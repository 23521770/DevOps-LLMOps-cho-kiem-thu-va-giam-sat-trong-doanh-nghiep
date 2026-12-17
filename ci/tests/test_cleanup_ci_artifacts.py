"""Fixture cleanup artifact Jenkins; không đụng agent thật."""

import importlib.util
import os
from pathlib import Path
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "cleanup-ci-artifacts.py"
SPEC = importlib.util.spec_from_file_location("cleanup_ci_artifacts", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class CleanupTests(unittest.TestCase):
    def test_plan_apply_verify_only_removes_old_matching_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rag"
            frontend = Path(tmp) / "frontend"
            oci = Path(tmp) / "oci"
            for directory in (root, frontend, oci):
                directory.mkdir(mode=0o700)
            old = root / "run-old"
            keep = root / "run-new"
            wrong = root / "other"
            old.mkdir()
            keep.mkdir()
            wrong.mkdir()
            (old / "image.tar").write_bytes(b"old")
            now = os.stat(old).st_mtime
            os.utime(old, (now - 3600, now - 3600))
            original = MODULE.ROOTS
            MODULE.ROOTS = (("rag", root, "run-"), ("frontend", frontend, "run-"), ("rag-oci", oci, "oci-"))
            try:
                planned = MODULE.plan(10)
                self.assertEqual([item["name"] for item in planned["items"]], ["run-old"])
                applied = MODULE.apply(planned)
                verified = MODULE.verify(applied)
                self.assertTrue(verified["verified"])
                self.assertFalse(old.exists())
                self.assertTrue(keep.exists())
                self.assertTrue(wrong.exists())
            finally:
                MODULE.ROOTS = original


if __name__ == "__main__":
    unittest.main()
