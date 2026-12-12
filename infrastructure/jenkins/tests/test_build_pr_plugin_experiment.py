import hashlib
import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("experiment", ROOT / "infrastructure/jenkins/scripts/build_pr_plugin_experiment.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.candidate = self.base / "candidate.tar"
        self.upstream = self.base / "upstream.tar"
        self.lock = self.base / "lock.json"
        self.output = self.base / "result"
        self.old, self.new = b"old", b"new"
        self.write_tar(self.candidate, self.old)
        self.write_tar(self.upstream, self.new)
        self.lock.write_text(json.dumps({"archive_sha256": module.digest(self.candidate),
            "plugins": [{"name": module.PLUGIN, "version": "1", "sha256": hashlib.sha256(self.old).hexdigest()}]}), encoding="utf-8")
        self.sha_patch = mock.patch.object(module, "EXPERIMENTAL_SHA", hashlib.sha256(self.new).hexdigest())
        self.archive_patch = mock.patch.object(module, "UPSTREAM_ARCHIVE_SHA", module.digest(self.upstream))
        self.sha_patch.start()
        self.archive_patch.start()

    def tearDown(self):
        self.sha_patch.stop()
        self.archive_patch.stop()
        self.tmp.cleanup()

    def write_tar(self, path, data):
        with tarfile.open(path, "w") as tar:
            entry = tarfile.TarInfo(module.PLUGIN + ".jpi")
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))

    def test_replaces_only_experimental_plugin(self):
        result = module.create(self.candidate, self.lock, self.upstream, self.output)
        self.assertTrue(result["experimental_unmerged"])
        self.assertFalse(result["deployed"])
        with tarfile.open(self.output / "candidate.tar") as tar:
            self.assertEqual(tar.extractfile(module.PLUGIN + ".jpi").read(), self.new)

    def test_wrong_upstream_hash_blocks_output(self):
        self.upstream.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            module.create(self.candidate, self.lock, self.upstream, self.output)
        self.assertFalse(self.output.exists())

    def test_existing_output_is_preserved(self):
        self.output.mkdir()
        with self.assertRaises(ValueError):
            module.create(self.candidate, self.lock, self.upstream, self.output)


if __name__ == "__main__":
    unittest.main()