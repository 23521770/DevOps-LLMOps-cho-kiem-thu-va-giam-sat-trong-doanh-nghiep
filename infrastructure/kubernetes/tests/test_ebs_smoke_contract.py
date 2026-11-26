import copy
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'ansible/scripts/ebs_smoke_contract.py'
spec = importlib.util.spec_from_file_location('ebs_smoke_contract', path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def fixture():
    run = '123456abcdef'; name = m.PREFIX + run
    ns = {'metadata': {'name': name, 'uid': 'ns-uid', 'resourceVersion': '1', 'labels': {'nt548.dev/ebs-smoke-id': run}}}
    pvc = {'metadata': {'name': 'data', 'namespace': name, 'uid': 'claim-uid', 'resourceVersion': '2', 'labels': {'nt548.dev/ebs-smoke-id': run}},
           'spec': {'storageClassName': m.CLASS, 'volumeName': 'pvc-test'}, 'status': {'phase': 'Bound'}}
    pv = {'metadata': {'name': 'pvc-test', 'uid': 'pv-uid', 'resourceVersion': '3'}, 'spec': {'storageClassName': m.CLASS,
          'persistentVolumeReclaimPolicy': 'Retain', 'claimRef': {'uid': 'claim-uid', 'namespace': name, 'name': 'data'},
          'csi': {'driver': 'ebs.csi.aws.com', 'volumeHandle': 'vol-1234567890abcdef0'}}}
    vol = {'VolumeId': 'vol-1234567890abcdef0', 'Size': 1, 'VolumeType': 'gp3', 'Encrypted': True, 'AvailabilityZone': 'ap-southeast-2a',
           'Attachments': [{'InstanceId': m.WORKERS['worker-1']}], 'Tags': [{'Key': 'Project', 'Value': 'nt548-llmops'},
           {'Key': 'ebs.csi.aws.com/cluster', 'Value': 'true'}, {'Key': 'CSIVolumeName', 'Value': 'pvc-test'}]}
    return [run, ns, pvc, pv, vol, m.ACCOUNT]


class EbsSmokeContractTests(unittest.TestCase):
    def test_manifests_are_bounded_and_non_root(self):
        ns, pvc, pod = m.manifests('123456abcdef')
        self.assertEqual(ns['metadata']['name'], m.PREFIX + '123456abcdef')
        self.assertEqual(pvc['spec']['resources']['requests']['storage'], '1Gi')
        self.assertEqual(pvc['spec']['storageClassName'], m.CLASS)
        self.assertFalse(pod['spec']['automountServiceAccountToken'])
        self.assertEqual(pod['spec']['securityContext']['runAsUser'], 1000)
        self.assertIn('@sha256:', pod['spec']['containers'][0]['image'])

    def test_valid_plan_is_bound_to_uid_and_volume(self):
        f = fixture(); result = m.cleanup_snapshot(*f)
        self.assertEqual(result['volume_id'], f[4]['VolumeId'])
        self.assertEqual(result['pvc_uid'], 'claim-uid')
        self.assertEqual(len(m.digest(result)), 64)

    def test_rejects_wrong_identity_or_storage(self):
        for change in ('account', 'label', 'claim', 'pv', 'volume', 'tag', 'duplicate-tag', 'size', 'attachment', 'delete'):
            f = copy.deepcopy(fixture())
            if change == 'account': f[5] = '000000000000'
            if change == 'label': f[2]['metadata']['labels'] = {}
            if change == 'claim': f[3]['spec']['claimRef']['uid'] = 'other'
            if change == 'pv': f[3]['metadata']['name'] = 'another'
            if change == 'volume': f[4]['VolumeId'] = 'vol-abcdef123'
            if change == 'tag': f[4]['Tags'][-1]['Value'] = 'another'
            if change == 'duplicate-tag': f[4]['Tags'].append({'Key': 'Project', 'Value': 'nt548-llmops'})
            if change == 'size': f[4]['Size'] = 5
            if change == 'attachment': f[4]['Attachments'][0]['InstanceId'] = 'i-unknown'
            if change == 'delete': f[2]['metadata']['deletionTimestamp'] = 'now'
            with self.subTest(change=change), self.assertRaises(ValueError): m.cleanup_snapshot(*f)

    def test_rejects_untrusted_run_id(self):
        for value in ('../../test', 'ABCDEF123456', '123', '', None):
            with self.subTest(value=value), self.assertRaises(ValueError): m.validate_run_id(value)

    def test_cleanup_requires_matching_snapshot_and_detached_volume(self):
        f = fixture(); f[4]['Attachments'] = []; f[4]['State'] = 'available'
        plan = m.cleanup_snapshot(*f)
        self.assertEqual(m.validate_cleanup_execution(plan, plan, f[4]), f[4]['VolumeId'])
        changed = dict(plan, pv_uid='foreign')
        with self.assertRaises(ValueError): m.validate_cleanup_execution(plan, changed, f[4])
        f[4]['State'] = 'in-use'
        with self.assertRaises(ValueError): m.validate_cleanup_execution(plan, plan, f[4])

    def test_prerequisites_require_three_ready_and_healthy_csi(self):
        nodes = [{'metadata': {'name': name}, 'spec': {}, 'status': {'addresses': [{'type': 'InternalIP', 'address': m.WORKER_IPS[name]}] if name in m.WORKERS else [], 'conditions': [{'type': 'Ready', 'status': 'True'}]}} for name in ('control-plane', 'worker-1', 'worker-2')]
        workers = {name: {'InstanceId': instance, 'PrivateIpAddress': m.WORKER_IPS[name], 'Placement': {'AvailabilityZone': 'ap-southeast-2a'}, 'State': {'Name': 'running'}} for name, instance in m.WORKERS.items()}
        sc = {'metadata': {'name': m.CLASS}, 'provisioner': 'ebs.csi.aws.com', 'reclaimPolicy': 'Retain', 'volumeBindingMode': 'WaitForFirstConsumer', 'parameters': {'type': 'gp3', 'encrypted': 'true'}}
        app = {'metadata': {'name': 'platform-ebs-csi'}, 'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}}
        m.validate_prerequisites(nodes, sc, app, workers, m.ACCOUNT)
        wrong = copy.deepcopy(workers); wrong['worker-1']['InstanceId'] = 'i-other'
        with self.assertRaises(ValueError): m.validate_prerequisites(nodes, sc, app, wrong, m.ACCOUNT)
        app['status']['health']['status'] = 'Missing'
        with self.assertRaises(ValueError): m.validate_prerequisites(nodes, sc, app, workers, m.ACCOUNT)


if __name__ == '__main__': unittest.main()
