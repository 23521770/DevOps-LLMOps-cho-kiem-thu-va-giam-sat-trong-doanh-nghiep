"""Kiểm Plan/Apply binding ESO bằng fixtures; không gọi AWS/cluster."""
import copy
import base64
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / 'infrastructure/kubernetes/ansible/scripts'
sys.path.insert(0, str(SCRIPTS))
import manage_eso_bootstrap as boot
import manage_eso_sync as sync
spec = importlib.util.spec_from_file_location('binding_fixture', SCRIPTS / 'manage_eso_binding.py')
binding = importlib.util.module_from_spec(spec); spec.loader.exec_module(binding)
REV, BOOT, HELPER = 'a' * 40, 'b' * 64, 'c' * 64


class FakeCluster:
    def __init__(self):
        self.docs = [yaml.safe_load((ROOT / x).read_text()) for x in boot.BOOTSTRAP_FILES]
        self.apps = {}
        self.objects = {}
        self.calls = []
        self.secret_value = b'nt548-eso-smoke-not-a-real-credential'
        for doc in self.docs:
            if doc['kind'] != 'Application': continue
            app = copy.deepcopy(doc); name = app['metadata']['name']
            app['metadata'].update(uid='uid-' + name, resourceVersion='123')
            app['status'] = {'sync': {'status': 'Synced', 'revision': REV}, 'health': {'status': 'Healthy'}, 'resources': []}
            if name == 'platform-external-secrets':
                app['status']['sync'] = {'status': 'Synced', 'revisions': ['2.15.0', REV, REV]}
            if name == binding.APP:
                app['status']['sync']['status'] = 'OutOfSync'; app['status']['health']['status'] = 'Missing'
                app['status']['resources'] = copy.deepcopy(binding.ITEMS)
            self.apps[name] = app
        self.objects[('', 'Secret', 'rag-dev', 'eso-aws-dev-reader')] = {'uid': 'reader', 'resourceVersion': '1', 'labels': {'app.kubernetes.io/managed-by': 'nt548-eso-reader-bootstrap'}}

    def run(self, args, payload=None):
        self.calls.append(args)
        if args[:4] == ['-n', 'argocd', 'get', 'Application']:
            return json.dumps(self.apps[args[4]])
        if args[:4] == ['-n', 'external-secrets', 'get', 'deployment']:
            return json.dumps({'status': {'readyReplicas': 1}})
        if args[:5] == ['-n', 'rag-dev', 'get', 'secret', 'rag-provider-credentials'] and 'jsonpath-as-json={.metadata}' not in args:
            return json.dumps({'data': {'AWS_BEARER_TOKEN_BEDROCK': base64.b64encode(self.secret_value).decode()}})
        if 'jsonpath-as-json={.metadata}' in args:
            kind, _, group = args[3].partition('.')
            obj = self.objects.get((group, kind, args[1], args[4]))
            return json.dumps([obj]) if obj else ''
        if args[:3] == ['-n', 'rag-dev', 'get'] and args[3] in ('SecretStore.external-secrets.io', 'ExternalSecret.external-secrets.io'):
            return json.dumps({'metadata': {'uid': 'external-uid'}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}})
        if args[:4] == ['-n', 'argocd', 'patch', 'application']:
            return 'patched'
        raise AssertionError(args)

    def writes(self): return [x for x in self.calls if 'patch' in x and '--dry-run=server' not in x]


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.cluster = FakeCluster()
        self.payload = {'bootstrap': {'manifests': self.cluster.docs, 'source_sha256': 'd' * 64, 'helper_sha256': BOOT, 'source_revision': REV, 'source_published': True, 'unpublished_paths': []}, 'helper_sha256': HELPER, 'sync_sha256': 'f' * 64}
        self.guard = patch.object(boot, 'operate', return_value={'cluster_state_sha256': 'e' * 64})
        self.guard.start(); self.addCleanup(self.guard.stop)

    def call(self, action, plan=None):
        return binding.operate(action, self.payload, run=self.cluster.run, bootstrap_sha=BOOT, helper_sha=HELPER, sync_sha='f' * 64, source_sha=(plan or {}).get('source_sha256', ''), state_sha=(plan or {}).get('cluster_state_sha256', ''), wait=0)

    def test_plan_readonly_and_apply_exact_scope(self):
        plan = self.call('plan'); self.assertEqual(plan['resource_count'], 2); self.assertEqual(self.cluster.writes(), [])
        self.assertEqual(self.call('apply', plan)['status'], 'SYNC_REQUESTED')
        args = self.cluster.writes()[0]; operation = json.loads(args[args.index('-p') + 1])[1]['value']
        self.assertEqual(operation['sync']['resources'], binding.ITEMS); self.assertFalse(operation['sync']['prune'])

    def test_foreign_target_and_stale_plan_block(self):
        plan = self.call('plan')
        self.cluster.objects[('', 'Secret', 'rag-dev', 'rag-provider-credentials')] = {'uid': 'foreign'}
        with self.assertRaises(ValueError): self.call('apply', plan)
        self.assertEqual(self.cluster.writes(), [])

    def test_chart_not_healthy_or_source_changed_blocks(self):
        self.cluster.apps['platform-external-secrets']['status']['health']['status'] = 'Degraded'
        with self.assertRaises(ValueError): self.call('plan')
        self.cluster.apps['platform-external-secrets']['status']['health']['status'] = 'Healthy'
        self.payload['bootstrap']['source_published'] = False; self.payload['bootstrap']['unpublished_paths'] = ['x']
        with self.assertRaises(ValueError): self.call('plan')
        self.assertEqual(self.cluster.writes(), [])

    def test_verify_requires_ready_and_owned_target_without_secret_data(self):
        app = self.cluster.apps[binding.APP]
        app['status']['sync']['status'] = 'Synced'; app['status']['health']['status'] = 'Healthy'
        for item in binding.ITEMS:
            token = binding.APP + ':' + item['group'] + '/' + item['kind'] + ':' + item['namespace'] + '/' + item['name']
            self.cluster.objects[sync.key(item)] = {'uid': item['name'], 'annotations': {'argocd.argoproj.io/tracking-id': token}}
        target = ('', 'Secret', 'rag-dev', 'rag-provider-credentials')
        self.cluster.objects[target] = {'uid': 'target', 'ownerReferences': [{'kind': 'ExternalSecret', 'name': 'rag-provider-credentials', 'uid': 'external-uid'}]}
        result = self.call('verify')
        self.assertEqual(result['status'], 'BINDING_FAKE_VALUE_VERIFIED')
        self.assertTrue(result['secret_data_read']); self.assertTrue(result['fake_value_matches']); self.assertFalse(self.cluster.writes())
        self.cluster.secret_value = b'wrong-value'
        with self.assertRaisesRegex(ValueError, 'khớp giá trị thử'): self.call('verify')
        self.cluster.objects[target]['ownerReferences'] = []
        with self.assertRaises(ValueError): self.call('verify')

    def test_stale_helper_and_source_block(self):
        plan = self.call('plan'); self.payload['sync_sha256'] = '0' * 64
        with self.assertRaises(ValueError): self.call('apply', plan)
        self.assertEqual(self.cluster.writes(), [])

    def test_prepare_entrypoint_accepts_bundle_without_status(self):
        with patch.object(binding, 'prepare', return_value={'bootstrap': {}}), patch.object(sys, 'argv', ['manage_eso_binding.py', '--prepare']), patch('builtins.print'):
            binding.main()


if __name__ == '__main__': unittest.main()
