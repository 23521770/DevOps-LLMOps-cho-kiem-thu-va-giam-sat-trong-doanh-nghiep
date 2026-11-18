"""Kiểm saved plan/receipt và lỗi workflow bằng Terraform giả, không AWS."""

import copy
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("manage_identity", Path(__file__).resolve().parents[1] / "scripts/manage_identity.py")
manager = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manager)


def plan(actions=None):
    return {"resource_changes": [{"address": address, "mode": "managed", "change": {"actions": actions or ["create"]}} for address in sorted(manager.EXPECTED)]}


def tls_plan():
    value = plan(["no-op"])
    policy = {"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": "s3:GetObject", "Principal": "*", "Resource": ["arn:aws:s3:::fixture/discovery", "arn:aws:s3:::fixture/jwks"]},
        {"Sid": "DenyHttp", "Effect": "Deny", "Action": "s3:*", "Principal": "*", "Resource": ["arn:aws:s3:::fixture", "arn:aws:s3:::fixture/*"],
         "Condition": {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}}},
    ]}
    after = copy.deepcopy(policy)
    after["Statement"][1]["Condition"] = {"Bool": {"aws:SecureTransport": "false"}, "BoolIfExists": {"aws:PrincipalIsAWSService": "false"}}
    item = next(x for x in value["resource_changes"] if x["address"] == manager.TLS_POLICY_ADDRESS)
    item["change"] = {"actions": ["update"], "before": {"bucket": "fixture", "id": "fixture", "policy": json.dumps(policy)},
                      "after": {"bucket": "fixture", "id": "fixture", "policy": json.dumps(after)}}
    return value


class FakeRunner:
    def __init__(self, folder):
        self.folder = folder
        self.calls = []
        self.applied = False
        self.failed_apply = False
        self.plan_result = None

    def tf(self, *args, log=None):
        self.calls.append(args)
        if args[0] == "plan":
            path = Path(next(a[5:] for a in args if a.startswith("-out=")))
            path.write_bytes(b"reviewed-saved-plan")
            return "fixture plan"
        if args[0] == "show":
            return json.dumps(plan(["no-op"]) if self.applied else (self.plan_result or plan()))
        if args[0] == "apply":
            if self.failed_apply:
                raise ValueError("Partial apply failure")
            self.applied = True
            return "fixture applied"
        raise AssertionError(args)


