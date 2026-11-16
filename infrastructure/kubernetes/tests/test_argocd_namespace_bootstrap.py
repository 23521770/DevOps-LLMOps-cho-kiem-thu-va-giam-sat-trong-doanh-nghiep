"""Kiểm bootstrap namespace bằng Ansible thật/kubectl giả, không SSH hoặc cloud."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[3]
PLAY = ROOT / 'infrastructure/kubernetes/ansible/playbooks/60-bootstrap-namespace-application.yml'
BOOTSTRAP = ROOT / 'gitops/bootstrap'
NAMES = ['rag-dev', 'rag-staging', 'rag-production', 'external-secrets']

FAKE = r'''
import copy, json, os, pathlib, sys, yaml
statefile = pathlib.Path(os.environ['BOOTSTRAP_FIXTURE_STATE'])
s = json.loads(statefile.read_text())
a = sys.argv[1:]
s['calls'].append(a)
mode = s['mode']
def finish(code=0, value=''):
    statefile.write_text(json.dumps(s))
    if value: print(value if isinstance(value, str) else json.dumps(value))
    sys.exit(code)
if any(x.startswith('--force') or 'insecure' in x for x in a): finish(98, 'forbidden option')
if 'get' in a:
    i = a.index('get'); resource, name = a[i+1:i+3]
    if resource == 'crd':
        names = {} if mode == 'old_crd' else {'name': {'type': 'string'}}
        finish(value={'spec': {'versions': [{'name': 'v1alpha1', 'schema': {'openAPIV3Schema': {'properties': {'spec': {'properties': {'clusterResourceWhitelist': {'items': {'properties': names}}}}}}}}]}})
    if resource == 'secret':
        if '-o' not in a or a[a.index('-o')+1] != 'name': finish(98, 'Secret data must not be read')
        finish(1 if mode == 'missing_repo' else 0, 'secret/repo-nt548-github')
    if resource in ('appproject', 'application'):
        obj = s['objects'].get(resource)
        if any(x.startswith('jsonpath=') for x in a):
            finish(value=(name+'|'+obj['metadata']['labels']['app.kubernetes.io/managed-by']) if obj else '')
        if not obj: finish(1, 'not found')
        obj = copy.deepcopy(obj)
        if resource == 'appproject' and mode == 'wide_project':
            obj['spec']['clusterResourceWhitelist'] = [{'group': '*', 'kind': '*'}]
        if resource == 'application':
            if mode == 'wrong_source': obj['spec']['source']['path'] = 'other'
            obj['status'] = {
                'sync': {'status': 'Synced' if s['synced'] else 'OutOfSync', 'revision': 'a'*40},
                'health': {'status': 'Degraded' if mode == 'unhealthy' else ('Healthy' if s['synced'] else 'Missing')},
                'resources': [{'kind': 'Namespace', 'name': n, 'status': 'Synced'} for n in s['names']]}
            if mode == 'extra_resource':
                obj['status']['resources'].append({'kind': 'Secret', 'name': 'unexpected', 'status': 'Synced'})
        finish(value=obj)
    if resource == 'namespace':
        if mode == 'missing_namespace': finish(1, 'not found')
        finish(value={'metadata': {'name': name, 'labels': {'environment': 'wrong' if mode == 'wrong_environment' else ('dev' if name == 'external-secrets' else name.removeprefix('rag-'))}}, 'status': {'phase': 'Active'}})
if 'diff' in a or 'apply' in a:
    if '--server-side' not in a or '--field-manager=nt548-gitops-bootstrap' not in a: finish(98, 'wrong apply mode')
    docs = list(yaml.safe_load_all(sys.stdin.read()))
    if [x['kind'] for x in docs] != ['AppProject', 'Application']: finish(98, 'wrong bootstrap resource set')
    if not all(x['metadata']['namespace'] == 'argocd' for x in docs): finish(98, 'wrong bootstrap namespace')
    if 'diff' in a:
        different = any(s['objects'].get(key) != value for key, value in zip(('appproject', 'application'), docs))
        finish(2 if mode == 'diff_error' else int(different), 'fixture diff' if different else '')
    if mode == 'partial_apply':
        s['objects']['appproject'] = docs[0]
        finish(1, 'fixture partial apply error')
    if mode == 'apply_error': finish(1, 'fixture apply error')
    s['objects'] = dict(zip(('appproject', 'application'), docs))
    finish(value='two bootstrap objects applied; no namespace created')
finish(97, 'unexpected command')
'''


class NamespaceBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='nt548-namespace-bootstrap-')
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        repo = base / 'repo'
        playbooks = repo / 'infrastructure/kubernetes/ansible/playbooks'
        playbooks.mkdir(parents=True)
        bootstrap = repo / 'gitops/bootstrap'
        bootstrap.mkdir(parents=True)
        self.docs = {}
        for kind, filename in [('appproject', 'namespaces-project.yaml'), ('application', 'namespaces-application.yaml')]:
            content = (BOOTSTRAP / filename).read_text()
            (bootstrap / filename).write_text(content)
            self.docs[kind] = yaml.safe_load(content)
        fake = base / 'kubectl'
        fake.write_text('#!' + sys.executable + '\n' + FAKE)
        fake.chmod(0o700)
        # Chỉ cô lập play thứ hai; import preflight có suite SSH giả riêng.
        play = yaml.safe_load(PLAY.read_text())[1]
        play['become'] = False
        play['vars']['kubectl_argv'] = [str(fake), '--kubeconfig', '/fixture/admin.conf']
        self.target = playbooks / '60.yml'
        self.target.write_text(yaml.safe_dump([play], sort_keys=False, allow_unicode=True))
        self.inventory = base / 'hosts.yml'
        self.inventory.write_text(yaml.safe_dump({'all': {'children': {'control_plane': {'hosts': {'control-plane': {'ansible_connection': 'local', 'ansible_python_interpreter': sys.executable}}}}}}))
        config = base / 'ansible.cfg'
        config.write_text('[defaults]\nhost_key_checking=True\nretry_files_enabled=False\n')
        self.statefile = base / 'state.json'
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('ANSIBLE_', 'AWS_', 'TF_'))}
        self.env.update(ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR='1', BOOTSTRAP_FIXTURE_STATE=str(self.statefile))

    def run_play(self, action=None, mode='normal', state=None, extra=()):
        state = copy.deepcopy(state or {'objects': {}, 'synced': False, 'names': NAMES})
        state.update(mode=mode, calls=[])
        self.statefile.write_text(json.dumps(state))
        command = [sys.executable, '-m', 'ansible.cli.playbook', '-i', str(self.inventory), str(self.target)]
        if action is not None:
            command += ['-e', json.dumps({'argocd_bootstrap_action': action})]
        result = subprocess.run(command + list(extra), env=self.env, capture_output=True, text=True, timeout=60)
        return result, json.loads(self.statefile.read_text())

    def assert_ok(self, result, changed):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, rf'changed={changed}\b')

    def test_manifest_permission_and_deletion_contract(self):
        project = self.docs['appproject']['spec']
        self.assertEqual(project['clusterResourceWhitelist'], [{'group': '', 'kind': 'Namespace', 'name': n} for n in NAMES])
        self.assertEqual(project['namespaceResourceBlacklist'], [{'group': '*', 'kind': '*'}])
        app = self.docs['application']
        self.assertNotIn('automated', app['spec']['syncPolicy'])
        self.assertNotIn('finalizers', app['metadata'])
        self.assertEqual(app['spec']['syncPolicy']['syncOptions'], ['FailOnSharedResource=true'])
        namespaces = list(yaml.safe_load_all((ROOT / 'gitops/platform/namespaces/namespaces.yaml').read_text()))
        self.assertEqual([n['metadata']['name'] for n in namespaces], NAMES)
        declared = yaml.safe_load(PLAY.read_text())[1]['vars']['namespace_environments']
        self.assertEqual(declared, {n['metadata']['name']: n['metadata']['labels']['environment'] for n in namespaces})
        for namespace in namespaces:
            self.assertEqual(namespace['metadata']['annotations']['argocd.argoproj.io/sync-options'], 'Prune=false,Delete=false')

    def test_plan_apply_rerun_and_verify(self):
        result, state = self.run_play()
        self.assert_ok(result, 0)
        self.assertFalse(any('apply' in c for c in state['calls']))
        result, state = self.run_play('apply', state=state)
        self.assert_ok(result, 1)
        self.assertEqual(sum('apply' in c for c in state['calls']), 1)
        result, state = self.run_play('apply', state=state)
        self.assert_ok(result, 0)
        self.assertFalse(any('apply' in c for c in state['calls']))
        result, state = self.run_play('verify', state=state)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('sync=OutOfSync', result.stdout)
        self.assertIn('health=Missing', result.stdout)
        self.assertIn('operation=chưa ghi nhận', result.stdout)
        self.assertFalse(any('apply' in c or 'diff' in c for c in state['calls']))
        state['synced'] = True
        result, state = self.run_play('verify', state=state)
        self.assert_ok(result, 0)
        self.assertFalse(any('apply' in c or 'diff' in c for c in state['calls']))

    def test_guard_and_command_errors(self):
        expectations = {
            'old_crd': 'CRD AppProject chưa hỗ trợ',
            'missing_repo': 'Chỉ đọc metadata repository Secret',
            'foreign_project': 'không thuộc nt548-bootstrap',
            'foreign_application': 'không thuộc nt548-bootstrap',
            'diff_error': 'Diff lỗi',
            'apply_error': 'fixture apply error',
        }
        for mode, message in expectations.items():
            with self.subTest(mode=mode):
                state = None
                if mode.startswith('foreign_'):
                    kind = 'appproject' if mode == 'foreign_project' else 'application'
                    obj = copy.deepcopy(self.docs[kind])
                    obj['metadata']['labels']['app.kubernetes.io/managed-by'] = 'someone-else'
                    state = {'objects': {kind: obj}, 'synced': False, 'names': NAMES}
                result, state = self.run_play('apply', mode, state)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(message, result.stdout)
                if mode != 'apply_error':
                    self.assertFalse(any('apply' in c for c in state['calls']))
        for action, extra in [('invalid', ()), ('apply', ('--check',))]:
            result, state = self.run_play(action, extra=extra)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertFalse(state['calls'])

    def test_verify_rejects_drift_and_missing_namespaces(self):
        state = {'objects': self.docs, 'synced': True, 'names': NAMES}
        for mode in ('wide_project', 'wrong_source', 'unhealthy', 'extra_resource', 'missing_namespace', 'wrong_environment'):
            with self.subTest(mode=mode):
                result, after = self.run_play('verify', mode, state)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(any('apply' in c or 'diff' in c for c in after['calls']))

    def test_partial_apply_can_be_retried(self):
        result, state = self.run_play('apply', 'partial_apply')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('appproject', state['objects'])
        self.assertNotIn('application', state['objects'])
        result, state = self.run_play('apply', state=state)
        self.assert_ok(result, 1)
        self.assertEqual(set(state['objects']), {'appproject', 'application'})


if __name__ == '__main__':
    unittest.main()
