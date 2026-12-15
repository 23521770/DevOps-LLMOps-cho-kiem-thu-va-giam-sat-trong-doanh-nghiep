"""Kiểm guard, quyền và loader bằng fixture; không truy cập cloud/cluster."""
import copy
import contextlib
import io
import json
from pathlib import Path
import sys
import subprocess
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / 'infrastructure/kubernetes/ansible/scripts'
sys.path.insert(0, str(SCRIPTS))
import manage_reloader_bootstrap as bootstrap
import preview_reloader_chart as preview


def bundle(published=True):
    files = {name: (ROOT / name).read_text(encoding='utf-8').replace('\r\n', '\n') for name in bootstrap.FILES}
    hashes = {key: bootstrap.digest(files[bootstrap.SCRIPT + name]) for key, name in
        (('helper', 'manage_reloader_bootstrap.py'), ('preview', 'preview_reloader_chart.py'), ('common', 'manage_ebs_csi_bootstrap.py'))}
    return {'files': files, 'hashes': hashes, 'source_sha256': bootstrap.common.checksum({'files': files, 'hashes': hashes}),
            'revision': 'a' * 40, 'published': published, 'missing': [] if published else [preview.BOOT[0]]}


class FakeKube:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.writes = []
        self.cluster = bootstrap.CLUSTER_UID
        self.ready = True
        self.ip = '10.50.0.98'
        self.foreign = False
        self.fail_app = False
        self.race = False

    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args == ['get', 'namespace', 'kube-system', '-o', 'json']: return json.dumps({'metadata': {'uid': self.cluster}})
        if args == ['get', 'nodes', '-o', 'json']:
            return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True' if self.ready else 'False'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:5] == ['-n', 'default', 'get', 'service', 'kubernetes']: return json.dumps({'spec': {'clusterIP': '10.96.0.1'}})
        if args[:5] == ['-n', 'default', 'get', 'endpoints', 'kubernetes']:
            return json.dumps({'subsets': [{'addresses': [{'ip': self.ip}], 'ports': [{'name': 'https', 'port': 6443, 'protocol': 'TCP'}]}]})
        if args[:3] == ['get', 'namespace', 'rag-dev']: return 'namespace/rag-dev'
        if args[:5] == ['-n', 'argocd', 'get', 'secret', 'repo-nt548-github']:
            assert args[-2:] == ['-o', 'name']
            return 'secret/repo-nt548-github'
        if args[:3] == ['-n', 'argocd', 'get']:
            key = args[3] + '/' + args[4]
            if self.race and key.startswith('Application/') and len([c for c, _ in self.calls if c[:5] == args[:5]]) > 2:
                desired = yaml.safe_load((ROOT / preview.BOOT[1]).read_text())
                desired['metadata'].update(uid='raced', resourceVersion='2')
                self.objects[key] = desired
            return json.dumps(self.objects[key]) if key in self.objects else ''
        if args[:3] == ['-n', 'rag-dev', 'get']: return 'deployment/foreign' if self.foreign else ''
        if '--dry-run=server' in args:
            assert payload['kind'] == 'List' and len(payload['items']) == 2
            return 'dry-run-ok'
        if args[0] in ('create', 'apply'):
            if self.fail_app and payload['kind'] == 'Application': raise ValueError('fixture failure after Project')
            obj = copy.deepcopy(payload)
            obj['metadata'].update(uid='fixture-' + obj['kind'], resourceVersion='1')
            key = obj['kind'] + '/' + obj['metadata']['name']
            self.objects[key] = obj
            self.writes.append(key)
            return key
        raise AssertionError(args)


