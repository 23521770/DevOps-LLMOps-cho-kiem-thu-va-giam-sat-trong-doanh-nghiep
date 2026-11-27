"""Fixture Plan/Apply/Verify Argo; không gọi Kubernetes thật."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_kb_restore_gitops as m


def fixture(published=True):
    files = {n: (ROOT / n).read_text(encoding='utf-8').replace('\r\n', '\n') for n in m.FILES}
    docs = [yaml.safe_load(files[n]) for n in m.BOOT]
    job = yaml.safe_load(files['gitops/apps/rag/kb-restore/dev/job.yaml'])
    cm_name = 'rag-kb-restore-runner-123456789a'
    job['spec']['template']['spec']['volumes'][0]['configMap']['name'] = cm_name
    cm = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': cm_name, 'namespace': 'rag-dev'}, 'data': {'runner.py': files['gitops/apps/rag/kb-restore/dev/runner.py']}}
    return {'docs': docs, 'revision': 'a' * 40, 'published': published, 'missing': [] if published else ['local'],
            'helper_sha': 'c' * 64, 'common_sha': 'd' * 64, 'stage_sha': 'e' * 64,
            'source_sha': m.common.checksum({'files': files, 'helper': 'c' * 64}), 'files': files,
            'resources': [cm, job], 'scan': {'sha256': 'f' * 64, 'created_at': datetime.now(timezone.utc).isoformat(), 'image': m.stage.IMAGE_DIGEST}}


class Fake:
    def __init__(self):
        self.objects = {}; self.workloads = {}; self.calls = []; self.foreign = False
    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args[:3] == ['get', 'namespace', 'kube-system']: return json.dumps({'metadata': {'uid': m.UID}})
        if 'nodes' in args: return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:3] == ['get', 'namespace', 'rag-dev']: return 'namespace/rag-dev'
        if 'repo-nt548-github' in args: return 'secret/repo-nt548-github'
        if '--dry-run=server' in args: return 'dry-run'
        if 'logs' in args: return 'KB_RESTORE_WAITING_FOR_BUNDLE'
        if 'argocd' in args and 'get' in args:
            name = args[args.index('get') + 2]
            if name == 'qdrant-dev': return json.dumps({'metadata': {'uid': 'qdrant'}, 'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}})
            return json.dumps(self.objects[name]) if name in self.objects else ''
        if 'get' in args:
            name = args[args.index('get') + 2]
            if name in self.workloads:
                return json.dumps(self.workloads[name])
            return 'foreign' if self.foreign else ''
        if 'create' in args or 'apply' in args:
            obj = copy.deepcopy(payload); obj['metadata'].update(uid='uid-' + obj['metadata']['name'], resourceVersion='1')
            self.objects[obj['metadata']['name']] = obj
            return obj['kind'] + '/' + obj['metadata']['name']
        if 'patch' in args: return 'application/' + m.APP
        raise AssertionError(args)


def call(comp, action, bundle, runner, **kwargs):
    return m.operate(comp, action, bundle, run=runner, helper_sha='c' * 64, common_sha='d' * 64, stage_sha='e' * 64, **kwargs)


def bootstrap(runner, bundle):
    p = call('bootstrap', 'plan', bundle, runner)
    call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
    app = runner.objects[m.APP]
    app['status'] = {'sync': {'revision': bundle['revision'], 'status': 'OutOfSync'}, 'resources': [dict(zip(('group', 'kind', 'namespace', 'name'), m.key(x))) for x in bundle['resources']]}
    return p


class GitOpsTests(unittest.TestCase):
    def test_bootstrap_plan_apply_verify(self):
        runner, bundle = Fake(), fixture()
        p = bootstrap(runner, bundle)
        self.assertEqual(p['status'], 'KB_BOOTSTRAP_PLAN')
        self.assertEqual(call('bootstrap', 'verify', bundle, runner)['status'], 'KB_BOOTSTRAP_VERIFIED')
        self.assertFalse(any('patch' in args for args, _ in runner.calls))

    def test_unpublished_source_never_applies(self):
        runner, bundle = Fake(), fixture(False)
        p = call('bootstrap', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertFalse(runner.objects)

    def test_stale_plan_or_foreign_job_block(self):
        runner, bundle = Fake(), fixture()
        p = call('bootstrap', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state='0' * 64)
        runner.foreign = True
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)

    def test_partial_apply_reported_without_retry(self):
        runner, bundle = Fake(), fixture()
        p = call('bootstrap', 'plan', bundle, runner)
        def fail(args, payload=None):
            if 'create' in args and payload['kind'] == 'Application': raise ValueError('timeout')
            return runner(args, payload)
        out = call('bootstrap', 'apply', bundle, fail, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(out['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertEqual(out['applied'], ['AppProject/' + m.PROJECT])

    def test_sync_plan_apply_with_no_bundle_or_prune(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        p = call('sync', 'plan', bundle, runner)
        self.assertEqual(p['status'], 'WOULD_SYNC_KB_JOB')
        self.assertFalse(p['restore_started'])
        out = call('sync', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(out['status'], 'KB_SYNC_REQUESTED')
        patches = [a for a, _ in runner.calls if 'patch' in a and '--dry-run=server' not in a]
        self.assertEqual(len(patches), 1)
        patch = json.loads(patches[0][patches[0].index('-p') + 1])
        self.assertFalse(patch[1]['value']['sync']['prune'])

    def test_sync_verify_waiting_and_refuse_received_bundle(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        runner.objects[m.APP]['status']['sync']['status'] = 'Synced'
        for resource in bundle['resources']:
            obj = copy.deepcopy(resource)
            kind = m.key(obj)
            obj['metadata'].update(uid='uid-' + kind[3], resourceVersion='2', annotations={'argocd.argoproj.io/tracking-id': f"{m.APP}:{kind[0]}/{kind[1]}:rag-dev/{kind[3]}"})
            if obj['kind'] == 'Job': obj['status'] = {'active': 1}
            runner.workloads[kind[3]] = obj
        self.assertEqual(call('sync', 'verify', bundle, runner)['status'], 'KB_JOB_WAITING_VERIFIED')
        def already_started(args, payload=None):
            if 'logs' in args: return 'KB_RESTORE_WAITING_FOR_BUNDLE\nKB_RESTORE_BUNDLE_RECEIVED'
            return runner(args, payload)
        with self.assertRaises(ValueError): call('sync', 'verify', bundle, already_started)

    def test_sync_uncertain_not_retried(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        p = call('sync', 'plan', bundle, runner)
        def timeout(args, payload=None):
            if 'patch' in args and '--dry-run=server' not in args: raise ValueError('timeout')
            return runner(args, payload)
        out = call('sync', 'apply', bundle, timeout, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(out['status'], 'SYNC_REQUEST_UNCERTAIN')
        self.assertTrue(out['changed'])

    def test_sync_rejects_changed_resources_and_stale_plan(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        p = call('sync', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('sync', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state='0' * 64)
        bundle['resources'][1]['spec']['template']['spec']['containers'][0]['image'] = 'untrusted'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_sync_rejects_old_scan_and_existing_job(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        bundle['scan']['created_at'] = '2020-01-01T00:00:00+00:00'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
        bundle = fixture(); runner.objects[m.APP]['status']['sync']['revision'] = bundle['revision']
        runner.foreign = True
        with self.assertRaises((ValueError, json.JSONDecodeError)): call('sync', 'plan', bundle, runner)

    def test_source_tamper_rejected(self):
        bundle = fixture(); bundle['files'][m.BOOT[0]] += '\n# modified'
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, Fake())


if __name__ == '__main__': unittest.main()
