"""Thử guard key CSI bằng AWS giả; không tạo key hoặc EBS thật."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT/'infrastructure/kubernetes/ansible/scripts'/f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


creator = load('create_ebs_csi_key')
verifier = load('verify_ebs_csi_key')


class CsiKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.directory = self.home/'keys'
        self.directory.mkdir(mode=0o700)
        self.path = self.directory/'key.json'
        self.policy = {'Version': '2012-10-17', 'Statement': []}
        self.hash = hashlib.sha256(json.dumps(self.policy, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        self.calls = []
        self.home_patch = patch.object(Path, 'home', return_value=self.home)
        self.home_patch.start()
        self.addCleanup(self.home_patch.stop)
        self.policy_patch = patch.object(creator, 'POLICY_SHA256', self.hash)
        self.policy_patch.start()
        self.addCleanup(self.policy_patch.stop)

    def aws(self, cli, args, env):
        self.calls.append(args)
        if args[:2] == ['sts', 'get-caller-identity']: return {'Account': creator.ACCOUNT}
        if args[:2] == ['iam', 'get-user']: return {'User': {'Arn': creator.ARN}}
        if args[:2] == ['iam', 'list-attached-user-policies']: return {'AttachedPolicies': []}
        if args[:2] == ['iam', 'list-groups-for-user']: return {'Groups': []}
        if args[:2] == ['iam', 'list-user-policies']: return {'PolicyNames': ['ebs-csi-sydney-workers']}
        if args[:2] == ['iam', 'get-user-policy']: return {'PolicyDocument': self.policy}
        if args[:2] == ['iam', 'list-access-keys']: return {'AccessKeyMetadata': []}
        if args[:2] == ['iam', 'create-access-key']:
            return {'AccessKey': {'UserName': creator.USER, 'AccessKeyId': 'AKIA' + 'A'*16, 'SecretAccessKey': 'fixture-value'}}
        raise AssertionError(args)

    def test_key_written_once_with_private_mode(self):
        with patch.object(creator, 'aws', side_effect=self.aws):
            result = creator.create(self.path, 'aws', 'fixture', {})
            with self.assertRaises(ValueError): creator.create(self.path, 'aws', 'fixture', {})
        self.assertEqual(result['status'], 'KEY_FILE_CREATED')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(sum('create-access-key' in call for call in self.calls), 1)

    def test_wrong_policy_stops_before_key_creation(self):
        self.policy = {'Version': '2012-10-17', 'Statement': [{'Effect': 'Allow', 'Action': '*', 'Resource': '*'}]}
        with patch.object(creator, 'aws', side_effect=self.aws):
            with self.assertRaisesRegex(ValueError, 'không khớp'): creator.create(self.path, 'aws', 'fixture', {})
        self.assertFalse(self.path.exists())
        self.assertFalse(any('create-access-key' in call for call in self.calls))

    def test_timeout_keeps_file_and_blocks_retry(self):
        def uncertain(cli, args, env):
            if args[:2] == ['iam', 'create-access-key']:
                self.calls.append(args)
                raise ValueError('fixture timeout')
            return self.aws(cli, args, env)
        with patch.object(creator, 'aws', side_effect=uncertain):
            with self.assertRaisesRegex(ValueError, 'chưa rõ'): creator.create(self.path, 'aws', 'fixture', {})
            with self.assertRaises(ValueError): creator.create(self.path, 'aws', 'fixture', {})
        self.assertTrue(self.path.exists())
        self.assertEqual(sum('create-access-key' in call for call in self.calls), 1)

    def test_verify_identity_and_dryruns_without_key_in_args(self):
        self.path.write_text(json.dumps({'access-key-id': 'AKIA' + 'A'*16, 'secret-access-key': 'fixture-secret'}))
        self.path.chmod(0o600)
        calls = []
        class Result:
            def __init__(self, code, out='', err=''): self.returncode, self.stdout, self.stderr = code, out, err
        def run(args, **kwargs):
            calls.append(args)
            self.assertNotIn('fixture-secret', str(args))
            if args[1:3] == ['sts', 'get-caller-identity']:
                return Result(0, json.dumps({'Account': verifier.ACCOUNT, 'Arn': verifier.ARN}))
            self.assertIn('--dry-run', args)
            return Result(1, err='DryRunOperation' if 'Project,Value=nt548-llmops' in str(args) else 'UnauthorizedOperation')
        with patch.object(verifier.subprocess, 'run', side_effect=run):
            result = verifier.verify(self.path, 'aws', {})
        self.assertEqual(result['status'], 'CSI_IDENTITY_AND_DRYRUN_OK')
        self.assertFalse(result['volume_created'])
        self.assertEqual(len(calls), 3)


if __name__ == '__main__': unittest.main()
