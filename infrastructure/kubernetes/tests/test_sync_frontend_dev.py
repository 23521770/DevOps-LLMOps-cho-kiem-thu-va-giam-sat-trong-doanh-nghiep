"""Kiểm guard Sync frontend bằng Kubernetes/AWS giả; không ghi cluster."""
import copy
from datetime import datetime, timezone, timedelta
import hashlib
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
    report = {'SchemaVersion': 2, 'CreatedAt': now.isoformat(), 'ArtifactType': 'container_image',
              'Metadata': {'ImageID': 'sha256:' + '2' * 64, 'OS': {'Family': 'alpine'}},
              'Results': [{'Class': 'os-pkgs', 'Type': 'alpine', 'Packages': [{'Name': 'fixture'}], 'Vulnerabilities': []}]}
    db = {'Version': '0.76.2', 'VulnerabilityDB': {'UpdatedAt': (now - timedelta(minutes=1)).isoformat()}}
    plan = {'schema_version': 1, 'inputs': {'candidate': m.REVISION, 'main': 'e' * 40},
            'binding': {'repository': m.preview.IMAGE.split('@')[0], 'tag': 'frontend-' + m.REVISION[:12],
                'source': {'candidate_commit': m.REVISION},
                'artifact': {'source_commit': m.REVISION, 'config_digest': report['Metadata']['ImageID'], 'high_critical': 0},
                'oci': {'oci_manifest_digest': m.DIGEST, 'oci_config_digest': 'sha256:' + '3' * 64}}}
    scan = {'publication': {'state': 'verified', 'plan': plan}, 'report': json.dumps(report), 'db': json.dumps(db),
            'ecr': {'account': m.ACCOUNT, 'region': m.REGION, 'repository': m.REPOSITORY, 'digest': m.DIGEST,
                    'config_digest': plan['binding']['oci']['oci_config_digest']}}
    bind_scan(scan)
    return {'files': files, 'docs': [yaml.safe_load(files[n]) for n in m.bootstrap.BOOT], 'resources': resources,
            'revision': 'f' * 40, 'published': published, 'missing': [] if published else ['local'], 'hashes': HASHES, 'scan': scan,
            'source_sha': m.common.checksum({'files': files, 'hashes': HASHES, 'resources': resources, 'scan': scan})}


def refresh(bundle):
    bundle['source_sha'] = m.common.checksum({'files': bundle['files'], 'hashes': bundle['hashes'], 'resources': bundle['resources'], 'scan': bundle['scan']})


