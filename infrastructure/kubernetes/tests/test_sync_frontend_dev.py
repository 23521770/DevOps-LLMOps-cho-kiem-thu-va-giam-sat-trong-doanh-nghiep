"""Kiểm guard Sync frontend bằng Kubernetes/AWS giả; không ghi cluster."""
import copy
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import sync_frontend_dev as m

HASHES = {'common': 'a' * 64, 'bootstrap': 'b' * 64, 'preview': 'c' * 64, 'helper': 'd' * 64}


def fixture(published=True):
    files = {n: (ROOT / n).read_text(encoding='utf-8').replace('\r\n', '\n') for n in m.FILES}
    cm_name = 'rag-frontend-nginx-abcdefgh12'
    cm = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': cm_name, 'namespace': 'rag-dev'},
          'data': {'nginx.conf': files[m.preview.SOURCES[3]]}}
    service = yaml.safe_load(files[m.preview.SOURCES[2]])
    service['metadata']['namespace'] = 'rag-dev'
    dep = yaml.safe_load(files[m.preview.SOURCES[1]])
    dep['metadata']['namespace'] = 'rag-dev'
    dep['spec']['template']['spec']['volumes'][0]['configMap']['name'] = cm_name
    resources = [cm, service, dep]
    now = datetime.now(timezone.utc)
    scan = {'image': {'manifest_digest': m.DIGEST, 'revision': m.REVISION, 'archive_sha256': '1' * 64},
            'report': {'CreatedAt': now.isoformat(), 'ArtifactType': 'container_image', 'Metadata': {'ImageID': m.DIGEST},
                       'Results': [{'Class': 'os-pkgs', 'Type': 'alpine', 'Vulnerabilities': []}]},
            'db': {'UpdatedAt': (now - timedelta(minutes=1)).isoformat()},
            'ecr': {'account': m.ACCOUNT, 'region': m.REGION, 'repository': m.REPOSITORY, 'digest': m.DIGEST}}
    return {'files': files, 'docs': [yaml.safe_load(files[n]) for n in m.bootstrap.BOOT], 'resources': resources,
            'revision': 'f' * 40, 'published': published, 'missing': [] if published else ['local'], 'hashes': HASHES, 'scan': scan,
            'source_sha': m.common.checksum({'files': files, 'hashes': HASHES, 'resources': resources, 'scan': scan})}


def refresh(bundle):
    bundle['source_sha'] = m.common.checksum({'files': bundle['files'], 'hashes': bundle['hashes'], 'resources': bundle['resources'], 'scan': bundle['scan']})


class Fake:
    def __init__(self, bundle):
        self.calls, self.workloads, self.fail_patch = [], {}, False
        self.bad_uid, self.rag_ready = False, True
        self.objects = {}
        for doc in bundle['docs']:
            obj = copy.deepcopy(doc)
            obj['metadata'].update(uid='uid-' + obj['metadata']['name'], resourceVersion='5')
            self.objects[obj['metadata']['name']] = obj
        self.objects[m.APP]['status'] = {'sync': {'revision': bundle['revision'], 'status': 'OutOfSync'},
            'resources': [dict(zip(('group', 'kind', 'namespace', 'name'), m.preview.key(x))) for x in bundle['resources']]}

    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args[:3] == ['get', 'namespace', 'kube-system']: return json.dumps({'metadata': {'uid': 'wrong' if self.bad_uid else m.bootstrap.UID}})
        if 'nodes' in args: return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:5] == ['-n', 'rag-dev', 'get', 'deployment', 'rag-api']:
            return json.dumps({'metadata': {'uid': 'rag-uid', 'generation': 1}, 'status': {'observedGeneration': 1, 'readyReplicas': int(self.rag_ready)}})
        if args[:5] == ['-n', 'rag-dev', 'get', 'service', 'rag-api']:
            return json.dumps({'metadata': {'uid': 'svc-uid'}, 'spec': {'type': 'ClusterIP', 'ports': [{'port': 8000}]}})
        if args[:3] == ['-n', 'argocd', 'get']:
            obj = self.objects.get(args[4]); return json.dumps(obj) if obj else ''
        if args[:3] == ['-n', 'rag-dev', 'get']:
            obj = self.workloads.get((args[3], args[4])); return json.dumps(obj) if obj else ''
        if 'patch' in args:
            if '--dry-run=server' not in args and self.fail_patch: raise OSError('timeout')
            return 'application/' + m.APP
        raise AssertionError(args)


def call(action, bundle, fake, **kwargs):
    return m.operate(action, bundle, HASHES, run=fake, **kwargs)


