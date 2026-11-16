"""Migration issuer với API/filesystem giả; không SSH, gọi AWS hoặc đọc token."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml


SPEC = importlib.util.spec_from_file_location("configure_rag_oidc", Path(__file__).resolve().parents[1] / "ansible/scripts/configure_rag_oidc.py")
oidc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oidc)
HELPER_SHA = hashlib.sha256(b"fixture helper").hexdigest()


def pod():
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "kube-apiserver", "namespace": "kube-system"}, "spec": {"hostNetwork": True, "containers": [{"name": "kube-apiserver", "image": "registry.k8s.io/kube-apiserver:v1.36.5", "command": ["kube-apiserver", "--advertise-address=10.50.0.98", "--service-account-key-file=/etc/kubernetes/pki/sa.pub", "--service-account-signing-key-file=/etc/kubernetes/pki/sa.key", "--service-account-issuer=" + oidc.INTERNAL]}]}}


class ConfigureOidcTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.manifest = folder / "watched/kube-apiserver.yaml"
        self.manifest.parent.mkdir()
        self.manifest.write_text(yaml.safe_dump(pod()))
        self.original = self.manifest.read_bytes()
        self.backups = folder / "private-backups"
        for patcher in (patch.object(oidc, "MANIFEST", self.manifest), patch.object(oidc, "BACKUPS", self.backups), patch.object(oidc, "ready_nodes"), patch.object(oidc, "check_public_and_cluster", return_value="public-sha"), patch.object(oidc, "kube_raw", side_effect=self.raw), patch.object(oidc, "verify_runtime", side_effect=self.verify), patch.object(oidc, "wait_ready", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def raw(self, route):
        self.assertEqual(route, "/.well-known/openid-configuration")
        _, migrated, _ = oidc.propose(yaml.safe_load(self.manifest.read_text()))
        return json.dumps({"issuer": oidc.ISSUER if migrated else oidc.INTERNAL})

    def verify(self):
        _, migrated, _ = oidc.propose(yaml.safe_load(self.manifest.read_text()))
        oidc.require(migrated, "API chưa dùng issuer mới")

    def apply(self, manifest_sha=None, helper_sha=HELPER_SHA):
        return oidc.operate("apply", manifest_sha or oidc.sha(self.original), helper_sha, HELPER_SHA)

    def test_proposal_preserves_non_identity_fields_and_api_audience(self):
        source = pod()
        desired, migrated, audiences = oidc.propose(source)
        self.assertFalse(migrated)
        self.assertEqual(source, pod())
        command = desired["spec"]["containers"][0]["command"]
        self.assertEqual(oidc.values(command, "--service-account-issuer="), [oidc.ISSUER, oidc.INTERNAL])
        self.assertEqual(audiences, [oidc.INTERNAL])
        self.assertEqual(oidc.values(command, "--api-audiences="), [oidc.INTERNAL])
        self.assertEqual(oidc.values(command, "--service-account-signing-key-file="), ["/etc/kubernetes/pki/sa.key"])
        self.assertTrue(oidc.propose(desired)[1])

    def test_reject_wrong_version_key_issuer_or_sts_api_audience(self):
        for mode in ("image", "key", "issuer", "audience"):
            value = pod()
            container = value["spec"]["containers"][0]
            if mode == "image": container["image"] = "other:latest"
            elif mode == "key": container["command"][3] = "--service-account-signing-key-file=/tmp/other.key"
            elif mode == "issuer": container["command"][-1] = "--service-account-issuer=https://wrong.example"
            else: container["command"].append("--api-audiences=" + oidc.INTERNAL + ",sts.amazonaws.com")
            with self.subTest(mode=mode), self.assertRaises(ValueError): oidc.propose(value)

    def test_plan_does_not_write_or_create_backup(self):
        report = oidc.operate("plan", helper_sha=HELPER_SHA)
        self.assertEqual(report["status"], "WOULD_UPDATE_APISERVER_IDENTITY")
        self.assertFalse(report["changed"])
        self.assertEqual(self.manifest.read_bytes(), self.original)
        self.assertFalse(self.backups.exists())

    def test_apply_requires_both_reviewed_hashes(self):
        for manifest_sha, helper_sha in (("0" * 64, HELPER_SHA), (oidc.sha(self.original), "1" * 64)):
            with self.assertRaises(ValueError): self.apply(manifest_sha, helper_sha)
        self.assertEqual(self.manifest.read_bytes(), self.original)
        self.assertFalse(self.backups.exists())

    def test_apply_backup_rerun_and_verify(self):
        report = self.apply()
        self.assertTrue(report["changed"])
        backup = Path(report["backup"])
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertFalse(backup.is_relative_to(self.manifest.parent))
        self.assertEqual([x.name for x in self.manifest.parent.iterdir()], ["kube-apiserver.yaml"])
        self.assertFalse(self.apply()["changed"])
        self.assertEqual(oidc.operate("verify", helper_sha=HELPER_SHA)["status"], "APISERVER_OIDC_VERIFIED")

    def test_verify_before_apply_is_rejected(self):
        with self.assertRaises(ValueError): oidc.operate("verify", helper_sha=HELPER_SHA)
        self.assertFalse(self.backups.exists())

    def test_timeout_restores_exact_original_and_reports_recovery(self):
        oidc.wait_ready.side_effect = [False, True]
        with self.assertRaises(oidc.MigrationError) as caught:
            self.apply()
        self.assertTrue(caught.exception.restored and caught.exception.api_ready)
        self.assertEqual(self.manifest.read_bytes(), self.original)
        self.assertEqual(oidc.wait_ready.call_args_list[0].args, (oidc.ISSUER,))
        self.assertEqual(oidc.wait_ready.call_args_list[1].args, (oidc.INTERNAL,))

    def test_foreign_manifest_change_is_not_force_overwritten(self):
        def foreign_update():
            self.manifest.write_text("foreign-update")
            raise ValueError("runtime failed")
        oidc.verify_runtime.side_effect = foreign_update
        with self.assertRaises(oidc.MigrationError) as caught:
            self.apply()
        self.assertFalse(caught.exception.restored)
        self.assertEqual(self.manifest.read_text(), "foreign-update")

    def test_failed_restore_reports_recovery_required(self):
        original_writer = oidc.atomic_write
        calls = []
        def writer(path, content):
            calls.append(content)
            if len(calls) == 2: raise OSError("fixture disk failure")
            original_writer(path, content)
        oidc.wait_ready.return_value = False
        with patch.object(oidc, "atomic_write", side_effect=writer):
            with self.assertRaises(oidc.MigrationError) as caught:
                self.apply()
        self.assertFalse(caught.exception.restored)
        self.assertTrue(Path(caught.exception.backup).is_file())
        self.assertNotEqual(self.manifest.read_bytes(), self.original)

    def test_public_metadata_failure_prevents_mutation(self):
        oidc.check_public_and_cluster.side_effect = ValueError("JWKS mismatch")
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual(self.manifest.read_bytes(), self.original)
        self.assertFalse(self.backups.exists())

    def test_wait_requires_new_issuer_not_only_readyz(self):
        # Dùng hàm thật: API cũ có thể còn ready trước khi kubelet restart static Pod.
        real_spec = importlib.util.spec_from_file_location("configure_oidc_wait", SPEC.origin)
        real = importlib.util.module_from_spec(real_spec)
        real_spec.loader.exec_module(real)
        with patch.object(real, "kube_raw", side_effect=["ok", json.dumps({"issuer": real.INTERNAL}), "ok", json.dumps({"issuer": real.ISSUER})]), patch.object(real.time, "sleep") as sleep:
            self.assertTrue(real.wait_ready(real.ISSUER))
            sleep.assert_called_once_with(3)


if __name__ == "__main__":
    unittest.main()
