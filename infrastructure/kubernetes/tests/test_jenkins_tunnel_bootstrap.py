"""Fixtures bootstrap Tunnel Argo; không gọi GitHub, Kubernetes hoặc Cloudflare thật."""

import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "infrastructure/kubernetes/ansible/scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("manage_jenkins_tunnel_bootstrap", SCRIPTS / "manage_jenkins_tunnel_bootstrap.py")
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


def make_bundle(published=True, target="webhook"):
    tunnel = bootstrap.TUNNELS[target]
    files = {name: (ROOT / name).read_text(encoding="utf-8").replace("\r\n", "\n") for name in tunnel.files}
    helper_sha = bootstrap.digest(files[bootstrap.SCRIPT + "manage_jenkins_tunnel_bootstrap.py"])
    common_sha = bootstrap.digest(files[bootstrap.SCRIPT + "manage_ebs_csi_bootstrap.py"])
    return {
        "docs": [yaml.safe_load(files[name]) for name in tunnel.bootstrap_files],
        "files": files,
        "revision": "c" * 40,
        "published": published,
        "missing": [] if published else [bootstrap.PLAYBOOK],
        "helper_sha": helper_sha,
        "common_sha": common_sha,
        "source_sha": bootstrap.common.checksum({"files": files, "helper_sha": helper_sha, "common_sha": common_sha}),
    }


class FakeKube:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.collisions = set()
        self.dry_run_fails = False
        self.write_fails = None
        self.cluster_uid = bootstrap.CLUSTER_UID
        self.missing_tunnel_secret = False
        self.configmaps = []

    def __call__(self, args, payload=None):
        self.calls.append((args, copy.deepcopy(payload)))
        if args == ["get", "--raw=/readyz"]:
            return "ok"
        if args[:3] == ["get", "namespace", "kube-system"]:
            return json.dumps({"metadata": {"uid": self.cluster_uid}})
        if args[:2] == ["get", "nodes"]:
            names = ("control-plane", "worker-1", "worker-2")
            return json.dumps({"items": [{"metadata": {"name": name}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}} for name in names]})
        if args[:3] == ["get", "namespace", "jenkins"]:
            return "namespace/jenkins"
        if args[:4] in (["-n", "argocd", "get", "secret"], ["-n", "jenkins", "get", "secret"]):
            if args[1] == "jenkins" and self.missing_tunnel_secret:
                raise ValueError("fixture secret not found")
            return "secret/metadata-only"
        if args[:3] == ["get", "crd", "appprojects.argoproj.io"]:
            properties = {"namespaceResourceWhitelist": {"items": {"properties": {"kind": {"type": "string"}}}}}
            return json.dumps({"spec": {"versions": [{"name": "v1alpha1", "schema": {"openAPIV3Schema": {"properties": {"spec": {"properties": properties}}}}}]}})
        if args[:4] == ["-n", "argocd", "get", "AppProject"] or args[:4] == ["-n", "argocd", "get", "Application"]:
            value = self.objects.get(args[3] + "/" + args[4])
            return json.dumps(value) if value else ""
        if "configmap" in args and "-o" in args and "name" in args:
            if args[:4] == ["-n", "jenkins", "get", "configmap"]:
                return "\n".join(self.configmaps)
        if "--ignore-not-found=true" in args and "-o" in args and "name" in args:
            identity = args[3] + "/" + args[4]
            return identity if identity in self.collisions else ""
        if "--dry-run=server" in args:
            if self.dry_run_fails:
                raise ValueError("fixture server dry-run rejected")
            return "server dry-run ok"
        if args[0] in ("create", "apply"):
            identity = bootstrap.common.identity(payload)
            if args[0] == "create" and identity in self.objects:
                raise ValueError("fixture AlreadyExists")
            if args[0] == "apply" and payload["metadata"].get("resourceVersion") != self.objects[identity]["metadata"].get("resourceVersion"):
                raise ValueError("fixture Conflict")
            value = copy.deepcopy(payload)
            value["metadata"].setdefault("uid", "uid-" + value["metadata"]["name"])
            value["metadata"]["resourceVersion"] = "2"
            self.objects[identity] = value
            if self.write_fails == identity:
                raise subprocess.TimeoutExpired("kubectl", 45)
            return identity
        raise AssertionError(args)

    def writes(self):
        return [(args, payload) for args, payload in self.calls if args[0] in ("create", "apply") and "--dry-run=server" not in args]


