import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / ("infrastructure/jenkins/scripts/" + name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SnapshotRoundtripTests(unittest.TestCase):
    def test_git_commit_reaches_unpacked_directory(self):
        package = load("package_pr_snapshot")
        unpack = load("unpack_pr_snapshot")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.STDOUT)
            git("init", "-q")
            git("config", "user.name", "fixture")
            git("config", "user.email", "fixture@example.invalid")
            git("config", "core.autocrlf", "false")
            (repo / "src").mkdir()
            (repo / "src/a.txt").write_bytes(b"committed\n")
            git("add", ".")
            git("commit", "-qm", "fixture")
            sha = git("rev-parse", "HEAD").decode().strip()
            (repo / "src/a.txt").write_bytes(b"uncommitted\n")
            (repo / "untracked.txt").write_bytes(b"untracked\n")
            first = package.package(repo, sha, base / "snapshot.tar")
            second = unpack.unpack(base / "snapshot.tar", first["archive_sha256"], base / "pod-source")
            self.assertEqual((base / "pod-source/src/a.txt").read_bytes(), b"committed\n")
            self.assertFalse((base / "pod-source/untracked.txt").exists())
            self.assertFalse((base / "pod-source/.git").exists())
            self.assertEqual(first["files"], second["files"])
            self.assertEqual(first["bytes"], second["bytes"])


if __name__ == "__main__":
    unittest.main()