def bind_scan(scan):
    artifact = scan['publication']['plan']['binding']['artifact']
    artifact.update(report_sha256='sha256:' + hashlib.sha256(scan['report'].encode()).hexdigest(),
                    db_metadata_sha256='sha256:' + hashlib.sha256(scan['db'].encode()).hexdigest(),
                    scanned_at=json.loads(scan['report'])['CreatedAt'],
                    db_updated_at=json.loads(scan['db'])['VulnerabilityDB']['UpdatedAt'])
    scan['publication']['plan_sha256'] = hashlib.sha256(json.dumps(scan['publication']['plan'], sort_keys=True,
        separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def install_workloads(fake, bundle, image=None, defaults=False):
    for obj in bundle['resources']:
        item = copy.deepcopy(obj)
        group, kind, _, name = m.preview.key(item)
        item['metadata'].update(uid='uid-' + name, resourceVersion='2',
            annotations={'argocd.argoproj.io/tracking-id': f'{m.APP}:{group}/{kind}:rag-dev/{name}'})
        if kind == 'Deployment':
            item['metadata']['generation'] = 1
            item['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
            spec = item['spec']
            spec['template']['spec']['containers'][0]['image'] = image or m.preview.IMAGE
            if defaults:
                spec.update(progressDeadlineSeconds=600, strategy={'type': 'RollingUpdate',
                    'rollingUpdate': {'maxSurge': '25%', 'maxUnavailable': '25%'}})
                spec['template']['metadata']['creationTimestamp'] = None
                pod = spec['template']['spec']
                pod.update(dnsPolicy='ClusterFirst', restartPolicy='Always', schedulerName='default-scheduler', terminationGracePeriodSeconds=30)
                container = pod['containers'][0]
                container.update(terminationMessagePath='/dev/termination-log', terminationMessagePolicy='File')
                for probe in ('readinessProbe', 'livenessProbe'):
                    container[probe].update(failureThreshold=3, successThreshold=1, timeoutSeconds=1)
                    container[probe]['httpGet']['scheme'] = 'HTTP'
                pod['volumes'][0]['configMap']['defaultMode'] = 420
        fake.workloads[(kind + ('.' + group if group else ''), name)] = item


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


def call(action, bundle, fake, trusted_publication=None, **kwargs):
    with patch.object(m, 'PUBLICATION_PLAN_SHA', trusted_publication or bundle['scan']['publication']['plan_sha256']):
        return m.operate(action, bundle, HASHES, run=fake, **kwargs)


class SyncTests(unittest.TestCase):
    def test_ecr_multiple_tags_accepts_only_identical_manifest_records(self):
        manifest = json.dumps({'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json',
                              'config': {'digest': 'sha256:' + '3' * 64}})
        digest = 'sha256:' + hashlib.sha256(manifest.encode()).hexdigest()
        first = {'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY,
                 'imageId': {'imageDigest': digest, 'imageTag': 'frontend-old'},
                 'imageManifest': manifest, 'imageManifestMediaType': 'application/vnd.oci.image.manifest.v1+json'}
        second = copy.deepcopy(first)
        second['imageId']['imageTag'] = 'frontend-new'
        cases = [({'images': [first, second]}, True), ({'images': []}, False),
                 ({'images': [first, second], 'failures': [{'failureCode': 'ImageNotFound'}]}, False)]
        for field, value in (('registryId', '000000000000'), ('repositoryName', 'other'),
                             ('imageManifest', '{"tampered":true}'),
                             ('imageManifestMediaType', 'application/vnd.docker.distribution.manifest.v2+json'),
                             ('imageId', {'imageDigest': 'sha256:' + '0' * 64})):
            bad = copy.deepcopy(second)
            bad[field] = value
            cases.append(({'images': [first, bad]}, False))
        for response, accepted in cases:
            replies = [{'Account': m.ACCOUNT},
                       {'imageDetails': [{'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageDigest': digest}]},
                       response]
            def fake_cli(args, **kwargs):
                self.assertTrue(any(command in args for command in ('get-caller-identity', 'describe-images', 'batch-get-image')))
                self.assertIn('--ca-bundle', args)
                return type('Result', (), {'returncode': 0, 'stdout': json.dumps(replies.pop(0))})()
            with self.subTest(accepted=accepted, response=response), patch.object(m, 'DIGEST', digest), \
                 patch.object(m.subprocess, 'run', side_effect=fake_cli):
                if accepted:
                    self.assertEqual(m.check_ecr('aws', 'fixture', 'ca')['config_digest'], 'sha256:' + '3' * 64)
                else:
                    with self.assertRaises(ValueError):
                        m.check_ecr('aws', 'fixture', 'ca')

    def test_ecr_read_only_checks_account_and_exact_digest(self):
        manifest = json.dumps({'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json',
                              'config': {'digest': 'sha256:' + '3' * 64}})
        digest = 'sha256:' + hashlib.sha256(manifest.encode()).hexdigest()
        replies = [
            {'Account': m.ACCOUNT},
            {'imageDetails': [{'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageDigest': digest}]},
            {'images': [{'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageId': {'imageDigest': digest},
                         'imageManifest': manifest, 'imageManifestMediaType': 'application/vnd.oci.image.manifest.v1+json'}]},
        ]
        def fake_cli(args, **kwargs):
            self.assertNotIn('put-image', args)
            return type('Result', (), {'returncode': 0, 'stdout': json.dumps(replies.pop(0))})()
        with patch.object(m, 'DIGEST', digest), patch.object(m.subprocess, 'run', side_effect=fake_cli):
            self.assertEqual(m.check_ecr('aws', 'fixture', 'ca')['digest'], digest)
        replies[:] = [
            {'Account': m.ACCOUNT},
            {'imageDetails': [{'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageDigest': digest}]},
            {'images': [{'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageId': {'imageDigest': digest},
                         'imageManifest': manifest, 'imageManifestMediaType': 'application/vnd.oci.image.manifest.v1+json'}]},
        ]
        def windows_cli(args, **kwargs):
            self.assertEqual(args[args.index('--ca-bundle') + 1], 'C:\\public\\ca.pem')
            self.assertNotIn('--no-verify-ssl', args)
            return fake_cli(args, **kwargs)
        with patch.object(m, 'DIGEST', digest), patch.object(m.subprocess, 'check_output', return_value='C:\\public\\ca.pem\n') as convert, \
             patch.object(m.subprocess, 'run', side_effect=windows_cli):
            m.check_ecr('/mnt/c/aws.exe', 'fixture', Path('/mnt/c/public/ca.pem'))
            convert.assert_called_once_with(['wslpath', '-w', '/mnt/c/public/ca.pem'], text=True, timeout=10)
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
            if issue == 'stale':
                db = json.loads(bundle['scan']['db']); db['VulnerabilityDB']['UpdatedAt'] = '2020-01-01T00:00:00Z'
                bundle['scan']['db'] = json.dumps(db); bind_scan(bundle['scan'])
            if issue == 'finding':
                report = json.loads(bundle['scan']['report']); report['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}]
                bundle['scan']['report'] = json.dumps(report); bind_scan(bundle['scan'])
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
        install_workloads(fake, bundle, defaults=True)
        result = call('verify', bundle, fake)
        self.assertEqual(result['status'], 'FRONTEND_DEPLOYMENT_VERIFIED')
        self.assertFalse(result['http_tested'])
        fake.workloads[('ConfigMap', 'rag-frontend-nginx-abcdefgh12')]['data']['nginx.conf'] += 'changed'
        with self.assertRaises(ValueError): call('verify', bundle, fake)

    def test_image_update_only_syncs_deployment_through_argo(self):
        bundle = fixture(); fake = Fake(bundle)
        install_workloads(fake, bundle, m.PREVIOUS_IMAGE, defaults=True)
        plan = call('plan', bundle, fake)
        self.assertEqual(plan['status'], 'WOULD_UPDATE_FRONTEND_IMAGE')
        self.assertEqual(plan['previous_image'], m.PREVIOUS_IMAGE)
        self.assertEqual(plan['sync_resources'], [{'group': 'apps', 'kind': 'Deployment', 'namespace': 'rag-dev', 'name': 'rag-frontend'}])
        call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        patches = [a for a, _ in fake.calls if 'patch' in a and '--dry-run=server' not in a]
        self.assertEqual(len(patches), 1)
        self.assertEqual(patches[0][:5], ['-n', 'argocd', 'patch', 'application', m.APP])
        operation = json.loads(patches[0][patches[0].index('-p') + 1])[1]['value']['sync']
        self.assertFalse(operation['prune'])
        self.assertEqual(operation['resources'], plan['sync_resources'])

    def test_image_update_rejects_drift_or_unhealthy_baseline(self):
        for issue in ('image', 'command', 'secret', 'resources', 'replicas', 'config', 'public', 'not-ready', 'strategy', 'owner', 'deleting'):
            with self.subTest(issue=issue):
                bundle = fixture(); fake = Fake(bundle)
                install_workloads(fake, bundle, m.PREVIOUS_IMAGE, defaults=True)
                dep = fake.workloads[('Deployment.apps', 'rag-frontend')]
                container = dep['spec']['template']['spec']['containers'][0]
                if issue == 'image': container['image'] = 'unreviewed/image:latest'
                if issue == 'command': container['command'] = ['sh']
                if issue == 'secret': container['envFrom'] = [{'secretRef': {'name': 'unexpected'}}]
                if issue == 'resources': container['resources']['limits']['memory'] = '1Gi'
                if issue == 'replicas': dep['spec']['replicas'] = 2
                if issue == 'config': fake.workloads[('ConfigMap', 'rag-frontend-nginx-abcdefgh12')]['data']['nginx.conf'] += '# changed'
                if issue == 'public': fake.workloads[('Service', 'rag-frontend')]['spec']['type'] = 'NodePort'
                if issue == 'not-ready': dep['status']['readyReplicas'] = 0
                if issue == 'strategy': dep['spec']['strategy'] = {'type': 'Recreate'}
                if issue == 'owner': dep['metadata']['ownerReferences'] = [{'uid': 'another-controller'}]
                if issue == 'deleting': dep['metadata']['deletionTimestamp'] = '2026-12-02T00:00:00Z'
                with self.assertRaises(ValueError): call('plan', bundle, fake)
                self.assertFalse(any('patch' in a for a, _ in fake.calls))

    def test_current_image_is_noop_and_changed_resource_version_blocks_apply(self):
        bundle = fixture(); fake = Fake(bundle)
        install_workloads(fake, bundle, defaults=True)
        fake.objects[m.APP]['status'].update(sync={'revision': bundle['revision'], 'status': 'Synced'}, health={'status': 'Healthy'})
        self.assertEqual(call('apply', bundle, fake)['status'], 'FRONTEND_ALREADY_CURRENT')
        self.assertFalse(any('patch' in a for a, _ in fake.calls))
        fake.workloads[('Deployment.apps', 'rag-frontend')]['spec']['template']['spec']['containers'][0]['image'] = m.PREVIOUS_IMAGE
        plan = call('plan', bundle, fake)
        fake.workloads[('Deployment.apps', 'rag-frontend')]['metadata']['resourceVersion'] = 'changed'
        with self.assertRaises(ValueError):
            call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertFalse(any('patch' in a and '--dry-run=server' not in a for a, _ in fake.calls))

    def test_publication_pin_and_exact_report_bytes_are_required(self):
        for issue in ('bytes', 'state', 'hash', 'empty-inventory', 'wrong-config'):
            with self.subTest(issue=issue):
                bundle = fixture(); fake = Fake(bundle)
                trusted = bundle['scan']['publication']['plan_sha256']
                if issue == 'bytes': bundle['scan']['report'] += '\n'
                if issue == 'state': bundle['scan']['publication']['state'] = 'ready'
                if issue == 'hash':
                    bundle['scan']['publication']['plan']['inputs']['main'] = '0' * 40
                    bind_scan(bundle['scan'])
                if issue in ('empty-inventory', 'wrong-config'):
                    report = json.loads(bundle['scan']['report'])
                    if issue == 'empty-inventory': report['Results'][0]['Packages'] = []
                    else: report['Metadata']['ImageID'] = 'sha256:' + '9' * 64
                    bundle['scan']['report'] = json.dumps(report); bind_scan(bundle['scan'])
                    trusted = bundle['scan']['publication']['plan_sha256']
                refresh(bundle)
                with self.assertRaises(ValueError): call('plan', bundle, fake, trusted_publication=trusted)


if __name__ == '__main__':
    unittest.main()
