import importlib.util
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("prepare", ROOT / "infrastructure/jenkins/scripts/prepare_pr_snapshot.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PreparePrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.git_tmp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.git_tmp.name) / "repo"
        cls.repo.mkdir()
        def git(*args):
            return subprocess.check_output(["git", "-C", str(cls.repo), *args], stderr=subprocess.STDOUT)
        git("init", "-q")
        git("config", "user.name", "CI fixture")
        git("config", "user.email", "ci@example.invalid")
        git("config", "core.autocrlf", "false")
        for name in mod.contract.FILES:
            path = cls.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("trusted: " + name + "\n").encode())
        (cls.repo / "app.py").write_bytes(b"original\n")
        git("add", ".")
        git("commit", "-qm", "base")
        cls.base_sha = git("rev-parse", "HEAD").decode().strip()
        (cls.repo / "app.py").write_bytes(b"changed app\n")
        git("add", ".")
        git("commit", "-qm", "head")
        cls.head_sha = git("rev-parse", "HEAD").decode().strip()
        (cls.repo / "frontend/package-lock.json").write_bytes(b"changed dependency\n")
        git("add", ".")
        git("commit", "-qm", "dependency change")
        cls.changed_sha = git("rev-parse", "HEAD").decode().strip()

    @classmethod
    def tearDownClass(cls):
        cls.git_tmp.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.contract_file = self.base / "contract.json"
        mod.contract.create(self.repo, self.base_sha, self.contract_file)
        self.sha = mod.scanner.digest(self.contract_file)
        self.output = self.base / "handoff"
        self.payload = {"number": 82, "state": "open",
            "base": {"repo": {"full_name": mod.identity.REPO}, "ref": "main", "sha": self.base_sha},
            "head": {"repo": {"full_name": "fork/repo"}, "sha": self.head_sha}}

    def tearDown(self):
        self.tmp.cleanup()

    def fake_scan(self, archive, sha, scanner, scanner_sha, report):
        report.write_text('{"findings":[]}', encoding="utf-8")
        return {"status": "PR_SNAPSHOT_SECRET_SCAN_PASS"}

    def run_prepare(self, head=None):
        return mod.prepare(self.repo, 82, head or self.head_sha, self.base_sha, "main", "fixture-token",
                           None, self.contract_file, self.sha, self.base / "scanner", "0" * 64, self.output)

    def test_success_creates_handoff_after_double_identity_check(self):
        with mock.patch.object(mod.identity, "fetch", return_value=self.payload) as fetch,              mock.patch.object(mod.scanner, "scan", side_effect=self.fake_scan):
            result = self.run_prepare()
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(result["status"], "PR_SNAPSHOT_PREPARED")
        self.assertFalse(result["pod_transfer_verified"])
        self.assertTrue((self.output / "source.tar").is_file())
        receipt = json.loads((self.output / "result.json").read_text())
        self.assertEqual(receipt["secret_report_sha256"], mod.scanner.digest(self.output / "secret-report.json"))
        self.assertEqual(receipt["scanner_sha256"], "0" * 64)
        self.assertNotIn("fixture-token", (self.output / "result.json").read_text())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE((self.output / "result.json").stat().st_mode), 0o600)

    def test_pr_changed_during_preparation_does_not_publish(self):
        moved = json.loads(json.dumps(self.payload))
        moved["head"]["sha"] = "c" * 40
        with mock.patch.object(mod.identity, "fetch", side_effect=[self.payload, moved]),              mock.patch.object(mod.scanner, "scan", side_effect=self.fake_scan):
            with self.assertRaises(ValueError):
                self.run_prepare()
        self.assertFalse(self.output.exists())

    def test_base_moves_during_preparation_does_not_publish(self):
        moved = json.loads(json.dumps(self.payload))
        moved["base"]["sha"] = "d" * 40
        with mock.patch.object(mod.identity, "fetch", side_effect=[self.payload, moved]), \
             mock.patch.object(mod.scanner, "scan", side_effect=self.fake_scan):
            with self.assertRaises(ValueError):
                self.run_prepare()
        self.assertFalse(self.output.exists())

    def test_existing_output_does_not_overwrite_or_call_api(self):
        self.output.mkdir()
        marker = self.output / "keep"
        marker.write_text("keep", encoding="utf-8")
        with mock.patch.object(mod.identity, "fetch") as fetch:
            with self.assertRaises(ValueError):
                self.run_prepare()
        fetch.assert_not_called()
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_base_contract_mismatch_stops_before_scan(self):
        image_contract = json.loads(self.contract_file.read_text(encoding="utf-8"))
        name = next(iter(image_contract["files"]))
        image_contract["files"][name] = "0" * 64
        self.contract_file.write_text(json.dumps(image_contract), encoding="utf-8")
        self.sha = mod.scanner.digest(self.contract_file)
        with mock.patch.object(mod.identity, "fetch", return_value=self.payload), \
             mock.patch.object(mod.scanner, "scan") as scan:
            with self.assertRaises(ValueError):
                self.run_prepare()
        scan.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_changed_dependency_stops_before_handoff(self):
        self.payload["head"]["sha"] = self.changed_sha
        with mock.patch.object(mod.identity, "fetch", return_value=self.payload),              mock.patch.object(mod.scanner, "scan", side_effect=self.fake_scan):
            with self.assertRaisesRegex(ValueError, "dependency"):
                self.run_prepare(self.changed_sha)
        self.assertFalse(self.output.exists())

    def test_secret_finding_stops_before_handoff(self):
        with mock.patch.object(mod.identity, "fetch", return_value=self.payload),              mock.patch.object(mod.scanner, "scan", return_value={"status": "PR_SNAPSHOT_SECRET_SCAN_FAIL"}):
            with self.assertRaisesRegex(ValueError, "finding"):
                self.run_prepare()
        self.assertFalse(self.output.exists())

    def test_contract_hash_or_existing_output_stops_before_api(self):
        self.contract_file.write_bytes(b"changed")
        with mock.patch.object(mod.identity, "fetch") as fetch:
            with self.assertRaises(ValueError):
                self.run_prepare()
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()