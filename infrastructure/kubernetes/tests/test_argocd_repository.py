"""Fixtures localhost cho playbook kết nối repo; không dùng key/SSH/AWS thật."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import yaml

SOURCE = Path(__file__).resolve().parents[1] / 'ansible/playbooks/59-connect-github-repository.yml'
FAKE = r'''#!/usr/bin/env python3
import base64, json, os, pathlib, sys
p = pathlib.Path(os.environ['REPO_FIXTURE_STATE'])
s = json.loads(p.read_text())
a = sys.argv[1:]
s['calls'].append(a)
def finish(code=0, out=''):
    p.write_text(json.dumps(s))
    if out: print(out)
    sys.exit(code)
if any(x.startswith('--force') for x in a): finish(95, 'forbidden force')
if 'get' in a:
    assert '--ignore-not-found=true' in a
    assert 'jsonpath={.metadata.name}{"|"}{.metadata.labels.app\\.kubernetes\\.io/managed-by}' in a
    finish(out=('repo-nt548-github|' + s['owner']) if s['exists'] else '')
if 'diff' in a or 'apply' in a:
    data=sys.stdin.read()
    # Nội dung stdin được kiểm trong fixture, không xuất vào log của test.
    assert 'kind: Secret' in data and 'namespace: argocd' in data
    assert 'stringData:' not in data
    assert base64.b64encode(os.environ['FIXTURE_KEY'].encode()).decode() in data
    assert 'insecure' not in data.lower()
    assert '--server-side' in a and '--field-manager=nt548-repo-bootstrap' in a
    if 'diff' in a:
        finish(2 if s['mode']=='diff_error' else (0 if s['exists'] else 1), data)
    if s['mode']=='apply_error': finish(1, data)
    s['exists']=True; s['owner']='nt548-bootstrap'
    finish(out='secret/repo-nt548-github serverside-applied')
finish(96, 'unexpected command')
'''

class RepositoryConnectionFixtureTests(unittest.TestCase):
    def test_configuration_rerun_and_failure_paths(self):
        with tempfile.TemporaryDirectory(prefix='nt548-repository-fixture-') as temporary:
            root=Path(temporary)
            repo=root/'repo'
            playbooks=repo/'infrastructure/kubernetes/ansible/playbooks'
            playbooks.mkdir(parents=True)
            keys=root/'home/.ssh'
            keys.mkdir(parents=True)
            key=keys/'deploy-key'
            # Chỉ sinh key dùng một lần trong thư mục test, không có quyền Git/EC2.
            subprocess.run(['/usr/bin/ssh-keygen','-q','-t','ed25519','-N','','-C','fixture-only','-f',str(key)],check=True,capture_output=True,text=True)
            marker=key.read_text()
            encrypted=keys/'encrypted'
            subprocess.run(['/usr/bin/ssh-keygen','-q','-t','ed25519','-N','fixture-only-passphrase','-C','fixture-only','-f',str(encrypted)],check=True,capture_output=True,text=True)
            invalid=keys/'invalid'; invalid.write_text('FIXTURE_INVALID_KEY_DO_NOT_PRINT\n')
            public=keys/'deploy-key.pub'; public.write_text('fixture public')
            inside=repo/'key'; inside.write_text(marker)
            symlink=keys/'linked'; symlink.symlink_to(key)
            fake=root/'kubectl-fixture'; fake.write_text(FAKE); fake.chmod(0o700)
            statefile=root/'state.json'
            play=yaml.safe_load(SOURCE.read_text())[1]
            play['become']=False
            play['vars']['kubectl_argv']=[str(fake),'--kubeconfig','/fixture/admin.conf']
            target=playbooks/'59.yml'; target.write_text(yaml.safe_dump([play],allow_unicode=True,sort_keys=False))
            inventory=root/'hosts.yml'
            inventory.write_text(yaml.safe_dump({'all':{'children':{'control_plane':{'hosts':{'control-plane':{'ansible_connection':'local','ansible_python_interpreter':sys.executable}}}}}}))
            config=root/'ansible.cfg'; config.write_text('[defaults]\nhost_key_checking=True\nretry_files_enabled=False\n')
            env={k:v for k,v in os.environ.items() if not k.startswith(('ANSIBLE_', 'AWS_', 'TF_'))}
            env.update(ANSIBLE_CONFIG=str(config),ANSIBLE_NOCOLOR='1',REPO_FIXTURE_STATE=str(statefile),FIXTURE_KEY=marker)
            executable=Path(sys.executable).with_name('ansible-playbook')
            def run(mode='normal', path=key, state=None):
                state=state or {'mode':mode,'exists':mode=='foreign','owner':'foreign','calls':[]}
                state['calls']=[]
                statefile.write_text(json.dumps(state))
                command=[str(executable),'-i',str(inventory),str(target)]
                if path is not None:
                    command += ['-e',json.dumps({'argocd_repository_private_key_path':str(path)})]
                result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=60)
                assert marker.strip() not in result.stdout+result.stderr
                assert base64.b64encode(marker.encode()).decode() not in result.stdout+result.stderr
                assert encrypted.read_text().strip() not in result.stdout+result.stderr
                assert invalid.read_text().strip() not in result.stdout+result.stderr
                return result,json.loads(statefile.read_text())
            result,state=run()
            assert result.returncode==0, result.stdout+result.stderr
            assert re.search(r'changed=1\b',result.stdout)
            assert sum('apply' in call for call in state['calls'])==1
            print('PASS first configuration; Secret stays out of logs',flush=True)
            result,state=run(state=state)
            assert result.returncode==0 and re.search(r'changed=0\b',result.stdout), result.stdout+result.stderr
            assert not any('apply' in call for call in state['calls'])
            print('PASS rerun; changed=0',flush=True)
            # Cùng key nhưng định dạng file Windows/thiếu newline: probe và Secret
            # đều phải nhận bản LF chuẩn. Không biến đổi phần dữ liệu mật mã.
            for name,content in [('CRLF',marker.replace('\n','\r\n')),('missing_final_LF',marker.rstrip('\n'))]:
                key.write_bytes(content.encode())
                result,state=run()
                assert result.returncode==0 and re.search(r'changed=1\b',result.stdout), (name,result.stdout+result.stderr)
                assert sum('apply' in call for call in state['calls'])==1
                print('PASS normalize '+name+' for probe and Secret',flush=True)
            key.write_bytes(marker.encode())
            cases=[('missing_input',None),('missing_file',keys/'missing'),('public_key',public),('inside_repo',inside),('symlink',symlink)]
            for name,path in cases:
                result,state=run(path=path)
                assert result.returncode!=0 and not state['calls'], (name,result.stdout+result.stderr)
                print('PASS reject '+name,flush=True)
            for name,path in [('encrypted_key',encrypted),('invalid_key',invalid)]:
                result,state=run(path=path)
                assert result.returncode!=0 and not state['calls'], (name,result.stdout+result.stderr)
                assert 'Không mở được deploy key với passphrase rỗng' in result.stdout
                assert ('DEPLOY_KEY_ENCRYPTED' if name=='encrypted_key' else 'DEPLOY_KEY_FORMAT') in result.stdout, (name,result.stdout+result.stderr)
                print('PASS reject '+name+' before kubectl',flush=True)
            for mode in ('foreign','diff_error','apply_error'):
                result,state=run(mode)
                assert result.returncode!=0, result.stdout+result.stderr
                if mode!='apply_error': assert not any('apply' in call for call in state['calls'])
                print('PASS reject '+mode,flush=True)
        print('14 fixture scenarios passed; only disposable test keys, no SSH or AWS were used.',flush=True)


if __name__ == '__main__':
    unittest.main()
