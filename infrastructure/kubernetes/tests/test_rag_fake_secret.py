"""Kiểm fixture giả, owner, annotation và phạm vi ignore; không cloud/model."""
import base64
import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import rag_fake_secret as fake
import manage_rag_api_gitops as gitops
from test_preview_rag_api import fixture as rendered
from test_rag_api_gitops import Fake as Kube, HASHES, fixture as bundle, bootstrap, existing_workloads, budget_previous_workloads, call, SCAN
import smoke_rag_api as smoke
from test_smoke_rag_api import Fake as SmokeFake


class Provider:
    def __init__(self):
        self.calls = []; self.objects = {}; self.tracking_mode = None
        folder = ROOT / 'gitops/platform/environments/dev'
        for kind, filename, uid in (('externalsecret.external-secrets.io', 'rag-provider-external-secret.yaml', 'es-uid'),
                                    ('secretstore.external-secrets.io', 'rag-secret-store.yaml', 'store-uid')):
            obj = yaml.safe_load((folder / filename).read_text(encoding='utf-8'))
            obj['metadata'].update(uid=uid)
            obj['metadata'].setdefault('annotations', {})['argocd.argoproj.io/tracking-id'] = f"platform-rag-dev-secrets:external-secrets.io/{obj['kind']}:rag-dev/{obj['metadata']['name']}"
            obj['status'] = {'conditions': [{'type': 'Ready', 'status': 'True'}]}
            self.objects[kind] = obj
        secret = {'metadata': {'name': fake.SECRET, 'namespace': 'rag-dev', 'uid': 'secret-uid', 'resourceVersion': '1',
                  'ownerReferences': [{'apiVersion': 'external-secrets.io/v1', 'kind': 'ExternalSecret', 'name': fake.SECRET, 'uid': 'es-uid', 'controller': True}]},
                  'type': 'Opaque', 'data': {fake.FIELD: base64.b64encode(fake.FAKES['baseline'].encode()).decode()}}
        self.objects['secret'] = secret
        dep = list(yaml.safe_load_all((ROOT / 'infrastructure/kubernetes/tests/fixtures/reloader-2.2.21.yaml').read_text()))[1]
        dep['metadata'].update(uid='reloader-uid', generation=1)
        dep['metadata'].setdefault('annotations', {})['argocd.argoproj.io/tracking-id'] = f'platform-reloader-dev:apps/Deployment:rag-dev/{fake.RELOADER}'
        dep['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
        self.objects['deployment.apps'] = dep

    def __call__(self, args, payload=None):
        self.calls.append(args)
        if args[:5] == ['-n', 'argocd', 'get', 'configmap', 'argocd-cm']:
            return json.dumps({'data': {} if self.tracking_mode is None else {'application.resourceTrackingMethod': self.tracking_mode}})
        assert args[:3] == ['-n', 'rag-dev', 'get'] and args[-2:] == ['-o', 'json'] and payload is None
        return json.dumps(self.objects[args[3]])


class MetadataProvider(Provider):
    def __call__(self, args, payload=None):
        if args[:5] == ['-n', 'rag-dev', 'get', 'secret', fake.SECRET]:
            self.calls.append(args)
            assert payload is None and args[-2] == '-o'
            mode = args[-1]
            if mode == 'jsonpath={.metadata}': return json.dumps(self.objects['secret']['metadata'])
            if mode == 'jsonpath={.type}': return self.objects['secret']['type']
            if mode == 'jsonpath={.immutable}': return str(self.objects['secret'].get('immutable', '')).lower()
            if mode.startswith('go-template='): return '\n'.join(self.objects['secret']['data']) + '\n'
            raise AssertionError('Không được đọc Secret data.')
        return super().__call__(args, payload)


def disconnected(kube, b):
    existing_workloads(kube, b)
    dep = kube.workloads[('Deployment.apps', 'rag-api')]
    dep['metadata']['annotations'].pop(fake.OPT_IN)
    dep['spec']['template']['spec']['containers'][0]['env'] = copy.deepcopy(fake.BASE_ENV)
    kube.objects[gitops.APP]['status'].update(sync={'revision': b['revision'], 'status': 'OutOfSync'}, health={'status': 'Healthy'})
    return dep


class FakeSecretTests(unittest.TestCase):
    def test_metadata_only_accepts_unread_value_and_rejects_owner_or_extra_key(self):
        provider = MetadataProvider()
        provider.objects['secret']['data'][fake.FIELD] = 'DO_NOT_READ_FIXTURE'
        result = fake.prerequisite(provider, metadata_only=True)
        self.assertFalse(result['credential_value_verified'])
        self.assertFalse(result['secret_data_compared_in_memory'])
        self.assertNotIn('DO_NOT_READ_FIXTURE', json.dumps(result))
        self.assertTrue(all(args[-1] != 'json' for args in provider.calls
                            if args[:5] == ['-n', 'rag-dev', 'get', 'secret', fake.SECRET]))
        provider.objects['secret']['data']['OTHER'] = 'unused'
        with self.assertRaises(ValueError): fake.prerequisite(provider, metadata_only=True)
        provider = MetadataProvider()
        provider.objects['secret']['metadata']['ownerReferences'][0]['uid'] = 'other'
        with self.assertRaises(ValueError): fake.prerequisite(provider, metadata_only=True)

    def test_ready_eso_owned_public_fixture_only(self):
        provider = Provider(); result = fake.prerequisite(provider)
        self.assertEqual(result['fixture_generation'], 'baseline')
        self.assertTrue(result['secret_data_compared_in_memory']); self.assertFalse(result['secret_value_logged'])
        self.assertNotIn(fake.FAKES['baseline'], json.dumps(result))
        provider.objects['secret']['data'][fake.FIELD] = base64.b64encode(fake.FAKES['rotated'].encode()).decode()
        self.assertEqual(fake.prerequisite(provider)['fixture_generation'], 'rotated')

    def test_unknown_value_extra_key_foreign_owner_and_not_ready_block(self):
        for scenario in ('unknown-value', 'extra-key', 'owner', 'ready', 'source', 'wrong-store'):
            provider = Provider(); secret = provider.objects['secret']
            if scenario == 'unknown-value': secret['data'][fake.FIELD] = base64.b64encode(b'not-an-approved-test-fixture').decode()
            if scenario == 'extra-key': secret['data']['OTHER'] = 'eA=='
            if scenario == 'owner': secret['metadata']['ownerReferences'][0]['uid'] = 'foreign'
            if scenario == 'ready': provider.objects['externalsecret.external-secrets.io']['status']['conditions'][0]['status'] = 'False'
            if scenario == 'source': provider.objects['externalsecret.external-secrets.io']['spec']['data'][0]['remoteRef']['key'] = 'nt548/rag/production/provider'
            if scenario == 'wrong-store': provider.objects['secretstore.external-secrets.io']['spec']['provider']['aws']['region'] = 'us-east-1'
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): fake.prerequisite(provider)

    def test_reloader_wrong_image_flags_or_readiness_block(self):
        for scenario in ('image', 'flags', 'ready'):
            provider = Provider(); dep = provider.objects['deployment.apps']
            if scenario == 'image': dep['spec']['template']['spec']['containers'][0]['image'] = 'other'
            if scenario == 'flags': dep['spec']['template']['spec']['containers'][0]['args'].append('--auto-reload-all')
            if scenario == 'ready': dep['status']['readyReplicas'] = 0
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): fake.prerequisite(provider)

    def test_only_expected_api_defaults_are_accepted(self):
        provider = Provider(); spec = provider.objects['externalsecret.external-secrets.io']['spec']
        spec['refreshPolicy'] = 'Periodic'; spec['data'][0]['remoteRef'].update(conversionStrategy='Default', decodingStrategy='None', metadataPolicy='None')
        self.assertEqual(fake.prerequisite(provider)['fixture_generation'], 'baseline')
        spec['data'][0]['remoteRef']['decodingStrategy'] = 'Base64'
        with self.assertRaises(ValueError): fake.prerequisite(provider)

    def test_eso_inherited_tracking_allowed_but_secret_owner_token_blocked(self):
        provider = Provider(); meta = provider.objects['secret']['metadata']
        meta['annotations'] = {'argocd.argoproj.io/tracking-id': f'platform-rag-dev-secrets:external-secrets.io/ExternalSecret:rag-dev/{fake.SECRET}'}
        self.assertEqual(fake.prerequisite(provider)['fixture_generation'], 'baseline')
        meta['annotations']['argocd.argoproj.io/tracking-id'] = f'platform-rag-dev-secrets:/Secret:rag-dev/{fake.SECRET}'
        with self.assertRaises(ValueError): fake.prerequisite(provider)
        provider = Provider(); provider.tracking_mode = 'label'
        with self.assertRaises(ValueError): fake.prerequisite(provider)

    def test_connection_is_all_or_nothing_and_no_extra_opt_in(self):
        deployment = rendered()[0][3]
        self.assertTrue(fake.connected(deployment))
        deployment['metadata']['annotations'].pop(fake.OPT_IN)
        with self.assertRaises(ValueError): fake.connected(deployment)
        deployment['spec']['template']['spec']['containers'][0]['env'] = copy.deepcopy(fake.BASE_ENV)
        self.assertFalse(fake.connected(deployment))
        deployment['metadata']['annotations']['reloader.stakater.com/auto'] = 'true'
        with self.assertRaises(ValueError): fake.connected(deployment)

    def test_only_bound_runtime_marker_is_ignored(self):
        spec = rendered()[0][3]['spec']; expected = copy.deepcopy(spec)
        marker = {'type': 'SECRET', 'name': fake.SECRET, 'namespace': 'rag-dev', 'hash': 'a' * 40, 'containerRefs': ['rag-api'], 'observedAt': 1}
        spec['template']['metadata']['annotations'] = {fake.MARKER: json.dumps(marker)}
        self.assertEqual(fake.strip_marker(spec), expected)
        for field, value in (('name', 'other'), ('namespace', 'rag-production'), ('containerRefs', ['other']), ('type', 'CONFIGMAP')):
            changed = copy.deepcopy(marker); changed[field] = value
            spec['template']['metadata']['annotations'][fake.MARKER] = json.dumps(changed)
            with self.subTest(field=field), self.assertRaises(ValueError): fake.strip_marker(spec)
        spec['template']['metadata']['annotations'] = {fake.MARKER: json.dumps(marker), 'foreign': 'keep'}
        self.assertEqual(fake.strip_marker(spec)['template']['metadata']['annotations'], {'foreign': 'keep'})


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(gitops.candidate, 'PUBLICATION_PLAN_SHA', SCAN['publication']['plan_sha256']); p.start(); self.addCleanup(p.stop)
        self.provider = MetadataProvider()
        # Giữ hàm thật để mock không gọi chính nó qua alias module.
        self.real_prerequisite = fake.prerequisite
        p = patch.object(gitops.fake, 'prerequisite', side_effect=lambda run, **kwargs: self.real_prerequisite(self.provider, **kwargs)); p.start(); self.addCleanup(p.stop)
        p = patch.object(gitops, 'budget_state', side_effect=lambda run, mounted: {'claim_uid': 'fixture-pvc', 'claim_version': '1', 'pod_name': 'rag-api-fixture', 'phase': 'Bound' if mounted else 'Pending'}); p.start(); self.addCleanup(p.stop)
        self.kube, self.bundle = Kube(), bundle(); bootstrap(self.kube, self.bundle); disconnected(self.kube, self.bundle)

    def test_real_secret_metadata_version_change_blocks_budget_rollout(self):
        provider = MetadataProvider()
        provider.objects['secret']['data'][fake.FIELD] = 'DO_NOT_READ_FIXTURE'
        runner, value = Kube(), bundle()
        bootstrap(runner, value); budget_previous_workloads(runner, value)
        with patch.object(gitops.fake, 'prerequisite', side_effect=lambda run, **kwargs: self.real_prerequisite(provider, **kwargs)):
            plan = call('sync', 'plan', value, runner)
            self.assertEqual(plan['status'], 'WOULD_UPDATE_RAG_BUDGET_IMAGE')
            self.assertFalse(plan['secret_metadata']['credential_value_verified'])
            provider.objects['secret']['metadata']['resourceVersion'] = '2'
            with self.assertRaises(ValueError):
                call('sync', 'apply', value, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertFalse(any('patch' in args and '--dry-run=server' not in args for args, _ in runner.calls))

    def test_selective_plan_apply_and_connected_noop(self):
        plan = call('sync', 'plan', self.bundle, self.kube)
        self.assertEqual(plan['status'], 'WOULD_CONNECT_RAG_FAKE_SECRET')
        self.assertEqual(plan['sync_resources'], [{'group': 'apps', 'kind': 'Deployment', 'namespace': 'rag-dev', 'name': 'rag-api'}])
        self.assertFalse(plan['prune'] or plan['bedrock_called']); self.assertTrue(plan['restart_required'])
        self.assertEqual(call('sync', 'apply', self.bundle, self.kube, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])['status'], 'RAG_API_SYNC_REQUESTED')
        existing_workloads(self.kube, self.bundle)
        self.kube.objects[gitops.APP]['status']['sync']['status'] = 'Synced'
        self.assertEqual(call('sync', 'plan', self.bundle, self.kube)['status'], 'RAG_API_ALREADY_CURRENT')

    def test_out_of_sync_baseline_still_blocks_unhealthy_or_foreign_drift(self):
        self.kube.objects[gitops.APP]['status']['health']['status'] = 'Progressing'
        with self.assertRaises(ValueError): call('sync', 'plan', self.bundle, self.kube)
        self.kube.objects[gitops.APP]['status']['health']['status'] = 'Healthy'
        dep = self.kube.workloads[('Deployment.apps', 'rag-api')]
        dep['spec']['template']['spec']['containers'][0]['image'] = 'foreign-image'
        with self.assertRaises(ValueError): call('sync', 'plan', self.bundle, self.kube)
        self.assertFalse(any('patch' in args and '--dry-run=server' not in args for args, _ in self.kube.calls))

    def test_unknown_sync_status_or_connected_out_of_sync_is_not_noop(self):
        self.kube.objects[gitops.APP]['status']['sync']['status'] = 'Unknown'
        with self.assertRaises(ValueError): call('sync', 'plan', self.bundle, self.kube)
        existing_workloads(self.kube, self.bundle)
        self.kube.objects[gitops.APP]['status']['sync']['status'] = 'OutOfSync'
        with self.assertRaises(ValueError): call('sync', 'plan', self.bundle, self.kube)

    def test_secret_version_change_stops_before_sync(self):
        plan = call('sync', 'plan', self.bundle, self.kube)
        self.provider.objects['secret']['metadata']['resourceVersion'] = '2'
        with self.assertRaises(ValueError): call('sync', 'apply', self.bundle, self.kube, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertFalse(any('patch' in args and '--dry-run=server' not in args for args, _ in self.kube.calls))

    def test_ignore_cannot_expand_to_other_resources_or_fields(self):
        for scenario in ('namespace', 'whole-template', 'autosync'):
            b = bundle(); app = b['docs'][1]
            if scenario == 'namespace': app['spec']['ignoreDifferences'][0]['namespace'] = 'rag-production'
            if scenario == 'whole-template': app['spec']['ignoreDifferences'][0]['jsonPointers'] = ['/spec/template']
            if scenario == 'autosync': app['spec']['syncPolicy']['automated'] = {}
            b['files'][gitops.BOOT[1]] = yaml.safe_dump(app)
            b['source_sha'] = gitops.common.checksum({'files': b['files'], 'hashes': HASHES})
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): gitops.validate(b, HASHES)

    def test_draft_plan_allowed_but_apply_stays_blocked(self):
        self.bundle['published'] = False; self.bundle['missing'] = ['local']
        self.assertFalse(call('sync', 'plan', self.bundle, self.kube)['published'])
        with self.assertRaises(ValueError): call('sync', 'apply', self.bundle, self.kube)

    def test_bootstrap_policy_update_uses_uid_spec_version_tests_without_force(self):
        app = self.kube.objects[gitops.APP]
        app['spec'].pop('ignoreDifferences'); app['spec']['syncPolicy']['syncOptions'] = ['FailOnSharedResource=true']
        plan = call('bootstrap', 'plan', self.bundle, self.kube)
        self.assertEqual(plan['operations'][1]['operation'], 'UPDATE')
        command = next(args for args, _ in self.kube.calls if 'patch' in args)
        operations = json.loads(command[command.index('-p') + 1])
        self.assertEqual([op['path'] for op in operations], ['/metadata/uid', '/metadata/resourceVersion', '/spec', '/spec'])
        self.assertEqual([op['op'] for op in operations], ['test', 'test', 'test', 'replace'])
        self.assertNotIn('--force-conflicts', command); self.assertNotIn('--server-side', command)
        self.assertEqual(call('bootstrap', 'apply', self.bundle, self.kube, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])['status'], 'RAG_API_BOOTSTRAP_APPLIED')
        self.assertEqual(call('bootstrap', 'verify', self.bundle, self.kube)['status'], 'RAG_API_BOOTSTRAP_VERIFIED')

    def test_bootstrap_stale_spec_blocks_update(self):
        app = self.kube.objects[gitops.APP]
        app['spec'].pop('ignoreDifferences'); app['spec']['syncPolicy']['syncOptions'] = ['FailOnSharedResource=true']
        plan = call('bootstrap', 'plan', self.bundle, self.kube)
        app['spec']['source']['targetRevision'] = 'other'
        before = len([args for args, _ in self.kube.calls if 'patch' in args and '--dry-run=server' not in args])
        with self.assertRaises(ValueError): call('bootstrap', 'apply', self.bundle, self.kube, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        after = len([args for args, _ in self.kube.calls if 'patch' in args and '--dry-run=server' not in args])
        self.assertEqual(before, after)


class FakeSecretSmokeTests(unittest.TestCase):
    def test_metadata_smoke_does_not_read_or_print_credential(self):
        class Connected(SmokeFake):
            def __call__(self, args):
                value = json.loads(super().__call__(args))
                if 'deployment' in args:
                    value['metadata']['annotations'][fake.OPT_IN] = fake.SECRET
                    value['spec']['template']['spec']['containers'][0]['env'] = copy.deepcopy(fake.BASE_ENV + [fake.ENV])
                if 'exec' in args: value['secret_env_present'] = True
                return json.dumps(value)
        runner = Connected()
        with patch.object(smoke.fake_secret, 'prerequisite', return_value={'credential_value_verified': False}) as prereq:
            result = smoke.smoke(runner, metadata_only=True)
        prereq.assert_called_once_with(runner, metadata_only=True)
        self.assertTrue(result['secret_env_present'])
        self.assertFalse(result['credential_value_verified'] or result['fake_secret_loaded'] or result['bedrock_called'])
        code = next(args[-1] for args in runner.calls if 'exec' in args)
        self.assertNotIn('private-fixture-value', code)
        with patch.dict(os.environ, {'LLM_PROVIDER': 'mock', 'USE_MOCK_EMBEDDING': 'false'}, clear=True), patch('urllib.request.urlopen') as http:
            with self.assertRaisesRegex(ValueError, 'credential missing'): exec(compile(code, '<smoke>', 'exec'), {})
            http.assert_not_called()

    def test_feature_smoke_requires_ref_and_env_proof(self):
        with self.assertRaises(ValueError): smoke.smoke(SmokeFake(), require_fake_secret=True)
        class Connected(SmokeFake):
            def __call__(self, args):
                value = json.loads(super().__call__(args))
                if 'deployment' in args:
                    value['metadata']['annotations'][fake.OPT_IN] = fake.SECRET
                    value['spec']['template']['spec']['containers'][0]['env'] = copy.deepcopy(fake.BASE_ENV + [fake.ENV])
                if 'exec' in args: value['fake_secret_loaded'] = True
                return json.dumps(value)
        runner = Connected()
        with patch.object(smoke.fake_secret, 'prerequisite', return_value={'fixture_generation': 'baseline'}):
            self.assertTrue(smoke.smoke(runner, require_fake_secret=True)['fake_secret_loaded'])
        code = next(args[-1] for args in runner.calls if 'exec' in args)
        with patch.dict(os.environ, {'LLM_PROVIDER': 'mock', 'USE_MOCK_EMBEDDING': 'false', fake.FIELD: 'wrong-fixture'}, clear=True), patch('urllib.request.urlopen') as http:
            with self.assertRaisesRegex(ValueError, 'fake secret env mismatch'): exec(compile(code, '<smoke>', 'exec'), {})
            http.assert_not_called()


if __name__ == '__main__': unittest.main()
