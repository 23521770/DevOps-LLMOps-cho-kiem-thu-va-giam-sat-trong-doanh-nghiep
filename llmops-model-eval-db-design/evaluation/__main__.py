"""CLI local/CI dùng chung; plan không gọi model, collect và score opt-in paid."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from .budget import Budget, SONNET_MAX_OUTPUT_TOKENS, remaining
from .dataset import Dataset
from .io import digest, read, save

ROOT = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "collect", "score"])
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["dev", "ci", "behavior", "holdout"], default="dev")
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--metric", action="append", choices=["faithfulness", "answer_relevancy", "context_precision", "context_recall"])
    parser.add_argument("--allow-holdout", action="store_true")
    parser.add_argument("--config", type=Path, default=ROOT / "config/evaluator.sonnet.v1.json")
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--budget-start-total", type=float, required=True)
    parser.add_argument("--budget-usd", type=float, default=1)
    parser.add_argument("--kb-manifest", type=Path)
    parser.add_argument("--runtime-report", type=Path)
    parser.add_argument("--embedding-cache", default="/app/.hf-cache")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--allow-paid", action="store_true")
    args = parser.parse_args(argv)
    try:
        dataset = Dataset(args.dataset_dir, args.split, args.case_id, args.limit, args.allow_holdout)
        config = read(args.config)
        if args.metric and (args.command != "score" or len(set(args.metric)) != len(args.metric)):
            raise ValueError("--metric chỉ dùng score và không trùng")
        if config["model_id"] != "us.anthropic.claude-haiku-4-5-20251001-v1:0" or not 1 <= config["max_output_tokens"] <= 1024:
            raise ValueError("Model/output khác contract được duyệt")
        if "judge_model_id" in config or "judge_max_output_tokens" in config:
            if (config.get("judge_model_id") not in ("global.anthropic.claude-sonnet-4-5-20250929-v1:0", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
                    or not 1 <= config.get("judge_max_output_tokens", 0) <= SONNET_MAX_OUTPUT_TOKENS):
                raise ValueError("Judge/output khác contract được duyệt")
        available = remaining(args.ledger, args.budget_start_total, args.budget_usd)
        if args.command == "plan":
            print({"cases": [case["id"] for case in dataset.cases], "dataset": dataset.manifest_hash,
                   "evaluator_id": config["evaluator_id"], "remaining_reservation_usd": available,
                   "metrics": config["metrics"], "release_gate": False})
            return 0
        if not args.allow_paid or args.output_dir is None:
            raise ValueError("Cần --allow-paid và --output-dir")
        if available <= 0 or args.output_dir.exists():
            raise ValueError("Hết budget hoặc output đã tồn tại")
        if args.command == "collect" and (args.kb_manifest is None or not args.kb_manifest.exists()):
            raise ValueError("Collect cần KB manifest ready")
        if args.command == "collect" and read(args.kb_manifest).get("corpus_hash") != dataset.manifest["corpus_sha256"]:
            raise ValueError("KB và gold dataset khác corpus snapshot")
        if args.command == "score" and (args.runtime_report is None or not args.runtime_report.exists()):
            raise ValueError("Score cần report runtime thật")
        args.output_dir.mkdir(parents=True)
        report = {"schema_version": "nt548-evaluation-v1", "created_at": datetime.now(timezone.utc).isoformat(),
            "dataset_version": dataset.manifest["dataset_version"], "dataset_manifest_sha256": dataset.manifest_hash,
            "split": args.split, "selected_ids": [case["id"] for case in dataset.cases],
            "evaluator_id": config["evaluator_id"], "config_sha256": digest(args.config), "config": config,
            "selected_metrics": args.metric or config["metrics"],
            "mock": False, "human_calibration": "NOT_PERFORMED", "candidate_image_digest": None,
            "candidate_note": "Local pilot chưa phải artifact release gate"}
        budget = Budget(args.ledger, args.budget_start_total, args.budget_usd)
        output = args.output_dir / "report.json"
        report["status"] = "INITIALIZING"
        save(output, report)
        if args.command == "collect":
            import rag_prototype
            from rag_prototype.generator import PROMPT_VERSION, get_prompt_version
            from .provenance import source_identity
            report["source_sha256"] = source_identity(rag_prototype.__file__)
            report["prompt_version"] = get_prompt_version()
            from .runtime import Runtime
            from .runner import collect
            runtime = Runtime(args.kb_manifest.resolve(), config, budget)
            report["snapshot_id"] = runtime.pipeline.snapshot_id
            report["runtime_config"] = runtime.identity
            report["kb_manifest_sha256"] = digest(args.kb_manifest)
            return collect(dataset, runtime, report, output, budget)
        from .judge import Judge
        import rag_prototype
        from .provenance import source_identity
        report["source_sha256"] = source_identity(rag_prototype.__file__)
        from .ragas_metrics import RagasScorer
        from .behavior import BEHAVIOR_PROMPT_VERSION, score_behavior
        from .runner import score
        judge = Judge(config, budget)
        scorer = RagasScorer(config, judge, args.embedding_cache, args.metric) if any(case["kind"] == "answerable" for case in dataset.cases) else None
        collected = read(args.runtime_report)
        if any(case["kind"] != "answerable" for case in dataset.cases):
            report["behavior_prompt_version"] = BEHAVIOR_PROMPT_VERSION
        report["runtime_report_sha256"] = digest(args.runtime_report)
        return score(dataset, collected, scorer, lambda case, result, rubric: score_behavior(case, result, rubric, judge), report, output, budget)
    except Exception as error:
        if "output" in locals() and "report" in locals():
            report["status"], report["error_type"] = "ERROR", type(error).__name__
            if "budget" in locals():
                report["budget"] = budget.summary()
            save(output, report)
        print(f"Evaluator dừng ({type(error).__name__}): {error if isinstance(error, ValueError) else 'xem checkpoint; không tự retry'}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
