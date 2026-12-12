"""Fixture runner PR; chỉ chạy subprocess giả, không gọi cloud hoặc code PR."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("pr_checks", ROOT / "infrastructure/jenkins/scripts/run_pr_source_checks.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SourceChecksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root / "fixture"
        self.src.mkdir()
        entries = {}
        for name in mod.contract.FILES:
            data = ("fixture " + name).encode()
            path = self.src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            entries[name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        self.contract = self.root / "contract.json"
        self.contract.write_text(json.dumps({"schema": 1, "trusted_commit": "a" * 40, "files": entries}))
        self.archive = self.root / "source.tar"
        with tarfile.open(self.archive, "w") as tar:
            for name in mod.contract.FILES:
                tar.add(self.src / name, arcname=name, recursive=False)
        self.report = self.root / "report.json"
        self.report.write_text(json.dumps({"status": "PR_SNAPSHOT_SECRET_SCAN_PASS",
            "archive_sha256": digest(self.archive), "scanner_sha256": "b" * 64,
            "findings": [], "source_executed": False}))
        self.receipt = self.root / "result.json"
        self.receipt.write_text(json.dumps({"status": "PR_SNAPSHOT_PREPARED", "head_sha": "c" * 40,
            "github_head_base_checked_twice": True, "secret_findings": 0,
            "snapshot_sha256": digest(self.archive), "secret_report_sha256": digest(self.report),
            "scanner_sha256": "b" * 64, "contract_sha256": digest(self.contract)}))
        self.receipt_sha = digest(self.receipt)
        self.bin = self.root / "tools"
        self.bin.mkdir()
        self.python, self.node, self.npm = (self.bin / name for name in ("python", "node", "npm"))
        for path in (self.python, self.node, self.npm):
            path.write_text("fixture")
            path.chmod(0o700)
        self.modules = self.root / "node_modules"
        self.modules.mkdir()
        (self.modules / "fixture").write_text("dependency")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, runner):
        with mock.patch.object(mod.os, "geteuid", return_value=1000, create=True):
            return mod.run_checks(self.archive, self.receipt, self.receipt_sha, self.report,
                                  self.contract, self.python, self.node, self.npm, self.modules, runner=runner)

    def test_success_runs_fixed_stages_with_clean_environment(self):
        calls = []
        def runner(command, **kwargs):
            calls.append((command, kwargs))
            return SimpleNamespace(returncode=0)
        with mock.patch.dict(os.environ, {"AWS_SECRET_ACCESS_KEY": "secret", "GITHUB_TOKEN": "token",
                                         "SSH_AUTH_SOCK": "/sensitive"}, clear=False):
            result = self.call(runner)
        self.assertEqual(result["status"], "PR_SOURCE_CHECKS_PASS")
        self.assertEqual(len(calls), 6)
        self.assertFalse(result["full_ci_verified"])
        self.assertFalse(result["network_isolation_verified"])
        for command, options in calls:
            self.assertIsInstance(command, list)
            self.assertNotIn("AWS_SECRET_ACCESS_KEY", options["env"])
            self.assertNotIn("GITHUB_TOKEN", options["env"])
            self.assertNotIn("SSH_AUTH_SOCK", options["env"])
            self.assertEqual(options["env"]["AWS_EC2_METADATA_DISABLED"], "true")

    def test_receipt_tampering_blocks_before_code(self):
        self.receipt.write_text("{}")
        runner = mock.Mock()
        with self.assertRaises(ValueError):
            self.call(runner)
        runner.assert_not_called()

    def test_report_tampering_blocks_before_code(self):
        self.report.write_text("{}")
        runner = mock.Mock()
        with self.assertRaises(ValueError):
            self.call(runner)
        runner.assert_not_called()

    def test_archive_tampering_blocks_before_code(self):
        with self.archive.open("ab") as out:
            out.write(b"x")
        runner = mock.Mock()
        with self.assertRaises(ValueError):
            self.call(runner)
        runner.assert_not_called()

    def test_contract_change_blocks_before_code(self):
        self.contract.write_text("{}")
        runner = mock.Mock()
        with self.assertRaises(ValueError):
            self.call(runner)
        runner.assert_not_called()

    def test_pr_dependency_change_blocks_before_code(self):
        (self.src / "frontend/package-lock.json").write_text("changed dependency")
        with tarfile.open(self.archive, "w") as tar:
            for name in mod.contract.FILES:
                tar.add(self.src / name, arcname=name, recursive=False)
        report = json.loads(self.report.read_text())
        report["archive_sha256"] = digest(self.archive)
        self.report.write_text(json.dumps(report))
        receipt = json.loads(self.receipt.read_text())
        receipt["snapshot_sha256"] = digest(self.archive)
        receipt["secret_report_sha256"] = digest(self.report)
        self.receipt.write_text(json.dumps(receipt))
        self.receipt_sha = digest(self.receipt)
        runner = mock.Mock()
        with self.assertRaisesRegex(ValueError, "Dependency"):
            self.call(runner)
        runner.assert_not_called()

    def test_stage_failure_stops_before_next_stage(self):
        runner = mock.Mock(side_effect=[SimpleNamespace(returncode=0), SimpleNamespace(returncode=7)])
        result = self.call(runner)
        self.assertEqual(result["status"], "PR_SOURCE_CHECKS_FAILED")
        self.assertEqual(result["failed"], "rag-python")
        self.assertEqual(runner.call_count, 2)

    def test_timeout_does_not_report_success(self):
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired(["fixture"], 1))
        result = self.call(runner)
        self.assertEqual(result["status"], "PR_SOURCE_CHECKS_TIMEOUT")
        self.assertEqual(result["failed"], "root-python")

    def test_root_execution_rejected(self):
        if not hasattr(mod.os, "geteuid"):
            self.skipTest("Kiểm UID dành cho Linux")
        runner = mock.Mock()
        with mock.patch.object(mod.os, "geteuid", return_value=0):
            with self.assertRaisesRegex(ValueError, "root"):
                mod.run_checks(self.archive, self.receipt, self.receipt_sha, self.report,
                               self.contract, self.python, self.node, self.npm, self.modules, runner=runner)
        runner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
