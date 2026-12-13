"""Fixture kiểm ràng buộc Plan ECR; không gọi AWS hoặc push."""
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone

PATH = Path(__file__).resolve().parents[1] / "scripts/publish-cloudflared-ecr.py"
spec = importlib.util.spec_from_file_location("publish_cloudflared", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PublicationTests(unittest.TestCase):
    def test_plan_receipt_and_refuse_existing_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "plan.json"
            binding = {"index_digest": "sha256:" + "a" * 64}
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=(binding, None)):
                result = module.plan()
                self.assertFalse(result["pushed"])
                self.assertEqual(module.load_receipt(result["plan_sha256"])["binding"], binding)
                with self.assertRaises(FileExistsError):
                    module.plan()
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=(binding, "sha256:" + "b" * 64)):
                with self.assertRaises(ValueError):
                    module.plan()

    def test_verify_and_reject_mismatch_without_push(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "plan.json"
            binding = {"index_digest": "sha256:" + "a" * 64}
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=(binding, None)):
                plan = module.plan()
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=(binding, binding["index_digest"])):
                self.assertEqual(module.operate("verify", plan["plan_sha256"])["status"], "CLOUDFLARED_ECR_VERIFIED")
                with self.assertRaises(ValueError):
                    module.operate("apply", plan["plan_sha256"])
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=({"index_digest": "changed"}, None)):
                with self.assertRaises(ValueError):
                    module.operate("apply", plan["plan_sha256"])

    def test_reject_modified_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "plan.json"
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=({"index_digest": "sha256:" + "a" * 64}, None)):
                plan = module.plan()
                data = json.loads(receipt.read_text())
                data["binding"]["index_digest"] = "sha256:" + "b" * 64
                receipt.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    module.load_receipt(plan["plan_sha256"])

    def test_apply_tags_reviewed_digest_and_disables_token_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "plan.json"
            binding = {"index_digest": "sha256:" + "a" * 64}
            calls = []
            def fake_invoke(args, env=None, **kwargs):
                config = json.loads((Path(env["DOCKER_CONFIG"]) / "config.json").read_text())
                self.assertEqual(config, {"credHelpers": {module.REGISTRY: "ecr-login"}})
                self.assertEqual(env["AWS_ECR_DISABLE_CACHE"], "true")
                calls.append(args)
                return mock.Mock(returncode=0)
            with mock.patch.object(module, "RECEIPT", receipt), mock.patch.object(module, "current", return_value=(binding, None)):
                plan = module.plan()
                with mock.patch.object(module, "invoke", side_effect=fake_invoke), mock.patch.object(module, "registry_digest", return_value=binding["index_digest"]):
                    self.assertEqual(module.operate("apply", plan["plan_sha256"])["status"], "CLOUDFLARED_ECR_APPLIED")
            self.assertEqual(calls[0][2], binding["index_digest"])
            self.assertEqual(calls[1][:2], ["docker", "push"])

    def test_scan_report_binding_and_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            report_path, dockerfile = Path(tmp) / "report.json", Path(tmp) / "Dockerfile"
            dockerfile.write_text("fixture")
            config = "a" * 64
            image = {"Descriptor": {"digest": "sha256:" + "b" * 64}, "Os": "linux",
                     "Architecture": "amd64", "RootFS": {"Layers": ["sha256:layer"]}}
            report = {"CreatedAt": datetime.now(timezone.utc).isoformat(), "SchemaVersion": 2,
                      "ArtifactType": "container_image", "Metadata": {"DiffIDs": ["sha256:layer"], "ImageID": "sha256:" + config},
                      "Results": [{"Type": "debian"}, {"Type": "gobinary"}]}

            def fake_command(args, **kwargs):
                if args[1:3] == ["image", "inspect"]:
                    return mock.Mock(stdout=json.dumps([image]))
                self.assertEqual(args[1], "save")
                archive = Path(args[args.index("--output") + 1])
                content = json.dumps([{"Config": "blobs/sha256/" + config}]).encode()
                with tarfile.open(archive, "w") as stream:
                    info = tarfile.TarInfo("manifest.json")
                    info.size = len(content)
                    stream.addfile(info, io.BytesIO(content))
                return mock.Mock(stdout="")

            with mock.patch.object(module, "REPORT", report_path), mock.patch.object(module, "DOCKERFILE", dockerfile), mock.patch.object(module, "invoke", side_effect=fake_command):
                report_path.write_text(json.dumps(report))
                self.assertEqual(module.inspect_candidate()["image_config"], "sha256:" + config)
                report["Results"][0]["Vulnerabilities"] = [{"Severity": "HIGH"}]
                report_path.write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "HIGH/CRITICAL"):
                    module.inspect_candidate()
                report["Results"][0]["Vulnerabilities"] = []
                report["Metadata"]["DiffIDs"] = ["sha256:other"]
                report_path.write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "không khớp"):
                    module.inspect_candidate()


if __name__ == "__main__":
    unittest.main()