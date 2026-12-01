"""Chạy playbook với action fixtures; không cài gói hay kết nối AWS."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

DOMAIN = Path(__file__).resolve().parents[1]
HAS_ANSIBLE = importlib.util.find_spec('ansible') is not None
FAKE = r'''
import json, os
from pathlib import Path
from ansible.plugins.action import ActionBase
class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        path = Path(os.environ['SKOPEO_FIXTURE'])
        state = json.loads(path.read_text())
        args = dict(self._task.args)
        module = args.pop('fixture_module')
        state['calls'].append(module)
        result = {'changed': False}
        if module == 'uri':
            result['content'] = 'fixture-token' if args['method'] == 'PUT' else json.dumps(state['identity'])
        elif module == 'stat':
            exists = state['manual'] if args['path'] == '/usr/local/bin/skopeo' else state['installed']
            result['stat'] = {'exists': exists, 'islnk': False, 'uid': 0}
        elif module == 'package_facts':
            result['ansible_facts'] = {'packages': {'skopeo': [{'version': state['version']}]} if state['installed'] else {}}
        elif module == 'command':
            argv = args['argv']
            if argv[0:2] == ['systemctl', 'show']:
                stdout = state['protection']
            elif argv == ['/usr/bin/python3', '-']:
                stdout = json.dumps({'status':'SKOPEO_APT_PLAN'})
                if state['bad_plan']: result.update(failed=True, msg='bad fixture plan')
            elif argv[0] == 'dpkg-query':
                stdout = state['version'] if state['installed'] else ''
            elif argv[0] == 'apt-mark':
                stdout = 'skopeo' if state['hold'] else ''
            elif argv[0] == '/usr/bin/skopeo':
                stdout = 'skopeo version 1.13.3' if state['installed'] else ''
            else: raise AssertionError('Unexpected command')
            result.update(stdout=stdout, stdout_lines=stdout.splitlines(), rc=0)
        elif module == 'apt':
            result['changed'] = not state['installed']
            state['installed'] = True
        elif module == 'dpkg_selections':
            result['changed'] = not state['hold']
            state['hold'] = True
        else: raise AssertionError('Unexpected module')
        path.write_text(json.dumps(state))
        return result
'''


@unittest.skipUnless(os.name == 'posix' and HAS_ANSIBLE, 'Cần WSL/Linux có Ansible')
class PlaybookTests(unittest.TestCase):
    def setUp(self):
        import yaml
        self.yaml = yaml
        self.tmp = tempfile.TemporaryDirectory(prefix='nt548-skopeo-fixture-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        play = root / 'ansible/playbooks/23-skopeo.yml'
        play.parent.mkdir(parents=True)
        (root / 'scripts').mkdir()
        shutil.copy(DOMAIN / 'scripts/check-skopeo-apt.py', root / 'scripts')
        data = yaml.safe_load((DOMAIN / 'ansible/playbooks/23-skopeo.yml').read_text())
        data[0]['gather_facts'] = False
        data[0]['become'] = False
        data[0]['pre_tasks'] = [{'ansible.builtin.set_fact': {'ansible_facts': {
            'distribution':'Ubuntu', 'distribution_version':'24.04', 'architecture':'x86_64',
            'all_ipv4_addresses':['10.50.0.87']}}}]
        self.transform(data)
        play.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
        plugins = root / 'plugins'; plugins.mkdir(); (plugins / 'skopeo_fixture.py').write_text(FAKE)
        self.config = root / 'ansible.cfg'; self.config.write_text('[defaults]\naction_plugins = '+str(plugins)+'\n')
        self.inventory = root / 'hosts.yml'
        self.inventory.write_text(yaml.safe_dump({'all':{'children':{'ci_agents':{'hosts':{'ci-linux-1':{
            'ansible_connection':'local', 'ci_private_ip':'10.50.0.87', 'ec2_instance_id':'i-083a5ca8475996e20'}}}}}}))
        self.play = play; self.guard = root / 'scripts/check-skopeo-apt.py'; self.state_path = root / 'state.json'
        self.state = {'calls':[], 'installed':False, 'manual':False, 'hold':False, 'bad_plan':False,
                      'version':'1.13.3+ds1-2ubuntu0.24.04.3',
                      'identity':{'accountId':'685623625363','region':'ap-southeast-2',
                                  'instanceId':'i-083a5ca8475996e20','privateIp':'10.50.0.87'},
                      'protection':'User=jenkins\nNoNewPrivileges=yes\nProtectSystem=strict'}
        self.save()
        self.env = {k:v for k,v in os.environ.items() if not k.startswith(('AWS_', 'ANSIBLE_', 'TF_'))}
        self.env.update(ANSIBLE_CONFIG=str(self.config), SKOPEO_FIXTURE=str(self.state_path))

    def transform(self, item):
        if isinstance(item, list):
            for value in item: self.transform(value)
        elif isinstance(item, dict):
            for key in list(item):
                if key.startswith('ansible.builtin.') and key.rsplit('.', 1)[1] in {
                        'uri','stat','package_facts','command','apt','dpkg_selections'}:
                    args = item.pop(key)
                    item['skopeo_fixture'] = {'fixture_module':key.rsplit('.',1)[1], **args}
                else: self.transform(item[key])

    def save(self): self.state_path.write_text(json.dumps(self.state))

    def run_play(self, action, extra=None):
        args = {'ci_skopeo_action':action,
                'ci_skopeo_expected_playbook_sha256':hashlib.sha256(self.play.read_bytes()).hexdigest(),
                'ci_skopeo_expected_guard_sha256':hashlib.sha256(self.guard.read_bytes()).hexdigest(),
                **(extra or {})}
        result = subprocess.run([sys.executable,'-m','ansible.cli.playbook','-i',str(self.inventory),
                                 str(self.play),'-e',json.dumps(args)], env=self.env,
                                capture_output=True,text=True,timeout=90,check=False)
        self.state = json.loads(self.state_path.read_text())
        return result.returncode, result.stdout + result.stderr

    def no_writes(self):
        self.assertFalse([x for x in self.state['calls'] if x in ('apt','dpkg_selections')])

    def test_plan_is_read_only(self):
        rc, out = self.run_play('plan'); self.assertEqual(rc, 0, out)
        self.assertIn('SKOPEO_APT_PLAN', out); self.no_writes()

    def test_wrong_identity_or_bad_plan_stops_before_writes(self):
        for field in ('wrong_identity', 'bad_plan', 'manual', 'protection'):
            with self.subTest(field=field):
                original = json.loads(json.dumps(self.state))
                if field == 'wrong_identity': self.state['identity']['accountId'] = '000000000000'
                elif field == 'protection': self.state['protection'] = 'User=jenkins\nNoNewPrivileges=no'
                else: self.state[field] = True
                self.save(); rc, out = self.run_play('apply'); self.assertNotEqual(rc, 0, out); self.no_writes()
                self.state = original; self.state['calls'] = []; self.save()

    def test_apply_verify_and_idempotent_repeat(self):
        rc, out = self.run_play('apply'); self.assertEqual(rc, 0, out)
        self.assertTrue(self.state['installed']); self.assertTrue(self.state['hold'])
        self.state['calls'] = []; self.save()
        rc, out = self.run_play('verify'); self.assertEqual(rc, 0, out); self.no_writes()
        rc, out = self.run_play('apply'); self.assertEqual(rc, 0, out); self.assertIn('changed=0', out)

    def test_verify_rejects_missing_or_wrong_version(self):
        rc, out = self.run_play('verify'); self.assertNotEqual(rc, 0, out)
        self.state.update(installed=True, hold=True, version='0.0.1'); self.save()
        rc, out = self.run_play('verify'); self.assertNotEqual(rc, 0, out)

    def test_wrong_source_hash_stops_before_writes(self):
        for key in ('ci_skopeo_expected_playbook_sha256', 'ci_skopeo_expected_guard_sha256'):
            with self.subTest(key=key):
                self.state['calls'] = []; self.save()
                rc, out = self.run_play('apply', {key:'0'*64})
                self.assertNotEqual(rc, 0, out); self.no_writes()


if __name__ == '__main__':
    unittest.main()
