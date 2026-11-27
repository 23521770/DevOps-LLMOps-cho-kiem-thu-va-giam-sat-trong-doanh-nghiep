"""Kiểm preflight bundle bằng dữ liệu giả; không dùng AWS/Kubernetes."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "ansible/scripts/inspect_kb_handoff.py"
spec = importlib.util.spec_from_file_location("kb_preflight", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.corpus = self.root / "corpus"
        self.corpus.write_bytes(b"corpus")
        recipe = {"corpus_hash": hashlib.sha256(b"corpus").hexdigest(), "version": 1}
        sid = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()[:20]
        self.manifest = {"schema_version": 1, "status": "ready", "snapshot_id": sid,
                         "collection": "example", "recipe": recipe, "doc_ids": ["1"],
                         "documents": 1, "chunks": 3}
        self.snapshot = b"snapshot"
        self.archive = self.root / "bundle.zip"

    def make(self, *, extra=False, corrupt=False):
        data = json.dumps(self.manifest).encode()
        sha = lambda b: hashlib.sha256(b).hexdigest()
        descriptor = {"schema_version": 1, "status": "ready", "single_node_collection": True,
                      "snapshot_id": self.manifest["snapshot_id"], "collection": "example",
                      "qdrant_version": "1.19.2", "content_sha256": "a" * 64,
                      "files": {"kb-manifest.json": {"bytes": len(data), "sha256": sha(data)},
                                "collection.snapshot": {"bytes": len(self.snapshot), "sha256": sha(self.snapshot)}}}
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("bundle.json", json.dumps(descriptor))
            z.writestr("kb-manifest.json", data)
            z.writestr("collection.snapshot", b"badvalue" if corrupt else self.snapshot)
            if extra:
                z.writestr("../other", "x")
        return hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def test_valid(self):
        result = mod.inspect(self.archive, self.make(), self.corpus)
        self.assertEqual(result["documents"], 1)
        self.assertFalse(result["runtime_image_checked"])
        self.assertFalse(result["qdrant_restored"])

    def test_archive_hash_mismatch(self):
        self.make()
        with self.assertRaises(ValueError): mod.inspect(self.archive, "0" * 64, self.corpus)

    def test_unexpected_path(self):
        sha = self.make(extra=True)
        with self.assertRaises(ValueError): mod.inspect(self.archive, sha, self.corpus)

    def test_snapshot_corruption(self):
        sha = self.make(corrupt=True)
        with self.assertRaises(ValueError): mod.inspect(self.archive, sha, self.corpus)

    def test_corpus_mismatch(self):
        sha = self.make()
        self.corpus.write_bytes(b"other")
        with self.assertRaises(ValueError): mod.inspect(self.archive, sha, self.corpus)

    def test_manifest_recipe_identity(self):
        self.manifest["recipe"]["version"] = 2
        sha = self.make()
        with self.assertRaises(ValueError): mod.inspect(self.archive, sha, self.corpus)

    def test_duplicate_doc_id(self):
        self.manifest["doc_ids"] = ["1", "1"]
        self.manifest["documents"] = 2
        sha = self.make()
        with self.assertRaises(ValueError): mod.inspect(self.archive, sha, self.corpus)


if __name__ == "__main__":
    unittest.main()
