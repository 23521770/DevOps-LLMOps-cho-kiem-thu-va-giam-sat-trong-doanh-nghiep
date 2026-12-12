import argparse
import hashlib
import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("alpine", ROOT / "infrastructure/jenkins/scripts/build_pr_plugin_alpine.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class AlpineImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.archive, self.prepare, self.lock_path = self.base / "bundle.tar", self.base / "prepare.sh", self.base / "lock.json"
        self.prepare.write_bytes(b"prepare")
        self.sha_patch = mock.patch.object(mod, "PREPARE_SHA", hashlib.sha256(b"prepare").hexdigest())
        self.sha_patch.start()
        self.data = b"plugin"
        with tarfile.open(self.archive, "w") as tar:
            m = tarfile.TarInfo("git.jpi")
            m.size = len(self.data)
            tar.addfile(m, io.BytesIO(self.data))
        self.lock = {"archive_sha256": mod.digest(self.archive),
                     "plugins": [{"name": "git", "sha256": hashlib.sha256(self.data).hexdigest()}]}
        self.lock_path.write_text(json.dumps(self.lock), encoding="utf-8")
        self.args = argparse.Namespace(action="plan", archive=self.archive, lock=self.lock_path,
                                      prepare=self.prepare, image_tag="nt548-jenkins-plugin-candidate:alpine-test",
                                      patched=False, apk_ca=None)

    def tearDown(self):
        self.sha_patch.stop()
        self.tmp.cleanup()

    def test_plan_marks_experimental_without_deploy(self):
        with mock.patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            result = mod.run(self.args)
        self.assertEqual(result["plugins"], 1)
        self.assertTrue(result["experimental"])
        self.assertFalse(result["deployed"])

    def test_bad_prepare_and_archive_are_rejected(self):
        self.prepare.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            mod.validate(self.archive, self.lock, self.prepare)
        self.prepare.write_bytes(b"prepare")
        self.lock["plugins"][0]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            mod.validate(self.archive, self.lock, self.prepare)

    def test_existing_tag_blocks_build(self):
        self.args.action = "build"
        with mock.patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            with self.assertRaisesRegex(ValueError, "Tag"):
                mod.run(self.args)

    def test_patch_requires_ca(self):
        self.args.patched = True
        with self.assertRaisesRegex(ValueError, "CA"):
            mod.run(self.args)

    def test_wrong_tag_rejected(self):
        self.args.image_tag = "production:latest"
        with self.assertRaises(ValueError):
            mod.run(self.args)


if __name__ == "__main__":
    unittest.main()