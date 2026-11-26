"""Guard Sync CSI: fixture hoàn toàn, không gọi AWS hoặc Kubernetes."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_ebs_csi_bootstrap as boot
import manage_ebs_csi_sync as sync


def fixture():
    docs = [yaml.safe_load((ROOT / f).read_text(encoding='utf-8')) for f in boot.BOOTSTRAP_FILES]
    bundle = {'manifests': docs, 'source_sha256': 'b' * 64, 'helper_sha256': 'a' * 64,
              'source_revision': 'c' * 40, 'source_published': True, 'unpublished_paths': []}
    project, desired = docs
    resources = [{'group': x['group'], 'kind': x['kind'], 'namespace': '', 'name': x['name']} for x in project['spec']['clusterResourceWhitelist']]
    resources += [{'group': group, 'kind': kind, 'namespace': 'kube-system', 'name': name} for group, kind, name in [
        ('', 'ServiceAccount', 'ebs-csi-controller-sa'), ('', 'ServiceAccount', 'ebs-csi-node-sa'),
        ('apps', 'Deployment', 'ebs-csi-controller'), ('apps', 'DaemonSet', 'ebs-csi-node'),
        ('policy', 'PodDisruptionBudget', 'ebs-csi-controller'), ('rbac.authorization.k8s.io', 'Role', 'ebs-csi-leases-role'),
        ('rbac.authorization.k8s.io', 'RoleBinding', 'ebs-csi-leases-rolebinding')]]
    lock = json.loads((ROOT / 'gitops/platform/ebs-csi/images.lock.json').read_text(encoding='utf-8'))
    refs = [x.split('@')[0].rsplit(':', 1)[0] + '@' + x.split('@')[1] for x in lock['images']]
    scan = {'status': 'PASS', 'cluster_changed': False, 'database_sha256': 'd' * 64,
            'scan_time_utc': datetime.now(timezone.utc).isoformat(), 'images': [{'image': x, 'high_critical': 0} for x in refs]}
    payload = {'bootstrap': bundle, 'resources': resources, 'scan': scan, 'lock': lock, 'helper_sha256': 'e' * 64,
               'sync_source_published': True, 'unpublished_sync_paths': []}
    app = copy.deepcopy(desired)
    app['metadata'].update(uid='fixture-app', resourceVersion='10')
    app['status'] = {'sync': {'status': 'OutOfSync', 'revisions': ['2.68.1', 'c' * 40, 'c' * 40]},
                     'health': {'status': 'Missing'}, 'resources': copy.deepcopy(resources)}
    return payload, app


class SyncTests(unittest.TestCase):
    def test_cluster_tracking_accepts_destination_namespace_but_not_other_owner(self):
        item = {'group': 'rbac.authorization.k8s.io', 'kind': 'ClusterRole', 'namespace': '', 'name': 'ebs-external-attacher-role'}
        meta = {'uid': 'uid', 'resourceVersion': '1', 'annotations': {'argocd.argoproj.io/tracking-id': 'platform-ebs-csi:rbac.authorization.k8s.io/ClusterRole:kube-system/ebs-external-attacher-role'}}
        self.assertEqual(sync.owner(meta, item)['uid'], 'uid')
        meta['annotations']['argocd.argoproj.io/tracking-id'] = 'other:rbac.authorization.k8s.io/ClusterRole:kube-system/ebs-external-attacher-role'
        with self.assertRaises(ValueError): sync.owner(meta, item)
        meta['annotations']['argocd.argoproj.io/tracking-id'] = 'platform-ebs-csi:rbac.authorization.k8s.io/ClusterRole:foreign/ebs-external-attacher-role'
        with self.assertRaises(ValueError): sync.owner(meta, item)
        meta['namespace'] = 'foreign'
        meta['annotations']['argocd.argoproj.io/tracking-id'] = 'platform-ebs-csi:rbac.authorization.k8s.io/ClusterRole:kube-system/ebs-external-attacher-role'
        with self.assertRaises(ValueError): sync.owner(meta, item)

    def run_operation(self, action, payload, app, calls, **kwargs):
        def run(args, payload=None):
            calls.append(args)
            if 'jsonpath-as-json={.metadata}' in args:
                if 'ebs-csi-aws-credentials' in args:
                    return json.dumps([{'uid': 'secret-uid', 'resourceVersion': '20', 'labels': {'app.kubernetes.io/managed-by': 'nt548-ebs-csi-bootstrap'}}])
                return ''
            if 'patch' in args: return 'application/platform-ebs-csi'
            raise AssertionError(args)
        with patch.object(boot, 'operate', return_value={'status': 'BOOTSTRAP_VERIFIED'}), patch.object(boot, 'get_object', return_value=app):
            return sync.operate(action, payload, run=run, helper_sha='e' * 64, bootstrap_sha='a' * 64, **kwargs)

    def test_plan_is_dry_run_and_apply_requires_hashes(self):
        payload, app = fixture(); calls = []
        plan = self.run_operation('plan', payload, app, calls)
        self.assertEqual(plan['status'], 'WOULD_SYNC_CSI')
        self.assertFalse(plan['changed'])
        self.assertTrue(all('--dry-run=server' in x for x in calls if 'patch' in x))
        with self.assertRaises(ValueError): self.run_operation('apply', payload, app, [], expected_source='wrong', expected_state='wrong')
        calls = []
        applied = self.run_operation('apply', payload, app, calls, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(applied['status'], 'SYNC_REQUESTED')
        writes = [x for x in calls if 'patch' in x and '--dry-run=server' not in x]
        self.assertEqual(len(writes), 1)
        operation = json.loads(writes[0][writes[0].index('-p') + 1])[1]['value']
        self.assertFalse(operation['sync']['prune'])
        self.assertEqual(len(operation['sync']['resources']), 19)

    def test_unpublished_stale_scan_and_foreign_resource_fail(self):
        payload, app = fixture()
        payload['sync_source_published'] = False
        with self.assertRaises(ValueError): self.run_operation('plan', payload, app, [])
        payload, app = fixture(); payload['scan']['scan_time_utc'] = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
        with self.assertRaises(ValueError): self.run_operation('plan', payload, app, [])
        payload, app = fixture()
        def unowned(_, item):
            if item['kind'] == 'Secret': return {'uid': 'secret', 'resourceVersion': '20', 'labels': {'app.kubernetes.io/managed-by': 'nt548-ebs-csi-bootstrap'}}
            return {'uid': 'other', 'labels': {}}
        with patch.object(boot, 'operate', return_value={}), patch.object(boot, 'get_object', return_value=app), patch.object(sync, 'metadata', side_effect=unowned):
            with self.assertRaises(ValueError): sync.operate('plan', payload, run=lambda *a: '', helper_sha='e' * 64, bootstrap_sha='a' * 64)

    def test_changed_state_prevents_apply(self):
        payload, app = fixture(); plan = self.run_operation('plan', payload, app, [])
        app['metadata']['uid'] = 'different'
        with self.assertRaises(ValueError):
            self.run_operation('apply', payload, app, [], expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])

    def test_missing_or_changed_csi_secret_blocks_sync(self):
        payload, app = fixture(); plan = self.run_operation('plan', payload, app, [])
        with patch.object(boot, 'operate', return_value={}), patch.object(boot, 'get_object', return_value=app), patch.object(sync, 'metadata', return_value=None):
            with self.assertRaisesRegex(ValueError, 'Secret CSI'):
                sync.operate('plan', payload, run=lambda *a: '', helper_sha='e' * 64, bootstrap_sha='a' * 64)
        def changed_secret(_, item):
            if item['kind'] == 'Secret': return {'uid': 'secret-uid', 'resourceVersion': '21', 'labels': {'app.kubernetes.io/managed-by': 'nt548-ebs-csi-bootstrap'}}
            return None
        calls = []
        with patch.object(boot, 'operate', return_value={}), patch.object(boot, 'get_object', return_value=app), patch.object(sync, 'metadata', side_effect=changed_secret):
            with self.assertRaisesRegex(ValueError, 'Source/state khác Plan'):
                sync.operate('apply', payload, run=lambda args: calls.append(args) or '', helper_sha='e' * 64, bootstrap_sha='a' * 64,
                             expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertTrue(all('--dry-run=server' in x for x in calls if 'patch' in x))

    def test_uncertain_sync_is_not_retried(self):
        payload, app = fixture(); plan = self.run_operation('plan', payload, app, [])
        writes = []
        def runner(args, payload=None):
            if 'jsonpath-as-json={.metadata}' in args:
                if 'ebs-csi-aws-credentials' in args:
                    return json.dumps([{'uid': 'secret-uid', 'resourceVersion': '20', 'labels': {'app.kubernetes.io/managed-by': 'nt548-ebs-csi-bootstrap'}}])
                return ''
            if 'patch' in args:
                if '--dry-run=server' in args: return 'dry-run'
                writes.append(args)
                raise ValueError('timeout after possible send')
            raise AssertionError(args)
        with patch.object(boot, 'operate', return_value={}), patch.object(boot, 'get_object', return_value=app):
            result = sync.operate('apply', payload, run=runner, helper_sha='e' * 64, bootstrap_sha='a' * 64,
                                  expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN')
        self.assertEqual(len(writes), 1)

    def test_verify_runtime_and_missing_worker(self):
        def runner(args):
            if 'deployment' in args:
                return json.dumps({'metadata': {'generation': 1}, 'status': {'observedGeneration': 1, 'readyReplicas': 1, 'availableReplicas': 1}})
            if 'daemonset' in args:
                return json.dumps({'metadata': {'generation': 1}, 'status': {'observedGeneration': 1, 'desiredNumberScheduled': 2, 'numberReady': 2, 'updatedNumberScheduled': 2}})
            if 'csidriver' in args:
                return json.dumps({'metadata': {'name': 'ebs.csi.aws.com'}})
            if 'storageclass' in args:
                return json.dumps({'provisioner': 'ebs.csi.aws.com', 'reclaimPolicy': 'Retain', 'volumeBindingMode': 'WaitForFirstConsumer', 'parameters': {'encrypted': 'true', 'type': 'gp3'}})
            raise AssertionError(args)
        self.assertFalse(sync.verify_runtime(runner)['pvc_tested'])
        def broken(args):
            if 'daemonset' in args:
                return json.dumps({'metadata': {'generation': 1}, 'status': {'observedGeneration': 1, 'desiredNumberScheduled': 2, 'numberReady': 1, 'updatedNumberScheduled': 2}})
            return runner(args)
        with self.assertRaises(ValueError): sync.verify_runtime(broken)


if __name__ == '__main__': unittest.main()
