"""Thử Sync/Verify bằng API giả; fixture YAML là render chart pin 2.2.21 + access Git."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import yaml
from test_reloader_bootstrap import bundle as bootstrap_bundle, FakeKube as BootstrapKube, ROOT
import manage_reloader_sync as sync
import preview_reloader_chart as preview
from test_reloader_image import packet as scan_packet


def fixture():
    root = ROOT / 'infrastructure/kubernetes/tests/fixtures/reloader-2.2.21.yaml'
    return list(yaml.safe_load_all(root.read_text()))


def bundle():
    packet, _ = scan_packet()
    return {'bootstrap': bootstrap_bundle(), 'files': {name: (ROOT / name).read_text().replace('\r\n', '\n') for name in sync.EXTRA},
            'hashes': sync.hashes(), 'resources': fixture(), 'scan': packet, 'published': True, 'missing': []}


class FakeKube(BootstrapKube):
    def __init__(self, source):
        super().__init__(); self.workloads = {}; self.syncs = []; self.rbac_failure = False
        self.counter = 0; self.app_race = False; self.metadata_foreign = False
        self.replica_owner_uid = 'uid-Deployment'; self.bad_runtime_metadata = False
        for name in preview.BOOT:
            obj = yaml.safe_load(source['bootstrap']['files'][name])
            obj['metadata'].update(uid='fixture-' + obj['kind'], resourceVersion='10')
            self.objects[obj['kind'] + '/' + obj['metadata']['name']] = obj
        self.app = self.objects['Application/' + preview.APP]
        self.app['status'] = {'sync': {'revisions': ['2.2.21', 'a' * 40, 'a' * 40], 'status': 'OutOfSync'},
                              'health': {'status': 'Missing'}, 'resources': [sync.resource(x) for x in source['resources']]}

    def make_ready(self, source):
        self.app['status']['sync']['status'] = 'Synced'; self.app['status']['health']['status'] = 'Healthy'
        for item in source['resources']:
            obj = copy.deepcopy(item); r = sync.resource(obj)
            obj['metadata'].update(uid='uid-' + obj['kind'], resourceVersion='20', generation=1)
            obj['metadata'].setdefault('annotations', {})['argocd.argoproj.io/tracking-id'] = preview.APP + ':' + r['group'] + '/' + r['kind'] + ':' + r['namespace'] + '/' + r['name']
            if obj['kind'] == 'Deployment': obj['status'] = {'observedGeneration': 1, 'replicas': 1, 'readyReplicas': 1, 'availableReplicas': 1, 'updatedReplicas': 1}
            self.workloads[(r['kind'], r['name'])] = obj

    def __call__(self, args, payload=None):
        if args[:5] == ['-n', 'argocd', 'get', 'Application', preview.APP]:
            self.counter += 1
            if self.app_race and self.counter >= 3: self.app['metadata']['uid'] = 'raced'
        if args[:3] == ['-n', 'rag-dev', 'get']:
            self.calls.append((args, payload))
            if args[3] == 'pods':
                dep = self.workloads[('Deployment', preview.NAME)]
                return json.dumps({'items': [{'metadata': {'name': 'controller-pod', 'ownerReferences': [{'apiVersion': 'apps/v1', 'kind': 'ReplicaSet', 'name': preview.NAME + '-fixture', 'uid': 'uid-rs', 'controller': True}]}, 'spec': dep['spec']['template']['spec'],
                    'status': {'phase': 'Running', 'containerStatuses': [{'ready': True, 'imageID': preview.IMAGE}]}}]})
            if args[3] == 'replicaset.apps':
                return json.dumps({'metadata': {'uid': 'uid-rs', 'ownerReferences': [{'apiVersion': 'apps/v1', 'kind': 'Deployment', 'name': preview.NAME, 'uid': self.replica_owner_uid, 'controller': True}]}})
            if args[3:5] == ['configmap', 'reloader-meta-info']:
                if args[-1] == 'name': return 'configmap/old' if self.metadata_foreign else ''
                options = {'autoReloadAll': self.bad_runtime_metadata, 'reloadStrategy': 'annotations', 'reloadOnCreate': False, 'reloadOnDelete': False, 'syncAfterRestart': False, 'enableHA': False, 'enableCSIIntegration': False, 'resourcesToIgnore': ['configmaps'], 'workloadTypesToIgnore': ['jobs', 'cronjobs'], 'enablePProf': False}
                return json.dumps({'metadata': {'name': 'reloader-meta-info', 'namespace': 'rag-dev', 'labels': {'reloader.stakater.com/meta-info': 'reloader'}}, 'data': {'deploymentInfo': json.dumps({'name': preview.NAME, 'namespace': 'rag-dev'}), 'buildInfo': json.dumps({'releaseVersion': 'v1.4.25'}), 'reloaderOptions': json.dumps(options)}})
            obj = self.workloads.get((args[3].split('.')[0], args[4]))
            return json.dumps(obj) if obj else ''
        if args[:3] == ['-n', 'argocd', 'patch']:
            patch_value = json.loads(args[args.index('-p') + 1])
            self.assert_patch(patch_value)
            if '--dry-run=server' not in args: self.syncs.append(patch_value)
            return 'application/' + preview.APP
        return super().__call__(args, payload)

    @staticmethod
    def assert_patch(value):
        assert value[0] == {'op': 'test', 'path': '/metadata/resourceVersion', 'value': '10'}
        operation = value[1]['value']['sync']
        assert value[1]['path'] == '/operation' and len(operation['resources']) == 5
        assert operation['prune'] is False and operation['syncStrategy'] == {'apply': {}}
        assert operation['revisions'] == ['2.2.21', 'a' * 40, 'a' * 40]

    def can(self, args):
        if self.rbac_failure: return True
        assert '--as-group=system:serviceaccounts:rag-dev' in args
        if '--all-namespaces' in args or '--subresource=token' in args: return False
        ns = args[args.index('-n') + 1]
        if ns != 'rag-dev': return False
        return (args[0], args[1]) in {('get', 'secrets'), ('list', 'secrets'), ('watch', 'secrets'),
            ('patch', 'deployments.apps/rag-api'), ('update', 'deployments.apps/rag-api'), ('get', 'configmaps/reloader-meta-info')}


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.bundle = bundle(); self.kube = FakeKube(self.bundle)
        self.gate = patch.object(sync.image, 'validate', return_value={'status': 'fixture-scan-verified'}); self.gate.start(); self.addCleanup(self.gate.stop)

    def run_action(self, action, plan=None):
        return sync.operate(action, self.bundle, self.bundle['hashes'], self.kube, self.kube.can,
            expected_source=(plan or {}).get('source_sha256', ''), expected_state=(plan or {}).get('cluster_state_sha256', ''), wait_seconds=0)

    def test_plan_readonly_exact_five_then_apply_once(self):
        plan = self.run_action('plan')
        self.assertEqual(plan['status'], 'WOULD_CREATE_RELOADER'); self.assertFalse(plan['changed'])
        self.assertEqual(len(plan['resources']), 5); self.assertEqual(self.kube.syncs, [])
        result = self.run_action('apply', plan)
        self.assertEqual(result['status'], 'RELOADER_SYNC_REQUESTED'); self.assertEqual(len(self.kube.syncs), 1)
        self.assertFalse(result['secret_value_read'] or result['bedrock_called'])

    def test_no_apply_without_review_or_draft_publication(self):
        with self.assertRaises(ValueError): self.run_action('apply')
        self.bundle['published'] = False; self.bundle['missing'] = [sync.EXTRA[0]]
        self.assertFalse(self.run_action('plan')['published'])
        for action in ('apply', 'verify'):
            with self.subTest(action=action), self.assertRaises(ValueError): self.run_action(action)
        self.assertEqual(self.kube.syncs, [])

    def test_wrong_cluster_source_inventory_revision_operation_block(self):
        scenarios = [lambda: setattr(self.kube, 'cluster', 'other'), lambda: self.kube.app['status']['resources'].pop(),
                     lambda: self.kube.app['status']['sync'].update(revisions=['other']), lambda: self.kube.app.update(operation={'sync': {}}),
                     lambda: self.bundle['files'].__setitem__(sync.EXTRA[0], 'tampered')]
        for change in scenarios:
            self.bundle = bundle(); self.kube = FakeKube(self.bundle); change()
            with self.subTest(change=change), self.assertRaises(ValueError): self.run_action('plan')
            self.assertEqual(self.kube.syncs, [])

    def test_foreign_owner_and_partial_sync_not_taken_over(self):
        self.kube.make_ready(self.bundle)
        obj = self.kube.workloads[('Role', preview.NAME)]
        obj['metadata']['annotations']['argocd.argoproj.io/tracking-id'] = 'foreign'
        with self.assertRaises(ValueError): self.run_action('plan')
        self.kube = FakeKube(self.bundle); self.kube.metadata_foreign = True
        with self.assertRaises(ValueError): self.run_action('plan')
        self.kube.make_ready(self.bundle); self.kube.workloads.pop(('Role', preview.NAME))
        with self.assertRaises(ValueError): self.run_action('apply', {})
        self.assertEqual(self.kube.syncs, [])

    def test_stale_state_and_application_race_block_before_operation(self):
        plan = self.run_action('plan'); self.kube.app['metadata']['uid'] = 'new'
        with self.assertRaises(ValueError): self.run_action('apply', plan)
        self.kube = FakeKube(self.bundle); self.kube.app_race = True
        with self.assertRaises(ValueError): self.run_action('plan')
        self.assertEqual(self.kube.syncs, [])

    def test_verify_runtime_rbac_and_rerun_noop(self):
        self.kube.make_ready(self.bundle)
        result = self.run_action('verify')
        self.assertEqual(result['status'], 'RELOADER_SYNC_VERIFIED'); self.assertEqual(result['rbac_impersonation_checks'], 17)
        plan = self.run_action('plan'); self.assertFalse(self.run_action('apply', plan)['changed'])
        self.assertEqual(self.kube.syncs, [])

    def test_verify_rejects_not_ready_drift_and_broad_rbac(self):
        for scenario in ('not-ready', 'privileged', 'sidecar', 'rbac'):
            self.kube = FakeKube(self.bundle); self.kube.make_ready(self.bundle)
            dep = self.kube.workloads[('Deployment', preview.NAME)]
            if scenario == 'not-ready': dep['status']['readyReplicas'] = 0
            if scenario == 'privileged': dep['spec']['template']['spec']['containers'][0]['securityContext']['privileged'] = True
            if scenario == 'sidecar': dep['spec']['template']['spec']['containers'].append({'name': 'other'})
            if scenario == 'rbac': self.kube.rbac_failure = True
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): self.run_action('verify')

    def test_known_api_defaults_allowed_but_unexpected_field_rejected(self):
        desired = fixture()[1]; actual = copy.deepcopy(desired)
        actual['spec']['progressDeadlineSeconds'] = 600
        actual['spec']['strategy'] = {'type': 'RollingUpdate', 'rollingUpdate': {'maxSurge': '25%', 'maxUnavailable': '25%'}}
        pod = actual['spec']['template']['spec']; pod['serviceAccount'] = preview.NAME; pod['dnsPolicy'] = 'ClusterFirst'
        c = pod['containers'][0]; c['ports'][0]['protocol'] = 'TCP'
        c['env'][2]['valueFrom']['fieldRef']['apiVersion'] = 'v1'; c['readinessProbe']['httpGet']['scheme'] = 'HTTP'
        sync.normalized(actual, desired)
        pod['hostNetwork'] = True
        with self.assertRaises(ValueError): sync.normalized(actual, desired)

    def test_failed_verify_does_not_resend_and_uncertain_apply_is_explicit(self):
        self.kube.app['status']['operationState'] = {'phase': 'Failed'}
        with self.assertRaises(ValueError): self.run_action('verify')
        self.assertEqual(self.kube.syncs, [])
        self.kube.app['status'].pop('operationState')
        plan = self.run_action('plan')
        original = self.kube
        def run(args, payload=None):
            if 'patch' in args and '--dry-run=server' not in args: raise OSError('fixture timeout')
            return original(args, payload)
        result = sync.operate('apply', self.bundle, self.bundle['hashes'], run, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN'); self.assertTrue(result['sync_requested'])

    def test_network_policy_omitted_empty_ingress_is_same_deny_all(self):
        desired = fixture()[4]; actual = copy.deepcopy(desired)
        actual['spec'].pop('ingress')
        self.assertEqual(sync.normalized(actual, desired)['spec']['ingress'], [])
        # Cả luồng Verify cũng phải đạt mà không thay policy/Sync lại.
        self.kube.make_ready(self.bundle)
        self.kube.workloads[('NetworkPolicy', preview.NAME + '-api-only')]['spec'].pop('ingress')
        self.assertEqual(self.run_action('verify')['status'], 'RELOADER_SYNC_VERIFIED')
        self.assertEqual(self.kube.syncs, [])

    def test_network_policy_widened_ingress_or_missing_isolation_still_blocked(self):
        desired = fixture()[4]
        for scenario in ('allow-all', 'null', 'no-ingress-type', 'extra-egress'):
            actual = copy.deepcopy(desired)
            if scenario == 'allow-all': actual['spec']['ingress'] = [{}]
            if scenario == 'null': actual['spec']['ingress'] = None
            if scenario == 'no-ingress-type': actual['spec'].pop('ingress'); actual['spec']['policyTypes'] = ['Egress']
            if scenario == 'extra-egress': actual['spec']['egress'].append({})
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): sync.normalized(actual, desired)

    def test_pod_owner_chain_and_runtime_flags_must_match(self):
        for scenario in ('foreign-replicaset', 'reload-all'):
            self.kube = FakeKube(self.bundle); self.kube.make_ready(self.bundle)
            if scenario == 'foreign-replicaset': self.kube.replica_owner_uid = 'other-deployment'
            if scenario == 'reload-all': self.kube.bad_runtime_metadata = True
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): self.run_action('verify')

    def test_remote_loader_runs_plan_without_local_files(self):
        play = yaml.safe_load((ROOT / 'infrastructure/kubernetes/ansible/playbooks/89-sync-reloader-dev.yml').read_text())[1]
        task = next(x for x in play['tasks'] if x['name'] == 'Điều phối Argo operation có source và state guard')
        filenames = {'common': 'manage_ebs_csi_bootstrap.py', 'preview': 'preview_reloader_chart.py', 'bootstrap': 'manage_reloader_bootstrap.py', 'image': 'reloader_image.py', 'sync': 'manage_reloader_sync.py'}
        sources = {k: (ROOT / sync.boot.SCRIPT / f).read_text().replace('\r\n', '\n') for k, f in filenames.items()}
        output = io.StringIO()
        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, self.kube(args[3:-1], json.loads(kwargs['input']) if kwargs.get('input') else None), '')
        # Loader chạy validator thật với clock cố định để fixture không hết hạn theo ngày.
        report, reference = scan_packet()
        sources['image'] += '\nIMAGE = ' + repr(reference) + '\n_original_validate = validate\nvalidate = lambda packet: _original_validate(packet, __import__("datetime").datetime(2026,12,6,6,tzinfo=__import__("datetime").timezone.utc))\n'
        self.bundle['scan'] = report
        self.bundle['files'][sync.boot.SCRIPT + 'reloader_image.py'] = sources['image']
        self.bundle['hashes']['image'] = sync.boot.digest(sources['image'])
        code = task['ansible.builtin.command']['argv'][2]
        code = code.replace(next(x for x in code.splitlines() if x.strip().startswith('sources = ')), 'sources = ' + json.dumps(sources))
        self.assertLess(len(code.encode()), 131072)
        with patch.dict(sys.modules), patch.object(sys, 'argv', ['python', '--action', 'plan']), patch.object(sys, 'stdin', io.StringIO(json.dumps(self.bundle))), patch('subprocess.run', side_effect=run), patch('os.geteuid', return_value=0, create=True), contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as stopped: exec(compile(code, '<loader>', 'exec'), {})
        self.assertEqual(stopped.exception.code, 0, output.getvalue())
        self.assertEqual(json.loads(output.getvalue())['status'], 'WOULD_CREATE_RELOADER')
        self.assertEqual(self.kube.syncs, [])


if __name__ == '__main__': unittest.main()
