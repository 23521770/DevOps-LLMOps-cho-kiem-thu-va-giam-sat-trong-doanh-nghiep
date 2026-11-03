"""Kiểm bộ cài bằng archive giả local; không tải mạng trong test."""

import hashlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


spec = importlib.util.spec_from_file_location("install_gitleaks", Path(__file__).with_name("install-gitleaks.py"))
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-install-test-")
        self.addCleanup(self.temp.cleanup)
        self.destination = Path(self.temp.name) / "scanner"

    def invoke(self):
        with patch.object(sys, "argv", ["install-gitleaks.py", "--destination", str(self.destination)]):
            return installer.main()

    def test_checksum_mismatch_does_not_create_destination(self):
        with patch.object(installer.platform, "system", return_value="Windows"), \
                patch.object(installer.platform, "machine", return_value="AMD64"), \
                patch.object(installer.urllib.request, "urlopen", return_value=io.BytesIO(b"invalid archive")):
            self.assertEqual(self.invoke(), 2)
        self.assertFalse(self.destination.exists())

    def test_existing_destination_is_not_overwritten(self):
        self.destination.mkdir()
        marker = self.destination / "keep.txt"
        marker.write_text("keep")
        with patch.object(installer.urllib.request, "urlopen") as download:
            self.assertEqual(self.invoke(), 2)
            download.assert_not_called()
        self.assertEqual(marker.read_text(), "keep")

    def test_destination_in_repo_is_rejected_before_download(self):
        self.destination = Path(__file__).resolve().parent / "must-not-create-scanner"
        with patch.object(installer.urllib.request, "urlopen") as download:
            self.assertEqual(self.invoke(), 2)
            download.assert_not_called()
        self.assertFalse(self.destination.exists())

    def test_verified_archive_extracts_only_binary(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("gitleaks.exe", b"fixture binary, never executed")
            archive.writestr("../must-not-extract", b"ignore")
        data = stream.getvalue()
        with patch.object(installer.platform, "system", return_value="Windows"), \
                patch.object(installer.platform, "machine", return_value="AMD64"), \
                patch.object(installer, "ASSETS", {"Windows": ("fixture.zip", hashlib.sha256(data).hexdigest())}), \
                patch.object(installer.urllib.request, "urlopen", return_value=io.BytesIO(data)):
            self.assertEqual(self.invoke(), 0)
        self.assertEqual([item.name for item in self.destination.iterdir()], ["gitleaks.exe"])
        self.assertFalse((self.destination.parent / "must-not-extract").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
