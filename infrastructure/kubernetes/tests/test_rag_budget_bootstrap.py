"""Kiểm bootstrap RAG budget bằng API giả; không truy cập cluster."""
import copy
import json
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_rag_budget_bootstrap as m


def fixture(published=True):
    docs = [yaml.safe_load((ROOT / name).read_text(encoding='utf-8')) for name in m.FILES[:2]]
    return {'docs': docs, 'revision': 'a' * 40, 'published': published, 'missing': [] if published else ['source'],
            'source_sha': 'b' * 64, 'helper_sha': 'c' * 64, 'common_sha': 'd' * 64}


class Fake:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.foreign = False
        self.wrong_cluster = False

    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args[:3] == ['get', 'namespace', 'kube-system']:
            return json.dumps({'metadata': {'uid': 'wrong' if self.wrong_cluster else 'c1c0d4ed-b339-4705-acbc-cbc2993a07c6'}})
        if 'nodes' in args:
            return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if 'namespace' in args: return 'namespace/rag-dev'
        if 'repo-nt548-github' in args: return 'secret/repo-nt548-github'
        if '--dry-run=server' in args: return 'dry-run'
        if 'argocd' in args and 'get' in args:
            name = args[args.index('get') + 2]
            return json.dumps(self.objects[name]) if name in self.objects else ''
        if 'get' in args: return 'persistentvolumeclaim/rag-budget-ledger' if self.foreign else ''
        if 'create' in args or 'apply' in args:
            obj = copy.deepcopy(payload)
            obj['metadata'].update(uid='fixture-' + obj['metadata']['name'], resourceVersion='10')
            self.objects[obj['metadata']['name']] = obj
            return obj['kind'] + '/' + obj['metadata']['name']
        raise AssertionError(args)


def call(action, bundle, runner, **kwargs):
    return m.operate(action, bundle, run=runner, helper_sha='c' * 64, common_sha='d' * 64, **kwargs)


class RagBudgetBootstrapTests(unittest.TestCase):
    def test_wrong_cluster_is_rejected_before_changes(self):
        runner = Fake(); runner.wrong_cluster = True
        with self.assertRaisesRegex(ValueError, 'Sai cluster'):
            call('plan', fixture(), runner)
        self.assertFalse(any('create' in args or 'apply' in args for args, _ in runner.calls))

    def test_plan_apply_verify_without_sync(self):
        bundle = fixture(); runner = Fake()
        plan = call('plan', bundle, runner)
        self.assertEqual(plan['status'], 'RAG_BUDGET_BOOTSTRAP_PLAN')
        self.assertFalse(plan['sync_requested'])
        self.assertFalse(plan['pvc_created'])
        self.assertFalse(runner.objects)
        result = call('apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_BUDGET_BOOTSTRAP_APPLIED')
        self.assertEqual(len(runner.objects), 2)
        self.assertEqual(call('verify', bundle, runner)['status'], 'RAG_BUDGET_BOOTSTRAP_VERIFIED')
        self.assertFalse(any('patch' in args for args, _ in runner.calls))

    def test_unpublished_source_allows_plan_only(self):
        bundle = fixture(False); runner = Fake()
        self.assertFalse(call('plan', bundle, runner)['source_published'])
        with self.assertRaisesRegex(ValueError, 'chưa lên main'):
            call('apply', bundle, runner, expected_source='b' * 64, expected_state='a' * 64)

    def test_foreign_existing_workload_and_changed_hash_block(self):
        runner = Fake(); runner.foreign = True
        with self.assertRaisesRegex(ValueError, 'đã có'):
            call('plan', fixture(), runner)
        runner = Fake(); plan = call('plan', fixture(), runner)
        with self.assertRaisesRegex(ValueError, 'Plan source/state'):
            call('apply', fixture(), runner, expected_source=plan['source_sha256'], expected_state='f' * 64)
        self.assertFalse(runner.objects)

    def test_untrusted_project_and_auto_sync_rejected(self):
        bundle = fixture(); bundle['docs'][0]['spec']['namespaceResourceWhitelist'].append({'group': '', 'kind': 'Secret'})
        with self.assertRaises(ValueError): call('plan', bundle, Fake())
        bundle = fixture(); bundle['docs'][1]['spec']['syncPolicy']['automated'] = {}
        with self.assertRaises(ValueError): call('plan', bundle, Fake())

    def test_helper_mismatch_blocks_before_api(self):
        runner = Fake()
        with self.assertRaisesRegex(ValueError, 'Helper khác SHA'):
            m.operate('plan', fixture(), run=runner, helper_sha='c' * 64, common_sha='e' * 64)
        self.assertEqual(runner.calls, [])

    def test_partial_apply_is_not_retried(self):
        runner = Fake(); plan = call('plan', fixture(), runner)
        original = runner.__call__
        def failing(args, payload=None):
            if 'create' in args and payload['kind'] == 'Application': raise ValueError('timeout')
            return original(args, payload)
        result = m.operate('apply', fixture(), run=failing, helper_sha='c' * 64, common_sha='d' * 64,
                           expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertEqual(result['applied'], ['AppProject/nt548-rag-budget-dev'])


if __name__ == '__main__': unittest.main()
