import importlib.util
import os
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("package_pr_snapshot", ROOT / "infrastructure/jenkins/scripts/package_pr_snapshot.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "ci@example.invalid")
        self.git("config", "user.name", "CI test")
        self.git("config", "core.autocrlf", "false")
        (self.repo / "app.py").write_bytes(b"print(1)\n")
        self.commit()

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], stderr=subprocess.STDOUT)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test", "--allow-empty")
        self.sha = self.git("rev-parse", "HEAD").decode().strip()

    def test_packages_commit_not_working_tree(self):
        (self.repo / "app.py").write_text("uncommitted", encoding="utf-8")
        dest = self.base / "snapshot.tar"
        receipt = mod.package(self.repo, self.sha, dest)
        with tarfile.open(dest) as tar:
            self.assertEqual(tar.extractfile("app.py").read(), b"print(1)\n")
        self.assertEqual(receipt["commit"], self.sha)
        self.assertFalse(receipt["pr_identity_verified"])

    def test_git_environment_removes_credentials_and_untrusted_config(self):
        fake_env = {"PATH": "/usr/bin", "GITHUB_TOKEN": "fixture",
                    "AWS_SECRET_ACCESS_KEY": "fixture", "SSH_AUTH_SOCK": "/tmp/fixture",
                    "GIT_CONFIG_COUNT": "1", "GIT_NO_REPLACE_OBJECTS": "0"}
        with mock.patch.dict(os.environ, fake_env, clear=True):
            env = mod.git_env()
        for key in ("GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "SSH_AUTH_SOCK", "GIT_CONFIG_COUNT"):
            self.assertNotIn(key, env)
        self.assertEqual(env["GIT_NO_REPLACE_OBJECTS"], "1")
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)

    def test_git_replace_ref_cannot_change_requested_commit(self):
        original_sha = self.sha
        (self.repo / "app.py").write_bytes(b"replacement\n")
        self.git("add", "app.py")
        self.git("commit", "-qm", "replacement")
        replacement_sha = self.git("rev-parse", "HEAD").decode().strip()
        self.git("replace", original_sha, replacement_sha)
        dest = self.base / "snapshot.tar"
        mod.package(self.repo, original_sha, dest)
        with tarfile.open(dest) as tar:
            self.assertEqual(tar.extractfile("app.py").read(), b"print(1)\n")

    def test_rejects_short_sha_and_existing_output(self):
        with self.assertRaises(ValueError):
            mod.package(self.repo, self.sha[:7], self.base / "a.tar")
        dest = self.base / "a.tar"
        dest.write_bytes(b"preserve")
        with self.assertRaises(ValueError):
            mod.package(self.repo, self.sha, dest)
        self.assertEqual(dest.read_bytes(), b"preserve")

    def test_rejects_output_in_checkout(self):
        with self.assertRaises(ValueError):
            mod.package(self.repo, self.sha, self.repo / "archive.tar")

    def test_preserves_file_despite_export_ignore(self):
        (self.repo / ".gitattributes").write_text("app.py export-ignore\n", encoding="utf-8")
        self.commit()
        dest = self.base / "a.tar"
        mod.package(self.repo, self.sha, dest)
        with tarfile.open(dest) as tar:
            self.assertEqual(tar.extractfile("app.py").read(), b"print(1)\n")

    def test_preserves_blob_despite_export_subst(self):
        (self.repo / "app.py").write_bytes(b"$Format:%H$\n")
        (self.repo / ".gitattributes").write_text("app.py export-subst\n", encoding="utf-8")
        self.commit()
        dest = self.base / "a.tar"
        mod.package(self.repo, self.sha, dest)
        with tarfile.open(dest) as tar:
            self.assertEqual(tar.extractfile("app.py").read(), b"$Format:%H$\n")
    def test_rejects_large_snapshot_before_archive(self):
        old = mod.MAX_BYTES
        try:
            mod.MAX_BYTES = 1
            with self.assertRaisesRegex(ValueError, "snapshot"):
                mod.package(self.repo, self.sha, self.base / "a.tar")
            self.assertFalse((self.base / "a.tar").exists())
        finally:
            mod.MAX_BYTES = old
    def test_rejects_symlink(self):
        blob = self.git("rev-parse", "HEAD:app.py").decode().strip()
        self.git("update-index", "--add", "--cacheinfo", "120000," + blob + ",link")
        self.git("commit", "-qm", "symlink")
        self.sha = self.git("rev-parse", "HEAD").decode().strip()
        with self.assertRaisesRegex(ValueError, "symlink"):
            mod.package(self.repo, self.sha, self.base / "a.tar")
    def test_rejects_gitlink(self):
        self.git("update-index", "--add", "--cacheinfo", "160000," + self.sha + ",nested")
        self.git("commit", "-qm", "gitlink")
        self.sha = self.git("rev-parse", "HEAD").decode().strip()
        with self.assertRaisesRegex(ValueError, "submodule"):
            mod.package(self.repo, self.sha, self.base / "a.tar")


if __name__ == "__main__":
    unittest.main()