class BootstrapTests(unittest.TestCase):
    def setUp(self): self.bundle, self.kube = bundle(), FakeKube()

    def run_action(self, action, review=None):
        return bootstrap.operate(action, self.bundle, self.bundle['hashes'], self.kube,
            expected_source=(review or {}).get('source_sha256', ''), expected_state=(review or {}).get('cluster_state_sha256', ''))

    def test_default_plan_is_readonly(self):
        result = self.run_action('plan')
        self.assertEqual(result['status'], 'RELOADER_BOOTSTRAP_PLAN')
        self.assertEqual([x['operation'] for x in result['operations']], ['CREATE', 'CREATE'])
        self.assertFalse(result['sync_requested'] or result['changed'] or result['secret_value_read'])
        self.assertEqual(self.kube.writes, [])

    def test_apply_verify_and_rerun(self):
        plan = self.run_action('plan')
        self.assertEqual(self.run_action('apply', plan)['status'], 'RELOADER_BOOTSTRAP_APPLIED')
        count = len(self.kube.writes)
        self.assertEqual(self.run_action('verify')['status'], 'RELOADER_BOOTSTRAP_VERIFIED')
        plan = self.run_action('plan')
        self.assertEqual([x['operation'] for x in plan['operations']], ['NO_CHANGE', 'NO_CHANGE'])
        self.assertFalse(self.run_action('apply', plan)['changed'])
        self.assertEqual(len(self.kube.writes), count)

    def test_apply_without_hashes_never_writes(self):
        with self.assertRaises(ValueError): self.run_action('apply')
        self.assertEqual(self.kube.writes, [])

    def test_plan_draft_allowed_but_apply_and_verify_blocked(self):
        self.bundle = bundle(False)
        self.assertFalse(self.run_action('plan')['published'])
        for action in ('apply', 'verify'):
            with self.subTest(action=action), self.assertRaises(ValueError): self.run_action(action)
        self.assertEqual(self.kube.writes, [])

    def test_cluster_node_or_endpoint_drift_blocks(self):
        for field, value in (('cluster', 'other'), ('ready', False), ('ip', '10.50.0.99')):
            with self.subTest(field=field):
                self.kube = FakeKube(); setattr(self.kube, field, value)
                with self.assertRaises(ValueError): self.run_action('plan')
                self.assertEqual(self.kube.writes, [])

    def test_existing_namespaced_object_not_taken_over(self):
        self.kube.foreign = True
        with self.assertRaises(ValueError): self.run_action('plan')
        self.assertEqual(self.kube.writes, [])

    def test_foreign_owner_finalizer_or_automated_application_blocks(self):
        self.run_action('apply', self.run_action('plan'))
        key = 'Application/' + preview.APP
        original = copy.deepcopy(self.kube.objects[key])
        for scenario in ('owner', 'finalizer', 'automated', 'operation'):
            obj = copy.deepcopy(original)
            if scenario == 'owner': obj['metadata']['labels']['app.kubernetes.io/managed-by'] = 'foreign'
            if scenario == 'finalizer': obj['metadata']['finalizers'] = ['cascade']
            if scenario == 'automated': obj['spec']['syncPolicy']['automated'] = {}
            if scenario == 'operation': obj['operation'] = {'sync': {}}
            self.kube.objects[key] = obj
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): self.run_action('plan')

    def test_stale_state_blocks_before_write(self):
        plan = self.run_action('plan')
        doc = yaml.safe_load(self.bundle['files'][preview.BOOT[0]])
        doc['metadata'].update(uid='changed', resourceVersion='2')
        self.kube.objects['AppProject/' + preview.PROJECT] = doc
        with self.assertRaises(ValueError): self.run_action('apply', plan)
        self.assertEqual(self.kube.writes, [])

    def test_race_blocks_without_retry(self):
        plan = self.run_action('plan')
        self.kube.race = True
        result = self.run_action('apply', plan)
        self.assertEqual(result['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertEqual(self.kube.writes, ['AppProject/' + preview.PROJECT])

    def test_partial_apply_is_explicit_and_old_plan_not_replayed(self):
        plan = self.run_action('plan'); self.kube.fail_app = True
        result = self.run_action('apply', plan)
        self.assertEqual(result['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        count = len(self.kube.writes)
        with self.assertRaises(ValueError): self.run_action('apply', plan)
        self.assertEqual(len(self.kube.writes), count)
        self.assertEqual([x['operation'] for x in self.run_action('plan')['operations']], ['NO_CHANGE', 'CREATE'])

    def test_tampered_bundle_or_wrong_helper_stops_before_calls(self):
        self.bundle['files'][preview.BOOT[0]] += '\n# change'
        with self.assertRaises(ValueError): self.run_action('plan')
        self.assertEqual(self.kube.calls, [])
        good = bundle()
        with self.assertRaises(ValueError): bootstrap.operate('plan', good, dict(good['hashes'], helper='b' * 64), self.kube)

    def test_prepare_binds_render_source_and_marks_unpublished(self):
        b = bundle(); files = b['files']
        def git(*args, allow_missing=False):
            if args[:2] == ('remote', 'get-url'): return bootstrap.common.REPO
            if args[0] == 'ls-remote': return 'a' * 40 + '\trefs/heads/main\n'
            if args[0] == 'cat-file': return ''
            if args[0] == 'show': return None if args[1].endswith(preview.BOOT[0]) else files[args[1].split(':', 1)[1]]
            raise AssertionError(args)
        proof = {'files_sha256': bootstrap.common.checksum({x: files[x] for x in preview.SOURCES})}
        with patch.object(preview, 'render', return_value=proof), patch.object(bootstrap.common, 'git_reader', return_value=git):
            result = bootstrap.prepare(ROOT, b['hashes'], Path('/fixture'))
        self.assertEqual(result['missing'], [preview.BOOT[0]])
        self.assertFalse(result['published'])
        with patch.object(preview, 'render', return_value={'files_sha256': 'b' * 64}):
            with self.assertRaises(ValueError): bootstrap.prepare(ROOT, b['hashes'], Path('/fixture'))

    def test_remote_ansible_loader_executes_plan_without_local_imports(self):
        play = yaml.safe_load((ROOT / 'infrastructure/kubernetes/ansible/playbooks/88-bootstrap-reloader-dev.yml').read_text())[1]
        task = next(x for x in play['tasks'] if x['name'] == 'Bootstrap qua control plane, không Sync workload')
        code = task['ansible.builtin.command']['argv'][2]
        sources = {key: self.bundle['files'][bootstrap.SCRIPT + filename] for key, filename in
                   (('helper', 'manage_reloader_bootstrap.py'), ('preview', 'preview_reloader_chart.py'), ('common', 'manage_ebs_csi_bootstrap.py'))}
        code = code.replace(next(x for x in code.splitlines() if x.strip().startswith('sources = ')), 'sources = ' + json.dumps(sources))
        self.assertLess(len(code.encode()), 131072)
        def run(args, **kwargs):
            self.assertEqual(args[:3], ['/usr/bin/kubectl', '--kubeconfig', '/etc/kubernetes/admin.conf'])
            self.assertEqual(args[3], '--request-timeout=30s')
            value = json.loads(kwargs['input']) if kwargs.get('input') is not None else None
            return subprocess.CompletedProcess(args, 0, self.kube(args[4:], value), '')
        output = io.StringIO()
        with patch.dict(sys.modules), patch.object(sys, 'argv', ['python', '--action', 'plan']), patch.object(sys, 'stdin', io.StringIO(json.dumps(self.bundle))), patch('subprocess.run', side_effect=run), patch('os.geteuid', return_value=0, create=True), contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as exit_result: exec(compile(code, '<loader>', 'exec'), {})
        self.assertEqual(exit_result.exception.code, 0)
        self.assertEqual(json.loads(output.getvalue())['status'], 'RELOADER_BOOTSTRAP_PLAN')
        self.assertEqual(self.kube.writes, [])


class PreviewTests(unittest.TestCase):
    def test_real_sources_and_access(self):
        contract, docs, access = preview.validate_sources(preview.read_sources(ROOT))
        self.assertEqual(contract['chart']['version'], '2.2.21')
        self.assertEqual(len(docs), 2)
        self.assertEqual(len(access), 3)

    def test_widened_rbac_or_network_is_rejected(self):
        files = preview.read_sources(ROOT)
        _, _, original = preview.validate_sources(files)
        for scenario in ('secret-write', 'workload-all', 'production', 'internet'):
            access = copy.deepcopy(original)
            if scenario == 'secret-write': access[0]['rules'][0]['verbs'].append('update')
            if scenario == 'workload-all': access[0]['rules'][2].pop('resourceNames')
            if scenario == 'production': access[1]['subjects'][0]['namespace'] = 'rag-production'
            if scenario == 'internet': access[2]['spec']['egress'][0]['to'][0]['ipBlock']['cidr'] = '0.0.0.0/0'
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): preview.validate_access(access)

    def test_bootstrap_extra_source_autosync_or_cluster_access_rejected(self):
        for scenario in ('autosync', 'destination', 'cluster', 'repository'):
            files = preview.read_sources(ROOT)
            key = preview.BOOT[0] if scenario == 'cluster' else preview.BOOT[1]
            doc = yaml.safe_load(files[key])
            if scenario == 'autosync': doc['spec']['syncPolicy']['automated'] = {}
            if scenario == 'destination': doc['spec']['destination']['namespace'] = 'rag-production'
            if scenario == 'cluster': doc['spec']['clusterResourceWhitelist'] = [{'group': '*', 'kind': '*'}]
            if scenario == 'repository': doc['spec']['sources'][0]['repoURL'] = 'https://other.invalid'
            files[key] = yaml.safe_dump(doc)
            with self.subTest(scenario=scenario), self.assertRaises(ValueError): preview.validate_sources(files)

    def test_contract_digest_or_hash_change_requires_review(self):
        files = preview.read_sources(ROOT)
        contract = json.loads(files[preview.FOLDER + 'chart-source.json'])
        contract['image']['digest'] = 'sha256:' + 'f' * 64
        files[preview.FOLDER + 'chart-source.json'] = json.dumps(contract)
        with self.assertRaises(ValueError): preview.validate_sources(files)


if __name__ == '__main__': unittest.main()
