"""Fixture kiểm Sync PVC: không dùng AWS, cluster, ledger hoặc credential thật."""
import copy
import json
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_rag_budget_bootstrap as boot
import manage_rag_budget_sync as sync


def payload():
    docs = [yaml.safe_load((ROOT / name).read_text(encoding='utf-8')) for name in boot.FILES[:2]]
    return {'bootstrap': {'docs': docs, 'revision': 'a' * 40, 'published': True, 'missing': [],
                          'source_sha': 'b' * 64, 'helper_sha': 'c' * 64, 'common_sha': 'd' * 64},
            'helper_sha': 'e' * 64}


class Fake:
    def __init__(self):
        self.project = copy.deepcopy(payload()['bootstrap']['docs'][0])
        self.project['metadata'].update(uid='project-uid', resourceVersion='1')
        self.app = copy.deepcopy(payload()['bootstrap']['docs'][1])
        self.app['metadata'].update(uid='app-uid', resourceVersion='1')
        self.app['status'] = {'sync': {'revision': 'a' * 40, 'status': 'OutOfSync'}, 'resources': [sync.RESOURCE]}
        self.claim = None
        self.calls = []
        self.wrong_cluster = False
        self.uncertain = False

    def __call__(self, args, data=None):
        self.calls.append((args, data))
        if args[:3] == ['get', 'namespace', 'kube-system']:
            return json.dumps({'metadata': {'uid': 'wrong' if self.wrong_cluster else sync.CLUSTER_UID}})
        if 'patch' in args:
            if '--dry-run=server' not in args and self.uncertain:
                raise ValueError('ambiguous timeout')
            return 'application/rag-budget-dev'
        if 'storageclass' in args:
            return json.dumps({'metadata': {'uid': 'sc-uid', 'resourceVersion': '3'},
                               'provisioner': 'ebs.csi.aws.com', 'reclaimPolicy': 'Retain',
                               'volumeBindingMode': 'WaitForFirstConsumer',
                               'parameters': {'encrypted': 'true', 'type': 'gp3'}})
        if 'platform-ebs-csi' in args:
            return json.dumps({'metadata': {'uid': 'csi-uid'}, 'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}})
        if 'pvc' in args:
            return json.dumps(self.claim) if self.claim else ''
        if 'AppProject' in args and 'nt548-rag-budget-dev' in args:
            return json.dumps(self.project)
        if 'Application' in args and 'rag-budget-dev' in args:
            return json.dumps(self.app)
        raise AssertionError(args)


def call(action, runner, data=None, **kwargs):
    return sync.operate(action, data or payload(), run=runner, helper_sha='e' * 64,
                        bootstrap_sha='c' * 64, common_sha='d' * 64, **kwargs)


class LedgerSyncTests(unittest.TestCase):
    def test_plan_and_apply_request_only_exact_pvc(self):
        fake = Fake()
        plan = call('plan', fake)
        self.assertFalse(plan['changed'])
        self.assertFalse(plan['prune'])
        result = call('apply', fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'LEDGER_PVC_SYNC_REQUESTED')
        patch = next(args for args, _ in fake.calls if 'patch' in args and '--dry-run=server' not in args)
        operation = json.loads(patch[patch.index('-p') + 1])[1]['value']['sync']
        self.assertEqual(operation['resources'], [sync.RESOURCE])
        self.assertFalse(operation['prune'])
        self.assertNotIn('force', operation)

    def test_wrong_cluster_stale_plan_and_unpublished_source_block(self):
        fake = Fake(); fake.wrong_cluster = True
        with self.assertRaisesRegex(ValueError, 'cluster'): call('plan', fake)
        fake = Fake(); plan = call('plan', fake)
        with self.assertRaisesRegex(ValueError, 'khác Plan'):
            call('apply', fake, expected_source=plan['source_sha256'], expected_state='f' * 64)
        self.assertFalse(any('patch' in args and '--dry-run=server' not in args for args, _ in fake.calls))
        data = payload(); data['bootstrap']['published'] = False; data['bootstrap']['missing'] = ['source']
        with self.assertRaisesRegex(ValueError, 'chưa khớp main'): call('plan', Fake(), data)

    def test_foreign_existing_pvc_does_not_get_replaced(self):
        fake = Fake(); fake.claim = {'metadata': {'uid': 'foreign', 'resourceVersion': '2'}, 'spec': {}}
        with self.assertRaisesRegex(ValueError, 'owner'): call('plan', fake)
        self.assertFalse(any('patch' in args for args, _ in fake.calls))

    def test_broadened_project_or_unexpected_resource_block(self):
        fake = Fake()
        fake.project['spec']['namespaceResourceWhitelist'].append({'group': '', 'kind': 'Secret'})
        with self.assertRaisesRegex(ValueError, 'AppProject'): call('plan', fake)
        fake = Fake()
        fake.app['status']['resources'].append({'group': '', 'kind': 'Secret', 'namespace': 'rag-dev', 'name': 'other'})
        with self.assertRaisesRegex(ValueError, 'Inventory'): call('plan', fake)
        self.assertFalse(any('patch' in args for args, _ in fake.calls))

    def test_pending_owned_pvc_can_be_verified_without_consumer(self):
        fake = Fake(); fake.app['status']['sync']['status'] = 'Synced'
        fake.claim = {'metadata': {'uid': 'claim', 'resourceVersion': '2', 'annotations': {
            'argocd.argoproj.io/tracking-id': 'rag-budget-dev:/PersistentVolumeClaim:rag-dev/rag-budget-ledger',
            'argocd.argoproj.io/sync-options': 'Prune=false,Delete=false'}},
            'spec': {'storageClassName': 'nt548-ebs-gp3-retain', 'accessModes': ['ReadWriteOnce'],
                     'resources': {'requests': {'storage': '1Gi'}}}, 'status': {'phase': 'Pending'}}
        result = call('verify', fake)
        self.assertEqual(result['pvc_phase'], 'Pending')
        self.assertEqual(result['ledger_initialized'], 'NOT_CHECKED')
        with self.assertRaisesRegex(ValueError, 'đã tồn tại'): call('plan', fake)

    def test_uncertain_sync_is_reported_without_retry(self):
        fake = Fake(); plan = call('plan', fake); fake.uncertain = True
        result = call('apply', fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN')
        self.assertEqual(sum('patch' in args and '--dry-run=server' not in args for args, _ in fake.calls), 1)

    def test_pvc_manifest_must_retain_and_use_expected_storage(self):
        kustomization = yaml.safe_load((ROOT / boot.FILES[2]).read_text(encoding='utf-8'))
        pvc = yaml.safe_load((ROOT / boot.FILES[3]).read_text(encoding='utf-8'))
        boot.validate_storage(kustomization, pvc)
        pvc['metadata']['annotations']['argocd.argoproj.io/sync-options'] = 'Prune=true'
        with self.assertRaises(ValueError): boot.validate_storage(kustomization, pvc)


if __name__ == '__main__':
    unittest.main()
