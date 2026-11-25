"""Plan/Apply/Verify Secret CSI với AWS và kubectl giả; không chạm cluster."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
PLAYBOOK = ROOT/'infrastructure/kubernetes/ansible/playbooks/79-bootstrap-ebs-csi-secret.yml'
CONFIG = ROOT/'infrastructure/kubernetes/ansible/ansible.cfg'
FAKE_AWS = r'''#!/usr/bin/env python3
import json, os, sys
args=sys.argv[1:]
if args[:2]==['sts','get-caller-identity']:
 print(json.dumps({'Account':'685623625363','Arn':'wrong' if os.getenv('CSI_FAKE_BAD_ID') else 'arn:aws:iam::685623625363:user/nt548/nt548-g5-ebs-csi-controller'}))
elif args[:2]==['ec2','create-volume'] and '--dry-run' in args:
 print('DryRunOperation' if 'Project,Value=nt548-llmops' in str(args) else 'UnauthorizedOperation',file=sys.stderr)
 sys.exit(1)
else:
 sys.exit(2)
'''
FAKE_KUBECTL = r'''import json, os, pathlib, sys
args=sys.argv[1:]
state=pathlib.Path(os.environ['CSI_SECRET_TEST_STATE'])
if 'get' in args and 'namespace' in args:
 print('namespace/kube-system')
elif 'get' in args and 'secret' in args:
 if state.exists(): print(state.read_text())
 elif '--ignore-not-found=true' not in args: sys.exit(1)
elif ('create' in args or ('apply' in args and '--server-side' in args)) and '-f' in args:
 if 'create' in args and os.getenv('CSI_FAKE_RACE'):
  state.write_text(json.dumps({'metadata':{'labels':{'app.kubernetes.io/managed-by':'foreign'}},'data':{}}))
  sys.exit(1)
 if 'create' in args and state.exists(): sys.exit(1)
 payload=json.load(sys.stdin)
 payload['metadata']['resourceVersion']='1'
 state.write_text(json.dumps(payload))
 print('secret/ebs-csi-aws-credentials configured')
else: sys.exit(2)
'''


class CsiSecretBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='nt548-csi-test-', dir=Path.home())
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.key = self.root/'key.json'
        self.key.write_text(json.dumps({'access-key-id': 'AKIA'+'A'*16, 'secret-access-key': 'fixture-secret-only'}))
        self.key.chmod(0o600)
        self.state = self.root/'state.json'
        self.aws = self.root/'aws-fixture'
        self.aws.write_text(FAKE_AWS); self.aws.chmod(0o700)
        self.kubectl = self.root/'kubectl.py'
        self.kubectl.write_text(FAKE_KUBECTL)
        self.inventory = self.root/'hosts.yml'
        self.inventory.write_text('all:\n  children:\n    kubernetes:\n      children:\n        control_plane:\n          hosts:\n            control-plane:\n              ansible_connection: local\n')
        self.env = dict(os.environ, ANSIBLE_CONFIG=str(CONFIG), CSI_SECRET_TEST_STATE=str(self.state),
                        PATH=str(Path(sys.executable).parent)+os.pathsep+os.environ['PATH'])

    def run_action(self, action, bad_identity=False, race=False, bad_cli=False):
        extra = {'csi_secret_action': action, 'csi_secret_file_path': str(self.key), 'csi_aws_cli': str(self.aws),
                 'kubectl_argv': [sys.executable, str(self.kubectl)], 'ansible_become': False}
        env = dict(self.env)
        if bad_identity: env['CSI_FAKE_BAD_ID'] = '1'
        if race: env['CSI_FAKE_RACE'] = '1'
        if bad_cli: extra['csi_aws_cli'] = str(self.root/'missing-cli')
        result = subprocess.run(['ansible-playbook', '-i', str(self.inventory), '--limit', 'control-plane',
                                 '--start-at-task', 'Chỉ nhận action, namespace và đường dẫn file hợp lệ',
                                 str(PLAYBOOK), '-e', json.dumps(extra)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
        output = result.stdout + result.stderr
        self.assertNotIn('fixture-secret-only', output)
        self.assertNotIn(base64.b64encode(b'fixture-secret-only').decode(), output)
        return result.returncode, output

    def test_plan_apply_verify_and_rerun(self):
        rc, output = self.run_action('plan')
        self.assertEqual(rc, 0, output); self.assertIn('WOULD_CREATE', output); self.assertFalse(self.state.exists())
        for action in ('apply', 'verify', 'apply'):
            rc, output = self.run_action(action); self.assertEqual(rc, 0, output)
        self.assertIn('changed=0', output)
        state = json.loads(self.state.read_text())
        self.assertEqual(state['metadata']['namespace'], 'kube-system')
        self.assertEqual(set(state['data']), {'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY'})

    def test_wrong_identity_stops_before_write(self):
        rc, output = self.run_action('apply', bad_identity=True)
        self.assertNotEqual(rc, 0, output); self.assertFalse(self.state.exists())

    def test_foreign_owner_and_bad_file_stop(self):
        self.key.chmod(0o644)
        self.assertNotEqual(self.run_action('apply')[0], 0); self.assertFalse(self.state.exists())
        self.key.chmod(0o600)
        self.assertEqual(self.run_action('apply')[0], 0)
        before = json.loads(self.state.read_text())
        before['metadata']['labels']['app.kubernetes.io/managed-by'] = 'foreign'
        self.state.write_text(json.dumps(before))
        self.assertNotEqual(self.run_action('apply')[0], 0)
        self.assertEqual(json.loads(self.state.read_text()), before)

    def test_create_race_does_not_overwrite_foreign_secret(self):
        rc, output = self.run_action('apply', race=True)
        self.assertNotEqual(rc, 0, output)
        self.assertEqual(json.loads(self.state.read_text())['metadata']['labels']['app.kubernetes.io/managed-by'], 'foreign')

    def test_missing_cli_is_reported_before_write(self):
        rc, output = self.run_action('apply', bad_cli=True)
        self.assertNotEqual(rc, 0, output)
        self.assertIn('Không tìm thấy AWS CLI', output)
        self.assertFalse(self.state.exists())


if __name__ == '__main__': unittest.main()
