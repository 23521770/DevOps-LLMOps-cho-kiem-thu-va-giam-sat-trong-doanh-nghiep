"""Fixture offline; không gọi Docker hoặc AWS thật."""
import importlib.util
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "publish_sydney_candidate.py"
spec = importlib.util.spec_from_file_location("publish_sydney_candidate", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
COMMIT = "a" * 40
IMAGE = "sha256:" + "b" * 64
DIGEST = "sha256:" + "c" * 64


def report():
    return {"ArtifactType": "container_image", "Metadata": {"ImageID": IMAGE}, "Results": [
        {"Class": "os-pkgs", "Type": "wolfi"},
        {"Class": "lang-pkgs", "Type": "python-pkg"},
    ]}


class PublishSafetyTests(unittest.TestCase):
    def test_clean_scan_requires_matching_image_and_both_package_types(self):
        module.require_clean_scan(report(), IMAGE)
        bad = report()
        bad["Metadata"]["ImageID"] = DIGEST
        with self.assertRaises(ValueError):
            module.require_clean_scan(bad, IMAGE)
        bad = report()
        bad["Results"].pop()
        with self.assertRaises(ValueError):
            module.require_clean_scan(bad, IMAGE)
        bad = report()
        bad["Results"][1]["Vulnerabilities"] = [{"Severity": "HIGH"}]
        with self.assertRaises(ValueError):
            module.require_clean_scan(bad, IMAGE)

    def test_wrong_account_stops_before_repository_lookup(self):
        with patch.object(module, "run", return_value="000000000000") as run:
            with self.assertRaises(ValueError):
                module.check_ecr(["aws"])
            self.assertEqual(run.call_count, 1)

    def test_dirty_worktree_cannot_build(self):
        with patch.object(module, "run", side_effect=[COMMIT, " M something"]):
            with self.assertRaises(ValueError):
                module.clean_commit()

    def test_clean_commit_must_match_fetched_main(self):
        with patch.object(module, "run", side_effect=[COMMIT, "", "d" * 40]):
            with self.assertRaises(ValueError):
                module.clean_commit()

    def test_invalid_receipt_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"schema": 1, "commit": COMMIT, "tag": "latest",
                                        "repository": module.URI, "image_id": IMAGE}))
            with self.assertRaises(ValueError):
                module.read_receipt(path)

    def test_plan_builds_archive_and_writes_receipt_without_push(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            calls = []

            def fake_run(args, **kwargs):
                calls.append(args)
                if args[:2] == ["git", "archive"]:
                    archive = next(x.split("=", 1)[1] for x in args if x.startswith("--output="))
                    with tarfile.open(archive, "w"):
                        pass
                return ""

            with patch.object(module, "clean_commit", return_value=COMMIT), \
                 patch.object(module, "check_ecr"), patch.object(module, "remote_digest", return_value=None), \
                 patch.object(module, "inspect_image", return_value=IMAGE), \
                 patch.object(module, "scan", return_value=Path(tmp) / "report.json") as scan, \
                 patch.object(module, "run", side_effect=fake_run), patch("builtins.print"):
                module.plan(SimpleNamespace(ca_bundle=None), ["aws"], path)
            self.assertEqual(json.loads(path.read_text())["image_id"], IMAGE)
            self.assertEqual(scan.call_args.args[0], IMAGE)
            self.assertTrue(any(cmd[:3] == ["docker", "buildx", "build"] for cmd in calls))
            self.assertFalse(any("push" in cmd or "login" in cmd for cmd in calls))

    def test_plan_preserves_existing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text("keep")
            with patch.object(module, "clean_commit") as clean:
                with self.assertRaises(ValueError):
                    module.plan(SimpleNamespace(ca_bundle=None), ["aws"], path)
                clean.assert_not_called()
            self.assertEqual(path.read_text(), "keep")

    def test_apply_blocks_existing_tag_before_scan_and_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"schema": 1, "commit": COMMIT, "tag": "candidate-" + COMMIT[:12],
                                        "repository": module.URI, "image_id": IMAGE}))
            with patch.object(module, "clean_commit", return_value=COMMIT), \
                 patch.object(module, "check_ecr"), patch.object(module, "remote_digest", return_value=DIGEST), \
                 patch.object(module, "scan") as scan, patch.object(module, "run") as run:
                with self.assertRaises(ValueError):
                    module.apply(SimpleNamespace(ca_bundle=None), ["aws"], path)
                scan.assert_not_called()
                run.assert_not_called()

    def test_apply_blocks_failed_scan_before_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"schema": 1, "commit": COMMIT, "tag": "candidate-" + COMMIT[:12],
                                        "repository": module.URI, "image_id": IMAGE}))
            with patch.object(module, "clean_commit", return_value=COMMIT), \
                 patch.object(module, "check_ecr"), patch.object(module, "remote_digest", return_value=None), \
                 patch.object(module, "inspect_image", return_value=IMAGE), \
                 patch.object(module, "scan", side_effect=ValueError("HIGH")), patch.object(module, "run") as run:
                with self.assertRaises(ValueError):
                    module.apply(SimpleNamespace(ca_bundle=None), ["aws"], path)
                run.assert_not_called()

    def test_apply_scans_exact_image_and_sends_token_only_via_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"schema": 1, "commit": COMMIT, "tag": "candidate-" + COMMIT[:12],
                                        "repository": module.URI, "image_id": IMAGE}))
            calls = []

            def fake_run(args, **kwargs):
                calls.append((args, kwargs))
                return "fake-token" if "get-login-password" in args else ""

            with patch.object(module, "clean_commit", return_value=COMMIT), \
                 patch.object(module, "check_ecr"), \
                 patch.object(module, "remote_digest", side_effect=[None, DIGEST]), \
                 patch.object(module, "inspect_image", return_value=IMAGE), \
                 patch.object(module, "scan") as scan, patch.object(module, "run", side_effect=fake_run), \
                 patch("builtins.print"):
                module.apply(SimpleNamespace(ca_bundle=None), ["aws"], path)
            self.assertEqual(scan.call_args.args[0], IMAGE)
            login = next(call for call in calls if "login" in call[0])
            self.assertNotIn("fake-token", login[0])
            self.assertEqual(login[1]["stdin"], "fake-token\n")
            self.assertEqual(json.loads(path.read_text())["digest"], DIGEST)


if __name__ == "__main__":
    unittest.main()