class SyncTests(unittest.TestCase):
    def test_ecr_read_only_checks_account_and_exact_digest(self):
        replies = [
            {'Account': m.ACCOUNT},
            {'imageDetails': [{'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageDigest': m.DIGEST}]},
        ]
        def fake_cli(args, **kwargs):
            self.assertNotIn('put-image', args)
            return type('Result', (), {'returncode': 0, 'stdout': json.dumps(replies.pop(0))})()
        with patch.object(m.subprocess, 'run', side_effect=fake_cli):
            self.assertEqual(m.check_ecr('aws', 'fixture', 'ca')['digest'], m.DIGEST)
        replies[:] = [{'Account': '000000000000'}]
        with patch.object(m.subprocess, 'run', side_effect=fake_cli):
            with self.assertRaises(ValueError): m.check_ecr('aws', 'fixture', 'ca')

    def test_initial_plan_apply_exactly_three_and_no_prune(self):
        bundle = fixture(); fake = Fake(bundle)
        plan = call('plan', bundle, fake)
        self.assertEqual(plan['status'], 'WOULD_SYNC_FRONTEND')
        self.assertEqual(len(plan['sync_resources']), 3)
        result = call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'FRONTEND_SYNC_REQUESTED')
        args = [a for a, _ in fake.calls if 'patch' in a and '--dry-run=server' not in a][0]
        operation = json.loads(args[args.index('-p') + 1])[1]['value']['sync']
        self.assertFalse(operation['prune'])
        self.assertEqual(operation['resources'], plan['sync_resources'])

    def test_unpublished_or_changed_state_block(self):
        bundle = fixture(False); fake = Fake(bundle)
        with self.assertRaises(ValueError): call('plan', bundle, fake)
        bundle = fixture(); fake = Fake(bundle); plan = call('plan', bundle, fake)
        with self.assertRaises(ValueError): call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state='0' * 64)
        self.assertFalse(any('patch' in a and '--dry-run=server' not in a for a, _ in fake.calls))

    def test_bad_scan_ecr_and_source_block(self):
        for issue in ('stale', 'finding', 'ecr', 'source'):
            bundle = fixture(); fake = Fake(bundle)
            if issue == 'stale': bundle['scan']['db']['UpdatedAt'] = '2020-01-01T00:00:00Z'
            if issue == 'finding': bundle['scan']['report']['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}]
            if issue == 'ecr': bundle['scan']['ecr']['account'] = '000000000000'
            if issue == 'source': bundle['files'][m.preview.SOURCES[3]] += '# altered\n'
            refresh(bundle)
            with self.assertRaises(ValueError): call('plan', bundle, fake)

    def test_wrong_cluster_not_ready_or_existing_object_stop(self):
        for issue in ('cluster', 'rag', 'object'):
            bundle = fixture(); fake = Fake(bundle)
            if issue == 'cluster': fake.bad_uid = True
            if issue == 'rag': fake.rag_ready = False
            if issue == 'object': fake.workloads[('Service', 'rag-frontend')] = {'kind': 'Service', 'metadata': {'annotations': {}}}
            with self.assertRaises(ValueError): call('plan', bundle, fake)

    def test_uncertain_patch_is_not_retried(self):
        bundle = fixture(); fake = Fake(bundle); plan = call('plan', bundle, fake)
        fake.fail_patch = True
        result = call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'FRONTEND_SYNC_UNCERTAIN')
        self.assertEqual(len([a for a, _ in fake.calls if 'patch' in a and '--dry-run=server' not in a]), 1)

    def test_verify_owned_ready_and_data(self):
        bundle = fixture(); fake = Fake(bundle)
        fake.objects[m.APP]['status'].update(sync={'revision': bundle['revision'], 'status': 'Synced'}, health={'status': 'Healthy'})
        for obj in bundle['resources']:
            item = copy.deepcopy(obj); group, kind, _, name = m.preview.key(item)
            item['metadata'].update(uid='uid-' + name, resourceVersion='2', annotations={'argocd.argoproj.io/tracking-id': f'{m.APP}:{group}/{kind}:rag-dev/{name}'})
            if kind == 'Deployment': item['metadata']['generation'] = 1; item['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
            fake.workloads[(kind + ('.' + group if group else ''), name)] = item
        result = call('verify', bundle, fake)
        self.assertEqual(result['status'], 'FRONTEND_DEPLOYMENT_VERIFIED')
        self.assertFalse(result['http_tested'])
        fake.workloads[('ConfigMap', 'rag-frontend-nginx-abcdefgh12')]['data']['nginx.conf'] += 'changed'
        with self.assertRaises(ValueError): call('verify', bundle, fake)


if __name__ == '__main__':
    unittest.main()
