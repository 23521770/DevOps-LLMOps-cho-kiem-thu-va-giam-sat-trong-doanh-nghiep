"""Chạy playbook reader với kubectl giả, không cần cluster."""
import json
from pathlib import Path
from unittest.mock import patch
try:
    from . import test_rag_secret_bootstrap as base
except ImportError:
    import test_rag_secret_bootstrap as base


class ReaderBootstrapTests(base.RagSecretBootstrapTest):
    def setUp(self):
        super().setUp()
        self.secret_file.write_text(json.dumps({'access-key-id':'fixture-token-only','secret-access-key':'fixture-secret-only'}))
        self.playbook_patch=patch.object(base,'PLAYBOOK',base.ROOT/'infrastructure/kubernetes/ansible/playbooks/77-bootstrap-eso-reader-secret.yml')
        self.playbook_patch.start()
        self.addCleanup(self.playbook_patch.stop)

    def test_create_verify_and_rerun(self):
        for action in ('plan','apply','verify','apply'):
            rc,output=self.run_action(action)
            self.assertEqual(rc,0,output)
            self.assertNotIn('fixture-secret-only',output)
        self.assertEqual(set(json.loads(self.state.read_text())['data']),{'access-key-id','secret-access-key'})
        self.assertIn('changed=0',output)

    def test_changed_file_and_foreign_owner(self):
        self.assertEqual(self.run_action('apply')[0],0)
        existing=json.loads(self.state.read_text())
        existing['metadata']['labels']['app.kubernetes.io/managed-by']='foreign'
        self.state.write_text(json.dumps(existing))
        self.assertNotEqual(self.run_action('apply')[0],0)
        self.assertEqual(json.loads(self.state.read_text()),existing)

    def test_unsafe_file_and_invalid_key_stop_before_write(self):
        self.secret_file.chmod(0o644)
        self.assertNotEqual(self.run_action('apply')[0],0)
        self.secret_file.chmod(0o600)
        self.secret_file.write_text(json.dumps({'AWS_BEARER_TOKEN_BEDROCK':'wrong-secret'}))
        self.assertNotEqual(self.run_action('apply')[0],0)
        self.assertFalse(self.state.exists())

    def test_bedrock_bearer_token_is_handled_without_logging(self):
        self.secret_file.write_text(json.dumps({'AWS_BEARER_TOKEN_BEDROCK':'bedrock-fixture-token-only'}))
        rc,output=self.run_action('apply')
        self.assertNotEqual(rc,0,output)
        self.assertNotIn('bedrock-fixture-token-only',output)
        self.assertFalse(self.state.exists())
