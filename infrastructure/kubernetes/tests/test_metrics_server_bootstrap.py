"""Kiểm Plan/Apply/Verify với kubectl giả; không SSH hoặc ghi cluster thật."""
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
SOURCE = ROOT / 'infrastructure/kubernetes/ansible/playbooks/67-bootstrap-metrics-server-application.yml'
BOOTSTRAP = ROOT / 'gitops/bootstrap'
VALUES = ROOT / 'gitops/platform/metrics-server/values.yaml'

FAKE_KUBECTL = r'''
import copy, json, os, pathlib, sys, yaml
path = pathlib.Path(os.environ['METRICS_BOOTSTRAP_STATE'])
state = json.loads(path.read_text())
args = sys.argv[1:]
state['calls'].append(args)
mode = state['mode']

def done(code=0, output=''):
    path.write_text(json.dumps(state))
    if output:
        print(output if isinstance(output, str) else json.dumps(output))
    sys.exit(code)

if any(x.startswith('--force') or 'insecure' in x for x in args):
    done(98, 'forbidden option')
if 'get' in args:
    pos = args.index('get')
    resource, name = args[pos + 1:pos + 3]
    if resource == 'crd':
        properties = {} if mode == 'old_crd' else {'name': {'type': 'string'}}
        done(output={'spec': {'versions': [{'name': 'v1alpha1', 'schema': {'openAPIV3Schema': {'properties': {'spec': {'properties': {'clusterResourceWhitelist': {'items': {'properties': properties}}}}}}}}]}})
    if resource == 'secret':
        if args[args.index('-o') + 1] != 'name':
            done(98, 'Secret data read forbidden')
        done(1 if mode == 'missing_repo' else 0, 'secret/repo-nt548-github')
    if resource in ('appproject', 'application'):
        obj = state['objects'].get(resource)
        if any(x.startswith('jsonpath=') for x in args):
            owner = obj['metadata']['labels']['app.kubernetes.io/managed-by'] if obj else ''
            done(output=name + '|' + owner if obj else '')
        if obj is None:
            done(1, 'not found')
        obj = copy.deepcopy(obj)
        if mode == 'wide_project' and resource == 'appproject':
            obj['spec']['clusterResourceWhitelist'] = [{'group': '*', 'kind': '*'}]
        done(output=obj)
    if resource in ('deployment', 'apiservice'):
        done(output=resource + '/' + name if mode == 'existing_workload' else '')
if 'diff' in args or 'apply' in args:
    if '--server-side' not in args or '--field-manager=nt548-gitops-bootstrap' not in args:
        done(98, 'wrong apply mode')
    docs = list(yaml.safe_load_all(sys.stdin.read()))
    if [d['kind'] for d in docs] != ['AppProject', 'Application']:
        done(98, 'unexpected resources')
    if any(d['metadata']['namespace'] != 'argocd' for d in docs):
        done(98, 'wrong namespace')
    if 'diff' in args:
        different = any(state['objects'].get(k) != d for k, d in zip(('appproject', 'application'), docs))
        done(2 if mode == 'diff_error' else int(different), 'fixture diff' if different else '')
    if mode == 'partial_apply':
        state['objects']['appproject'] = docs[0]
        done(1, 'fixture partial apply error')
    state['objects'] = dict(zip(('appproject', 'application'), docs))
    done(output='bootstrap objects applied; no Sync')
done(97, 'unexpected kubectl call')
'''


class MetricsBootstrapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='nt548-metrics-bootstrap-')
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        repo = base / 'repo'
        playbooks = repo / 'infrastructure/kubernetes/ansible/playbooks'
        playbooks.mkdir(parents=True)
        bootstrap = repo / 'gitops/bootstrap'
        bootstrap.mkdir(parents=True)
        for name in ('metrics-server-project.yaml', 'metrics-server-application.yaml'):
            (bootstrap / name).write_text((BOOTSTRAP / name).read_text())
        values = repo / 'gitops/platform/metrics-server/values.yaml'
        values.parent.mkdir(parents=True)
        values.write_text(VALUES.read_text())

        fake = base / 'kubectl'
        fake.write_text('#!' + sys.executable + '\n' + FAKE_KUBECTL)
        fake.chmod(0o700)
        play = yaml.safe_load(SOURCE.read_text())[1]
        play['become'] = False
        play['vars']['kubectl_argv'] = [str(fake), '--kubeconfig', '/fixture/admin.conf']
        self.playbook = playbooks / '67.yml'
        self.playbook.write_text(yaml.safe_dump([play], sort_keys=False, allow_unicode=True))
        self.inventory = base / 'hosts.yml'
        self.inventory.write_text(yaml.safe_dump({'all': {'children': {'control_plane': {'hosts': {'control-plane': {'ansible_connection': 'local', 'ansible_python_interpreter': sys.executable}}}}}}))
        config = base / 'ansible.cfg'
        config.write_text('[defaults]\nhost_key_checking=True\nretry_files_enabled=False\n')
        self.statefile = base / 'state.json'
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('ANSIBLE_', 'AWS_', 'TF_'))}
        self.env.update(ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR='1', METRICS_BOOTSTRAP_STATE=str(self.statefile))

    def run_play(self, action=None, mode='normal', state=None):
        state = copy.deepcopy(state or {'objects': {}})
        state.update(mode=mode, calls=[])
        self.statefile.write_text(json.dumps(state))
        command = [sys.executable, '-m', 'ansible.cli.playbook', '-i', str(self.inventory), str(self.playbook)]
        if action:
            command += ['-e', json.dumps({'metrics_bootstrap_action': action})]
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=70)
        return result, json.loads(self.statefile.read_text())

    def test_default_plan_only_diffs(self):
        result, state = self.run_play()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('changed=0', result.stdout)
        self.assertIn('fixture diff', result.stdout)
        self.assertEqual(state['objects'], {})
        self.assertFalse(any('apply' in call for call in state['calls']))

    def test_apply_then_verify_and_rerun(self):
        first, state = self.run_play('apply')
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn('changed=1', first.stdout)
        self.assertEqual(set(state['objects']), {'appproject', 'application'})
        self.assertNotIn('automated', state['objects']['application']['spec']['syncPolicy'])
        second, state = self.run_play('apply', state=state)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn('changed=0', second.stdout)
        verified, state = self.run_play('verify', state=state)
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
        self.assertFalse(any('diff' in call or 'apply' in call for call in state['calls']))

    def test_blocks_foreign_owner_and_existing_workload(self):
        project = yaml.safe_load((BOOTSTRAP / 'metrics-server-project.yaml').read_text())
        project['metadata']['labels']['app.kubernetes.io/managed-by'] = 'other'
        foreign, state = self.run_play(state={'objects': {'appproject': project}})
        self.assertNotEqual(foreign.returncode, 0)
        self.assertFalse(any('apply' in call for call in state['calls']))
        existing, state = self.run_play(mode='existing_workload')
        self.assertNotEqual(existing.returncode, 0)
        self.assertFalse(any('apply' in call for call in state['calls']))

    def test_blocks_errors_and_widened_live_permissions(self):
        for mode in ('old_crd', 'missing_repo', 'diff_error'):
            with self.subTest(mode=mode):
                result, state = self.run_play('apply', mode=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any('apply' in call for call in state['calls']))
        applied, state = self.run_play('apply')
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        wide, _ = self.run_play('verify', mode='wide_project', state=state)
        self.assertNotEqual(wide.returncode, 0)


if __name__ == '__main__':
    unittest.main()
