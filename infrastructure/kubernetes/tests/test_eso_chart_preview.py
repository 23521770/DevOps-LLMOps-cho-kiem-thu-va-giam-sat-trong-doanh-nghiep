"""Kiểm quyền hiệu lực của YAML render giả, không tải chart hoặc gọi cluster."""

import copy
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml


SPEC = importlib.util.spec_from_file_location("preview_eso_chart", Path(__file__).resolve().parents[1] / "ansible/scripts/preview_eso_chart.py")
preview = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preview)


def fixture():
    contract = {"namespace": "external-secrets", "watchedNamespace": "rag-dev", "releaseName": "nt548-eso-dev"}
    docs = list(yaml.safe_load_all((preview.SOURCE / "rbac/cert-controller.yaml").read_text()))
    docs += [
        {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "Role", "metadata": {"name": "nt548-eso-dev-controller", "namespace": "rag-dev"}, "rules": [{"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"]}]},
        {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": {"name": "nt548-eso-dev-controller", "namespace": "rag-dev"}, "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "nt548-eso-dev-controller"}, "subjects": [{"kind": "ServiceAccount", "name": "nt548-eso-dev", "namespace": "external-secrets"}]},
    ]
    for name in ("nt548-eso-dev", "nt548-eso-dev-webhook", "nt548-eso-dev-cert-controller"):
        docs.append({"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": name, "namespace": "external-secrets"}, "spec": {"replicas": 1, "template": {"spec": {"containers": [{"image": "ghcr.io/external-secrets/external-secrets:v2.15.0", "args": ["--namespace=rag-dev"], "resources": {"requests": {"memory": "64Mi"}, "limits": {"memory": "128Mi"}}, "securityContext": {"runAsNonRoot": True, "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True}}]}}}})
    return docs, contract


class EsoPreviewTests(unittest.TestCase):
    def binding_source(self):
        directory = preview.ROOT / "gitops/platform/environments/dev"
        resources = yaml.safe_load((directory / "kustomization.yaml").read_text())["resources"]
        return [obj for name in resources for obj in yaml.safe_load_all((directory / name).read_text()) if obj]

    def test_dev_binding_source_has_scoped_auth_and_no_secret_value(self):
        self.assertEqual(preview.inspect_bindings(self.binding_source())["dev_binding_objects"], 2)

    def test_dev_binding_rejects_wrong_reader_secret(self):
        docs = self.binding_source()
        next(x for x in docs if x["kind"] == "SecretStore")["spec"]["provider"]["aws"]["auth"]["secretRef"]["accessKeyIDSecretRef"]["name"] = "admin-credentials"
        with self.assertRaises(ValueError): preview.inspect_bindings(docs)

    def test_dev_binding_rejects_wrong_region_identity_or_production_key(self):
        for kind in ("region", "identity", "key"):
            docs = self.binding_source()
            if kind == "region":
                next(x for x in docs if x["kind"] == "SecretStore")["spec"]["provider"]["aws"]["region"] = "ap-southeast-1"
            elif kind == "identity":
                next(x for x in docs if x["kind"] == "SecretStore")["spec"]["provider"]["aws"]["auth"] = {}
            else:
                next(x for x in docs if x["kind"] == "ExternalSecret")["spec"]["data"][0]["remoteRef"]["key"] = "nt548/rag/production/provider"
            with self.subTest(kind=kind), self.assertRaises(ValueError): preview.inspect_bindings(docs)

    def test_dev_binding_rejects_literal_secret_and_owner_deletion(self):
        docs = self.binding_source()
        with self.assertRaises(ValueError): preview.inspect_bindings(docs + [{"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "inline", "namespace": "rag-dev"}}])
        next(x for x in docs if x["kind"] == "ExternalSecret")["metadata"]["annotations"].pop("argocd.argoproj.io/sync-options")
        with self.assertRaises(ValueError): preview.inspect_bindings(docs)

    def test_bootstrap_has_manual_sync_narrow_ignore_and_namespace_allowlist(self):
        base = preview.ROOT / "gitops/bootstrap"
        app = yaml.safe_load((base / "external-secrets-application.yaml").read_text())["spec"]
        self.assertNotIn("automated", app["syncPolicy"])
        self.assertEqual(len(app["ignoreDifferences"]), 3)
        self.assertEqual(app["ignoreDifferences"][0]["jsonPointers"], ["/data"])
        self.assertEqual(app["ignoreDifferences"][0]["name"], "nt548-eso-dev-webhook")
        project = yaml.safe_load((base / "rag-dev-secrets-project.yaml").read_text())["spec"]
        self.assertEqual(project["destinations"], [{"server": "https://kubernetes.default.svc", "namespace": "rag-dev"}])
        self.assertEqual(project["clusterResourceWhitelist"], [])
        self.assertNotIn("Secret", [x["kind"] for x in project["namespaceResourceWhitelist"]])

    def test_scoped_roles_and_all_three_deployments_pass(self):
        docs, contract = fixture()
        report = preview.inspect_documents(docs, contract)
        self.assertFalse(report["cluster_secret_permissions"])
        self.assertEqual(report["main_secret_namespace"], "rag-dev")
        self.assertEqual(len(report["deployments"]), 3)

    def test_cluster_secret_permission_is_rejected(self):
        docs, contract = fixture()
        role = next(x for x in docs if x["kind"] == "ClusterRole")
        role["rules"].append({"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "list"]})
        with self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_cluster_endpoint_slice_is_read_only(self):
        docs, contract = fixture()
        role = next(x for x in docs if x["kind"] == "ClusterRole")
        rule = next(x for x in role["rules"] if x.get("resources") == ["endpointslices"])
        self.assertEqual(set(rule["verbs"]), {"list", "watch"})
        rule["verbs"].append("delete")
        with self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_binding_cannot_grant_cluster_admin_or_cross_namespace(self):
        original, contract = fixture()
        for field in ("role", "subject"):
            docs = copy.deepcopy(original)
            binding = next(x for x in docs if x["kind"] == "RoleBinding")
            if field == "role": binding["roleRef"] = {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "cluster-admin"}
            else: binding["subjects"][0]["namespace"] = "production"
            with self.subTest(field=field), self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_cert_secret_and_cluster_metadata_write_are_limited(self):
        original, contract = fixture()
        for kind in ("Role", "ClusterRole"):
            docs = copy.deepcopy(original)
            role = next(x for x in docs if x["kind"] == kind)
            rule = next(x for x in role["rules"] if "update" in x["verbs"])
            rule.pop("resourceNames")
            with self.subTest(kind=kind), self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_token_creation_and_unscoped_controller_are_rejected(self):
        original, contract = fixture()
        for kind in ("token", "namespace"):
            docs = copy.deepcopy(original)
            if kind == "token":
                role = next(x for x in docs if x["kind"] == "Role" and x["metadata"]["namespace"] == "rag-dev")
                role["rules"].append({"apiGroups": [""], "resources": ["serviceaccounts/token"], "verbs": ["create"]})
            else:
                next(x for x in docs if x["kind"] == "Deployment")["spec"]["template"]["spec"]["containers"][0]["args"] = []
            with self.subTest(kind=kind), self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_missing_rbac_duplicate_and_cluster_crd_are_rejected(self):
        original, contract = fixture()
        for docs in (original[1:], original + [copy.deepcopy(original[0])], original + [{"apiVersion": "apiextensions.k8s.io/v1", "kind": "CustomResourceDefinition", "metadata": {"name": "fixture.external-secrets.io"}, "spec": {"scope": "Cluster"}}]):
            with self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_image_and_privilege_drift_are_rejected(self):
        original, contract = fixture()
        for kind in ("image", "privilege"):
            docs = copy.deepcopy(original)
            container = next(x for x in docs if x["kind"] == "Deployment")["spec"]["template"]["spec"]["containers"][0]
            if kind == "image": container["image"] = "untrusted:latest"
            else: container["securityContext"]["allowPrivilegeEscalation"] = True
            with self.subTest(kind=kind), self.assertRaises(ValueError): preview.inspect_documents(docs, contract)

    def test_cache_reuse_and_tampering_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "archive"
            payload = b"fixture-public-download"
            checksum = hashlib.sha256(payload).hexdigest()
            with patch.object(preview, "urlopen", return_value=io.BytesIO(payload)) as fetch:
                preview.cache_file("https://fixture.invalid/chart", checksum, target, None)
                preview.cache_file("https://fixture.invalid/chart", checksum, target, None)
                self.assertEqual(fetch.call_count, 1)
            target.write_bytes(b"tampered")
            with self.assertRaises(ValueError): preview.cache_file("https://fixture.invalid/chart", checksum, target, None)

    def test_bad_download_hash_does_not_publish_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "archive"
            with patch.object(preview, "urlopen", return_value=io.BytesIO(b"wrong")):
                with self.assertRaises(ValueError): preview.cache_file("https://fixture.invalid/chart", "0" * 64, target, None)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