class ManageIdentityTests(unittest.TestCase):
    def setUp(self):
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.jwks = self.folder / "public-jwks.json"
        self.jwks.write_text('{"keys":[]}')
        self.runner = FakeRunner(self.folder)
        self.sources = {"source.tf": "reviewed"}
        self.patchers = [patch.object(manager, "source_snapshot", lambda: copy.deepcopy(self.sources)), patch.object(manager, "check_live_public_files")]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def make_plan(self):
        return manager.do_plan(self.runner, self.jwks)

    def test_plan_does_not_apply_and_verify_requires_no_change(self):
        directory = self.make_plan()
        self.assertEqual(len(json.loads((directory / "summary.json").read_text())["changes"]), 11)
        self.assertFalse(any(c[0] == "apply" for c in self.runner.calls))
        with self.assertRaisesRegex(ValueError, "no-change"):
            manager.do_verify(self.runner, directory)
        manager.do_apply(self.runner, directory)
        manager.do_verify(self.runner, directory)
        self.assertTrue(self.runner.applied)

    def test_reject_update_delete_replace_and_foreign_resource(self):
        for actions in (["update"], ["delete"], ["delete", "create"]):
            with self.assertRaises(ValueError):
                manager.inspect_plan(plan(actions))
        value = plan()
        value["resource_changes"][0]["address"] = "module.compute.aws_instance.nodes"
        with self.assertRaises(ValueError):
            manager.inspect_plan(value)

    def test_tls_mode_only_accepts_reviewed_condition_change(self):
        changes = manager.inspect_plan(tls_plan(), "tls-hardening")
        self.assertEqual(changes, [{"address": manager.TLS_POLICY_ADDRESS, "actions": ["update"]}])
        self.assertEqual(manager.inspect_plan(plan(["no-op"]), "tls-hardening"), [])
        with self.assertRaises(ValueError):
            manager.inspect_plan(tls_plan())

    def test_tls_mode_rejects_other_actions_and_resources(self):
        for actions in (["create"], ["delete"], ["delete", "create"], ["update"]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                manager.inspect_plan(plan(actions), "tls-hardening")
        with self.assertRaises(ValueError):
            manager.inspect_plan(plan(), "any-update")

    def test_tls_mode_rejects_public_scope_or_bucket_change(self):
        for kind in ("public", "bucket", "deny"):
            value = tls_plan()
            item = next(x for x in value["resource_changes"] if x["address"] == manager.TLS_POLICY_ADDRESS)
            after = item["change"]["after"]
            if kind == "bucket":
                after["bucket"] = "other"
            else:
                policy = json.loads(after["policy"])
                policy["Statement"][0 if kind == "public" else 1]["Action"] = "s3:PutObject"
                after["policy"] = json.dumps(policy)
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                manager.inspect_plan(value, "tls-hardening")

    def test_tls_plan_mode_is_preserved_through_apply_verify(self):
        self.runner.plan_result = tls_plan()
        directory = manager.do_plan(self.runner, self.jwks, "tls-hardening")
        summary = json.loads((directory / "summary.json").read_text())
        self.assertEqual((summary["create_count"], summary["update_count"]), (0, 1))
        self.assertEqual(json.loads((directory / "receipt.json").read_text())["plan_mode"], "tls-hardening")
        self.assertFalse(self.runner.applied)
        manager.do_apply(self.runner, directory)
        manager.do_verify(self.runner, directory)

    def test_reject_changed_source_before_apply(self):
        directory = self.make_plan()
        self.sources["source.tf"] = "changed"
        with self.assertRaisesRegex(ValueError, "Source/lock"):
            manager.do_apply(self.runner, directory)
        self.assertFalse(self.runner.applied)

    def test_reject_plan_and_input_tampering(self):
        for filename in ("identity.tfplan", "inputs.tfvars.json"):
            directory = self.make_plan()
            (directory / filename).write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                manager.do_apply(self.runner, directory)
        self.assertFalse(self.runner.applied)

    def test_reject_changed_public_jwks(self):
        directory = self.make_plan()
        self.jwks.write_text('{"keys":["changed"]}')
        with self.assertRaisesRegex(ValueError, "JWKS"):
            manager.do_apply(self.runner, directory)

    def test_expired_or_wrong_backend_receipt(self):
        directory = self.make_plan()
        path = directory / "receipt.json"
        receipt = json.loads(path.read_text())
        receipt["created_at"] -= 86401
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "24"):
            manager.load_receipt(directory)
        receipt["backend"]["key"] = "nt548/shared/infrastructure.tfstate"
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "backend"):
            manager.load_receipt(directory)

    def test_no_replay_after_started_apply_or_partial_failure(self):
        directory = self.make_plan()
        self.runner.failed_apply = True
        with self.assertRaisesRegex(ValueError, "Partial"):
            manager.do_apply(self.runner, directory)
        self.runner.failed_apply = False
        with self.assertRaisesRegex(ValueError, "replay"):
            manager.do_apply(self.runner, directory)
        self.assertFalse(self.runner.applied)

    def test_private_json_and_artifact_path_guards(self):
        path = self.folder / "private.json"
        manager.private_json(path, {"same": True})
        manager.private_json(path, {"same": True})
        with self.assertRaises(ValueError):
            manager.private_json(path, {"same": False})
        with self.assertRaises(ValueError):
            manager.outside_git(manager.ROOT / "never-create")

    @unittest.skipUnless(os.name == "posix", "Runner is WSL/Linux only")
    def test_reject_cli_override_before_launch(self):
        with patch.dict(os.environ, {"TF_CLI_ARGS": "-destroy"}):
            with self.assertRaisesRegex(ValueError, "override"):
                manager.Runner(Path("/no-tool-run"), self.folder)


if __name__ == "__main__":
    unittest.main()
