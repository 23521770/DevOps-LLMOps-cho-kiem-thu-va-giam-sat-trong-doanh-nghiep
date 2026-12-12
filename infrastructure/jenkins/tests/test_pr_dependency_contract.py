import hashlib
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("contract", ROOT / "infrastructure/jenkins/scripts/pr_dependency_contract.py")
contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(contract)


class DependencyContractTests(unittest.TestCase):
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
        for name in contract.FILES:
            path = cls.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("trusted: " + name + "\n").encode())
        git("add", ".")
        git("commit", "-qm", "trusted")
        cls.sha = git("rev-parse", "HEAD").decode().strip()

    @classmethod
    def tearDownClass(cls):
        cls.git_tmp.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.out = self.base / "contract.json"
        self.candidate = self.base / "candidate"
        self.candidate.mkdir()
        for name in contract.FILES:
            source = self.repo / name
            dest = self.candidate / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(source.read_bytes())
        contract.create(self.repo, self.sha, self.out)

    def tearDown(self):
        self.tmp.cleanup()

    def test_equal_inputs_do_not_claim_runtime_or_image_trust(self):
        report = contract.inspect(self.candidate, contract.load_contract(self.out))
        self.assertEqual(report["status"], "PR_DEPENDENCIES_MATCH")
        self.assertFalse(report["image_binding_verified"])
        self.assertFalse(report["candidate_identity_verified"])
        self.assertFalse(report["runtime_tested"])

    def test_changed_and_missing_inputs_require_rebuild(self):
        (self.candidate / "frontend/package-lock.json").write_bytes(b"changed")
        (self.candidate / "pyproject.toml").unlink()
        report = contract.inspect(self.candidate, contract.load_contract(self.out))
        self.assertEqual(report["status"], "PR_DEPENDENCY_IMAGE_REBUILD_REQUIRED")
        self.assertIn({"file": "frontend/package-lock.json", "reason": "changed"}, report["differences"])
        self.assertIn({"file": "pyproject.toml", "reason": "missing"}, report["differences"])

    def test_create_reads_git_commit_not_dirty_worktree(self):
        path = self.repo / "pyproject.toml"
        original = path.read_bytes()
        try:
            path.write_bytes(b"uncommitted")
            output = self.base / "second.json"
            report = contract.create(self.repo, self.sha, output)
            self.assertEqual(report["trusted_commit"], self.sha)
            self.assertEqual(contract.load_contract(output)["files"]["pyproject.toml"]["sha256"],
                             hashlib.sha256(original).hexdigest())
        finally:
            path.write_bytes(original)

    def test_rejects_short_commit_and_existing_output(self):
        with self.assertRaises(ValueError):
            contract.create(self.repo, self.sha[:7], self.base / "short.json")
        original = self.out.read_bytes()
        with self.assertRaises(ValueError):
            contract.create(self.repo, self.sha, self.out)
        self.assertEqual(self.out.read_bytes(), original)

    def test_rejects_contract_inside_checkout(self):
        with self.assertRaises(ValueError):
            contract.create(self.repo, self.sha, self.repo / "contract.json")

    def test_contract_cannot_omit_or_extend_file_list(self):
        data = json.loads(self.out.read_text())
        data["files"].pop(contract.FILES[0])
        self.out.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            contract.load_contract(self.out)

    def test_symlink_in_candidate_is_rejected(self):
        path = self.candidate / "frontend/package.json"
        path.unlink()
        try:
            path.symlink_to(self.repo / "frontend/package.json")
        except (OSError, NotImplementedError):
            self.skipTest("Không tạo được symlink trong môi trường này")
        with self.assertRaises(ValueError):
            contract.inspect(self.candidate, contract.load_contract(self.out))


if __name__ == "__main__":
    unittest.main()