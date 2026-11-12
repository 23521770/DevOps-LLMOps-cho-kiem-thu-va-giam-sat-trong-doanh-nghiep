"""Fixture WSL: kiểm Plan/Apply/Verify Secret RAG mà không gọi cluster thật."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PLAYBOOK = ROOT / "infrastructure/kubernetes/ansible/playbooks/72-bootstrap-rag-provider-secret.yml"
CONFIG = ROOT / "infrastructure/kubernetes/ansible/ansible.cfg"
START_TASK = "Chỉ nhận action, namespace và đường dẫn file hợp lệ"


FAKE_KUBECTL = r'''import json, os, pathlib, sys
args = sys.argv[1:]
state = pathlib.Path(os.environ["RAG_SECRET_TEST_STATE"])
if "get" in args and "namespace" in args:
    print("namespace/rag-dev")
elif "get" in args and "secret" in args:
    if state.exists():
        print(state.read_text())
    elif "--ignore-not-found=true" not in args:
        sys.exit(1)
elif "apply" in args and "--server-side" in args and "-f" in args:
    payload = json.load(sys.stdin)
    state.write_text(json.dumps(payload))
    print("secret/rag-provider-credentials configured")
else:
    sys.exit(2)
'''


class RagSecretBootstrapTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-rag-secret-test-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.secret_file = base / "provider.json"
        self.secret_file.write_text(json.dumps({"OPENAI_API_KEY": "fixture-token-only"}))
        self.secret_file.chmod(0o600)
        self.state = base / "secret-state.json"
        self.fake_kubectl = base / "fake_kubectl.py"
        self.fake_kubectl.write_text(FAKE_KUBECTL)
        self.inventory = base / "hosts.yml"
        self.inventory.write_text(
            "all:\n  children:\n    kubernetes:\n      children:\n"
            "        control_plane:\n          hosts:\n            control-plane:\n"
            "              ansible_connection: local\n"
            "        workers:\n          hosts:\n            worker-1:\n"
            "              ansible_connection: local\n            worker-2:\n"
            "              ansible_connection: local\n"
        )
        self.env = dict(os.environ, ANSIBLE_CONFIG=str(CONFIG), RAG_SECRET_TEST_STATE=str(self.state))

    def run_action(self, action):
        extra = {
            "rag_secret_action": action,
            "rag_secret_namespace": "rag-dev",
            "rag_secret_file_path": str(self.secret_file),
            "kubectl_argv": [sys.executable, str(self.fake_kubectl)],
            "ansible_become": False,
        }
        result = subprocess.run(
            ["ansible-playbook", "-i", str(self.inventory), "--limit", "control-plane",
             "--start-at-task", START_TASK, str(PLAYBOOK), "-e", json.dumps(extra)],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        output = result.stdout + result.stderr
        self.assertNotIn("fixture-token-only", output)
        return result.returncode, output

    def test_create_verify_and_rerun(self):
        rc, output = self.run_action("plan")
        self.assertEqual(rc, 0, output)
        self.assertIn("WOULD_CREATE", output)
        self.assertFalse(self.state.exists())

        rc, output = self.run_action("apply")
        self.assertEqual(rc, 0, output)
        self.assertTrue(self.state.exists())
        saved = json.loads(self.state.read_text())
        self.assertEqual(saved["metadata"]["namespace"], "rag-dev")
        self.assertEqual(set(saved["data"]), {"OPENAI_API_KEY"})

        rc, output = self.run_action("verify")
        self.assertEqual(rc, 0, output)
        rc, output = self.run_action("plan")
        self.assertEqual(rc, 0, output)
        self.assertIn("NO_CHANGE", output)
        rc, output = self.run_action("apply")
        self.assertEqual(rc, 0, output)
        self.assertIn("changed=0", output)

    def test_changed_file_and_foreign_owner(self):
        self.assertEqual(self.run_action("apply")[0], 0)
        self.secret_file.write_text(json.dumps({"OPENAI_API_KEY": "new-fixture-token"}))
        rc, output = self.run_action("plan")
        self.assertEqual(rc, 0, output)
        self.assertIn("WOULD_UPDATE", output)

        foreign = json.loads(self.state.read_text())
        foreign["metadata"]["labels"]["app.kubernetes.io/managed-by"] = "another-owner"
        self.state.write_text(json.dumps(foreign))
        rc, output = self.run_action("apply")
        self.assertNotEqual(rc, 0, output)
        self.assertIn("không ghi đè", output)
        self.assertEqual(json.loads(self.state.read_text()), foreign)

    def test_unsafe_file_and_invalid_key_stop_before_write(self):
        self.secret_file.chmod(0o644)
        self.assertNotEqual(self.run_action("apply")[0], 0)
        self.assertFalse(self.state.exists())

        self.secret_file.chmod(0o600)
        self.secret_file.write_text(json.dumps({"QDRANT_URL": "not-a-secret"}))
        self.assertNotEqual(self.run_action("apply")[0], 0)
        self.assertFalse(self.state.exists())

    def test_bedrock_bearer_token_is_handled_without_logging(self):
        token = "bedrock-fixture-token-only"
        encoded = base64.b64encode(token.encode()).decode()
        self.secret_file.write_text(json.dumps({"AWS_BEARER_TOKEN_BEDROCK": token}))
        for action in ("plan", "apply", "verify"):
            rc, output = self.run_action(action)
            self.assertEqual(rc, 0, output)
            self.assertNotIn(token, output)
            self.assertNotIn(encoded, output)
            if action == "plan":
                self.assertIn("WOULD_CREATE", output)
                self.assertFalse(self.state.exists())
        saved = json.loads(self.state.read_text())
        self.assertEqual(set(saved["data"]), {"AWS_BEARER_TOKEN_BEDROCK"})
        self.assertEqual(base64.b64decode(saved["data"]["AWS_BEARER_TOKEN_BEDROCK"]).decode(), token)

    def test_verify_before_apply_explains_missing_secret(self):
        rc, output = self.run_action("verify")
        self.assertNotEqual(rc, 0, output)
        self.assertIn("Secret chưa có", output)
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
