"""Kiểm bootstrap CSI chỉ thay đúng hai object, không Sync hay chạm cluster thật."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('manage_ebs_csi_bootstrap', ROOT/'infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py')
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)
HELPER = 'a'*64


def bundle(published=True):
    return {'manifests': [yaml.safe_load((ROOT/p).read_text(encoding='utf-8')) for p in boot.BOOTSTRAP_FILES],
            'source_sha256': 'b'*64, 'helper_sha256': HELPER, 'source_revision': 'c'*40,
            'source_published': published, 'unpublished_paths': [] if published else [boot.SOURCE_FILES[2]]}


class FakeKube:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.collision = False

    def __call__(self, args, payload=None):
        self.calls.append((args, copy.deepcopy(payload)))
        if '--raw=/readyz' in args: return 'ok'
        if args[:2] == ['get', 'nodes']:
            return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}}
                                         for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:3] == ['get', 'crd', 'appprojects.argoproj.io']:
            props = {'clusterResourceWhitelist': {'items': {'properties': {'name': {'type': 'string'}}}}}
            return json.dumps({'spec': {'versions': [{'name': 'v1alpha1', 'schema': {'openAPIV3Schema': {'properties': {'spec': {'properties': props}}}}}]}})
        if args[:4] == ['-n', 'argocd', 'get', 'secret']: return 'secret/repo-nt548-github'
        if args[:3] == ['-n', 'argocd', 'get']:
            obj = self.objects.get(args[3]+'/'+args[4]); return json.dumps(obj) if obj else ''
        if '--ignore-not-found=true' in args and '-o' in args and 'name' in args:
            return 'csidriver/ebs.csi.aws.com' if self.collision and 'ebs.csi.aws.com' in args else ''
        if '--dry-run=server' in args: return 'dry-run objects'
        if args[0] in ('create', 'apply'):
            key = boot.identity(payload)
            if args[0] == 'create' and key in self.objects: raise ValueError('AlreadyExists')
            if args[0] == 'apply' and payload['metadata']['resourceVersion'] != self.objects[key]['metadata']['resourceVersion']:
                raise ValueError('Conflict')
            obj = copy.deepcopy(payload)
            obj['metadata'].setdefault('uid', 'fixture-'+obj['metadata']['name'])
            obj['metadata']['resourceVersion'] = '12'
            self.objects[key] = obj
            return key
        raise AssertionError(args)

    def writes(self):
        return [(a, p) for a, p in self.calls if a[0] in ('create', 'apply') and '--dry-run=server' not in a]


class CsiBootstrapTests(unittest.TestCase):
    def test_kubectl_timeout_precedes_exec_separator_and_preserves_payload(self):
        commands = [
            ['-n', 'rag-dev', 'exec', 'rag-api-fixture', '-c', 'rag-api', '--',
             'python', '-m', 'rag_prototype.bedrock_budget', '--status', '--path', '/app/budget/bedrock.sqlite'],
            ['-n', 'argocd', 'patch', 'application', 'rag-api-dev', '--type=json', '-p', '[]', '--dry-run=server'],
        ]
        for args in commands:
            response = type('Result', (), {'returncode': 0, 'stdout': 'ok'})()
            with self.subTest(args=args), patch.object(boot.subprocess, 'run', return_value=response) as run:
                self.assertEqual(boot.kubectl(args), 'ok')
                command = run.call_args.args[0]
                self.assertEqual(command[:4], ['/usr/bin/kubectl', '--kubeconfig',
                                               '/etc/kubernetes/admin.conf', '--request-timeout=30s'])
                self.assertEqual(command[4:], args)
                if '--' in args:
                    self.assertEqual(command[command.index('--') + 1:], args[args.index('--') + 1:])
                self.assertEqual(run.call_args.kwargs['timeout'], 45)

    def test_kubectl_failure_does_not_expose_stderr(self):
        response = type('Result', (), {'returncode': 1, 'stdout': '', 'stderr': 'fixture-sensitive'})()
        with patch.object(boot.subprocess, 'run', return_value=response):
            with self.assertRaisesRegex(ValueError, 'kubectl thất bại') as error:
                boot.kubectl(['-n', 'rag-dev', 'exec', 'pod', '--', 'python'])
        self.assertNotIn('fixture-sensitive', str(error.exception))

    def test_playbook_uses_existing_csi_helper(self):
        playbook = (ROOT/'infrastructure/kubernetes/ansible/playbooks/80-bootstrap-ebs-csi-application.yml').read_text(encoding='utf-8')
        self.assertEqual(playbook.count('manage_ebs_csi_bootstrap.py'), 2)
        self.assertNotIn('manage_ebs_bootstrap.py', playbook)

    def plan(self, b, k): return boot.operate('plan', b, run=k, helper_sha=HELPER)
    def apply(self, b, k, p):
        return boot.operate('apply', b, run=k, helper_sha=HELPER, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])

    def test_unpublished_plan_is_readonly_and_apply_blocked(self):
        b, k = bundle(False), FakeKube()
        plan = self.plan(b, k)
        self.assertEqual([x['operation'] for x in plan['operations']], ['CREATE', 'CREATE'])
        self.assertFalse(plan['changed']); self.assertEqual(k.writes(), [])
        with self.assertRaisesRegex(ValueError, 'chưa khớp origin/main'): self.apply(b, k, plan)
        self.assertEqual(k.writes(), [])

    def test_apply_verify_and_rerun_without_sync(self):
        b, k = bundle(), FakeKube()
        result = self.apply(b, k, self.plan(b, k))
        self.assertEqual(result['status'], 'BOOTSTRAP_APPLIED'); self.assertEqual(len(k.writes()), 2)
        self.assertFalse(result['sync_requested'])
        self.assertEqual(boot.operate('verify', b, run=k, helper_sha=HELPER)['status'], 'BOOTSTRAP_VERIFIED')
        self.assertFalse(self.apply(b, k, self.plan(b, k))['changed'])

    def test_existing_csi_is_not_adopted(self):
        b, k = bundle(), FakeKube(); k.collision = True
        with self.assertRaisesRegex(ValueError, 'đối chiếu owner'): self.plan(b, k)
        self.assertEqual(k.writes(), [])

    def test_state_change_and_unexpected_source_block_apply(self):
        b, k = bundle(), FakeKube(); plan = self.plan(b, k)
        k.objects['AppProject/nt548-platform-ebs-csi'] = copy.deepcopy(b['manifests'][0])
        with self.assertRaisesRegex(ValueError, 'state SHA'): self.apply(b, k, plan)
        self.assertEqual(k.writes(), [])
        bad = bundle(); bad['manifests'][1]['spec']['sources'][0]['repoURL'] = 'https://other.invalid'
        with self.assertRaisesRegex(ValueError, 'allowlist'): boot.validate(bad)


if __name__ == '__main__': unittest.main()
