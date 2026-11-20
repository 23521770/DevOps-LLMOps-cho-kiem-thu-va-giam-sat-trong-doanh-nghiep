"""Snapshot bền vững: không phục vụ build dở, không tự ghi khi restart."""
import json
from dataclasses import replace
from unittest.mock import patch

import pytest

from rag_prototype import RAGConfig, RAGPipeline
from rag_prototype.snapshots import identifier, load_manifest, recipe


@pytest.fixture
def setup_kb(tmp_path):
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_text(json.dumps({"id": "doc", "title": "Luật mẫu", "so_ky_hieu": "TEST",
        "full_text": "Điều 1. Phạm vi\n1. Quy định đấu thầu.\nĐiều 2. Áp dụng\nNội dung.",
        "tinh_trang_hieu_luc": "snapshot nghiên cứu"}, ensure_ascii=False), encoding="utf-8")
    cfg = RAGConfig(corpus_path=str(corpus), qdrant_mode="local",
        qdrant_local_path=str(tmp_path / "qdrant"), use_mock_embedding=True,
        use_pyvi=False, llm_provider="mock", kb_manifest_path="", sample_article_limit=0)
    return cfg, tmp_path / "kb.json"


def build(cfg, path):
    pipeline = RAGPipeline(cfg)
    try:
        return pipeline.build_snapshot(path)
    finally:
        pipeline.close()


def test_reopen_never_ingests_and_keeps_metadata(setup_kb):
    cfg, path = setup_kb
    summary = build(cfg, path)
    with patch.object(RAGPipeline, "ingest_sample", side_effect=AssertionError("must not ingest")):
        pipeline = RAGPipeline(replace(cfg, kb_manifest_path=str(path)))
        try:
            result = pipeline.query("đấu thầu")
            assert result["snapshot_id"] == summary["snapshot_id"]
            assert result["retrieved_contexts"][0]["payload"]["source_metadata"]["tinh_trang_hieu_luc"]
        finally:
            pipeline.close()


def test_ready_build_is_idempotent(setup_kb):
    cfg, path = setup_kb
    first = build(cfg, path)
    with patch.object(RAGPipeline, "ingest_sample", side_effect=AssertionError("must not ingest")):
        assert build(cfg, path) == first


def test_incomplete_build_is_rejected_and_can_retry(setup_kb):
    cfg, path = setup_kb
    with patch.object(RAGPipeline, "ingest_sample", side_effect=RuntimeError("fixture failure")):
        with pytest.raises(RuntimeError):
            build(cfg, path)
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "building"
    with pytest.raises(ValueError, match="ready"):
        load_manifest(path, cfg)
    assert build(cfg, path)["status"] == "ready"
    assert not path.with_suffix(".json.lock").exists()


@pytest.mark.parametrize("change", ["corpus", "revision", "pyvi", "collection", "count", "doc_ids"])
def test_incompatible_or_tampered_snapshot_fails(setup_kb, change):
    cfg, path = setup_kb
    summary = build(cfg, path)
    if change == "corpus":
        with open(cfg.corpus_path, "a", encoding="utf-8") as stream:
            stream.write("\n")
    elif change == "revision":
        # Model thật cần so revision; mock không dùng revision.
        summary["recipe"]["revision"] = "changed"
    elif change == "pyvi":
        cfg.use_pyvi = True
    elif change == "collection":
        summary["collection"] = "missing"
    elif change == "count":
        summary["chunks"] += 1
    else:
        summary["doc_ids"] = ["unknown"]
    path.write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises((ValueError, RuntimeError)):
        p = RAGPipeline(replace(cfg, kb_manifest_path=str(path)))
        p.close()


def test_new_recipe_uses_new_collection_old_snapshot_still_readable(setup_kb):
    cfg, path = setup_kb
    first = build(cfg, path)
    cfg2 = replace(cfg, sample_article_limit=1)
    second_path = path.with_name("second.json")
    second = build(cfg2, second_path)
    assert first["collection"] != second["collection"]
    p = RAGPipeline(replace(cfg, kb_manifest_path=str(path)))
    assert p.snapshot_id == first["snapshot_id"]
    p.close()


def test_torch_upgrade_requires_new_snapshot_identity(setup_kb):
    cfg, path = setup_kb
    cfg = replace(cfg, use_mock_embedding=False)
    versions = {"torch": "2.7.1", "sentence-transformers": "6.0.0", "transformers": "5.13.1", "tokenizers": "0.22.2"}
    with patch("rag_prototype.snapshots.importlib.metadata.version", side_effect=lambda name: versions[name]):
        old_recipe = recipe(cfg, 1, 0)
        path.write_text(json.dumps({"schema_version": 1, "status": "ready", "recipe": old_recipe}), encoding="utf-8")
        versions["torch"] = "2.10.0"
        assert identifier(recipe(cfg, 1, 0)) != identifier(old_recipe)
        with pytest.raises(ValueError, match="dependencies khác manifest"):
            load_manifest(path, cfg)


def test_writer_lock_does_not_get_removed(setup_kb):
    cfg, path = setup_kb
    lock = path.with_suffix(".json.lock")
    lock.write_text("another writer")
    with pytest.raises(ValueError, match="khóa"):
        build(cfg, path)
    assert lock.read_text() == "another writer"


