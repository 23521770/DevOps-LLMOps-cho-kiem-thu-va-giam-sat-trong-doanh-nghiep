import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "infrastructure/jenkins/scripts/capture_jenkins_origin_ca.py"
CERT = ROOT / "gitops/platform/jenkins-webhook-tunnel/jenkins-origin-ca.crt"
SPEC = importlib.util.spec_from_file_location("capture_jenkins_origin_ca", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CaptureJenkinsOriginCaTests(unittest.TestCase):
    def test_public_certificate_matches_origin_san(self):
        result = MODULE.inspect_certificate(CERT.read_bytes(), "10.50.0.15")
        self.assertTrue(result["fingerprint"])

    def test_private_key_material_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "public X.509"):
            MODULE.inspect_certificate(CERT.read_bytes() + b"\n-----BEGIN PRIVATE KEY-----\n", "10.50.0.15")

    def test_wrong_origin_san_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "SAN"):
            MODULE.inspect_certificate(CERT.read_bytes(), "192.0.2.1")

    def test_identical_certificate_is_noop(self):
        pem = CERT.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "origin.crt"
            changed, first = MODULE.store_certificate(target, pem, "10.50.0.15")
            changed_again, second = MODULE.store_certificate(target, pem, "10.50.0.15")
            self.assertTrue(changed)
            self.assertFalse(changed_again)
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
