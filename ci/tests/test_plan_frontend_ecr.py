"""Kiểm Plan ECR frontend bằng Git và AWS giả, không gọi cloud."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "plan-frontend-ecr.py"
SPEC = importlib.util.spec_from_file_location("frontend_ecr_plan", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class NotFound(Exception):
    pass


class FakeSession:
    def __init__(self):
        self.method = "iam-role"
        self.account = MODULE.ACCOUNT
        self.arn = MODULE.ROLE + "i-fixture"
        self.digest = None
        self.mutability = "IMMUTABLE"
        self.deny_repository_read = False
        self.calls = []
        self.exceptions = type("Exceptions", (), {"ImageNotFoundException": NotFound})

    def get_credentials(self):
        return type("Credentials", (), {"method": self.method})()

    def client(self, service, region_name):
        self.calls.append(("client", service, region_name))
        return self

    def get_caller_identity(self):
        return {"Account": self.account, "Arn": self.arn}

    def describe_repositories(self, **kwargs):
        self.calls.append(("describe_repositories", kwargs))
        if self.deny_repository_read:
            raise PermissionError("fixture-denied")
        return {"repositories": [{"registryId": MODULE.ACCOUNT, "repositoryName": MODULE.REPOSITORY,
                                  "repositoryUri": MODULE.URI, "imageTagMutability": self.mutability}]}

    def describe_images(self, **kwargs):
        self.calls.append(("describe_images", kwargs))
        if self.digest is None:
            raise NotFound()
        return {"imageDetails": [{"imageDigest": self.digest}]}


class FrontendEcrPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        (self.repo / "frontend").mkdir()
        (self.repo / "frontend" / "index.html").write_text("fixture")
        self.git("add", "frontend")
        self.git("commit", "-qm", "candidate")
        self.candidate = self.git("rev-parse", "HEAD")
        (self.repo / "notes.txt").write_text("other source")
        self.git("add", "notes.txt")
        self.git("commit", "-qm", "main")
        self.main = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", self.main)
        self.session = FakeSession()
        patcher = mock.patch.object(MODULE.PROOF, "verify", return_value={
            "status": "FRONTEND_CANDIDATE_PROOF_OK", "archive_sha256": "sha256:" + "a"*64})
        patcher.start()
        self.addCleanup(patcher.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def plan(self):
        return MODULE.plan(self.session, self.repo, self.repo / "artifact", self.candidate, self.main)

    def test_clean_main_and_missing_tag_produce_read_only_plan(self):
        result = self.plan()
        self.assertEqual(result["status"], "FRONTEND_ECR_READ_ONLY_PLAN")
        self.assertEqual(result["tag"], "frontend-" + self.candidate[:12])
        self.assertFalse(result["tag_exists"])
        self.assertFalse(result["pushed"])
        self.assertFalse(result["jenkins_job_success_verified"])
        self.assertFalse(result["source"]["remote_main_freshness_verified"])
        self.assertEqual([call[0] for call in self.session.calls], ["client", "client", "describe_repositories", "describe_images"])

    def test_mutable_repository_is_rejected_before_tag_lookup(self):
        self.session.mutability = "MUTABLE"
        with self.assertRaisesRegex(ValueError, "immutable"):
            self.plan()
        self.assertNotIn("describe_images", [call[0] for call in self.session.calls])

    def test_repository_read_denied_fails_before_tag_lookup(self):
        self.session.deny_repository_read = True
        with self.assertRaises(PermissionError):
            self.plan()
        self.assertNotIn("describe_images", [call[0] for call in self.session.calls])

    def test_existing_immutable_tag_is_reported_not_overwritten(self):
        self.session.digest = "sha256:" + "f" * 64
        result = self.plan()
        self.assertTrue(result["tag_exists"])
        self.assertEqual(result["existing_registry_digest"], self.session.digest)

    def test_wrong_account_or_role_or_credential_fails(self):
        for attr, invalid in (("method", "env"), ("account", "000000000000"), ("arn", "bad-role")):
            with self.subTest(attr=attr):
                original = getattr(self.session, attr)
                setattr(self.session, attr, invalid)
                with self.assertRaises(ValueError):
                    self.plan()
                setattr(self.session, attr, original)

    def test_frontend_change_rejects_old_image_before_aws(self):
        (self.repo / "frontend" / "index.html").write_text("new frontend")
        self.git("add", "frontend")
        self.git("commit", "-qm", "frontend change")
        self.main = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", self.main)
        with self.assertRaisesRegex(ValueError, "frontend đã đổi"):
            self.plan()
        self.assertFalse(self.session.calls)

    def test_dirty_checkout_or_wrong_main_rejected(self):
        (self.repo / "extra.txt").write_text("untracked")
        with self.assertRaisesRegex(ValueError, "sạch"):
            self.plan()
        (self.repo / "extra.txt").unlink()
        self.main = "0" * 40
        with self.assertRaisesRegex(ValueError, "main"):
            self.plan()
        self.assertFalse(self.session.calls)

    def test_wrong_scan_fails_before_aws(self):
        MODULE.PROOF.verify.side_effect = ValueError("scan chưa đạt")
        with self.assertRaisesRegex(ValueError, "scan"):
            self.plan()
        self.assertFalse(self.session.calls)

    def test_disallow_explicit_aws_credentials(self):
        with mock.patch.dict("os.environ", {"AWS_ACCESS_KEY_ID": "fixture"}, clear=True):
            with self.assertRaisesRegex(ValueError, "override"):
                MODULE.session_from_instance_role()


if __name__ == "__main__":
    unittest.main()