def test_explicit_source_scope_is_enforced_in_qdrant_and_unknown_source_refuses(setup_kb):
    cfg, path = setup_kb
    corpus = __import__("pathlib").Path(cfg.corpus_path)
    row = json.loads(corpus.read_text(encoding="utf-8"))
    row["so_ky_hieu"] = "22/2023/QH15"
    other = {**row, "id": "other", "so_ky_hieu": "43/2013/QH13"}
    corpus.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in [row, other]), encoding="utf-8")
    cfg.sample_doc_limit = 2
    build(cfg, path)
    p = RAGPipeline(replace(cfg, kb_manifest_path=str(path)))
    try:
        r = p.query("Điều 1 Luật số 22/2023/QH15 quy định gì?")
        assert r["retrieved_contexts"]
        assert all(h["payload"]["document_number"] == "22/2023/QH15" and
                   h["payload"]["article_number"] == "Điều 1" for h in r["retrieved_contexts"])
        assert p.query("Điều 999 Luật số 22/2023/QH15") ["status"] == "INSUFFICIENT_EVIDENCE"
        assert p.query("Luật số 99/2099/QH99") ["status"] == "INSUFFICIENT_EVIDENCE"
        assert not p._explicit_scope("Điều 1 quy định gì?")["article_numbers"]
    finally:
        p.close()


def test_failure_after_qdrant_write_can_retry_without_breaking_old_kb(setup_kb):
    from rag_prototype.vector_store import QdrantVectorStore
    cfg, path = setup_kb
    first = build(cfg, path)
    next_path = path.with_name("next.json")
    next_cfg = replace(cfg, sample_article_limit=1)
    with patch.object(QdrantVectorStore, "activate_snapshot", side_effect=RuntimeError("failure after write")):
        with pytest.raises(RuntimeError):
            build(next_cfg, next_path)
    assert json.loads(next_path.read_text(encoding="utf-8"))["status"] == "building"
    p = RAGPipeline(replace(cfg, kb_manifest_path=str(path)))
    try:
        assert p.snapshot_id == first["snapshot_id"]
        assert p.query("test")["status"] == "DEMO_MOCK"
        with pytest.raises(ValueError, match="chỉ đọc"):
            p.ingest_sample()
    finally:
        p.close()
    assert build(next_cfg, next_path)["status"] == "ready"


def test_api_restart_and_dependency_readiness(setup_kb, monkeypatch):
    from fastapi.testclient import TestClient
    from rag_prototype import service
    cfg, path = setup_kb
    summary = build(cfg, path)
    monkeypatch.setenv("OTEL_TRACES_SAMPLER_ARG", "0")
    monkeypatch.setattr(service, "RAGConfig", lambda: replace(cfg, kb_manifest_path=str(path)))
    for _ in range(2):
        with patch.object(RAGPipeline, "ingest_sample", side_effect=AssertionError("must not ingest")):
            with TestClient(service.app) as client:
                assert client.get("/health/live").status_code == 200
                assert client.get("/health/ready").status_code == 200
                assert client.get("/version").json()["snapshot_id"] == summary["snapshot_id"]
                assert client.post("/ask", json={"question": "đấu thầu"}).json()["status"] == "DEMO_MOCK"
                assert client.post("/ask", json={"question": "  "}).status_code == 422
                with patch.object(service.app.state.pipeline.vector_store.client, "count", side_effect=OSError):
                    assert client.get("/health/ready").status_code == 503
                    assert client.get("/health/live").status_code == 200


def test_generator_structured_refusal_does_not_depend_on_exact_sentence():
    from rag_prototype.generator import LLMGenerator
    gen = LLMGenerator(provider="bedrock")
    context = [{"payload": {"chunk_id": "doc:1", "text_raw": "tham khảo"}}]
    with patch.object(gen, "_generate_bedrock", return_value=(json.dumps({
            "status": "INSUFFICIENT_EVIDENCE", "answer": "Nguồn này chưa đủ thông tin."}), {"input": 20, "output": 10})):
        assert gen.generate_result("question", context)["status"] == "INSUFFICIENT_EVIDENCE"
    # Tái hiện response Bedrock thật: JSON được bao bởi code fence.
    with patch.object(gen, "_generate_bedrock", return_value=('```json\n' + json.dumps({
            "status": "INSUFFICIENT_EVIDENCE", "answer": "Nguồn chưa đủ."}) + '\n```', None)):
        assert gen.generate_result("question", context)["status"] == "INSUFFICIENT_EVIDENCE"


def test_only_known_citation_wrapper_is_normalized(setup_kb):
    cfg, path = setup_kb
    build(cfg, path)
    p = RAGPipeline(replace(cfg, kb_manifest_path=str(path)))
    try:
        source = p.query("đấu thầu")["sources"][0]["chunk_id"]
        with patch.object(p.generator, "generate_result", return_value={"status": "ANSWERED",
                "answer": f"Nguồn [chunk_id: {source}]", "token_usage": None}):
            result = p.query("đấu thầu")
            assert result["status"] == "ANSWERED" and f"[{source}]" in result["answer"]
        with patch.object(p.generator, "generate_result", return_value={"status": "INSUFFICIENT_EVIDENCE",
                "answer": "Không có căn cứ [chunk_id: fake:source]", "token_usage": None}):
            assert p.query("đấu thầu")["status"] == "ERROR"
    finally:
        p.close()


@pytest.mark.parametrize("answer", ['not json', '{"status":"ok","answer":"text"}',
    '{"status":"ANSWERED","answer":""}', '[]'])
def test_generator_malformed_envelope_is_error(answer):
    from rag_prototype.generator import LLMGenerator, ProviderError
    gen = LLMGenerator(provider="bedrock")
    with patch.object(gen, "_generate_bedrock", return_value=(answer, None)):
        with pytest.raises(ProviderError, match="JSON|status"):
            gen.generate_result("question", [{"payload": {"text_raw": "test"}}])
