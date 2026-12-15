"""Fixture bootstrap/Sync RAG API; không dùng AWS, cluster hay Bedrock."""
import copy
import json
from pathlib import Path
import sys
import subprocess
import unittest
from unittest.mock import patch

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
from test_preview_rag_api import fixture as render_fixture
from test_rag_api_candidate import scan_fixture
SCAN = scan_fixture()
import manage_rag_api_gitops as m

HASHES = {'helper': 'a' * 64, 'common': 'b' * 64, 'stage': 'c' * 64, 'oci': 'd' * 64, 'preview': 'e' * 64, 'candidate': 'f' * 64, 'corpus': '0' * 64, 'fake': '1' * 64}


def fixture(published=True):
    resources, _ = render_fixture()
    files = {n: (ROOT / n).read_text(encoding='utf-8').replace('\r\n', '\n') for n in m.FILES}
    return {'docs': [yaml.safe_load(files[n]) for n in m.BOOT], 'files': files, 'resources': resources,
            'revision': 'f' * 40, 'published': published, 'missing': [] if published else ['local'], 'hashes': HASHES,
            'source_sha': m.common.checksum({'files': files, 'hashes': HASHES}),
            'scan': copy.deepcopy(SCAN)}


class Fake:
    def __init__(self): self.objects = {}; self.workloads = {}; self.calls = []; self.wrong_snapshot = False; self.foreign = False
    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args[:3] == ['get', 'namespace', 'kube-system']: return json.dumps({'metadata': {'uid': m.stage.NAMESPACE_UID}})
        if 'nodes' in args: return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:3] == ['get', 'namespace', 'rag-dev']: return 'namespace/rag-dev'
        if 'repo-nt548-github' in args: return 'secret/repo-nt548-github'
        if '--dry-run=server' in args: return 'dry-run'
        if 'logs' in args: return json.dumps({'status': 'KB_RESTORE_VERIFIED', 'snapshot_id': 'bad' if self.wrong_snapshot else m.stage.SNAPSHOT, 'documents': 405, 'chunks': 21904, 'manifest_canonical_sha256': m.preview.CANONICAL})
        if 'argocd' in args and 'get' in args:
            name = args[args.index('get') + 2]
            if name in ('qdrant-dev', 'rag-kb-restore-dev'): return json.dumps({'metadata': {'uid': name}, 'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}})
            return json.dumps(self.objects[name]) if name in self.objects else ''
        if 'get' in args:
            kind, name = args[args.index('get') + 1:args.index('get') + 3]
            if name == m.stage.JOB: return json.dumps({'metadata': {'uid': 'job-uid'}, 'status': {'succeeded': 1}})
            if name == 'qdrant-storage-qdrant-0': return json.dumps({'metadata': {'uid': 'pvc-uid'}, 'status': {'phase': 'Bound'}})
            if (kind, name) in self.workloads: return json.dumps(self.workloads[(kind, name)])
            return 'foreign' if self.foreign else ''
        if 'create' in args or 'apply' in args:
            obj = copy.deepcopy(payload); obj['metadata'].update(uid='uid-' + obj['metadata']['name'], resourceVersion='1')
            self.objects[obj['metadata']['name']] = obj
            return obj['kind'] + '/' + obj['metadata']['name']
        if 'patch' in args:
            operations = json.loads(args[args.index('-p') + 1])
            for op in operations:
                if op['op'] == 'replace' and op['path'] == '/spec': self.objects[args[4]]['spec'] = copy.deepcopy(op['value'])
            return 'application/' + m.APP
        raise AssertionError(args)


def call(component, action, bundle, runner, **kwargs): return m.operate(component, action, bundle, HASHES, run=runner, **kwargs)


def bootstrap(runner, bundle):
    p = call('bootstrap', 'plan', bundle, runner)
    call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
    app = runner.objects[m.APP]
    app['status'] = {'sync': {'revision': bundle['revision'], 'status': 'OutOfSync'}, 'resources': [dict(zip(('group', 'kind', 'namespace', 'name'), m.key(x))) for x in bundle['resources']]}
    return p


def existing_workloads(runner, bundle):
    for obj in bundle['resources']:
        live = copy.deepcopy(obj)
        group, kind, _, name = m.key(obj)
        live['metadata'].update(uid='uid-' + name, resourceVersion='1')
        live['metadata'].setdefault('annotations', {})['argocd.argoproj.io/tracking-id'] = f'{m.APP}:{group}/{kind}:rag-dev/{name}'
        if kind == 'Deployment':
            live['metadata']['generation'] = 1
            live['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
        runner.workloads[(kind + ('.' + group if group else ''), name)] = live


def previous_workloads(runner, bundle):
    existing_workloads(runner, bundle)
    new_name = next(x['metadata']['name'] for x in bundle['resources'] if x['kind'] == 'ConfigMap' and x['metadata']['name'].startswith('rag-config-'))
    previous = runner.workloads.pop(('ConfigMap', new_name))
    old_name = 'rag-config-7gcfb2hb2b'
    previous['metadata'].update(name=old_name, uid='old-config', annotations={'argocd.argoproj.io/tracking-id': f'{m.APP}:/ConfigMap:rag-dev/{old_name}'})
    previous['data'] = m.preview.expected_config(previous=True)
    runner.workloads[('ConfigMap', old_name)] = previous
    pod = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']
    pod.pop('initContainers')
    pod['volumes'] = [v for v in pod['volumes'] if v['name'] != 'runtime-corpus']
    pod['containers'][0]['volumeMounts'] = [v for v in pod['containers'][0]['volumeMounts'] if v['name'] != 'runtime-corpus']
    container = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']['containers'][0]
    container['env'] = copy.deepcopy(m.fake.BASE_ENV)
    runner.workloads[('Deployment.apps', 'rag-api')]['metadata']['annotations'].pop(m.fake.OPT_IN, None)
    container.update(image=m.candidate.PREVIOUS_IMAGE, envFrom=[{'configMapRef': {'name': old_name}}])
    runner.objects[m.APP]['status']['resources'].append({'group': '', 'kind': 'ConfigMap', 'namespace': 'rag-dev', 'name': old_name})
    return previous


def budget_previous_workloads(runner, bundle):
    existing_workloads(runner, bundle)
    new_name = next(x['metadata']['name'] for x in bundle['resources'] if x['kind'] == 'ConfigMap' and x['metadata']['name'].startswith('rag-config-'))
    previous = runner.workloads.pop(('ConfigMap', new_name))
    old_name = 'rag-config-47mfkdcg9b'
    previous['metadata'].update(name=old_name, uid='old-config', annotations={'argocd.argoproj.io/tracking-id': f'{m.APP}:/ConfigMap:rag-dev/{old_name}'})
    previous['data'] = m.BASELINE_CONFIGS[old_name].copy()
    runner.workloads[('ConfigMap', old_name)] = previous
    pod = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']
    pod['initContainers'][0]['image'] = m.candidate.BUDGET_BASELINE_IMAGE
    pod['containers'][0].update(image=m.candidate.BUDGET_BASELINE_IMAGE, envFrom=[{'configMapRef': {'name': old_name}}])
    runner.objects[m.APP]['status']['resources'].append({'group': '', 'kind': 'ConfigMap', 'namespace': 'rag-dev', 'name': old_name})
    return previous


class GitOpsTests(unittest.TestCase):
    def setUp(self):
        mocked = patch.object(m.candidate, 'PUBLICATION_PLAN_SHA', SCAN['publication']['plan_sha256'])
        mocked.start(); self.addCleanup(mocked.stop)
        secret = patch.object(m.fake, 'prerequisite', return_value={'secret_uid': 'fixture-secret', 'secret_version': '1', 'fixture_generation': 'baseline'})
        secret.start(); self.addCleanup(secret.stop)
        budget = patch.object(m, 'budget_state', side_effect=lambda run, mounted: {'claim_uid': 'fixture-pvc', 'claim_version': '1', 'pod_name': 'rag-api-fixture', 'phase': 'Bound' if mounted else 'Pending'})
        budget.start(); self.addCleanup(budget.stop)
        probe = patch.object(m, 'budget_mount_probe', return_value={'mounted': True, 'writable': True, 'ledger_file_exists': False})
        probe.start(); self.addCleanup(probe.stop)

    def test_budget_mount_only_updates_deployment(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        runner.objects[m.APP]['status']['health'] = {'status': 'Healthy'}
        live = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']
        live['volumes'].remove(m.preview.BUDGET_VOLUME)
        live['containers'][0]['volumeMounts'].remove(m.preview.BUDGET_MOUNT)
        plan = call('sync', 'plan', bundle, runner)
        self.assertEqual(plan['status'], 'WOULD_MOUNT_RAG_BUDGET_LEDGER')
        self.assertEqual(plan['sync_resources'], [{'group': 'apps', 'kind': 'Deployment', 'namespace': 'rag-dev', 'name': 'rag-api'}])
        self.assertTrue(plan['new_ebs_possible'])
        self.assertFalse(plan['prune'] or plan['bedrock_called'])
        result = call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_API_SYNC_REQUESTED')

    def test_partial_budget_mount_and_other_drift_are_blocked(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        runner.objects[m.APP]['status']['health'] = {'status': 'Healthy'}
        live = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']
        live['containers'][0]['volumeMounts'].remove(m.preview.BUDGET_MOUNT)
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_budget_claim_change_after_plan_blocks_apply(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        runner.objects[m.APP]['status']['health'] = {'status': 'Healthy'}
        live = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']
        live['volumes'].remove(m.preview.BUDGET_VOLUME)
        live['containers'][0]['volumeMounts'].remove(m.preview.BUDGET_MOUNT)
        plan = call('sync', 'plan', bundle, runner)
        m.budget_state.side_effect = lambda run, mounted: {'claim_uid': 'changed', 'claim_version': '2', 'phase': 'Pending'}
        with self.assertRaisesRegex(ValueError, 'Source/state'):
            call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])

    def test_bootstrap_plan_apply_verify(self):
        runner, bundle = Fake(), fixture(); p = bootstrap(runner, bundle)
        self.assertEqual(p['status'], 'RAG_API_BOOTSTRAP_PLAN')
        self.assertEqual(call('bootstrap', 'verify', bundle, runner)['status'], 'RAG_API_BOOTSTRAP_VERIFIED')
        self.assertFalse(any('patch' in args for args, _ in runner.calls))

    def test_current_rag_image_update_and_baseline_drift(self):
        runner, bundle = Fake(), fixture(False)
        bootstrap(runner, fixture())
        previous = budget_previous_workloads(runner, bundle)
        old_name = 'rag-config-47mfkdcg9b'
        name = 'rag-config-dttfkh42d9'
        runner.workloads.pop(('ConfigMap', old_name))
        previous['metadata'].update(name=name, annotations={'argocd.argoproj.io/tracking-id': f'{m.APP}:/ConfigMap:rag-dev/{name}'})
        previous['data'] = m.BASELINE_CONFIGS[name].copy()
        runner.workloads[('ConfigMap', name)] = previous
        pod = runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']
        pod['initContainers'][0]['image'] = m.candidate.RECENT_BASELINE_IMAGE
        pod['containers'][0].update(image=m.candidate.RECENT_BASELINE_IMAGE, envFrom=[{'configMapRef': {'name': name}}])
        resources = runner.objects[m.APP]['status']['resources']
        for resource in resources:
            if resource['name'] == old_name:
                resource['name'] = name
        new_name = next(x['metadata']['name'] for x in bundle['resources'] if x['kind'] == 'ConfigMap' and x['metadata']['name'].startswith('rag-config-'))
        runner.objects[m.APP]['status']['resources'] = [x for x in resources if x['name'] != new_name]
        plan = call('sync', 'plan', bundle, runner)
        self.assertEqual(plan['status'], 'WOULD_UPDATE_RAG_BUDGET_IMAGE')
        self.assertEqual(plan['configmap_change']['changed_keys'], ['RELEASE_ID'])
        self.assertEqual(plan['configmap_change']['prune'], [name])
        self.assertEqual(plan['previous_image'], m.candidate.RECENT_BASELINE_IMAGE)
        self.assertFalse(plan['published'] or plan['bedrock_called'] or plan['new_pvc'])
        previous['data']['QDRANT_URL'] = 'http://unexpected:6333'
        with self.assertRaises(ValueError):
            call('sync', 'plan', bundle, runner)
        previous['data']['QDRANT_URL'] = m.BASELINE_CONFIGS[name]['QDRANT_URL']
        pod['initContainers'][0]['image'] = 'foreign'
        with self.assertRaises(ValueError):
            call('sync', 'plan', bundle, runner)

    def test_active_baseline_allows_reviewed_image_update_and_rejects_drift(self):
        resources, _ = render_fixture()
        config = next(x for x in resources if x['kind'] == 'ConfigMap' and x['metadata']['name'].startswith('rag-config-'))
        deployment = next(x for x in resources if x['kind'] == 'Deployment')
        new_release = 'candidate-' + 'a' * 12
        new_image = m.candidate.IMAGE.split('@')[0] + '@sha256:' + 'a' * 64
        config['data']['RELEASE_ID'] = new_release
        desired_pod = deployment['spec']['template']['spec']
        desired_pod['initContainers'][0]['image'] = new_image
        desired_pod['containers'][0]['image'] = new_image
        previous = copy.deepcopy(config)
        previous['metadata']['name'] = m.candidate.ACTIVE_BASELINE_CONFIG
        previous['data'] = copy.deepcopy(m.BASELINE_CONFIGS[m.candidate.ACTIVE_BASELINE_CONFIG])
        live = copy.deepcopy(deployment)
        live['metadata']['generation'] = 1
        live['status'] = {'observedGeneration': 1, 'readyReplicas': 1, 'updatedReplicas': 1}
        pod = live['spec']['template']['spec']
        pod['initContainers'][0]['image'] = m.candidate.ACTIVE_BASELINE_IMAGE
        pod['containers'][0].update(image=m.candidate.ACTIVE_BASELINE_IMAGE,
            envFrom=[{'configMapRef': {'name': m.candidate.ACTIVE_BASELINE_CONFIG}}])
        objects = [None if x is config else live if x is deployment else copy.deepcopy(x) for x in resources]
        with patch.object(m.candidate, 'RELEASE_ID', new_release):
            self.assertTrue(m.check_workloads(objects, resources, previous))
            pod['initContainers'][0]['image'] = new_image
            with self.assertRaises(ValueError): m.check_workloads(objects, resources, previous)
            pod['initContainers'][0]['image'] = m.candidate.ACTIVE_BASELINE_IMAGE
            previous['data']['QDRANT_URL'] = 'http://wrong:6333'
            with self.assertRaises(ValueError): m.check_workloads(objects, resources, previous)

    def test_budget_image_update_only_changes_reviewed_resources(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); old = budget_previous_workloads(runner, bundle)
        plan = call('sync', 'plan', bundle, runner)
        self.assertEqual(plan['status'], 'WOULD_UPDATE_RAG_BUDGET_IMAGE')
        self.assertEqual(plan['configmap_change']['changed_keys'], ['RELEASE_ID'])
        self.assertEqual(plan['configmap_change']['prune'], [old['metadata']['name']])
        self.assertEqual({x['kind'] for x in plan['sync_resources']}, {'ConfigMap', 'Deployment'})
        self.assertFalse(plan['bedrock_called'] or plan['new_pvc'])
        result = call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_API_SYNC_REQUESTED')

    def test_unpublished_budget_plan_can_preview_main_inventory_but_not_apply(self):
        runner, bundle = Fake(), fixture(False); bootstrap(runner, fixture()); budget_previous_workloads(runner, bundle)
        new_name = next(x['metadata']['name'] for x in bundle['resources'] if x['kind'] == 'ConfigMap' and x['metadata']['name'].startswith('rag-config-'))
        runner.objects[m.APP]['status']['resources'] = [x for x in runner.objects[m.APP]['status']['resources'] if x['name'] != new_name]
        plan = call('sync', 'plan', bundle, runner)
        self.assertEqual(plan['status'], 'WOULD_UPDATE_RAG_BUDGET_IMAGE')
        self.assertFalse(plan['published'])
        with self.assertRaises(ValueError):
            call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])

    def test_budget_baseline_drift_or_secret_rotation_blocks_apply(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); budget_previous_workloads(runner, bundle)
        plan = call('sync', 'plan', bundle, runner)
        self.assertTrue(plan['cluster_state_sha256'])
        deployment = runner.workloads[('Deployment.apps', 'rag-api')]
        deployment['spec']['template']['spec']['initContainers'][0]['image'] = 'foreign'
        with self.assertRaises(ValueError):
            call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])

    def test_image_and_hashed_config_update_prunes_only_baseline_last(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); old = previous_workloads(runner, bundle)
        plan = call('sync', 'plan', bundle, runner)
        self.assertEqual(plan['status'], 'WOULD_RECOVER_RAG_CORPUS_COMPATIBILITY')
        self.assertTrue(plan['prune']); self.assertEqual(plan['configmap_change']['changed_keys'], ['CORPUS_PATH', 'RELEASE_ID'])
        self.assertEqual(len(plan['sync_resources']), 3)
        self.assertEqual(plan['configmap_change']['prune'], [old['metadata']['name']])
        self.assertFalse(any(x['kind'] in ('Service', 'PersistentVolumeClaim', 'Secret', 'Job') for x in plan['sync_resources']))
        result = call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_API_SYNC_REQUESTED')
        command = next(a for a, _ in runner.calls if 'patch' in a and '--dry-run=server' not in a)
        operation = json.loads(command[command.index('-p') + 1])[1]['value']['sync']
        self.assertTrue(operation['prune']); self.assertIn('PruneLast=true', operation['syncOptions'])
        self.assertEqual(operation['resources'], plan['sync_resources'])

    def test_failed_first_rollout_recovers_without_replacing_data_or_image(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); old = previous_workloads(runner, bundle)
        failed = copy.deepcopy(old); name = 'rag-config-m5d4828dhk'
        failed['metadata'].update(name=name, uid='failed-config', annotations={'argocd.argoproj.io/tracking-id':f'{m.APP}:/ConfigMap:rag-dev/{name}'})
        failed['data'] = m.BASELINE_CONFIGS[name].copy()
        runner.workloads[('ConfigMap',name)] = failed
        dep=runner.workloads[('Deployment.apps','rag-api')];dep['status']['readyReplicas']=0
        dep['spec']['template']['spec']['containers'][0].update(image=m.candidate.BUDGET_BASELINE_IMAGE,envFrom=[{'configMapRef':{'name':name}}])
        runner.objects[m.APP]['status']['resources'].append({'group':'','kind':'ConfigMap','namespace':'rag-dev','name':name})
        plan=call('sync','plan',bundle,runner)
        self.assertEqual(plan['mode'],'RECOVER_CORPUS_COMPATIBILITY')
        self.assertEqual(plan['configmap_change']['prune'],['rag-config-7gcfb2hb2b',name])
        self.assertEqual(plan['configmap_change']['changed_keys'],['CORPUS_PATH', 'RELEASE_ID'])
        self.assertEqual(plan['previous_image'],m.candidate.BUDGET_BASELINE_IMAGE)
        self.assertEqual(len(plan['sync_resources']),4);self.assertFalse(plan['new_pvc'])
        self.assertFalse(any(x['kind'] in ('Job','Secret','PersistentVolumeClaim','Service') for x in plan['sync_resources']))

    def test_old_config_drift_foreign_owner_or_extra_inventory_never_prunes(self):
        for issue in ('data', 'owner', 'inventory', 'deployment'):
            runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); old = previous_workloads(runner, bundle)
            if issue == 'data': old['data']['LOG_LEVEL'] = 'DEBUG'
            if issue == 'owner': old['metadata']['annotations']['argocd.argoproj.io/tracking-id'] = 'foreign'
            if issue == 'inventory': runner.objects[m.APP]['status']['resources'].append({'kind': 'Secret', 'namespace': 'rag-dev', 'name': 'foreign'})
            if issue == 'deployment': runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']['containers'][0]['securityContext']['readOnlyRootFilesystem'] = False
            with self.subTest(issue=issue), self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
            self.assertFalse(any('patch' in a and '--dry-run=server' not in a for a, _ in runner.calls))

    def test_changed_live_state_and_partial_transition_block_apply(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); old = previous_workloads(runner, bundle)
        plan = call('sync', 'plan', bundle, runner); old['metadata']['resourceVersion'] = 'changed'
        with self.assertRaises(ValueError): call('sync', 'apply', bundle, runner, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); previous_workloads(runner, bundle)
        new = copy.deepcopy(bundle['resources'][0]); new['metadata'].update(uid='new-config', resourceVersion='1',
            annotations={'argocd.argoproj.io/tracking-id': f"{m.APP}:/ConfigMap:rag-dev/{new['metadata']['name']}"})
        runner.workloads[('ConfigMap', new['metadata']['name'])] = new
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_only_reviewed_api_defaults_are_ignored(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); previous_workloads(runner, bundle)
        spec = runner.workloads[('Deployment.apps', 'rag-api')]['spec']; spec['progressDeadlineSeconds'] = 600
        pod = spec['template']['spec']; pod['dnsPolicy'] = 'ClusterFirst'
        pod['containers'][0]['startupProbe']['httpGet']['scheme'] = 'HTTP'
        self.assertEqual(call('sync', 'plan', bundle, runner)['mode'], 'RECOVER_CORPUS_COMPATIBILITY')
        pod['containers'][0]['startupProbe']['httpGet']['scheme'] = 'HTTPS'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_ansible_embedded_loader_imports_new_candidate_without_cloud_calls(self):
        play = yaml.safe_load((ROOT / 'infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml').read_text(encoding='utf-8'))[1]
        task = next(t for t in play['tasks'] if t['name'] == 'Điều phối bootstrap hoặc Sync đúng Plan')
        code = task['ansible.builtin.command']['argv'][2]
        modules = {'common':'manage_ebs_csi_bootstrap', 'inspect':'inspect_kb_handoff', 'oci':'rag_image_proof',
                   'stage':'stage_kb_bundle', 'corpus':'rag_corpus_compat', 'candidate':'rag_api_candidate', 'fake':'rag_fake_secret', 'preview':'preview_rag_api', 'helper':'manage_rag_api_gitops'}
        sources = {key:(ROOT / ('infrastructure/kubernetes/ansible/scripts/' + name + '.py')).read_text(encoding='utf-8') for key,name in modules.items()}
        line = next(line for line in code.splitlines() if line.startswith('sources = '))
        code = code.replace(line, 'sources = ' + json.dumps(sources)).replace("'__name__': '__main__'", "'__name__': 'fixture_import_only'")
        self.assertLess(len(code.encode()), 131072, 'Loader vượt giới hạn một argv của Linux.')
        self.assertNotIn('{{', code)
        result = subprocess.run([sys.executable, '-'], input=code, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unpublished_and_changed_plan_do_not_apply(self):
        runner, bundle = Fake(), fixture(False); p = call('bootstrap', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        runner, bundle = Fake(), fixture(); p = call('bootstrap', 'plan', bundle, runner)
        with self.assertRaises(ValueError): call('bootstrap', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state='0' * 64)
        self.assertFalse(runner.objects)

    def test_missing_verified_snapshot_stops(self):
        runner, bundle = Fake(), fixture(); runner.wrong_snapshot = True
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)
        self.assertFalse(runner.objects)

    def test_foreign_workload_and_tampered_source_rejected(self):
        runner, bundle = Fake(), fixture(); runner.foreign = True
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)
        runner, bundle = Fake(), fixture(); bundle['files'][m.BOOT[0]] += '\n# changed'
        with self.assertRaises(ValueError): call('bootstrap', 'plan', bundle, runner)

    def test_sync_plan_apply_no_bedrock_or_prune(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        p = call('sync', 'plan', bundle, runner)
        self.assertEqual(p['status'], 'WOULD_SYNC_RAG_API'); self.assertFalse(p['bedrock_called']); self.assertFalse(p['new_pvc'])
        result = call('sync', 'apply', bundle, runner, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'RAG_API_SYNC_REQUESTED')
        patches = [a for a, _ in runner.calls if 'patch' in a and '--dry-run=server' not in a]
        operation = json.loads(patches[0][patches[0].index('-p') + 1])[1]['value']
        self.assertFalse(operation['sync']['prune']); self.assertEqual(len(operation['sync']['resources']), 4)

    def test_sync_rejects_stale_scan_and_secret(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        bundle['scan']['report'] += ' '
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        bundle['resources'][0]['data']['AWS_BEARER_TOKEN_BEDROCK'] = 'fixture'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_verify_requires_owned_ready_workloads_and_exact_config(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle)
        runner.objects[m.APP]['status'].update(sync={'revision': bundle['revision'], 'status': 'Synced'}, health={'status': 'Healthy'})
        existing_workloads(runner, bundle)
        result = call('sync', 'verify', bundle, runner)
        self.assertEqual(result['status'], 'RAG_API_DEPLOYMENT_VERIFIED')
        self.assertFalse(result['retrieval_tested'])
        config = next(o for o in runner.workloads.values() if o['kind'] == 'ConfigMap')
        config['data']['unexpected'] = 'changed'
        with self.assertRaises(ValueError): call('sync', 'verify', bundle, runner)

    def test_already_current_does_not_patch_and_drift_is_rejected(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        runner.objects[m.APP]['status'].update(sync={'revision': bundle['revision'], 'status': 'Synced'}, health={'status': 'Healthy'})
        p = call('sync', 'plan', bundle, runner)
        self.assertEqual(p['status'], 'RAG_API_ALREADY_CURRENT')
        self.assertFalse(any('patch' in a for a, _ in runner.calls))
        runner.workloads[('Deployment.apps', 'rag-api')]['spec']['template']['spec']['containers'][0].pop('env')
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)

    def test_existing_workload_drift_or_partial_is_rejected(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        config = next(o for o in runner.workloads.values() if o['kind'] == 'ConfigMap')
        config['data']['extra'] = 'changed'
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); existing_workloads(runner, bundle)
        del runner.workloads[('Service', 'rag-api')]
        with self.assertRaises(ValueError): call('sync', 'plan', bundle, runner)
    def test_uncertain_sync_never_retries(self):
        runner, bundle = Fake(), fixture(); bootstrap(runner, bundle); p = call('sync', 'plan', bundle, runner)
        def timeout(args, payload=None):
            if 'patch' in args and '--dry-run=server' not in args: raise ValueError('timeout')
            return runner(args, payload)
        result = call('sync', 'apply', bundle, timeout, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'SYNC_REQUEST_UNCERTAIN')

    def test_partial_bootstrap_reports_attempted(self):
        runner, bundle = Fake(), fixture(); p = call('bootstrap', 'plan', bundle, runner)
        def timeout(args, payload=None):
            if 'create' in args and '--dry-run=server' not in args and payload['kind'] == 'Application': raise ValueError('timeout')
            return runner(args, payload)
        result = call('bootstrap', 'apply', bundle, timeout, expected_source=p['source_sha256'], expected_state=p['cluster_state_sha256'])
        self.assertEqual(result['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertEqual(result['applied'], ['AppProject/' + m.PROJECT])


if __name__ == '__main__': unittest.main()
