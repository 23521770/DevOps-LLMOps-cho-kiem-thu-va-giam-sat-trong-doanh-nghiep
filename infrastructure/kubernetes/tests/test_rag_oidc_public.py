"""Kiểm public-only, giữ audience và export/rerun; không cloud hoặc model."""

import base64
import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location("rag_oidc_public", Path(__file__).resolve().parents[1] / "ansible/scripts/rag_oidc_public.py")
oidc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oidc)
BUCKET = "nt548-g5-oidc-public-682849160611-a7c9"


def payload():
    modulus = (2**2047 + 65537).to_bytes(256, "big")
    return {
        "discovery": {"issuer": oidc.DEFAULT_ISSUER},
        "jwks": {"keys": [{"alg": "RS256", "e": "AQAB", "kid": "fixture", "kty": "RSA", "n": base64.urlsafe_b64encode(modulus).decode().rstrip("="), "use": "sig"}]},
        "api_server_args": ["kube-apiserver", f"--service-account-issuer={oidc.DEFAULT_ISSUER}", "--service-account-key-file=/etc/kubernetes/pki/sa.pub"],
    }


class OidcPublicTests(unittest.TestCase):
    def test_proposal_preserves_old_issuer_and_audience(self):
        docs, report = oidc.prepare(payload(), BUCKET)
        self.assertEqual(report["proposed_service_account_issuers"], [f"https://{BUCKET}.s3.ap-southeast-1.amazonaws.com", oidc.DEFAULT_ISSUER])
        self.assertEqual(report["preserve_api_audiences"], [oidc.DEFAULT_ISSUER])
        self.assertFalse(report["private_key_read"])
        self.assertEqual(set(docs), {"public-jwks.json", "discovery.json"})
        self.assertNotIn("sa.key", json.dumps(docs))

    def test_private_fields_and_duplicate_kid_rejected(self):
        for mutation in (lambda x: x["jwks"]["keys"][0].update(d="PRIVATE_DO_NOT_EXPORT"), lambda x: x["jwks"]["keys"].append(copy.deepcopy(x["jwks"]["keys"][0]))):
            value = payload()
            mutation(value)
            with self.assertRaises(ValueError):
                oidc.prepare(value, BUCKET)

    def test_invalid_modulus_algorithm_or_bucket_rejected(self):
        for field, value in (("n", "AQAB"), ("alg", "none"), ("e", "Aw")):
            data = payload()
            data["jwks"]["keys"][0][field] = value
            with self.assertRaises(ValueError):
                oidc.prepare(data, BUCKET)
        with self.assertRaises(ValueError):
            oidc.prepare(payload(), "uit-nt548-g5-llmops-tfstate-2026-a7c9")

    def test_unexpected_issuer_and_sts_api_audience_rejected(self):
        value = payload()
        value["discovery"]["issuer"] = "https://unexpected.example"
        with self.assertRaises(ValueError):
            oidc.prepare(value, BUCKET)
        value = payload()
        value["api_server_args"].append(f"--api-audiences={oidc.DEFAULT_ISSUER},sts.amazonaws.com")
        with self.assertRaises(ValueError):
            oidc.prepare(value, BUCKET)

    def test_plan_does_not_write_and_rejects_repo_path(self):
        docs, _ = oidc.prepare(payload(), BUCKET)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "not-created"
            self.assertEqual(oidc.export_documents(docs, output, "plan"), "WOULD_EXPORT_PUBLIC_DOCUMENTS")
            self.assertFalse(output.exists())
        with self.assertRaises(ValueError):
            oidc.export_documents(docs, oidc.ROOT / "never-create", "plan")

    def test_migrated_issuer_requires_explicit_api_audience_and_public_jwks(self):
        value = payload()
        target = f"https://{BUCKET}.s3.ap-southeast-1.amazonaws.com"
        value["discovery"].update(issuer=target, jwks_uri=target + "/openid/v1/jwks")
        value["api_server_args"] = [f"--service-account-issuer={target}", f"--service-account-issuer={oidc.DEFAULT_ISSUER}", f"--api-audiences={oidc.DEFAULT_ISSUER}"]
        _, report = oidc.prepare(value, BUCKET)
        self.assertFalse(report["requires_control_plane_change"])
        value["api_server_args"].pop()
        with self.assertRaises(ValueError): oidc.prepare(value, BUCKET)

    @unittest.skipUnless(os.name == "posix", "Export runs in Ubuntu WSL")
    def test_export_verify_rerun_and_changed_content(self):
        docs, _ = oidc.prepare(payload(), BUCKET)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "public"
            self.assertEqual(oidc.export_documents(docs, output, "export"), "EXPORTED_PUBLIC_DOCUMENTS")
            self.assertEqual(oidc.export_documents(docs, output, "verify"), "PUBLIC_DOCUMENTS_MATCH")
            self.assertEqual(oidc.export_documents(docs, output, "export"), "NO_CHANGE")
            altered = copy.deepcopy(docs)
            altered["discovery.json"]["issuer"] = "https://different.example"
            with self.assertRaises(ValueError):
                oidc.export_documents(altered, output, "export")


if __name__ == "__main__":
    unittest.main()
