import hashlib
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("plan_pr_plugins", ROOT / "infrastructure/jenkins/scripts/plan_pr_plugins.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PluginPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.manager = self.base / "manager.jar"
        self.war = self.base / "jenkins.war"
        self.lock = self.base / "lock.json"
        self.manager.write_bytes(b"manager")
        self.war.write_bytes(b"war")
        self.manager_sha = hashlib.sha256(b"manager").hexdigest()
        self.war_sha = hashlib.sha256(b"war").hexdigest()
        self.data = {"plugins": [{"name": "git", "version": "1.2", "sha256": "a" * 64}]}
        self.lock.write_text(json.dumps(self.data), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self):
        return mod.plan(Path("java"), self.manager, self.manager_sha, self.war, self.war_sha, self.lock)

    def test_plan_is_no_download_and_captures_dependency_conflict(self):
        result = subprocess.CompletedProcess([], 1, "Plugin kubernetes depends on durable-task\n", "")
        with mock.patch.object(mod.subprocess, "run", return_value=result) as runner:
            report = self.invoke()
        self.assertEqual(report["status"], "PLUGIN_PLAN_BLOCKED")
        self.assertEqual(report["notices"], ["Plugin kubernetes depends on durable-task"])
        self.assertFalse(report["installed"])
        args = runner.call_args.args[0]
        self.assertIn("--no-download", args)
        self.assertIn("--latest", args)
        self.assertIn("kubernetes:4560.vc25b_83890c34", args)
        self.assertNotIn("--clean-download-directory", args)

    def test_pass_does_not_claim_runtime_verified(self):
        with mock.patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            report = self.invoke()
        self.assertEqual(report["status"], "PLUGIN_DEPENDENCIES_RESOLVED")
        self.assertFalse(report["runtime_verified"])
        self.assertFalse(report["security_scan_verified"])
        self.assertTrue(report["security_review_required"])

    def test_proposal_is_explicit_and_does_not_mutate_lock(self):
        result = subprocess.CompletedProcess([], 0, "", "")
        before = self.lock.read_bytes()
        with mock.patch.object(mod.subprocess, "run", return_value=result) as runner:
            report = mod.plan(Path("java"), self.manager, self.manager_sha, self.war,
                              self.war_sha, self.lock, proposed=["git:2.0", "github:1.46.0.1"])
        self.assertIn("git:2.0", runner.call_args.args[0])
        self.assertIn("github:1.46.0.1", runner.call_args.args[0])
        self.assertEqual(self.lock.read_bytes(), before)
        self.assertTrue(report["proposal_only_not_a_lock"])
        with self.assertRaises(ValueError):
            mod.lock_plugins(self.data, ["git:2", "git:3"])

    def test_wrong_war_fails_before_process(self):
        self.war.write_bytes(b"changed")
        with mock.patch.object(mod.subprocess, "run") as runner:
            with self.assertRaises(ValueError):
                self.invoke()
        runner.assert_not_called()

    def test_rejects_duplicate_or_invalid_lock(self):
        entry = self.data["plugins"][0]
        for entries in ([entry, entry], [{"name": "../bad", "version": "1", "sha256": "a" * 64}],
                        [{"name": "kubernetes", "version": "1", "sha256": "a" * 64}]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                mod.lock_plugins({"plugins": entries})


if __name__ == "__main__":
    unittest.main()