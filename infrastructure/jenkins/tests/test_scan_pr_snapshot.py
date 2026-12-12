import hashlib
import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("scan_pr", ROOT / "infrastructure/jenkins/scripts/scan_pr_snapshot.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class SnapshotScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.archive = self.base / "source.tar"
        with tarfile.open(self.archive, "w") as tar:
            data = b"source\n"
            info = tarfile.TarInfo("main.py")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        self.archive_sha = mod.digest(self.archive)
        self.scanner = self.base / "gitleaks"
        self.scanner.write_bytes(b"scanner")
        self.scanner_sha = mod.digest(self.scanner)
        self.report = self.base / "report.json"

    def tearDown(self):
        self.tmp.cleanup()

    def fake(self, findings, code):
        calls = []
        def run(args, **kwargs):
            calls.append((args, kwargs))
            if args[-1] == "version":
                return subprocess.CompletedProcess(args, 0, "8.24.2\n", "")
            report = Path(args[args.index("--report-path") + 1])
            report.write_text(json.dumps(findings), encoding="utf-8")
            return subprocess.CompletedProcess(args, code, "", "")
        return calls, run

    def test_clean_scan_uses_trusted_config_and_sanitized_environment(self):
        calls, run = self.fake([], 0)
        result = mod.scan(self.archive, self.archive_sha, self.scanner, self.scanner_sha, self.report, run=run)
        self.assertEqual(result["status"], "PR_SNAPSHOT_SECRET_SCAN_PASS")
        self.assertFalse(result["history_scanned"])
        args, options = calls[1]
        self.assertIn("--ignore-gitleaks-allow", args)
        self.assertIn("--gitleaks-ignore-path", args)
        self.assertIn("--redact=100", args)
        self.assertNotIn("GITHUB_TOKEN", options["env"])
        self.assertEqual(options["env"]["AWS_EC2_METADATA_DISABLED"], "true")

    def test_findings_are_sanitized_and_fail(self):
        fake_secret = "example-sensitive-value"
        finding = {"RuleID": "generic-api-key", "StartLine": 1, "EndLine": 1,
                   "Secret": fake_secret, "Match": fake_secret, "File": fake_secret}
        _, run = self.fake([finding], 10)
        result = mod.scan(self.archive, self.archive_sha, self.scanner, self.scanner_sha, self.report, run=run)
        self.assertEqual(result["status"], "PR_SNAPSHOT_SECRET_SCAN_FAIL")
        self.assertNotIn(fake_secret, self.report.read_text())

    def test_wrong_scanner_or_archive_stops_without_report(self):
        with self.assertRaises(ValueError):
            mod.scan(self.archive, self.archive_sha, self.scanner, "0" * 64, self.report)
        with self.assertRaises(ValueError):
            mod.scan(self.archive, "0" * 64, self.scanner, self.scanner_sha, self.report)
        self.assertFalse(self.report.exists())

    def test_mismatch_exit_and_findings_stops(self):
        _, run = self.fake([], 10)
        with self.assertRaises(ValueError):
            mod.scan(self.archive, self.archive_sha, self.scanner, self.scanner_sha, self.report, run=run)
        self.assertFalse(self.report.exists())

    def test_existing_report_is_preserved(self):
        self.report.write_bytes(b"preserve")
        with self.assertRaises(ValueError):
            mod.scan(self.archive, self.archive_sha, self.scanner, self.scanner_sha, self.report)
        self.assertEqual(self.report.read_bytes(), b"preserve")


if __name__ == "__main__":
    unittest.main()