import os
import sys
import json
import hashlib
import requests
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ollama-evaluation"))
from types import SimpleNamespace

from evaluation.io import read, save, digest
from local_collect import collect_fresh
from local_score_diagnostic import score
from rag_prototype.generator import PROMPT_VERSION
from evaluation.budget import Budget, BudgetExceeded
from evaluation.judge import Judge
from evaluation.ragas_metrics import RagasScorer
from evaluation.quality_gate import scores

root = Path(os.environ["DATA"])
manifest = read(root / "manifest.json")

assert manifest["status"] == "EXTERNAL_MATCHED_NOT_REVIEWED"
assert digest(root / "dataset.jsonl") == manifest["dataset_sha256"]
assert digest(root / "corpus.jsonl") == manifest["corpus_sha256"]

model = "au.anthropic.claude-haiku-4-5-20251001-v1:0"
region = "ap-southeast-2"

assert os.environ["AWS_REGION"] == region
assert os.environ["BEDROCK_MODEL_ID"] == model

os.environ.update({
    "CORPUS_PATH": str(root / "corpus.jsonl"),
    "QDRANT_MODE": "docker",
    "USE_MOCK_EMBEDDING": "false",
    "USE_PYVI": "true"
})

rows = [
    json.loads(line)
    for line in (root / "dataset.jsonl").read_text().splitlines()
]

assert len(rows) == manifest["count"]
assert len({r["id"] for r in rows}) == len(rows)

for row in rows:
    row["expected_status"] = (
        "ANSWERED" if row["kind"] == "answerable"
        else "INSUFFICIENT_EVIDENCE"
    )

answerable = [r for r in rows if r["kind"] == "answerable"]

assert answerable

action = sys.argv[1]
run = Path(sys.argv[2])
run.mkdir(parents=True, exist_ok=True)


cfg = read(Path("evaluation/config/evaluator.v1.json"))
cfg.update({
    "evaluator_id": "nt548-ragas-haiku-au-v1",
    "provider": "bedrock",
    "model_id": model,
    "region": region
})

config_hash = hashlib.sha256(
    json.dumps(cfg, sort_keys=True).encode()
).hexdigest()

kb = read(root / "kb-runtime.json")

assert kb["snapshot_id"] == manifest["snapshot_id"]

report = {
    "schema": "nt548-evaluation-v1",
    "source_commit": os.environ["CI_SOURCE_COMMIT"],
    "prompt_version": PROMPT_VERSION,
    "mock": False,
    "split": "ci",
    "config": cfg,
    "config_sha256": config_hash,
    "dataset_manifest_sha256": digest(root / "manifest.json"),
    "kb_manifest_sha256": digest(root / "kb-runtime.json"),
    "snapshot_id": kb["snapshot_id"],
    "selected_metrics": cfg["metrics"],
    "release_eligible": False
}


class AzureBudget(Budget):
    blocked = None

    def invoke(self, *args, **kwargs):
        if self.blocked:
            raise BudgetExceeded("Paid evaluation blocked")

        try:
            return super().invoke(*args, **kwargs)
        except Exception as exc:
            self.blocked = type(exc).__name__
            raise

    def summary(self):
        result = super().summary()
        result.update({
            "provider": "bedrock",
            "region": region,
            "blocked": self.blocked,
            "price_note": "Haiku Geo 1.10/5.50 USD per million tokens; estimate only"
        })
        return result

if action != "plan":
    assert os.environ.get("ALLOW_PAID") == "true"
    assert os.environ.get("AWS_BEARER_TOKEN_BEDROCK")

    budget = AzureBudget(
        os.environ["EVAL_LEDGER"],
        0,
        float(os.environ["BUDGET_USD"])
    )

    judge = Judge(cfg, budget)

if action == "plan":
    from rag_prototype.config import RAGConfig
    from rag_prototype.snapshots import load_manifest
    from rag_prototype.vector_store import QdrantVectorStore
    from huggingface_hub import try_to_load_from_cache

    assert len(rows) == 40
    assert len(answerable) == 27

    runtime_cfg = RAGConfig(
        corpus_path=str(root / "corpus.jsonl"),
        kb_manifest_path=str(root / "kb-runtime.json"),
        qdrant_mode="docker",
        qdrant_url=os.environ["QDRANT_URL"],
        qdrant_api_key="",
        use_mock_embedding=False,
        use_pyvi=True,
        llm_provider="mock"
    )

    verified = load_manifest(root / "kb-runtime.json", runtime_cfg)

    cached = try_to_load_from_cache(
        runtime_cfg.embedding_model_name,
        "model.safetensors",
        revision=runtime_cfg.embedding_revision,
        cache_dir=os.environ["EMBEDDING_CACHE_PATH"]
    )

    assert isinstance(cached, str) and Path(cached).is_file()

    store = QdrantVectorStore(
        mode="docker",
        url=runtime_cfg.qdrant_url,
        collection_name=verified["collection"],
        vector_dim=runtime_cfg.vector_dim,
        create_if_missing=False
    )

    try:
        store.activate_snapshot(
            verified["snapshot_id"],
            verified["chunks"],
            verified["doc_ids"]
        )
    finally:
        store.close()

    result = {
        "status": "EVALUATION_PREFLIGHT_PASS",
        "source_commit": report["source_commit"],
        "prompt_version": PROMPT_VERSION,
        "dataset_cases": len(rows),
        "answerable_cases": len(answerable),
        "documents": verified["documents"],
        "chunks": verified["chunks"],
        "snapshot_id": verified["snapshot_id"],
        "model_id": model, "region": region,
        "model_called": False,
        "release_eligible": False
    }

    save(run / "preflight.json", result)
    print(json.dumps(result, indent=2))


elif action == "collect":
    from evaluation.runtime import Runtime

    runtime = Runtime(root / "kb-runtime.json", cfg, budget)

    dataset = SimpleNamespace(
        cases=rows,
        manifest_hash=report["dataset_manifest_sha256"]
    )

    report["selected_ids"] = [r["id"] for r in rows]


    sys.exit(collect_fresh(
        dataset, runtime, report,
        run / "collect.json", budget
    ))

elif action == "score":
    collected = read(run / "collect.json")
    budget.blocked = collected.get("budget", {}).get("blocked")

    assert collected["config_sha256"] == config_hash
    assert collected["source_commit"] == report["source_commit"]
    assert collected["prompt_version"] == PROMPT_VERSION
    assert collected["kb_manifest_sha256"] == report["kb_manifest_sha256"]
    assert collected["status"] in {"COMPLETE", "FAIL"}

    dataset = SimpleNamespace(
        cases=answerable,
        manifest_hash=report["dataset_manifest_sha256"],
        rubrics={}
    )

    report["selected_ids"] = [r["id"] for r in answerable]

    scorer = RagasScorer(
        cfg, judge, os.environ["EMBEDDING_CACHE_PATH"]
    )

    assert not (run / "score-diagnostic.json").exists()

    sys.exit(score(
        dataset, collected, scorer, None,
        report, run / "score-diagnostic.json", budget
    ))

else:
    raise ValueError("Chỉ hỗ trợ plan, collect, score")
