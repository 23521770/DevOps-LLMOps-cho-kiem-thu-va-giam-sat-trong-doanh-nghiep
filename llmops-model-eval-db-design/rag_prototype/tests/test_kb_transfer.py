"""Export/restore fixtures: chặn sai gói và ghi đè trước mọi mutation."""
import json
from unittest.mock import MagicMock, Mock, patch

import pytest
from qdrant_client import QdrantClient, models

from rag_prototype import RAGConfig, RAGPipeline
from rag_prototype.kb_transfer import Transfer, inspect_bundle, fingerprint, MANIFEST, SNAPSHOT, DESCRIPTOR


@pytest.fixture
def bundle(tmp_path):
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_text(json.dumps({"id": "source", "title": "Fixture", "so_ky_hieu": "TEST",
        "full_text": "fixture content"}), encoding="utf-8")
    cfg = RAGConfig(corpus_path=str(corpus), qdrant_mode="local", qdrant_local_path=str(tmp_path / "db"),
        use_mock_embedding=True, use_pyvi=False, llm_provider="mock", kb_manifest_path="")
    manifest = tmp_path / "source.json"
    p = RAGPipeline(cfg)
    p.build_snapshot(manifest)
    p.close()
    transfer = Transfer(cfg)
    snapshot = MagicMock()
    snapshot.iter_content.return_value = [b"snapshot-fixture"]
    snapshot.__enter__.return_value = snapshot
    def fake_request(method, path, **kwargs):
        if path == "/cluster":
            return Mock(json=lambda: {"result": {"status": "disabled"}})
        if method == "POST":
            return Mock(json=lambda: {"result": {"name": "fixture.snapshot"}})
        return snapshot
    output = tmp_path / "release"
    with patch.object(transfer, "version", return_value="1.19.2"), \
            patch.object(transfer, "verify", return_value="a" * 64), \
            patch.object(transfer, "request", side_effect=fake_request):
        transfer.export(manifest, output)
    transfer.close()
    return cfg, output, tmp_path / "runtime.json"


def test_export_inspect_and_idempotent_export(bundle):
    cfg, folder, out = bundle
    descriptor, manifest = inspect_bundle(folder, cfg)
    assert descriptor["status"] == "ready" and manifest["documents"] == 1
    transfer = Transfer(cfg)
    with patch.object(transfer, "request") as request:
        assert transfer.export(folder / MANIFEST, folder) == descriptor
        request.assert_not_called()
    transfer.close()


@pytest.mark.parametrize("name", [MANIFEST, SNAPSHOT])
def test_corrupt_bundle_never_uploads(bundle, name):
    cfg, folder, out = bundle
    (folder / name).write_bytes(b"corrupt")
    transfer = Transfer(cfg)
    with patch.object(transfer, "request") as mutation:
        with pytest.raises(ValueError, match="Checksum"):
            transfer.restore(folder, out)
        mutation.assert_not_called()
    assert not out.exists()
    transfer.close()


def restore_patches(transfer, exists):
    transfer.version = Mock(return_value="1.19.2")
    transfer.request = Mock(return_value=Mock(json=lambda: {"result": {"status": "disabled"}}))
    response = Mock(status_code=200 if exists else 404)
    transfer.http.get = Mock(return_value=response)
    transfer.verify = Mock(return_value="a" * 64)


def test_restore_missing_uploads_once_then_publishes_manifest(bundle):
    cfg, folder, out = bundle
    transfer = Transfer(cfg)
    restore_patches(transfer, exists=False)
    assert transfer.restore(folder, out)["status"] == "verified"
    assert out.exists()
    upload = [c for c in transfer.request.call_args_list if c.args[0] == "POST"]
    assert len(upload) == 1
    assert upload[0].kwargs["params"]["priority"] == "snapshot"
    assert upload[0].kwargs["params"]["wait"] == "true"
    transfer.close()


def test_existing_collection_only_verified_never_overwritten_and_reruns(bundle):
    cfg, folder, out = bundle
    transfer = Transfer(cfg)
    restore_patches(transfer, exists=True)
    transfer.restore(folder, out)
    transfer.restore(folder, out)
    assert all(c.args[0] != "POST" for c in transfer.request.call_args_list)
    transfer.close()


def test_mismatching_existing_collection_or_partial_restore_not_published(bundle):
    cfg, folder, out = bundle
    transfer = Transfer(cfg)
    restore_patches(transfer, exists=True)
    transfer.verify.side_effect = ValueError("content mismatch")
    with pytest.raises(ValueError):
        transfer.restore(folder, out)
    assert not out.exists()
    assert all(c.args[0] != "POST" for c in transfer.request.call_args_list)
    transfer.close()


def test_version_mismatch_fails_before_restore(bundle):
    cfg, folder, out = bundle
    transfer = Transfer(cfg)
    transfer.version = Mock(return_value="1.20.0")
    with patch.object(transfer, "request") as mutation:
        with pytest.raises(ValueError, match="version"):
            transfer.restore(folder, out)
        mutation.assert_not_called()
    transfer.close()


def test_other_runtime_manifest_not_overwritten(bundle):
    cfg, folder, out = bundle
    out.write_text('{"other":"kb"}')
    transfer = Transfer(cfg)
    with patch.object(transfer, "request") as mutation:
        with pytest.raises(ValueError, match="KB khác"):
            transfer.restore(folder, out)
        mutation.assert_not_called()
    assert out.read_text() == '{"other":"kb"}'
    transfer.close()


def test_runtime_manifest_cannot_modify_immutable_bundle(bundle):
    cfg, folder, _ = bundle
    transfer = Transfer(cfg)
    with patch.object(transfer, "request") as mutation:
        with pytest.raises(ValueError, match="ngoài bundle"):
            transfer.restore(folder, folder / MANIFEST)
        mutation.assert_not_called()
    transfer.close()


def test_fingerprint_detects_payload_and_vectors_even_with_same_count():
    client = QdrantClient(":memory:")
    client.create_collection("kb", vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    def write(vector, text):
        client.upsert("kb", points=[models.PointStruct(id=1, vector=vector, payload={"text": text})])
    write([1.0, 0.0], "first")
    first = fingerprint(client, "kb")
    assert fingerprint(client, "kb") == first
    write([1.0, 0.0], "changed")
    assert fingerprint(client, "kb") != first
    write([0.0, 1.0], "first")
    assert fingerprint(client, "kb") != first
    client.close()


def test_auth_error_is_not_retried():
    import requests
    transfer = Transfer(RAGConfig())
    response = Mock(status_code=401)
    response.raise_for_status.side_effect = requests.HTTPError("unauthorized")
    transfer.http.get = Mock(return_value=response)
    with pytest.raises(requests.HTTPError):
        transfer.version()
    assert transfer.http.get.call_count == 1
    transfer.close()
