"""Kiểm PVC/PV và mount bằng fixture; không gọi cluster, AWS hoặc Bedrock."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_rag_api_gitops as m


class Fake:
    def __init__(self):
        self.project = {'metadata': {'uid': 'project', 'labels': {'app.kubernetes.io/managed-by': 'nt548-bootstrap'}},
                        'spec': {'sourceRepos': [m.common.REPO], 'destinations': [{'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}],
                                 'clusterResourceWhitelist': [], 'namespaceResourceWhitelist': [{'group': '', 'kind': 'PersistentVolumeClaim'}]}}
        self.app = {'metadata': {'uid': 'app', 'labels': {'app.kubernetes.io/managed-by': 'nt548-bootstrap'}}, 'spec': {'project': 'nt548-rag-budget-dev',
            'source': {'repoURL': m.common.REPO, 'targetRevision': 'main', 'path': 'gitops/apps/rag-budget/dev'}},
            'status': {'sync': {'status': 'Synced'}}}
        self.csi = {'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}}
        self.sc = {'metadata': {'uid': 'sc', 'resourceVersion': '1'}, 'provisioner': 'ebs.csi.aws.com',
                   'reclaimPolicy': 'Retain', 'volumeBindingMode': 'WaitForFirstConsumer',
                   'parameters': {'encrypted': 'true', 'type': 'gp3'}}
        self.claim = {'metadata': {'uid': 'claim', 'resourceVersion': '1', 'annotations': {
            'argocd.argoproj.io/tracking-id': 'rag-budget-dev:/PersistentVolumeClaim:rag-dev/rag-budget-ledger',
            'argocd.argoproj.io/sync-options': 'Prune=false,Delete=false'}},
            'spec': {'storageClassName': 'nt548-ebs-gp3-retain', 'accessModes': ['ReadWriteOnce'],
                     'resources': {'requests': {'storage': '1Gi'}}}, 'status': {'phase': 'Pending'}}
        self.pods = []
        self.pv = {'metadata': {'uid': 'pv'}, 'spec': {'claimRef': {'uid': 'claim'},
            'storageClassName': 'nt548-ebs-gp3-retain', 'persistentVolumeReclaimPolicy': 'Retain',
            'capacity': {'storage': '1Gi'}, 'csi': {'driver': 'ebs.csi.aws.com', 'volumeHandle': 'vol-1234abcd'}},
            'status': {'phase': 'Bound'}}
        self.probe = {'mounted': True, 'writable': True, 'ledger_file_exists': False}
        self.ledger = {'status': 'BUDGET_LEDGER_STATUS', 'budget_microusd': 1000000,
                       'max_calls': 10, 'reserved_microusd': 2000, 'calls_reserved': 1}

    def bind(self):
        self.claim['spec']['volumeName'] = 'pv-test'
        self.claim['status']['phase'] = 'Bound'
        self.pods = [{'metadata': {'name': 'rag-api-test', 'uid': 'pod', 'labels': {'app.kubernetes.io/name': 'rag-api'},
                                  'ownerReferences': [{'kind': 'ReplicaSet', 'controller': True}]},
                      'spec': {'volumes': [copy.deepcopy(m.preview.BUDGET_VOLUME)]},
                      'status': {'phase': 'Running', 'conditions': [{'type': 'Ready', 'status': 'True'}]}}]

    def __call__(self, args, payload=None):
        if 'exec' in args:
            return json.dumps(self.ledger if '--status' in args else self.probe)
        if 'nt548-rag-budget-dev' in args: return json.dumps(self.project)
        if 'rag-budget-dev' in args: return json.dumps(self.app)
        if 'platform-ebs-csi' in args: return json.dumps(self.csi)
        if 'storageclass' in args: return json.dumps(self.sc)
        if 'pvc' in args: return json.dumps(self.claim)
        if 'pods' in args: return json.dumps({'items': self.pods})
        if 'pv' in args: return json.dumps(self.pv)
        raise AssertionError(args)


class BudgetMountTests(unittest.TestCase):
    def test_pending_claim_has_no_consumer(self):
        result = m.budget_state(Fake(), mounted=False)
        self.assertEqual(result['phase'], 'Pending')
        self.assertNotIn('volume_id', result)

    def test_unapproved_owner_or_other_consumer_are_blocked(self):
        fake = Fake(); fake.claim['metadata']['annotations']['argocd.argoproj.io/tracking-id'] = 'other'
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=False)
        fake = Fake(); fake.project['spec']['namespaceResourceWhitelist'].append({'group': '', 'kind': 'Secret'})
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=False)
        fake = Fake(); fake.bind(); fake.claim['status']['phase'] = 'Pending'; fake.claim['spec'].pop('volumeName')
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=False)

    def test_bound_pv_must_match_claim_and_retention(self):
        fake = Fake(); fake.bind()
        result = m.budget_state(fake, mounted=True)
        self.assertEqual(result['volume_id'], 'vol-1234abcd')
        fake.pv['spec']['claimRef']['uid'] = 'wrong'
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=True)
        fake = Fake(); fake.bind(); fake.pv['spec']['persistentVolumeReclaimPolicy'] = 'Delete'
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=True)

    def test_multiple_pods_and_changed_storage_are_blocked(self):
        fake = Fake(); fake.bind(); fake.pods.append(copy.deepcopy(fake.pods[0]))
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=True)
        fake = Fake(); fake.sc['parameters']['encrypted'] = 'false'
        with self.assertRaises(ValueError): m.budget_state(fake, mounted=False)

    def test_probe_accepts_valid_existing_ledger_without_resetting_usage(self):
        fake = Fake()
        self.assertEqual(m.budget_mount_probe(fake, 'rag-api-test')['writable'], True)
        fake.probe['ledger_file_exists'] = True
        self.assertEqual(m.budget_mount_probe(fake, 'rag-api-test')['ledger'], fake.ledger)
        fake.ledger['calls_reserved'] = 11
        with self.assertRaises(ValueError): m.budget_mount_probe(fake, 'rag-api-test')

    def test_probe_fails_closed_for_bad_mount_or_invalid_ledger(self):
        fake = Fake()
        fake.probe['ledger_file_exists'] = True
        fake.ledger['budget_microusd'] = True
        with self.assertRaises(ValueError): m.budget_mount_probe(fake, 'rag-api-test')
        fake.probe.update(ledger_file_exists=False, writable=False)
        with self.assertRaises(ValueError): m.budget_mount_probe(fake, 'rag-api-test')
        with self.assertRaises(ValueError): m.budget_mount_probe(fake, 'other-pod')


if __name__ == '__main__':
    unittest.main()
