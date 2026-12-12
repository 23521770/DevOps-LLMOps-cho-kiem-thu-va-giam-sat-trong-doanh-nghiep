import base64
import hashlib
import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("verify", ROOT / "infrastructure/jenkins/scripts/verify_pr_plugin_sources.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class SourceVerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.archive = Path(self.tmp.name) / "plugins.tar"
        data = b"artifact"
        with tarfile.open(self.archive, "w") as tar:
            info = tarfile.TarInfo("git.jpi")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        self.sha = hashlib.sha256(data).hexdigest()
        self.lock = {"archive_sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest(),
                     "plugins": [{"name": "git", "version": "1.0", "sha256": self.sha}]}
        self.metadata = {"plugins": {"git": {"1.0": {"sha256": base64.b64encode(bytes.fromhex(self.sha)).decode()}}}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_match_does_not_claim_signature_or_scan(self):
        result = mod.verify(self.lock, self.archive, self.metadata)
        self.assertEqual(result["status"], "PLUGIN_CHECKSUMS_MATCH")
        self.assertFalse(result["signature_verified"])
        self.assertFalse(result["security_scan_verified"])

    def test_mismatch_and_missing_are_blocked(self):
        self.metadata["plugins"]["git"]["1.0"]["sha256"] = base64.b64encode(b"x" * 32).decode()
        self.assertEqual(mod.verify(self.lock, self.archive, self.metadata)["checksum_mismatch"], ["git:1.0"])
        self.assertEqual(mod.verify(self.lock, self.archive, {"plugins": {}})["missing_metadata"], ["git:1.0"])

    def test_redirect_host_is_checked_before_fetch(self):
        handler = mod.JenkinsRedirectHandler()
        request = mod.urllib.request.Request(mod.URL)
        with self.assertRaises(ValueError):
            handler.redirect_request(request, None, 302, "", {}, "https://evil.example/metadata")
        with self.assertRaises(ValueError):
            handler.redirect_request(request, None, 302, "", {}, "http://updates.jenkins.io/metadata")

    def test_archive_or_lock_tamper_rejected(self):
        self.lock["plugins"][0]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            mod.verify(self.lock, self.archive, self.metadata)


if __name__ == "__main__":
    unittest.main()