import hashlib
import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("unpack_pr_snapshot", ROOT / "infrastructure/jenkins/scripts/unpack_pr_snapshot.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class SnapshotUnpackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.tar = self.base / "input.tar"
        self.dest = self.base / "source"

    def tearDown(self):
        self.temp.cleanup()

    def archive(self, entries):
        with tarfile.open(self.tar, "w") as tar:
            for name, content, kind in entries:
                item = tarfile.TarInfo(name)
                if kind == "symlink":
                    item.type = tarfile.SYMTYPE
                    item.linkname = "../outside"
                    tar.addfile(item)
                else:
                    item.size = len(content)
                    item.mode = 0o644
                    tar.addfile(item, io.BytesIO(content))
        return hashlib.sha256(self.tar.read_bytes()).hexdigest()

    def test_extracts_verified_source(self):
        sha = self.archive([("src/app.py", b"hello", "file")])
        receipt = mod.unpack(self.tar, sha, self.dest)
        self.assertEqual((self.dest / "src/app.py").read_bytes(), b"hello")
        self.assertFalse(receipt["source_executed"])

    def test_wrong_hash_creates_no_output(self):
        self.archive([("a", b"ok", "file")])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            mod.unpack(self.tar, "0" * 64, self.dest)
        self.assertFalse(self.dest.exists())

    def test_rejects_traversal_and_absolute(self):
        for name in ("../outside", "/tmp/outside", "a/../outside", "a\\outside", "C:/outside"):
            with self.subTest(name=name):
                sha = self.archive([(name, b"x", "file")])
                with self.assertRaises(ValueError):
                    mod.unpack(self.tar, sha, self.dest)
                self.assertFalse(self.dest.exists())

    def test_rejects_symlinks_and_duplicates(self):
        for entries in ([("link", b"", "symlink")],
                        [("a", b"x", "file"), ("a", b"y", "file")]):
            sha = self.archive(entries)
            with self.assertRaises(ValueError):
                mod.unpack(self.tar, sha, self.dest)
            self.assertFalse(self.dest.exists())

    def test_rejects_file_directory_collision(self):
        sha = self.archive([("a", b"x", "file"), ("a/b", b"y", "file")])
        with self.assertRaises(ValueError):
            mod.unpack(self.tar, sha, self.dest)
        self.assertFalse(self.dest.exists())

    def test_refuses_existing_directory(self):
        sha = self.archive([("a", b"x", "file")])
        self.dest.mkdir()
        (self.dest / "keep").write_bytes(b"keep")
        with self.assertRaises(ValueError):
            mod.unpack(self.tar, sha, self.dest)
        self.assertEqual((self.dest / "keep").read_bytes(), b"keep")

    def test_rejects_large_unpacked_content(self):
        sha = self.archive([("a", b"big", "file")])
        old = mod.MAX_BYTES
        try:
            mod.MAX_BYTES = 1
            with self.assertRaises(ValueError):
                mod.unpack(self.tar, sha, self.dest)
            self.assertFalse(self.dest.exists())
        finally:
            mod.MAX_BYTES = old


if __name__ == "__main__":
    unittest.main()