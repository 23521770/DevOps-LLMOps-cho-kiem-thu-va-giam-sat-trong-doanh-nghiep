"""HTTP fixtures: không gọi Internet/AWS, không đọc Secret hoặc state."""

import copy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("check_oidc_endpoints", Path(__file__).resolve().parents[1] / "scripts/check_oidc_endpoints.py")
endpoint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(endpoint)


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.jwks = {"keys": [{"kid": "fixture-public-only"}]}
        self.answers = {
            endpoint.ISSUER + endpoint.DISCOVERY: (200, {
                "issuer": endpoint.ISSUER, "jwks_uri": endpoint.ISSUER + endpoint.JWKS,
                "id_token_signing_alg_values_supported": ["RS256"],
            }),
            endpoint.ISSUER + endpoint.JWKS: (200, self.jwks),
        }
        self.calls = []

    def read(self, url, want_json=False):
        self.calls.append((url, want_json))
        return self.answers.get(url, (403, None))

    def test_two_public_files_and_five_denials(self):
        report = endpoint.check(self.read, self.jwks)
        self.assertEqual(report["status"], "PUBLIC_ENDPOINTS_VERIFIED")
        self.assertEqual([x["http"] for x in report["checks"]], [200, 200, 403, 403, 403, 403, 403])
        self.assertFalse(report["sts_federation_verified"])
        self.assertEqual([flag for _, flag in self.calls], [True, True, False, False, False, False, False])

    def test_discovery_not_public_or_wrong_identity(self):
        for replacement in ((403, None), (200, {"issuer": "https://wrong.example"})):
            with self.subTest(replacement=replacement):
                self.answers[endpoint.ISSUER + endpoint.DISCOVERY] = replacement
                with self.assertRaises(ValueError):
                    endpoint.check(self.read, self.jwks)

    def test_discovery_wrong_signing_algorithm(self):
        self.answers[endpoint.ISSUER + endpoint.DISCOVERY][1]["id_token_signing_alg_values_supported"] = ["HS256"]
        with self.assertRaises(ValueError):
            endpoint.check(self.read, self.jwks)

    def test_changed_or_private_jwks_rejected(self):
        changed = copy.deepcopy(self.jwks)
        changed["keys"][0]["d"] = "fixture-must-not-appear"
        self.answers[endpoint.ISSUER + endpoint.JWKS] = (200, changed)
        with self.assertRaises(ValueError):
            endpoint.check(self.read, self.jwks)

    def test_each_denial_must_be_403(self):
        for url in (endpoint.ISSUER + "/?list-type=2", endpoint.ISSUER + "/nt548-public-access-probe.json",
                    endpoint.ISSUER.replace("https://", "http://", 1) + endpoint.DISCOVERY,
                    endpoint.STATE + "/?list-type=2", endpoint.STATE + "/nt548/secrets/infrastructure.tfstate"):
            with self.subTest(url=url):
                self.answers[url] = (200, None)
                with self.assertRaises(ValueError):
                    endpoint.check(self.read, self.jwks)
                del self.answers[url]

    def test_denial_reader_does_not_download_body(self):
        class Response:
            status = 200

            def __enter__(self): return self
            def __exit__(self, *_): return None
            def geturl(self): return endpoint.STATE + "/nt548/secrets/infrastructure.tfstate"
            def read(self, *_): raise AssertionError("Không tải nội dung state.")

        with patch.object(endpoint, "build_opener") as factory:
            factory.return_value.open.return_value = Response()
            self.assertEqual(endpoint.reader()(Response().geturl(), False), (200, None))
        self.assertIsNone(endpoint.NoRedirect().redirect_request(None, None, 302, "", {}, "https://wrong.example"))


if __name__ == "__main__":
    unittest.main()
