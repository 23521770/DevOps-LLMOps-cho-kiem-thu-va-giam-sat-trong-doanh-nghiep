"""Fixture Git/scanner local; mọi repo, chuỗi giả và report được dọn sau test."""

import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("scan-secrets.py")
spec = importlib.util.spec_from_file_location("secret_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class SecretGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scanner = os.environ.get("GITLEAKS_BIN") or shutil.which("gitleaks")
        if not cls.scanner:
            raise RuntimeError("Cần Gitleaks 8.24.2 thật qua PATH hoặc GITLEAKS_BIN; không skip fixture.")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-secret-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / "source repo"
        self.repo.mkdir()
        self.git("init", "--quiet")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Local fixture")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", str(self.base / "no-hooks"))
        (self.repo / "README.txt").write_text("Source sạch để kiểm gate.\n", encoding="utf-8")
        self.commit()
        self.report = self.base / "report.json"

    def git(self, *args):
        result = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True)
        self.assertEqual(result.returncode, 0, "Fixture Git lỗi (không in nội dung source).")
        return result.stdout

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "Local fixture")

    def fake_secret(self):
        # Hex ngẫu nhiên không có định dạng token của provider và không được cấp phát.
        value = secrets.token_hex(24)
        (self.repo / "settings.txt").write_text(f'api_key = "{value}"\n', encoding="utf-8")
        return value

    def invoke(self, *extra, scanner=None, report=None, repo=None):
        return subprocess.run([
            sys.executable, str(SCRIPT), "--repo", str(repo or self.repo),
            "--gitleaks", str(scanner or self.scanner),
            "--report", str(report or self.report), *extra,
        ], capture_output=True)

    def test_clean_exit_zero(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(self.report.read_text())["findings"], [])

    def test_fake_secret_fails_and_is_redacted(self):
        value = self.fake_secret()
        self.commit()
        result = self.invoke()
        self.assertEqual(result.returncode, 1)
        report = self.report.read_text()
        self.assertNotIn(value.encode(), result.stdout + result.stderr)
        self.assertNotIn(value, report)
        findings = json.loads(report)["findings"]
        self.assertTrue(findings)
        self.assertNotIn("Secret", findings[0])
        self.assertNotIn("Match", findings[0])

    def test_missing_scanner_fails(self):
        result = self.invoke(scanner=self.base / "missing-scanner")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"install-gitleaks.py", result.stdout)
        self.assertFalse(self.report.exists())

    def test_invalid_git_checkout_fails(self):
        result = self.invoke(repo=self.base)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.report.exists())

    def test_unborn_head_fails(self):
        empty = self.base / "empty"
        empty.mkdir()
        subprocess.run(["git", "init", "--quiet", str(empty)], check=True, capture_output=True)
        self.assertEqual(self.invoke(repo=empty).returncode, 2)

    def test_untracked_and_modified_files_are_outside_head_scope(self):
        self.fake_secret()
        (self.repo / "README.txt").write_text("Local edit only\n", encoding="utf-8")
        self.assertEqual(self.invoke().returncode, 0)

    def test_shallow_checkout_and_export_ignore_do_not_hide_head_secret(self):
        self.fake_secret()
        (self.repo / ".gitattributes").write_text("settings.txt export-ignore\n")
        self.commit()
        clone = self.base / "shallow"
        subprocess.run(["git", "clone", "--quiet", "--depth", "1", self.repo.as_uri(), str(clone)],
                       check=True, capture_output=True)
        self.assertEqual(self.invoke(repo=clone).returncode, 1)

    def test_repo_ignore_and_inline_allow_cannot_disable_gate(self):
        value = self.fake_secret()
        (self.repo / "settings.txt").write_text(f'api_key = "{value}" # gitleaks:allow\n')
        (self.repo / ".gitleaks.toml").write_text('title = "No rules"\n')
        (self.repo / ".gitignore").write_text("settings.txt\n")
        self.git("add", "--force", "settings.txt")
        self.commit()
        self.assertEqual(self.invoke().returncode, 1)

    def test_report_inside_repo_and_stale_report_fail(self):
        self.assertEqual(self.invoke(report=self.repo / "report.json").returncode, 2)
        self.report.write_text("stale")
        self.assertEqual(self.invoke().returncode, 2)
        self.assertEqual(self.report.read_text(), "stale")

    def test_old_deleted_secret_is_outside_snapshot_scope(self):
        self.fake_secret()
        self.commit()
        (self.repo / "settings.txt").unlink()
        self.commit()
        self.assertEqual(self.invoke().returncode, 0)

    def test_scanner_errors_and_wrong_version_fail_closed(self):
        real_run = gate.run

        for mode in ("version", "scan", "error-one", "missing-report", "bad-json", "mismatch"):
            def failing_run(args, **kwargs):
                if args[0] != "git":
                    if args[1] == "version" and mode == "version":
                        return subprocess.CompletedProcess(args, 0, b"0.0.0\n", b"")
                    if args[1] == "dir":
                        if mode in ("bad-json", "mismatch"):
                            raw = Path(args[args.index("--report-path") + 1])
                            raw.write_text("invalid" if mode == "bad-json" else "[]")
                            if mode == "bad-json":
                                # GateError và JSONDecodeError đều phải trở thành exit 2 qua main.
                                return subprocess.CompletedProcess(args, 10, b"", b"")
                        code = {"missing-report": 0, "error-one": 1, "mismatch": 10}.get(mode, 2)
                        return subprocess.CompletedProcess(args, code, b"", b"private diagnostic")
                return real_run(args, **kwargs)

            with self.subTest(mode=mode), patch.object(gate, "run", side_effect=failing_run):
                with self.assertRaises((gate.GateError, ValueError)):
                    gate.scan(self.repo, self.scanner, self.report)
            self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