class JenkinsTunnelBootstrapTests(unittest.TestCase):
    def test_playbook_calls_bootstrap_helper_but_never_syncs(self):
        playbook = (ROOT / "infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml").read_text(encoding="utf-8")
        self.assertIn("manage_jenkins_tunnel_bootstrap.py", playbook)
        self.assertIn("tunnel_bootstrap_action", playbook)
        self.assertIn("--expected-source-sha", playbook)
        self.assertEqual(playbook.count("- --target"), 2)
        self.assertNotIn("argocd app sync", playbook)
        self.assertNotIn("--prune", playbook)
        self.assertNotIn("--force-conflicts", playbook)

    def test_remote_plan_entrypoint_works_with_short_embedded_file_path(self):
        script = (SCRIPTS / "manage_jenkins_tunnel_bootstrap.py").read_text(encoding="utf-8")
        fake_file = "/tmp/manage_jenkins_tunnel_bootstrap.py"
        namespace = {
            "__name__": "remote_fixture",
            "__file__": fake_file,
            "_tunnel_helper_sha": "a" * 64,
            "_common_helper_sha": "b" * 64,
        }
        exec(compile(script, fake_file, "exec"), namespace)
        namespace["operate"] = lambda *args, **kwargs: {"status": "JENKINS_TUNNEL_BOOTSTRAP_PLAN"}
        output = io.StringIO()
        with (
            patch.object(sys, "argv", ["manage_jenkins_tunnel_bootstrap.py", "--action", "plan"]),
            patch.object(sys, "stdin", io.StringIO("{}")),
            patch.object(namespace["os"], "geteuid", return_value=0),
            contextlib.redirect_stdout(output),
        ):
            result = namespace["main"]()
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "JENKINS_TUNNEL_BOOTSTRAP_PLAN")

    def plan(self, bundle, kube):
        return bootstrap.operate("plan", bundle, *self._hashes(bundle), run=kube)

    @staticmethod
    def _hashes(bundle):
        return bundle["helper_sha"], bundle["common_sha"]

    def apply(self, bundle, kube, plan):
        helper_sha, common_sha = self._hashes(bundle)
        return bootstrap.operate("apply", bundle, helper_sha, common_sha, run=kube,
                                 expected_source=plan["source_sha256"], expected_state=plan["cluster_state_sha256"])

    def test_plan_is_read_only_and_names_only_two_objects(self):
        payload, kube = make_bundle(False), FakeKube()
        result = self.plan(payload, kube)
        self.assertEqual([item["operation"] for item in result["operations"]], ["CREATE", "CREATE"])
        self.assertFalse(result["changed"])
        self.assertFalse(result["sync_requested"])
        self.assertFalse(result["secret_value_read"])
        self.assertEqual(result["unpublished_paths"], [bootstrap.PLAYBOOK])
        self.assertEqual(kube.writes(), [])

    def test_admin_target_applies_only_admin_objects_and_requires_its_own_secret(self):
        bundle, kube = make_bundle(target="admin-ui"), FakeKube()
        hashes = self._hashes(bundle)
        kube.configmaps.append("configmap/jenkins-webhook-origin-ca-123")
        plan = bootstrap.operate("plan", bundle, *hashes, run=kube, target="admin-ui")
        self.assertIn((["-n", "jenkins", "get", "secret", "nt548-admin-ui-tunnel-token", "-o", "name"], None), kube.calls)
        self.assertNotIn((["-n", "jenkins", "get", "secret", "jenkins-webhook-tunnel-token", "-o", "name"], None), kube.calls)
        self.assertEqual(kube.writes(), [])
        with self.assertRaisesRegex(ValueError, "Bundle source"):
            self.apply(bundle, kube, plan)
        kube.configmaps.append("configmap/admin-ui-origin-ca-456")
        with self.assertRaisesRegex(ValueError, "ConfigMap CA connector"):
            bootstrap.operate("plan", bundle, *hashes, run=kube, target="admin-ui")
        kube.configmaps.pop()
        result = bootstrap.operate(
            "apply", bundle, *hashes, run=kube, target="admin-ui",
            expected_source=plan["source_sha256"], expected_state=plan["cluster_state_sha256"],
        )
        self.assertEqual(result["applied"], ["AppProject/nt548-admin-ui-tunnel", "Application/admin-ui-tunnel"])
        self.assertFalse(result["sync_requested"])
        verified = bootstrap.operate("verify", bundle, *hashes, run=kube, target="admin-ui")
        self.assertEqual(verified["status"], "JENKINS_TUNNEL_BOOTSTRAP_VERIFIED")

    def test_unpublished_bundle_cannot_apply_or_verify(self):
        payload, kube = make_bundle(False), FakeKube()
        plan = self.plan(payload, kube)
        with self.assertRaisesRegex(ValueError, "Source chưa khớp"):
            self.apply(payload, kube, plan)
        with self.assertRaisesRegex(ValueError, "Source chưa khớp"):
            bootstrap.operate("verify", payload, *self._hashes(payload), run=kube)
        self.assertEqual(kube.writes(), [])

    def test_apply_verify_and_idempotent_rerun_do_not_sync(self):
        payload, kube = make_bundle(True), FakeKube()
        result = self.apply(payload, kube, self.plan(payload, kube))
        self.assertEqual(result["status"], "JENKINS_TUNNEL_BOOTSTRAP_APPLIED")
        self.assertEqual(len(kube.writes()), 2)
        self.assertFalse(result["sync_requested"])
        verified = bootstrap.operate("verify", payload, *self._hashes(payload), run=kube)
        self.assertEqual(verified["status"], "JENKINS_TUNNEL_BOOTSTRAP_VERIFIED")
        rerun = self.apply(payload, kube, self.plan(payload, kube))
        self.assertFalse(rerun["changed"])
        self.assertEqual(len(kube.writes()), 2)

    def test_source_helper_cluster_state_and_foreign_owner_guard_apply(self):
        for change in ("source", "helper", "state", "owner"):
            payload, kube = make_bundle(True), FakeKube()
            plan = self.plan(payload, kube)
            if change == "source": payload["source_sha"] = "d" * 64
            elif change == "helper": payload["helper_sha"] = "d" * 64
            elif change == "state":
                kube.objects["Application/jenkins-webhook-tunnel"] = copy.deepcopy(payload["docs"][1])
            else:
                kube.objects["Application/jenkins-webhook-tunnel"] = copy.deepcopy(payload["docs"][1])
                kube.objects["Application/jenkins-webhook-tunnel"]["metadata"]["labels"]["app.kubernetes.io/managed-by"] = "other"
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.apply(payload, kube, plan)
            self.assertEqual(kube.writes(), [])

    def test_collision_and_server_dry_run_failure_never_write(self):
        payload, kube = make_bundle(True), FakeKube()
        kube.collisions.add("deployment/jenkins-webhook-tunnel")
        with self.assertRaisesRegex(ValueError, "đã có trước Application"):
            self.plan(payload, kube)
        self.assertEqual(kube.writes(), [])
        kube.collisions.clear()
        plan = self.plan(payload, kube)
        kube.dry_run_fails = True
        with self.assertRaisesRegex(ValueError, "dry-run rejected"):
            self.apply(payload, kube, plan)
        self.assertEqual(kube.writes(), [])

    def test_wrong_cluster_or_missing_secret_blocks_before_write(self):
        for condition in ("cluster", "secret"):
            payload, kube = make_bundle(True), FakeKube()
            if condition == "cluster": kube.cluster_uid = "wrong-cluster"
            else: kube.missing_tunnel_secret = True
            with self.subTest(condition=condition), self.assertRaises(ValueError):
                self.plan(payload, kube)
            self.assertEqual(kube.writes(), [])

    def test_secret_reads_are_metadata_only(self):
        payload, kube = make_bundle(True), FakeKube()
        self.plan(payload, kube)
        secret_reads = [args for args, _ in kube.calls if "secret" in args]
        self.assertTrue(secret_reads)
        self.assertTrue(all("-o" in args and args[args.index("-o") + 1] == "name" for args in secret_reads))

    def test_ambiguous_apply_timeout_requires_review_without_rollback(self):
        payload, kube = make_bundle(True), FakeKube()
        kube.write_fails = "AppProject/nt548-jenkins-webhook-tunnel"
        result = self.apply(payload, kube, self.plan(payload, kube))
        self.assertEqual(result["status"], "PARTIAL_APPLY_REVIEW_REQUIRED")
        self.assertEqual(result["attempted"], ["AppProject/nt548-jenkins-webhook-tunnel"])
        self.assertEqual(len(kube.writes()), 1)
        self.assertFalse(any(args[0] == "delete" for args, _ in kube.calls))

    def test_prepare_checks_every_file_against_origin_main(self):
        payload = make_bundle(True)
        changed = bootstrap.PLAYBOOK

        def fake_git(*args, allow_missing=False):
            if args[:3] == ("remote", "get-url", "origin"):
                return bootstrap.common.HTTPS_REPO + "\n"
            if args[0] == "ls-remote":
                return "c" * 40 + "\trefs/heads/main\n"
            if args[0] == "cat-file":
                return "commit exists\n"
            if args[0] == "show":
                name = args[1].split(":", 1)[1]
                return "stale\n" if name == changed else payload["files"][name]
            raise AssertionError(args)

        with patch.object(bootstrap.common, "git_reader", return_value=fake_git):
            result = bootstrap.prepare(ROOT, payload["helper_sha"], payload["common_sha"])
        self.assertFalse(result["published"])
        self.assertEqual(result["missing"], [changed])


if __name__ == "__main__":
    unittest.main()
