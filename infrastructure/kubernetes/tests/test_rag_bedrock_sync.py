"""Kiểm hợp đồng chuyển provider bằng Argo giả; không gọi AWS/Bedrock."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import yaml

from test_preview_rag_api import fixture
import manage_rag_bedrock_sync as m
import preview_rag_bedrock as preview
from test_preview_rag_bedrock import target


class BedrockSyncTests(unittest.TestCase):
    def setUp(self):
        baseline, _ = fixture(); desired = target(baseline)
        self.prepared = {'baseline': baseline, 'desired': desired, 'diff': preview.compare(baseline, desired),
                         'revision': 'f' * 40, 'published': True, 'source': 'a' * 64}
        self.state = {'app': {'metadata': {'uid': 'app', 'resourceVersion': '1'},
                              'spec': {'syncPolicy': {'syncOptions': ['FailOnSharedResource=true']}},
                              'status': {'sync': {'status': 'Synced'}}},
                      'secret': {'secret_uid': 'secret', 'secret_version': '1'},
                      'budget': {'pod_name': 'rag-api-test', 'volume_id': 'vol-123'},
                      'ledger': {'status': 'BUDGET_LEDGER_STATUS', 'budget_microusd': 1000000,
                                 'max_calls': 10, 'reserved_microusd': 0, 'calls_reserved': 0},
                      'kb': {'uid': 'kb'}, 'objects': [{'uid': 'object', 'version': '1'}]}
        self.calls = []
        self.patches = [patch.object(m, 'inspect', side_effect=lambda *a, **kw: copy.deepcopy(self.state)),
                        patch.object(m, 'refresh_application', side_effect=lambda run, state: state['app']),
                        patch.object(m.fake, 'prerequisite', side_effect=lambda *a, **kw: copy.deepcopy(self.state['secret'])),
                        patch.object(m.gitops, 'budget_state', side_effect=lambda *a, **kw: copy.deepcopy(self.state['budget'])),
                        patch.object(m.gitops, 'budget_mount_probe', side_effect=lambda *a, **kw: {'ledger': copy.deepcopy(self.state['ledger'])})]
        for item in self.patches: item.start(); self.addCleanup(item.stop)

    def run_kube(self, args):
        self.calls.append(args)
        return 'application/rag-api-dev'

    def op(self, action, **kwargs): return m.operate(action, self.prepared, self.run_kube, **kwargs)

    def test_plan_is_dry_run_and_apply_limits_resources(self):
        plan = self.op('plan'); self.assertFalse(plan['changed']); self.assertFalse(plan['bedrock_called'])
        self.assertTrue(all('--dry-run=server' in a for a in self.calls))
        result = self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.assertEqual(result['status'], 'RAG_BEDROCK_SYNC_REQUESTED')
        patch_args = self.calls[-1]
        operation = json.loads(patch_args[patch_args.index('-p') + 1])[1]['value']['sync']
        self.assertEqual([x['kind'] for x in operation['resources']], ['ConfigMap', 'Deployment', 'ConfigMap'])
        self.assertTrue(operation['prune']); self.assertIn('PruneLast=true', operation['syncOptions'])

    def test_unpublished_or_changed_source_or_state_cannot_apply(self):
        plan = self.op('plan'); self.prepared['published'] = False
        with self.assertRaises(ValueError): self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.prepared['published'] = True; self.state['budget']['volume_id'] = 'changed'
        with self.assertRaises(ValueError): self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.assertTrue(all('--dry-run=server' in a for a in self.calls))

    def test_uncertain_apply_is_reported_and_not_retried(self):
        plan = self.op('plan')
        def fail_on_write(args):
            if '--dry-run=server' not in args: raise OSError('connection lost')
            return 'ok'
        result = m.operate('apply', self.prepared, fail_on_write, plan['source_sha256'], plan['state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN')

    def test_secret_rotation_after_plan_blocks_real_write(self):
        plan = self.op('plan')
        with patch.object(m.fake, 'prerequisite', return_value={'secret_uid': 'secret', 'secret_version': '2'}):
            with self.assertRaises(ValueError):
                self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.assertTrue(all('--dry-run=server' in a for a in self.calls))

    def test_deployment_change_before_write_blocks_real_sync(self):
        plan = self.op('plan'); changed = copy.deepcopy(self.state)
        changed['objects'][0]['version'] = '2'
        with patch.object(m, 'inspect', side_effect=[copy.deepcopy(self.state), changed]):
            with self.assertRaises(ValueError):
                self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.assertTrue(all('--dry-run=server' in a for a in self.calls))

    def test_resourceversion_only_refresh_uses_latest_cas(self):
        plan = self.op('plan'); first = copy.deepcopy(self.state); latest = copy.deepcopy(self.state)
        first['app']['metadata']['resourceVersion'] = '2'
        latest['app']['metadata']['resourceVersion'] = '3'
        with patch.object(m, 'inspect', side_effect=[first, latest]):
            result = self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.assertEqual(result['status'], 'RAG_BEDROCK_SYNC_REQUESTED')
        args = self.calls[-1]
        self.assertEqual(json.loads(args[args.index('-p') + 1])[0]['value'], '3')

    def test_application_sync_change_blocks_real_sync(self):
        plan = self.op('plan'); self.state['app']['status']['sync']['status'] = 'OutOfSync'
        with self.assertRaises(ValueError):
            self.op('apply', expected_source=plan['source_sha256'], expected_state=plan['state_sha256'])
        self.assertTrue(all('--dry-run=server' in a for a in self.calls))

    def test_verify_does_not_patch(self):
        self.assertEqual(self.op('verify')['status'], 'RAG_BEDROCK_CONFIG_VERIFIED')
        self.assertEqual(self.calls, [])


class InspectTests(unittest.TestCase):
    def setUp(self):
        baseline, files = fixture(); desired = target(baseline)
        self.prepared = {'baseline': baseline, 'desired': desired, 'diff': preview.compare(baseline, desired),
                         'revision': 'f' * 40, 'files': files}
        for path in m.gitops.BOOT:
            self.prepared['files'][path] = (m.ROOT / path).read_text(encoding='utf-8')
        docs = [yaml.safe_load(self.prepared['files'][n]) for n in m.gitops.BOOT]
        self.docs = {obj['kind']: copy.deepcopy(obj) for obj in docs}
        self.docs['Application']['metadata'].update(uid='app', resourceVersion='1')
        self.docs['Application']['status'] = {'sync': {'revision': 'f' * 40, 'status': 'Synced'}, 'health': {'status': 'Healthy'}}
        self.live = {}
        for obj in baseline:
            item = copy.deepcopy(obj); group, kind, ns, name = m.gitops.key(item)
            item['metadata'].update(uid='uid-' + name, resourceVersion='1')
            item['metadata'].setdefault('annotations', {})['argocd.argoproj.io/tracking-id'] = f'rag-api-dev:{group}/{kind}:{ns}/{name}'
            if kind == 'Deployment':
                item['metadata']['generation'] = 1
                item['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
            self.live[(kind + ('.' + group if group else ''), name)] = item
        self.env = {'provider': 'mock', 'ledger_path': '', 'secret_present': True}
        self.ledger = {'status': 'BUDGET_LEDGER_STATUS', 'budget_microusd': 1000000,
                       'max_calls': 10, 'reserved_microusd': 0, 'calls_reserved': 0}
        patches = [patch.object(m.gitops, 'prerequisite', return_value={'uid': 'kb'}),
                   patch.object(m.common, 'get_object', side_effect=lambda run, obj: copy.deepcopy(self.docs[obj['kind']])),
                   patch.object(m.fake, 'prerequisite', return_value={'secret_uid': 'secret'}),
                   patch.object(m.gitops, 'budget_state', return_value={'pod_name': 'rag-api-test', 'volume_id': 'vol-123'}),
                   patch.object(m.gitops, 'budget_mount_probe', side_effect=lambda *a, **kw: {'ledger': copy.deepcopy(self.ledger)})]
        for item in patches: item.start(); self.addCleanup(item.stop)

    def run_kube(self, args):
        if 'exec' in args: return json.dumps(self.env)
        if 'get' in args:
            kind, name = args[args.index('get') + 1:args.index('get') + 3]
            return json.dumps(self.live[(kind, name)]) if (kind, name) in self.live else ''
        raise AssertionError(args)

    def test_inspect_accepts_current_mock_and_correct_policy(self):
        self.assertEqual(m.inspect(self.run_kube, self.prepared)['ledger'], self.ledger)

    def test_refresh_accepts_only_version_change_not_sync_or_spec(self):
        previous = self.docs['Application']
        current = copy.deepcopy(previous); current['metadata']['resourceVersion'] = '2'
        run = lambda args: json.dumps(current)
        self.assertEqual(m.refresh_application(run, {'app': previous})['metadata']['resourceVersion'], '2')
        current['status']['sync']['revision'] = 'a' * 40
        with self.assertRaises(ValueError): m.refresh_application(run, {'app': previous})
        current = copy.deepcopy(previous); current['spec']['project'] = 'foreign'
        with self.assertRaises(ValueError): m.refresh_application(run, {'app': previous})

    def test_wrong_ledger_provider_secret_or_owner_blocks(self):
        self.ledger['max_calls'] = 11
        with self.assertRaises(ValueError): m.inspect(self.run_kube, self.prepared)
        self.ledger['max_calls'] = 10; self.ledger['calls_reserved'] = 1
        with self.assertRaises(ValueError): m.inspect(self.run_kube, self.prepared)
        self.ledger['calls_reserved'] = 0; self.env['secret_present'] = False
        with self.assertRaises(ValueError): m.inspect(self.run_kube, self.prepared)
        self.env['secret_present'] = True; self.env['provider'] = 'bedrock'
        with self.assertRaises(ValueError): m.inspect(self.run_kube, self.prepared)
        self.env['provider'] = 'mock'; self.live[('Deployment.apps', 'rag-api')]['metadata']['annotations']['argocd.argoproj.io/tracking-id'] = 'foreign'
        with self.assertRaises(ValueError): m.inspect(self.run_kube, self.prepared)

    def test_verify_checks_target_provider_and_allows_recorded_usage(self):
        self.live = {}
        for obj in self.prepared['desired']:
            item = copy.deepcopy(obj); group, kind, ns, name = m.gitops.key(item)
            item['metadata'].update(uid='uid-' + name, resourceVersion='2')
            item['metadata'].setdefault('annotations', {})['argocd.argoproj.io/tracking-id'] = f'rag-api-dev:{group}/{kind}:{ns}/{name}'
            if kind == 'Deployment':
                item['metadata']['generation'] = 2
                item['status'] = {'observedGeneration': 2, 'readyReplicas': 1, 'updatedReplicas': 1}
            self.live[(kind + ('.' + group if group else ''), name)] = item
        self.env = {'provider': 'bedrock', 'ledger_path': m.bedrock.LEDGER, 'secret_present': True}
        self.ledger.update(calls_reserved=1, reserved_microusd=25000)
        self.assertEqual(m.inspect(self.run_kube, self.prepared, verify=True)['ledger'], self.ledger)
        self.env['ledger_path'] = '/tmp/wrong'
        with self.assertRaises(ValueError): m.inspect(self.run_kube, self.prepared, verify=True)


class SourceTests(unittest.TestCase):
    def test_only_exact_target_published_on_main_enables_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = (*m.gitops.FILES, *m.EXTRA)
            for name in names:
                destination = root / name; destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(m.ROOT / name, destination)
            files = {name: (root / name).read_text(encoding='utf-8').replace('\r\n', '\n') for name in names}
            desired = m.bedrock.candidate_files(files)
            baseline, _ = fixture(); target_resources = target(baseline)
            def git(*args, **kwargs):
                if args[:2] == ('remote', 'get-url'): return m.common.REPO
                if args[0] == 'ls-remote': return 'f' * 40 + ' refs/heads/main'
                if args[0] == 'cat-file': return ''
                if args[0] == 'show': return desired.get(args[1].split(':', 1)[1])
                if args[0] == 'merge-base': return m.candidate.PUBLICATION_MAIN
                if args[0] == 'diff': return ''
                raise AssertionError(args)
            def render(root_arg, kubectl, source):
                return copy.deepcopy(target_resources if 'LLM_PROVIDER=bedrock\n' in source[m.bedrock.ENV_FILE] else baseline)
            with patch.object(m.common, 'git_reader', return_value=git), patch.object(m.preview, 'render', side_effect=render), \
                 patch.object(m.candidate, 'evidence', return_value={'fixture': True}), \
                 patch.object(m.candidate, 'validate_scan'), patch.object(m.candidate, 'validate_manifest'), \
                 patch.object(m.gitops, 'validate'):
                # Simulate main before publishing target; then its exact reviewed target.
                desired[m.bedrock.ENV_FILE] = files[m.bedrock.ENV_FILE]
                self.assertFalse(m.prepare(root, Path('/kubectl'), Path('/evidence'), Path('/aws'), 'test', Path('/ca'))['published'])
                desired[m.bedrock.ENV_FILE] = m.bedrock.candidate_files(files)[m.bedrock.ENV_FILE]
                self.assertTrue(m.prepare(root, Path('/kubectl'), Path('/evidence'), Path('/aws'), 'test', Path('/ca'))['published'])
                (root / m.bedrock.ENV_FILE).write_text(desired[m.bedrock.ENV_FILE], encoding='utf-8')
                self.assertTrue(m.prepare(root, Path('/kubectl'), Path('/evidence'), Path('/aws'), 'test', Path('/ca'))['published'])
                desired[m.THIS] = '# tampered\n'
                self.assertFalse(m.prepare(root, Path('/kubectl'), Path('/evidence'), Path('/aws'), 'test', Path('/ca'))['published'])


if __name__ == '__main__': unittest.main()
