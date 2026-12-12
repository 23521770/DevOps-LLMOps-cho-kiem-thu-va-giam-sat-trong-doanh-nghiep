import argparse
import hashlib
import importlib.util
import json
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("bundle", ROOT / "infrastructure/jenkins/scripts/build_pr_plugin_candidate.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.manager = self.base / "manager.jar"
        self.war = self.base / "jenkins.war"
        self.lock = self.base / "lock.json"
        self.manager.write_bytes(b"manager")
        self.war.write_bytes(b"war")
        self.lock.write_text(json.dumps({"base_image": "example@sha256:" + "b" * 64,
                           "plugins": [{"name": "git", "version": "1.2", "sha256": "a" * 64}]}), encoding="utf-8")
        self.args = argparse.Namespace(action="build", java=Path("java"), manager=self.manager,
            manager_sha256=hashlib.sha256(b"manager").hexdigest(), war=self.war,
            war_sha256=hashlib.sha256(b"war").hexdigest(), lock=self.lock,
            output=self.base / "result", truststore=self.war)

    def tearDown(self):
        self.tmp.cleanup()

    def fake_manager(self, command, **kwargs):
        folder = Path(command[command.index("--plugin-download-directory") + 1])
        requested = command[command.index("--plugins") + 1:]
        for item in requested:
            name, version = item.split(":", 1)
            with zipfile.ZipFile(folder / (name + ".jpi"), "w") as archive:
                archive.writestr("META-INF/MANIFEST.MF", "Short-Name: " + name + "\nPlugin-Version: " + version + "\n")
        return subprocess.CompletedProcess(command, 0, "fixture", "")

    def test_build_records_unverified_candidate(self):
        with mock.patch.object(module.subprocess, "run", side_effect=self.fake_manager):
            result = module.build(self.args)
        self.assertEqual(result["status"], "CANDIDATE_BUNDLE_CREATED")
        self.assertFalse(result["security_scan_verified"])
        lock = json.loads((self.args.output / "plugins.lock.json").read_text(encoding="utf-8"))
        self.assertEqual(result["archive_sha256"], module.planner.digest(self.args.output / "candidate.tar"))
        with tarfile.open(self.args.output / "candidate.tar") as tar:
            self.assertEqual(len(tar.getmembers()), len(lock["plugins"]))

    def test_failed_manager_does_not_publish(self):
        with mock.patch.object(module.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "failed")):
            with self.assertRaises(ValueError):
                module.build(self.args)
        self.assertFalse(self.args.output.exists())

    def test_wrong_war_does_not_run_manager(self):
        self.war.write_bytes(b"changed")
        with mock.patch.object(module.subprocess, "run") as runner:
            with self.assertRaises(ValueError):
                module.build(self.args)
        runner.assert_not_called()

    def test_existing_output_is_preserved(self):
        self.args.output.mkdir()
        with self.assertRaises(ValueError):
            module.build(self.args)
        self.assertTrue(self.args.output.is_dir())

    def test_rejects_manifest_name_mismatch(self):
        folder = self.base / "plugins"
        folder.mkdir()
        with zipfile.ZipFile(folder / "git.jpi", "w") as archive:
            archive.writestr("META-INF/MANIFEST.MF", "Short-Name: other\nPlugin-Version: 1.2\n")
        with self.assertRaises(ValueError):
            module.validate_plugins(folder, ["git:1.2"])


if __name__ == "__main__":
    unittest.main()