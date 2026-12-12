import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("audit", ROOT / "infrastructure/jenkins/scripts/audit_pr_agent_rbac.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class RbacAuditTests(unittest.TestCase):
    def test_expected_no_and_controller_info(self):
        rows = [(key, False, expected) for key, _, _, _, expected in audit.CHECKS]
        report = audit.evaluate(rows)
        self.assertEqual(report["status"], "PR_AGENT_RBAC_READ_ONLY_PASS")
        self.assertFalse(report["all_users_audited"])

    def test_unexpected_allow_blocks(self):
        rows = [(key, key == "agent_get_pods", expected) for key, _, _, _, expected in audit.CHECKS]
        self.assertEqual(audit.evaluate(rows)["status"], "PR_AGENT_RBAC_DENIED")

    def test_missing_check_fails(self):
        with self.assertRaises(ValueError):
            audit.evaluate([])

    def test_ssh_failure_is_not_treated_as_denial(self):
        response = subprocess.CompletedProcess([], 1, "", "network error")
        with mock.patch.object(audit.subprocess, "run", return_value=response):
            with self.assertRaises(RuntimeError):
                audit.one(["ssh"], audit.CHECKS[0])

    def test_group_membership_is_included(self):
        response = subprocess.CompletedProcess([], 1, "no\n", "")
        with mock.patch.object(audit.subprocess, "run", return_value=response) as runner:
            audit.one(["ssh"], audit.CHECKS[0])
        command = runner.call_args.args[0]
        self.assertIn("--as-group=system:serviceaccounts:jenkins-pr-ci", command)
        self.assertIn("--as-group=system:authenticated", command)


if __name__ == "__main__":
    unittest.main()