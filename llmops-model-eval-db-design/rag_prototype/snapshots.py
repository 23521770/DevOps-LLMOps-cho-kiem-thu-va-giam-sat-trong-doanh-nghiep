"""Manifest KB không chứa secrets; hash cấu hình và ghi atomic sau khi xác minh."""
import hashlib
import importlib.metadata
import json
import os
import tempfile
from pathlib import Path

CHUNKER_VERSION = "legal-spans-v4-metadata"


def recipe(cfg, doc_limit, article_limit):
    packages = (("pyvi",) if cfg.use_pyvi else ()) + (() if cfg.use_mock_embedding else (
        "sentence-transformers", "transformers", "tokenizers", "torch"))
    versions = {}
    for name in packages:
        try:
            versions[name] = importlib.metadata.version(name).split("+")[0]
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "not-installed"
    return {"corpus_hash": hashlib.sha256(Path(cfg.corpus_path).read_bytes()).hexdigest(),
        "doc_limit": doc_limit, "article_limit": article_limit,
        "chunker_version": CHUNKER_VERSION, "max_tokens": cfg.chunk_max_tokens,
        "overlap_tokens": cfg.chunk_overlap_tokens, "pyvi": cfg.use_pyvi,
        "embedding": "mock-v2" if cfg.use_mock_embedding else cfg.embedding_model_name,
        "revision": None if cfg.use_mock_embedding else cfg.embedding_revision,
        "embedding_dim": cfg.vector_dim, "distance": "Cosine", "packages": versions}


def identifier(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:20]


def save_manifest(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load_manifest(path, cfg):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("status") != "ready":
        raise ValueError("Manifest chưa ready hoặc sai schema; chạy ingest trước.")
    spec = data.get("recipe", {})
    if spec != recipe(cfg, spec.get("doc_limit"), spec.get("article_limit")):
        raise ValueError("Corpus/model/revision/PyVi/dependencies khác manifest; dùng đúng môi trường hoặc build snapshot mới.")
    sid = identifier(spec)
    suffix = "mock" if cfg.use_mock_embedding else "bkai"
    if data.get("snapshot_id") != sid or data.get("collection") != f"{cfg.collection_name}_{suffix}_{sid}":
        raise ValueError("Snapshot/collection không khớp recipe.")
    ids = data.get("doc_ids")
    if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)) or data.get("documents") != len(ids):
        raise ValueError("Manifest có doc IDs/count không hợp lệ.")
    if type(data.get("chunks")) is not int or data["chunks"] < 1:
        raise ValueError("Manifest thiếu số chunks hợp lệ.")
    return data
