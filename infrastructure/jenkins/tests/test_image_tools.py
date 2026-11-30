"""Chạy Ansible thật với modules giả; kiểm ranh giới ghi, lỗi và chạy lại."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

DOMAIN = Path(__file__).resolve().parents[1]
HAS_ANSIBLE = importlib.util.find_spec("ansible") is not None
MUTATING = {"apt", "user", "file", "copy", "lineinfile", "get_url", "unarchive", "template", "systemd_service"}
FAKE_ACTION = r'''
import json, os
from pathlib import Path
from ansible.plugins.action import ActionBase
from jinja2 import Environment, StrictUndefined

class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        path = Path(os.environ['IMAGE_TOOLS_FIXTURE'])
        state = json.loads(path.read_text())
        args = dict(self._task.args)
        module = args.pop('fixture_module')
        state['calls'].append({'module': module, 'args': args})
        result = {'changed': False}
        def save_file(name, content='', owner='root', mode='0644'):
            record = {'content':content,'owner':owner,'mode':mode}
            changed = state['files'].get(name) != record
            state['files'][name] = record
            return changed
        if module == 'uri':
            if args['method'] == 'PUT' and args['url'].endswith('/latest/api/token'):
                result['content'] = 'fixture-token'
            elif args['method'] == 'GET' and args['url'].endswith('/instance-identity/document'):
                # IMDS document có thể dùng content-type text/plain, không có .json.
                result['content'] = json.dumps(state['identity'])
            else:
                raise AssertionError('Unexpected fixture URI')
        elif module == 'slurp':
            if args['src'] == '/sys/kernel/security/apparmor/profiles':
                value = state['apparmor']
            elif args['src'] == '/proc/4321/uid_map':
                value = '0 1001 1\n1 231072 65536\n' if state['rootless']=='true' else '0 0 4294967295\n'
            else:
                value = state['files'][args['src']]['content']
            import base64
            result['content'] = base64.b64encode(value.encode()).decode()
        elif module == 'stat':
            record = state['files'].get(args['path'])
            result['stat'] = {'exists':record is not None}
            if record:
                result['stat'].update(islnk=record.get('symlink',False),uid=0 if record['owner']=='root' else 1001,pw_name=record['owner'])
        elif module == 'command':
            argv = args['argv']
            result.update(rc=0,stdout='',stderr='')
            if argv[:2] == ['sysctl','-n']:
                result['stdout'] = state['sysctls'][argv[2]]
            elif argv[:3] == ['getent','passwd','nt548-builder']:
                result['rc'] = 0 if state['builder'] else 2
                result['stdout'] = state['builder'] or ''
            elif argv == ['cat','/etc/nt548-buildkit/owner']:
                record = state['files'].get(argv[1])
                result.update(rc=0 if record else 1,stdout=record['content'].strip() if record else '')
            elif argv == ['id','-u','nt548-builder']:
                result['stdout'] = '1001'
            elif argv == ['pgrep','-u','nt548-builder','-x','buildkitd']:
                result['stdout'] = '4321'
            elif argv[:3] == ['systemctl','show','nt548-jenkins-agent']:
                if argv != ['systemctl','show','nt548-jenkins-agent','--property=User,NoNewPrivileges,ProtectSystem','--no-pager']:
                    raise AssertionError('Property systemctl bi tach sai argv')
                result['stdout'] = state['agent_protection']
            elif argv == ['systemctl','is-active','nt548-buildkit']:
                result.update(rc=0 if state['active'] else 3,stdout='active' if state['active'] else 'inactive')
            elif argv[-1:] == ['--version']:
                result.update(rc=0 if argv[0] in state['binaries'] else 127,stdout=state['binaries'].get(argv[0],''))
            elif argv[1:5] == ['--addr','unix:///run/nt548-buildkit/buildkitd.sock','debug','workers']:
                if not state['active']:
                    result.update(rc=1,stderr='no builder')
                else:
                    result['stdout'] = json.dumps([{'id':'fixture-worker','labels':{'org.mobyproject.buildkit.worker.executor':'oci','org.mobyproject.buildkit.worker.oci.process-mode':'sandbox','org.mobyproject.buildkit.worker.snapshotter':'native'},'buildkitVersion':{'version':'v0.35.0'}}])
            else:
                raise AssertionError('Command khong duoc phep: '+repr(argv))
            result['stdout_lines'] = result['stdout'].splitlines()
            result['failed'] = result['rc'] != 0
        elif module == 'apt':
            result['changed'] = not state['packages']
            state['packages'] = True
        elif module == 'user':
            value = 'nt548-builder:x:1001:988:NT548 rootless BuildKit:/var/lib/nt548-buildkit:/usr/sbin/nologin'
            result['changed'] = state['builder'] != value
            state['builder'] = value
        elif module == 'file':
            result['changed'] = save_file(args['path'],owner=args['owner'],mode=args['mode'])
        elif module == 'copy':
            result['changed'] = save_file(args['dest'],args['content'],args['owner'],args['mode'])
        elif module == 'lineinfile':
            old = state['files'][args['path']]['content']
            new = old if args['line'] in old.splitlines() else old+args['line']+'\n'
            result['changed'] = save_file(args['path'],new)
        elif module == 'get_url':
            if state.get('checksum_fail'):
                result.update(failed=True,msg='checksum mismatch')
            else:
                result['changed'] = save_file(args['dest'],args['checksum'])
        elif module == 'unarchive':
            dest = args['dest']
            if 'buildkit-' in dest:
                binary = dest+'/bin/buildctl'
                version = 'buildctl github.com/moby/buildkit v0.35.0'
            else:
                binary = dest+'/trivy'
                version = 'Version: 0.76.2'
            result['changed'] = binary not in state['binaries']
            state['binaries'][binary] = version
        elif module == 'template':
            source = Path(os.environ['IMAGE_TOOLS_TEMPLATES'])/Path(args['src']).name
            rendered = Environment(undefined=StrictUndefined).from_string(source.read_text()).render(task_vars)
            result['changed'] = save_file(args['dest'],rendered,args['owner'],args['mode'])
        elif module == 'systemd_service':
            result['changed'] = not state['active'] or args['state']=='restarted'
            state['active'] = True
        else:
            raise AssertionError('Module chua duoc phep: '+module)
        path.write_text(json.dumps(state))
        return result
'''


@unittest.skipUnless(os.name == "posix" and HAS_ANSIBLE, "Cần Linux/WSL và venv Ansible")
class ImageToolsTest(unittest.TestCase):
    def setUp(self):
        import yaml
        self.yaml = yaml
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-image-tools-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.playbook = self.base / "playbooks/20-image-tools.yml"
        self.playbook.parent.mkdir()
        shutil.copytree(DOMAIN / "ansible/vars", self.base / "vars")
        shutil.copytree(DOMAIN / "ansible/templates", self.base / "templates")
        data = yaml.safe_load((DOMAIN / "ansible/playbooks/20-image-tools.yml").read_text())
        data[0]["gather_facts"] = False
        data[0]["become"] = False
        data[0]["pre_tasks"] = [{"ansible.builtin.set_fact":{"ansible_facts":{
            "distribution":"Ubuntu","distribution_version":"24.04","architecture":"x86_64",
            "all_ipv4_addresses":["10.50.0.87"]}}}]
        self.transform(data)
        self.playbook.write_text(yaml.safe_dump(data,sort_keys=False,allow_unicode=True))
        self.plugins = self.base / "action_plugins"
        self.plugins.mkdir()
        (self.plugins / "image_tools_fixture.py").write_text(FAKE_ACTION)
        self.inventory = self.base / "hosts.yml"
        self.inventory.write_text(yaml.safe_dump({"all":{"children":{"ci_agents":{"hosts":{"ci-linux-1":{
            "ansible_connection":"local","ansible_facts":{"distribution":"Ubuntu","distribution_version":"24.04",
            "architecture":"x86_64","all_ipv4_addresses":["10.50.0.87"]},"ci_private_ip":"10.50.0.87",
            "ec2_instance_id":"i-083a5ca8475996e20"}}}}}}))
        self.config = self.base / "ansible.cfg"
        self.config.write_text('[defaults]\naction_plugins = '+str(self.plugins)+'\nretry_files_enabled = False\n')
        self.state_path = self.base / "state.json"
        self.state = {
            "files":{name:{"content":"ubuntu:100000:65536\n","owner":"root","mode":"0644"} for name in ('/etc/subuid','/etc/subgid')},
            "calls":[],"builder":None,"packages":False,"active":False,"binaries":{},"rootless":"true",
            "apparmor":"rootlesskit (unconfined)\n",
            "identity":{"accountId":"685623625363","region":"ap-southeast-2","instanceId":"i-083a5ca8475996e20","privateIp":"10.50.0.87"},
            "sysctls":{"kernel.unprivileged_userns_clone":"1","user.max_user_namespaces":"12415","kernel.apparmor_restrict_unprivileged_userns":"1"},
            "agent_protection":"User=jenkins\nNoNewPrivileges=yes\nProtectSystem=strict",
        }
        self.persist()
        self.env = {key:value for key,value in os.environ.items() if not key.startswith(('AWS_','ANSIBLE_','TF_'))}
        self.env.update(ANSIBLE_CONFIG=str(self.config),IMAGE_TOOLS_FIXTURE=str(self.state_path),IMAGE_TOOLS_TEMPLATES=str(self.base/'templates'))

    def transform(self, value):
        if isinstance(value, list):
            for entry in value:
                self.transform(entry)
        elif isinstance(value, dict):
            for key in list(value):
                if key.startswith('ansible.builtin.') and key.rsplit('.',1)[1] in MUTATING | {'command','stat','slurp','uri'}:
                    args=value.pop(key)
                    value['image_tools_fixture']={'fixture_module':key.rsplit('.',1)[1],**args}
                else:
                    self.transform(value[key])

    def persist(self):
        self.state_path.write_text(json.dumps(self.state))

    def run_action(self, action='plan', extra=None):
        args={'ci_image_tools_action':action,**(extra or {})}
        result=subprocess.run([sys.executable,'-m','ansible.cli.playbook','-i',str(self.inventory),str(self.playbook),'-e',json.dumps(args)],env=self.env,capture_output=True,text=True,timeout=100,check=False)
        self.state=json.loads(self.state_path.read_text())
        return result.returncode,result.stdout+result.stderr

    def assert_no_mutation(self):
        self.assertFalse([entry for entry in self.state['calls'] if entry['module'] in MUTATING])

    def test_plan_is_read_only(self):
        rc,output=self.run_action()
        self.assertEqual(rc,0,output)
        self.assertIn('WOULD_ENSURE',output)
        self.assert_no_mutation()

    def test_apply_verify_and_idempotent_rerun(self):
        rc,output=self.run_action('apply')
        self.assertEqual(rc,0,output)
        self.assertTrue(self.state['active'])
        self.assertIn('nt548-builder:231072:65536',self.state['files']['/etc/subuid']['content'])
        self.state['calls']=[]
        self.persist()
        rc,output=self.run_action('verify')
        self.assertEqual(rc,0,output)
        self.assert_no_mutation()
        rc,output=self.run_action('apply')
        self.assertEqual(rc,0,output)
        self.assertIn('changed=0',output)

    def test_wrong_host_or_action_stops_before_writes(self):
        for extra in ({'ci_private_ip':'10.50.0.15'},{'ec2_instance_id':'i-00000000000000000'},{'ci_image_tools_action':'destroy'}):
            with self.subTest(extra=extra):
                rc,output=self.run_action('apply',extra)
                self.assertNotEqual(rc,0,output)
                self.assert_no_mutation()

    def test_wrong_imds_identity_stops_before_writes(self):
        for field, value in [('accountId', '000000000000'), ('region', 'ap-southeast-1'),
                             ('instanceId', 'i-00000000000000000'), ('privateIp', '10.50.0.15')]:
            with self.subTest(field=field):
                original = self.state['identity'][field]
                self.state['identity'][field] = value
                self.persist()
                rc, output = self.run_action('apply')
                self.assertNotEqual(rc, 0, output)
                self.assert_no_mutation()
                self.state['identity'][field] = original
                self.state['calls'] = []
                self.persist()

    def test_overlapping_uid_range_and_foreign_path_stop_before_writes(self):
        self.state['files']['/etc/subuid']['content']='other:240000:65536\n'
        self.persist()
        rc,output=self.run_action('apply')
        self.assertNotEqual(rc,0,output)
        self.assert_no_mutation()
        self.state['files']['/etc/subuid']['content']='ubuntu:100000:65536\n'
        self.state['files']['/etc/nt548-buildkit']={'content':'','owner':'root','mode':'0755'}
        self.persist()
        rc,output=self.run_action('apply')
        self.assertNotEqual(rc,0,output)
        self.assert_no_mutation()

    def test_missing_apparmor_or_weakened_agent_is_rejected(self):
        original=copy.deepcopy(self.state)
        for change in ({'apparmor':''},{'agent_protection':'User=jenkins\nNoNewPrivileges=no\nProtectSystem=strict'}):
            self.state=copy.deepcopy(original)
            self.state.update(change)
            self.persist()
            rc,output=self.run_action('apply')
            self.assertNotEqual(rc,0,output)
            self.assert_no_mutation()

    def test_failed_download_stops_before_extract_and_retry_recovers(self):
        self.state['checksum_fail']=True
        self.persist()
        rc,output=self.run_action('apply')
        self.assertNotEqual(rc,0,output)
        self.assertFalse([entry for entry in self.state['calls'] if entry['module'] in {'unarchive','systemd_service'}])
        self.state['checksum_fail']=False
        self.persist()
        rc,output=self.run_action('apply')
        self.assertEqual(rc,0,output)

    def test_verify_rejects_wrong_version_and_nonrootless_worker(self):
        rc,output=self.run_action('apply')
        self.assertEqual(rc,0,output)
        original=copy.deepcopy(self.state)
        self.state['binaries']['/opt/jenkins/tools/trivy-0.76.2/trivy']='Version: 0.1.0'
        self.persist()
        rc,output=self.run_action('verify')
        self.assertNotEqual(rc,0,output)
        self.state=copy.deepcopy(original)
        self.state['rootless']='false'
        self.persist()
        rc,output=self.run_action('verify')
        self.assertNotEqual(rc,0,output)


if __name__ == '__main__':
    unittest.main()
