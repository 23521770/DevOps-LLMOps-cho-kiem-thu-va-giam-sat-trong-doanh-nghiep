"""Fixture bootstrap/Sync RAG API; không dùng AWS, cluster hay Bedrock."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
from test_preview_rag_api import fixture as render_fixture
import manage_rag_api_gitops as m

HASHES = {'helper': 'a' * 64, 'common': 'b' * 64, 'stage': 'c' * 64, 'oci': 'd' * 64, 'preview': 'e' * 64}


def fixture(published=True):
    resources, _ = render_fixture()
    files = {n: (ROOT / n).read_text(encoding='utf-8').replace('\r\n', '\n') for n in m.FILES}
    return {'docs': [yaml.safe_load(files[n]) for n in m.BOOT], 'files': files, 'resources': resources,
            'revision': 'f' * 40, 'published': published, 'missing': [] if published else ['local'], 'hashes': HASHES,
            'source_sha': m.common.checksum({'files': files, 'hashes': HASHES}),
            'scan': {'sha256': '1' * 64, 'created_at': datetime.now(timezone.utc).isoformat(), 'image': m.stage.IMAGE_DIGEST,
                     'report_image': m.stage.IMAGE_DIGEST, 'artifact': m.stage.IMAGE_DIGEST, 'proof': None, 'proof_sha': None, 'db_metadata': None, 'db_sha': None}}


class Fake:
    def __init__(self): self.objects = {}; self.workloads = {}; self.calls = []; self.wrong_snapshot = False; self.foreign = False
    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args[:3] == ['get', 'namespace', 'kube-system']: return json.dumps({'metadata': {'uid': m.stage.NAMESPACE_UID}})
        if 'nodes' in args: return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:3] == ['get', 'namespace', 'rag-dev']: return 'namespace/rag-dev'
        if 'repo-nt548-github' in args: return 'secret/repo-nt548-github'
        if '--dry-run=server' in args: return 'dry-run'
        if 'logs' in args: return json.dumps({'status': 'KB_RESTORE_VERIFIED', 'snapshot_id': 'bad' if self.wrong_snapshot else m.stage.SNAPSHOT, 'documents': 405, 'chunks': 21904, 'manifest_canonical_sha256': m.preview.CANONICAL})
        if 'argocd' in args and 'get' in args:
            name = args[args.index('get') + 2]
            if name in ('qdrant-dev', 'rag-kb-restore-dev'): return json.dumps({'metadata': {'uid': name}, 'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}})
            return json.dumps(self.objects[name]) if name in self.objects else ''
        if 'get' in args:
            kind, name = args[args.index('get') + 1:args.index('get') + 3]
            if name == m.stage.JOB: return json.dumps({'metadata': {'uid': 'job-uid'}, 'status': {'succeeded': 1}})
            if name == 'qdrant-storage-qdrant-0': return json.dumps({'metadata': {'uid': 'pvc-uid'}, 'status': {'phase': 'Bound'}})
            if (kind, name) in self.workloads: return json.dumps(self.workloads[(kind, name)])
            return 'foreign' if self.foreign else ''
        if 'create' in args or 'apply' in args:
            obj = copy.deepcopy(payload); obj['metadata'].update(uid='uid-' + obj['metadata']['name'], resourceVersion='1')
            self.objects[obj['metadata']['name']] = obj
            return obj['kind'] + '/' + obj['metadata']['name']
        if 'patch' in args: return 'application/' + m.APP
        raise AssertionError(args)


def call(component, action, bundle, runner, **kwargs): return m.operate(component, action, bundle, HASHES, run=runner, **kwargs)


def bootstrap(runner, bundle):
    p = call('bootstrap', 'plan', bundle, runner)
    call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
    app = runner.objects[m.APP]
    app['status'] = {'sync': {'revision': bundle['revision'], 'status': 'OutOfSync'}, 'resources': [dict(zip(('group', 'kind', 'namespace', 'name'), m.key(x))) for x in bundle['resources']]}
    return p


def existing_workloads(runner, bundle):
    for obj in bundle['resources']:
        live = copy.deepcopy(obj)
        group, kind, _, name = m.key(obj)
        live['metadata'].update(uid='uid-' + name, resourceVersion='1', annotations={'argocd.argoproj.io/tracking-id': f'{m.APP}:{group}/{kind}:rag-dev/{name}'})
        if kind == 'Deployment':
            live['metadata']['generation'] = 1
            live['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
        runner.workloads[(kind + ('.' + group if group else ''), name)] = live


class GitOpsTests(unittest.TestCase):
    def test_bootstrap_plan_apply_verify(self):
        runner, bundle = Fake(), fixture(); p = bootstrap(runner, bundle)
        self.assertEqual(p['status'], 'RAG_API_BOOTSTRAP_PLAN')
        self.assertEqual(call('bootstrap', 'verify', bundle, runner)['status'], 'RAG_API_BOOTSTRAP_VERIFIED')
        self.assertFalse(any('patch' in args for args, _ in runner.calls))

    def test_unpublished_and_changed_plan_do_not_apply(self):
        runner, bundle = Fake(), fixture(False); p = call('bootstrap', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        runner, bundle = Fake(), fixture(); p = call('bootstrap', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state='0' * 64)
        self.assertFalse(runner.objects)

    def test_missing_verified_snapshot_stops(self):
        runner, bundle = Fake(), fixture(); runner.wrong_snapshot = True
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)
        self.assertFalse(runner.objects)

    def test_foreign_workload_and_tampered_source_rejected(self):
        runner, bundle = Fake(), fixture(); runner.foreign = True
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)
        runner, bundle = Fake(), fixture(); bundle['files'][m.BOOT[0]] += '\n# changed'
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)

    def test_sync_plan_apply_no_bedrock_or_prune(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        p = call('sync', 'plan', bundle, runner)
        self.assertEqual(p['status'], 'WOULD_SYNC_RAG_API'); self.assertFalse(p['bedrock_called']); self.assertFalse(p['new_pvc'])
        result = call('sync', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_API_SYNC_REQUESTED')
        patches = [a for a, _ in runner.calls if 'patch' in a and '--dry-run=server' not in a]
        operation = json.loads(patches[0][patches[0].index('-p') + 1])[1]['value']
        self.assertFalse(operation['sync']['prune']); self.assertEqual(len(operation['sync']['resources']), 4)

    def test_sync_rejects_stale_scan_and_secret(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        bundle['scan']['created_at'] = '2020-01-01T00:00:00Z'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        bundle['resources'][0]['data']['AWS_BEARER_TOKEN_BEDROCK'] = 'fixture'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_verify_requires_owned_ready_workloads_and_exact_config(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        runner.objects[m.APP]['status'].update(sync={'revision': bundle['revision'], 'status': 'Synced'}, health={'status': 'Healthy'})
        existing_workloads(runner, bundle)
        result = call('sync', 'verify', bundle, runner)
        self.assertEqual(result['status'], 'RAG_API_DEPLOYMENT_VERIFIED')
        self.assertFalse(result['retrieval_tested'])
        config = next(o for o in runner.workloads.values() if o['kind'] == 'ConfigMap')
        config['data']['unexpected'] = 'changed'
        with self.assertRaises(ValueError): call('sync', 'verify', bundle, runner)

    def test_existing_owned_workload_updates_only_deployment(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']['containers'][0].pop('env')
        p = call('sync', 'plan', bundle, runner)
        self.assertEqual(p['mode'], 'UPDATE_DEPLOYMENT')
        self.assertEqual(p['sync_resources'], [{'group': 'apps', 'kind': 'Deployment', 'namespace': 'rag-dev', 'name': 'rag-api'}])
        result = call('sync', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_API_SYNC_REQUESTED')
        patch_args = next(a for a, _ in runner.calls if 'patch' in a and '--dry-run=server' not in a)
        operation = json.loads(patch_args[patch_args.index('-p') + 1])[1]['value']
        self.assertFalse(operation['sync']['prune'])
        self.assertEqual(operation['sync']['resources'], p['sync_resources'])

    def test_existing_workload_drift_or_partial_is_rejected(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        config = next(o for o in runner.workloads.values() if o['kind'] == 'ConfigMap')
        config['data']['extra'] = 'changed'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        del runner.workloads[('Service', 'rag-api')]
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
    def test_uncertain_sync_never_retries(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); p = call('sync', 'plan', bundle, runner)
        def timeout(args, payload=None):
            if 'patch' in args and '--dry-run=server' not in args: raise ValueError('timeout')
            return runner(args, payload)
        result = call('sync', 'apply', bundle, timeout, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN')

    def test_partial_bootstrap_reports_attempted(self):
        runner, bundle = Fake(), fixture(); p = call('bootstrap', 'plan', bundle, runner)
        def timeout(args, payload=None):
            if 'create' in args and payload['kind'] == 'Application': raise ValueError('timeout')
            return runner(args, payload)
        result = call('bootstrap', 'apply', bundle, timeout, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertEqual(result['applied'], ['AppProject/' + m.PROJECT])


if __name__ == '__main__': unittest.main()
