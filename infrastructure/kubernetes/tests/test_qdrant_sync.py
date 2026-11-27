"""Plan/Sync Qdrant chỉ dùng fixture, không gọi AWS hay cluster."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_qdrant_sync as m
from test_qdrant_bootstrap import fixture as bootstrap_fixture


def fixture():
    bundle = bootstrap_fixture()
    resources = [{'group': g, 'kind': k, 'namespace': 'rag-dev', 'name': n} for g, k, n in [
        ('', 'ServiceAccount', 'qdrant'), ('', 'ConfigMap', 'qdrant'), ('', 'Service', 'qdrant'), ('', 'Service', 'qdrant-headless'), ('apps', 'StatefulSet', 'qdrant'), ('networking.k8s.io', 'NetworkPolicy', 'qdrant-allow-rag')]]
    contract = json.loads((ROOT / 'gitops/platform/qdrant/chart-source.json').read_text())
    scan = {'account': m.ACCOUNT, 'digest': m.DIGEST, 'completed_at': datetime.now(timezone.utc).isoformat(), 'high': 0, 'critical': 0}
    trivy = {'image_id': 'sha256:' + 'a' * 64, 'created_at': datetime.now(timezone.utc).isoformat(), 'high_critical': 0, 'report_sha256': 'b' * 64}
    payload = {'bootstrap': bundle, 'resources': resources, 'contract': contract, 'scan': scan, 'trivy': trivy,
               'sync_published': True, 'missing': [], 'helper_sha': 'e' * 64, 'sync_source_sha': 'f' * 64}
    app = copy.deepcopy(bundle['docs'][1]); app['metadata'].update(uid='app', resourceVersion='10')
    app['status'] = {'sync': {'status': 'OutOfSync', 'revisions': ['1.20.1', bundle['revision'], bundle['revision']]}, 'health': {'status': 'Missing'}, 'resources': copy.deepcopy(resources)}
    return payload, app


class Fake:
    def __init__(self): self.calls = []; self.fail_write = False
    def __call__(self, args, payload=None):
        self.calls.append(args)
        if 'platform-ebs-csi' in args: return json.dumps({'metadata': {'uid': 'csi'}, 'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}})
        if 'storageclass' in args: return json.dumps({'metadata': {'uid': 'sc', 'resourceVersion': '1'}, 'provisioner': 'ebs.csi.aws.com', 'reclaimPolicy': 'Retain', 'volumeBindingMode': 'WaitForFirstConsumer', 'parameters': {'encrypted': 'true', 'type': 'gp3'}})
        if 'pvc' in args: return ''
        if 'patch' in args:
            if self.fail_write and '--dry-run=server' not in args: raise ValueError('timeout')
            return 'application/qdrant-dev'
        raise AssertionError(args)


def operate(action, payload, app, runner, **kwargs):
    with patch.object(m.common, 'get_object', return_value=app), patch.object(m, 'metadata', return_value=None):
        return m.operate(action, payload, run=runner, helper_sha='e' * 64, bootstrap_sha='c' * 64, common_sha='d' * 64, **kwargs)


class QdrantSyncTests(unittest.TestCase):
    def test_plan_and_apply_only_argo_operation(self):
        payload, app = fixture(); runner = Fake()
        plan = operate('plan', payload, app, runner)
        self.assertEqual(plan['status'], 'WOULD_SYNC_QDRANT')
        self.assertEqual(plan['pvc_size_gib'], 5)
        self.assertFalse(plan['prune'])
        self.assertTrue(all('--dry-run=server' in x for x in runner.calls if 'patch' in x))
        result = operate('apply', payload, app, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUESTED')
        writes = [x for x in runner.calls if 'patch' in x and '--dry-run=server' not in x]
        self.assertEqual(len(writes), 1)
        self.assertFalse(json.loads(writes[0][writes[0].index('-p') + 1])[1]['value']['sync']['prune'])

    def test_missing_source_wrong_state_and_uncertain_do_not_retry(self):
        payload, app = fixture(); runner = Fake(); plan = operate('plan', payload, app, runner)
        payload['sync_published'] = False
        with self.assertRaisesRegex(ValueError, 'chưa khớp main'): operate('plan', payload, app, runner)
        payload['sync_published'] = True
        with self.assertRaisesRegex(ValueError, 'khác Plan'):
            operate('apply', payload, app, runner, expected_source=plan['source_sha256'], expected_state='bad')
        runner.fail_write = True
        result = operate('apply', payload, app, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN')
        self.assertEqual(len([x for x in runner.calls if 'patch' in x and '--dry-run=server' not in x]), 1)

    def test_different_runtime_image_is_blocked_even_if_scan_passes(self):
        payload, app = fixture(); payload['contract']['image_tag'] = 'example/other@' + m.DIGEST
        runner = Fake()
        with self.assertRaisesRegex(ValueError, 'Contract image'):
            operate('plan', payload, app, runner)
        self.assertEqual(runner.calls, [])

    def test_scan_requires_fresh_exact_digest_and_no_high(self):
        report = {'imageId': {'imageDigest': m.DIGEST}, 'imageScanStatus': {'status': 'COMPLETE'}, 'imageScanFindings': {'imageScanCompletedAt': datetime.now(timezone.utc).isoformat(), 'findingSeverityCounts': {}}}
        self.assertEqual(m.check_scan(m.ACCOUNT, report)['high'], 0)
        for change in ('account', 'digest', 'critical', 'old', 'incomplete'):
            case = copy.deepcopy(report); account = m.ACCOUNT
            if change == 'account': account = '000000000000'
            if change == 'digest': case['imageId']['imageDigest'] = 'sha256:bad'
            if change == 'critical': case['imageScanFindings']['findingSeverityCounts'] = {'CRITICAL': 1}
            if change == 'old': case['imageScanFindings']['imageScanCompletedAt'] = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
            if change == 'incomplete': case['imageScanStatus']['status'] = 'FAILED'
            with self.subTest(change=change), self.assertRaises(ValueError): m.check_scan(account, case)

    def test_trivy_report_is_bound_to_registry_manifest_config(self):
        image_id = 'sha256:' + 'a' * 64
        manifest = json.dumps({'config': {'digest': image_id}}, separators=(',', ':'))
        digest = 'sha256:' + hashlib.sha256(manifest.encode()).hexdigest()
        registry = {'images': [{'imageId': {'imageDigest': digest}, 'imageManifest': manifest}]}
        report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'Metadata': {'ImageID': image_id}, 'CreatedAt': datetime.now(timezone.utc).isoformat(), 'Results': [{'Vulnerabilities': []}]}
        with patch.object(m, 'DIGEST', digest):
            self.assertEqual(m.check_trivy(report, registry)['image_id'], image_id)
            bad = copy.deepcopy(report); bad['Metadata']['ImageID'] = 'sha256:' + 'b' * 64
            with self.assertRaises(ValueError): m.check_trivy(bad, registry)
            bad = copy.deepcopy(report); bad['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}]
            with self.assertRaises(ValueError): m.check_trivy(bad, registry)
            bad = copy.deepcopy(report); bad['Results'] = []
            with self.assertRaises(ValueError): m.check_trivy(bad, registry)
            bad = copy.deepcopy(report); bad['CreatedAt'] = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
            with self.assertRaises(ValueError): m.check_trivy(bad, registry)
            bad = copy.deepcopy(registry); bad['images'][0]['imageManifest'] += ' '
            with self.assertRaises(ValueError): m.check_trivy(report, bad)

    def test_owner_must_be_exact_argo_tracking(self):
        item = {'group': 'apps', 'kind': 'StatefulSet', 'name': 'qdrant', 'namespace': 'rag-dev'}
        meta = {'uid': '1', 'resourceVersion': '2', 'annotations': {'argocd.argoproj.io/tracking-id': 'qdrant-dev:apps/StatefulSet:rag-dev/qdrant'}}
        self.assertEqual(m.owner(meta, item)['uid'], '1')
        meta['annotations']['argocd.argoproj.io/tracking-id'] = 'other:apps/StatefulSet:rag-dev/qdrant'
        with self.assertRaises(ValueError): m.owner(meta, item)

    def test_verify_requires_ready_current_workload_and_bound_claim(self):
        payload, app = fixture()
        app['status']['sync']['status'] = 'Synced'; app['status']['health']['status'] = 'Healthy'
        runner = Fake()
        def run(args, payload_arg=None):
            if 'pvc' in args: return json.dumps({'spec': {'storageClassName': 'nt548-ebs-gp3-retain'}, 'status': {'phase': 'Bound'}})
            if 'statefulset' in args: return json.dumps({'metadata': {'generation': 2}, 'status': {'observedGeneration': 2, 'readyReplicas': 1, 'updatedReplicas': 1}, 'spec': {'template': {'spec': {'containers': [{'image': payload['contract']['image_tag']}]}}}})
            return runner(args, payload_arg)
        def metadata(_, item):
            return {'uid': item['name'], 'resourceVersion': '1', 'annotations': {'argocd.argoproj.io/tracking-id': 'qdrant-dev:' + item['group'] + '/' + item['kind'] + ':rag-dev/' + item['name']}}
        with patch.object(m.common, 'get_object', return_value=app), patch.object(m, 'metadata', side_effect=metadata):
            result = m.operate('verify', payload, run=run, helper_sha='e' * 64, bootstrap_sha='c' * 64, common_sha='d' * 64)
        self.assertEqual(result['status'], 'QDRANT_RUNTIME_VERIFIED')
        self.assertFalse(result['kb_restored'])
        self.assertFalse(result['rag_tested'])


if __name__ == '__main__': unittest.main()
