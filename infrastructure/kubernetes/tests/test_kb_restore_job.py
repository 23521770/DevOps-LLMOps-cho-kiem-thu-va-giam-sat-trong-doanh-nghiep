"""Kiểm source Job và guard nhận bundle; dùng fixture, không kết nối cluster."""
import hashlib
import importlib.util
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "infrastructure/kubernetes/ansible/scripts"))
import stage_kb_bundle as stage

RUNNER_PATH = ROOT / "gitops/apps/rag/kb-restore/dev/runner.py"
spec = importlib.util.spec_from_file_location("kb_job_runner", RUNNER_PATH)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class RunnerTests(unittest.TestCase):
    def test_unpack_valid_pinned_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "input.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("bundle.json", json.dumps({"snapshot_id": runner.SNAPSHOT_ID}))
                z.writestr("kb-manifest.json", "{}")
                z.writestr("collection.snapshot", "fixture")
            previous = runner.ARCHIVE_SHA
            self.addCleanup(setattr, runner, "ARCHIVE_SHA", previous)
            runner.ARCHIVE_SHA = hashlib.sha256(archive.read_bytes()).hexdigest()
            runner.unpack(archive, Path(tmp) / "out")
            self.assertEqual((Path(tmp) / "out/collection.snapshot").read_text(), "fixture")

    def test_unpack_rejects_wrong_sha_and_extra_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "input.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for name in runner.FILES: z.writestr(name, "x")
                z.writestr("../escape", "x")
            with self.assertRaises(ValueError): runner.unpack(archive, Path(tmp) / "out")
            previous = runner.ARCHIVE_SHA
            self.addCleanup(setattr, runner, "ARCHIVE_SHA", previous)
            runner.ARCHIVE_SHA = hashlib.sha256(archive.read_bytes()).hexdigest()
            with self.assertRaises(ValueError): runner.unpack(archive, Path(tmp) / "out")
            self.assertFalse((Path(tmp) / "escape").exists())

    def test_receiver_only_publishes_complete_matching_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = b"bundle"
            code = stage.RECEIVER.replace("/work/", tmp.replace("\\", "/") + "/")
            good = hashlib.sha256(data).hexdigest()
            run = lambda sha: subprocess.run([sys.executable, "-c", code, sha], input=data, capture_output=True)
            self.assertNotEqual(run("0" * 64).returncode, 0)
            self.assertFalse((Path(tmp) / "input.zip").exists())
            self.assertEqual(run(good).returncode, 0)
            self.assertEqual((Path(tmp) / "input.zip").read_bytes(), data)
            self.assertNotEqual(run(good).returncode, 0)
            self.assertEqual((Path(tmp) / "input.zip").read_bytes(), data)

    def test_receiver_preserves_another_upload(self):
        with tempfile.TemporaryDirectory() as tmp:
            partial = Path(tmp) / ".input.zip.part"
            partial.write_bytes(b"other upload")
            code = stage.RECEIVER.replace("/work/", tmp.replace("\\", "/") + "/")
            result = subprocess.run([sys.executable, "-c", code, "0" * 64], input=b"a", capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(partial.read_bytes(), b"other upload")


class SourceTests(unittest.TestCase):
    def fake_cluster(self):
        job = yaml.safe_load((RUNNER_PATH.parent / "job.yaml").read_text(encoding="utf-8"))
        job["metadata"].update({"uid": "job-uid", "annotations": {"argocd.argoproj.io/tracking-id": f"{stage.APP}:batch/Job:rag-dev/{stage.JOB}"}})
        job["spec"]["template"]["spec"]["volumes"][0]["configMap"]["name"] = "runner-hash"
        job["status"] = {"active": 1}
        pod = {"metadata": {"name": "restore-pod", "uid": "pod-uid", "ownerReferences": [{"uid": "job-uid", "kind": "Job"}], "labels": {"app.kubernetes.io/part-of": "nt548-rag"}},
               "spec": {"containers": job["spec"]["template"]["spec"]["containers"]},
               "status": {"phase": "Running", "containerStatuses": [{"ready": True}]}}
        app = yaml.safe_load((ROOT / "gitops/bootstrap/rag-kb-restore-dev-application.yaml").read_text(encoding="utf-8"))
        app["status"] = {"sync": {"status": "Synced", "revision": "a" * 40}}
        config = {"data": {"runner.py": RUNNER_PATH.read_text(encoding="utf-8")}}
        def fake(args):
            if args[:3] == ["get", "namespace", "kube-system"]: value = {"metadata": {"uid": stage.NAMESPACE_UID}}
            elif "application" in args: value = app
            elif "job" in args: value = job
            elif "configmap" in args: value = config
            elif "pods" in args: value = {"items": [pod]}
            else: raise AssertionError(args)
            return json.dumps(value)
        return fake, app, job, pod, config

    def test_job_and_project_security_contract(self):
        job = yaml.safe_load((RUNNER_PATH.parent / "job.yaml").read_text())
        project = yaml.safe_load((ROOT / "gitops/bootstrap/rag-kb-restore-dev-project.yaml").read_text())
        app = yaml.safe_load((ROOT / "gitops/bootstrap/rag-kb-restore-dev-application.yaml").read_text())
        spec = job["spec"]
        pod = spec["template"]["spec"]
        container = pod["containers"][0]
        self.assertEqual(spec["backoffLimit"], 0)
        self.assertEqual(pod["restartPolicy"], "Never")
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        self.assertEqual(container["image"], stage.IMAGE)
        self.assertEqual({(v["group"], v["kind"]) for v in project["spec"]["namespaceResourceWhitelist"]}, {("", "ConfigMap"), ("batch", "Job")})
        self.assertNotIn("automated", app["spec"].get("syncPolicy", {}))
        self.assertEqual(spec["template"]["metadata"]["labels"]["app.kubernetes.io/part-of"], "nt548-rag")

    def test_plan_rejects_wrong_cluster(self):
        def fake(_): return json.dumps({"metadata": {"uid": "different"}})
        with self.assertRaises(ValueError): stage.cluster_state(fake)

    def test_plan_checks_matching_owner_pod_and_runner(self):
        fake, app, job, pod, config = self.fake_cluster()
        self.assertEqual(stage.cluster_state(fake)["pod_uid"], "pod-uid")
        config["data"]["runner.py"] += "# modified"
        with self.assertRaises(ValueError): stage.cluster_state(fake)

    def test_plan_rejects_wrong_owner_and_injected_secret(self):
        fake, app, job, pod, config = self.fake_cluster()
        job["metadata"]["annotations"].clear()
        with self.assertRaises(ValueError): stage.cluster_state(fake)
        fake, app, job, pod, config = self.fake_cluster()
        job["spec"]["template"]["spec"]["containers"][0]["env"].append({"name": "KEY", "valueFrom": {"secretKeyRef": {"name": "x", "key": "y"}}})
        with self.assertRaises(ValueError): stage.cluster_state(fake)

    def test_verify_requires_job_completion(self):
        fake, app, job, pod, config = self.fake_cluster()
        with self.assertRaises(ValueError): stage.cluster_state(fake, finished=True)
        job["status"] = {"succeeded": 1}
        pod["status"] = {"phase": "Succeeded"}
        self.assertEqual(stage.cluster_state(fake, finished=True)["job_uid"], "job-uid")

    def test_receipt_rejects_repo_and_relative(self):
        with self.assertRaises(ValueError): stage.receipt_path(ROOT / "receipt.json")
        with self.assertRaises(ValueError): stage.receipt_path(Path("receipt.json"))

    def test_scan_must_match_image_be_fresh_and_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scan.json"
            report = {"SchemaVersion": 2, "ArtifactType": "container_image", "Metadata": {"ImageID": stage.IMAGE_DIGEST},
                      "CreatedAt": datetime.now(timezone.utc).isoformat(), "Results": [
                          {"Class": "os-pkgs", "Type": "wolfi"}, {"Class": "lang-pkgs", "Type": "python-pkg"}]}
            path.write_text(json.dumps(report))
            self.assertEqual(len(stage.check_scan(path)), 64)
            report["CreatedAt"] = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
            path.write_text(json.dumps(report))
            with self.assertRaises(ValueError): stage.check_scan(path)
            self.assertEqual(len(stage.check_scan(path, fresh=False)), 64)
            report["Results"][0]["Vulnerabilities"] = [{"Severity": "CRITICAL"}]
            path.write_text(json.dumps(report))
            with self.assertRaises(ValueError): stage.check_scan(path, fresh=False)

    def test_plan_apply_verify_and_reject_changed_pod(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive, corpus, known, receipt, report = (root / x for x in ("input.zip", "corpus", "hosts", "receipt.json", "scan.json"))
            manifest = {"snapshot_id": stage.SNAPSHOT, "documents": 1, "chunks": 2}
            with zipfile.ZipFile(archive, "w") as z: z.writestr("kb-manifest.json", json.dumps(manifest))
            corpus.write_text("fixture")
            known.write_text("fixture")
            state = {"pod_uid": "uid", "pod_name": "pod", "revision": "a" * 40}
            result = {"status": "KB_RESTORE_VERIFIED", "snapshot_id": stage.SNAPSHOT, "documents": 1,
                      "chunks": 2, "manifest_canonical_sha256": stage.canonical_manifest(archive)}
            class FakeTransport:
                def run(self, args, archive=None):
                    return "BUNDLE_STAGED\n" if archive else json.dumps(result)
            fake = FakeTransport()
            args = ["stage", "--host", "127.0.0.1", "--known-hosts", str(known), "--archive", str(archive), "--corpus", str(corpus), "--receipt", str(receipt), "--trivy-report", str(report)]
            with mock.patch.object(stage, "Transport", return_value=fake), \
                 mock.patch.object(stage.preflight, "inspect", return_value=manifest), \
                 mock.patch.object(stage, "check_scan", return_value="a" * 64), \
                 mock.patch.object(stage, "cluster_state", return_value=state):
                for action, status in (("plan", "KB_STAGE_PLAN"), ("apply", "BUNDLE_STAGED_RESTORE_STARTED"), ("verify", "KB_RESTORE_VERIFIED")):
                    output = io.StringIO()
                    with mock.patch.object(sys, "argv", args + ["--action", action]), contextlib.redirect_stdout(output): stage.main()
                    self.assertEqual(json.loads(output.getvalue())["status"], status)
                with mock.patch.object(stage, "cluster_state", return_value={**state, "pod_uid": "changed"}), \
                     mock.patch.object(sys, "argv", args + ["--action", "apply"]), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exc: stage.main()
                    self.assertEqual(exc.exception.code, 2)
                with mock.patch.object(stage, "source_hash", return_value="0" * 64), \
                     mock.patch.object(sys, "argv", args + ["--action", "apply"]), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exc: stage.main()
                    self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
