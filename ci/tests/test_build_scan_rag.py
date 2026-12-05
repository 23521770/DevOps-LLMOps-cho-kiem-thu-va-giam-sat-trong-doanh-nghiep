"""Git/BuildKit/Trivy giả để kiểm build RAG; không tải Torch hoặc gọi cloud."""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / 'build-scan-rag.py'
m = None
if os.name == 'posix':
    spec = importlib.util.spec_from_file_location('rag_build', SOURCE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Cần Linux user thường.')
class RagBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.repo, self.workspace = self.base/'repo', self.base/'agent'
        self.repo.mkdir()
        self.workspace.mkdir()
        for name in m.REQUIRED:
            path = self.repo/m.PREFIX/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture')
        (self.repo/m.PREFIX/'rag_prototype/.env.example').write_text('EXAMPLE_ONLY=\n')
        (self.repo/m.PREFIX/'rag_prototype/Dockerfile').write_text('FROM base@sha256:'+'1'*64+' AS base\nFROM base AS dependencies\nFROM scratch AS source\nFROM base\n')
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.commit()
        self.args = argparse.Namespace(action='run', repo=str(self.repo), workspace=str(self.workspace),
                                       expected_commit=self.sha, buildctl=str(self.base/'buildctl'), trivy=str(self.base/'trivy'))
        for name in ('buildctl', 'trivy'):
            path = self.base/name
            path.write_text('fixture')
            path.chmod(0o755)
        self.flag = ''
        self.calls = []
        self.patchers = [mock.patch.object(m, 'resources', return_value={'memory_available_mib':3072,'disk_available_mib':24576}),
                         mock.patch.object(m.COMMON, 'command', side_effect=self.command)]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], text=True).strip()

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'fixture')
        self.sha = self.git('rev-parse', 'HEAD')

    def command(self, command, log, cwd, env, timeout):
        self.calls.append(command)
        self.assertFalse(any(key.startswith(('AWS_', 'TRIVY_', 'OPENAI_', 'HF_TOKEN')) for key in env))
        if command[0] == self.args.buildctl:
            if self.flag == 'build_error': return 1
            self.assertIn('filename=rag_prototype/Dockerfile', command)
            self.assertIn('label:'+m.LABEL+'='+self.sha, command)
            self.assertNotIn('--allow', command)
            context = Path(next(value.split('=',1)[1] for value in command if value.startswith('context=')))
            self.assertFalse((context/'rag_prototype/.env.example').exists())
            data = {'os':'linux','architecture':'amd64','config':{'Cmd':m.CMD,'Labels':{m.LABEL:self.sha},'Env':['PYTHONPATH=/app']}}
            if self.flag == 'wrong_revision': data['config']['Labels'][m.LABEL] = '0'*40
            if self.flag == 'credential_env': data['config']['Env'].append('AWS_PROFILE=fixture')
            raw = json.dumps(data).encode()
            self.identity = 'sha256:'+hashlib.sha256(raw).hexdigest()
            self.image = Path(next(value.split('dest=',1)[1] for value in command if value.startswith('type=docker,')))
            with tarfile.open(self.image,'w') as archive:
                for name, payload in [('manifest.json',json.dumps([{'Config':'config.json'}]).encode()),('config.json',raw)]:
                    member=tarfile.TarInfo(name);member.size=len(payload);archive.addfile(member,io.BytesIO(payload))
            return 0
        now=datetime.now(timezone.utc)
        if '--version' in command:
            updated=now-timedelta(hours=73 if self.flag=='stale_db' else 1)
            log.write_text(json.dumps({'Version':'0.76.2','VulnerabilityDB':{'UpdatedAt':updated.isoformat()}}))
            return 0
        if self.flag == 'scanner_error': return 2
        rows=[{'Class':'os-pkgs','Type':'wolfi','Packages':[{'Name':'python-3.11'}],'Vulnerabilities':[]}]
        if self.flag != 'no_python': rows.append({'Class':'lang-pkgs','Type':'python-pkg','Packages':[{'Name':'torch'}],'Vulnerabilities':[]})
        if self.flag == 'high': rows[-1]['Vulnerabilities']=[{'Severity':'HIGH','VulnerabilityID':'CVE-fixture'}]
        if self.flag == 'empty_os': rows[0]['Packages']=[]
        report={'SchemaVersion':2,'ArtifactType':'container_image','CreatedAt':now.isoformat(),
                'Metadata':{'ImageID':self.identity,'OS':{'Family':'wolfi'}},'Results':rows}
        if self.flag == 'wrong_image': report['Metadata']['ImageID']='sha256:'+'0'*64
        Path(command[command.index('--output')+1]).write_text(json.dumps(report))
        if self.flag == 'tampered_archive':
            with self.image.open('ab') as stream: stream.write(b'changed')
        return 1 if self.flag=='high' else 0

    def test_plan_creates_no_artifact_and_reads_only_committed_source(self):
        self.args.action='plan'
        (self.repo/m.PREFIX/'rag_prototype/.env').write_text('LOCAL_ONLY=1')
        (self.repo/m.PREFIX/'rag_prototype/service.py').write_text('uncommitted')
        files=m.source_files(self.repo,self.sha)
        self.assertEqual(files['rag_prototype/service.py'][0],b'fixture')
        self.assertFalse(any(name.endswith('.env') for name in files))
        code,result=m.execute(self.args)
        self.assertEqual((code,result['status']),(0,'PLAN'))
        self.assertFalse(self.calls)
        self.assertFalse((self.workspace/'rag-image-reviews').exists())

    def test_success_scans_wolfi_and_python_and_cleans_context(self):
        with mock.patch.dict(os.environ,{'AWS_ACCESS_KEY_ID':'fixture','HF_TOKEN':'fixture'}):
            code,result=m.execute(self.args)
        self.assertEqual((code,result['status']),(0,'PASS'))
        self.assertEqual((result['os_packages'],result['python_packages']),(1,1))
        self.assertEqual(result['archive_sha256'],m.COMMON.checksum(self.image))
        self.assertFalse(result['published'] or result['quality_verified'] or result['runtime_smoke_verified'])
        self.assertFalse(list(Path(result['artifacts']).glob('context-*')))

    def test_build_failure_never_scans(self):
        self.flag='build_error'
        self.assertEqual(m.execute(self.args)[0],2)
        self.assertEqual(len(self.calls),1)

    def test_high_is_fail_but_scanner_incomplete_or_tampered_evidence_is_error(self):
        for flag in ('high','scanner_error','no_python','empty_os','wrong_image','wrong_revision','credential_env','stale_db','tampered_archive'):
            self.flag=flag
            with self.subTest(flag=flag):
                code,result=m.execute(self.args)
                self.assertEqual((code,result['status']),(1,'FAIL') if flag=='high' else (2,'ERROR'))

    def test_context_rejects_committed_secret_symlink_and_unpinned_base(self):
        for name in ('rag_prototype/.env','rag_prototype/private.key'):
            path=self.repo/m.PREFIX/name;path.write_text('fixture-only');self.commit()
            with self.assertRaises(ValueError): m.source_files(self.repo,self.sha)
            path.unlink()
        link=self.repo/m.PREFIX/'rag_prototype/link'
        link.symlink_to('/etc/passwd');self.commit()
        with self.assertRaisesRegex(ValueError,'symlink'): m.source_files(self.repo,self.sha)
        link.unlink()
        (self.repo/m.PREFIX/'rag_prototype/Dockerfile').write_text('FROM python:latest\n')
        self.commit()
        with self.assertRaisesRegex(ValueError,'pin SHA'): m.source_files(self.repo,self.sha)

    def test_wrong_commit_and_shared_frontend_lock_stop_build(self):
        with self.assertRaises(ValueError): m.source_files(self.repo,'0'*40)
        folder=self.workspace/'frontend-image-reviews';folder.mkdir()
        with (folder/'.build.lock').open('a') as stream:
            m.fcntl.flock(stream.fileno(),m.fcntl.LOCK_EX|m.fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError,'build frontend/RAG'): m.execute(self.args)
        self.assertFalse(self.calls)

    def test_memory_and_disk_preflight_fail_before_execution(self):
        self.patchers[0].stop()
        for available,free in ((1024,25*1024**3),(4096,19*1024**3)):
            with mock.patch.object(m.Path,'read_text',return_value=f'MemTotal: 4194304 kB\nMemAvailable: {available*1024} kB\n'), \
                 mock.patch.object(m.shutil,'disk_usage',return_value=mock.Mock(free=free)):
                with self.assertRaises(ValueError): m.resources(self.workspace)
        self.assertFalse(self.calls)

    def test_jenkins_summary_is_private_and_repeat_or_escape_stops_before_build(self):
        import sys
        command=['build-scan-rag.py','--action','run','--repo',str(self.repo),'--expected-commit',self.sha,
                 '--workspace',str(self.workspace),'--buildctl',self.args.buildctl,'--trivy',self.args.trivy,
                 '--summary-output','.ci-rag-review/build-17-image.json']
        with mock.patch.object(sys,'argv',command), mock.patch.object(m,'execute',return_value=(0,{'status':'PASS'})), redirect_stdout(io.StringIO()):
            self.assertEqual(m.main(),0)
        output=self.repo/'.ci-rag-review/build-17-image.json'
        self.assertEqual(output.stat().st_mode & 0o777,0o600)
        for value in ('.ci-rag-review/build-17-image.json','../escape.json'):
            command[-1]=value
            with mock.patch.object(sys,'argv',command), mock.patch.object(m,'execute') as execute, redirect_stdout(io.StringIO()):
                self.assertEqual(m.main(),2)
                execute.assert_not_called()

    def test_unsafe_metadata_parent_stops_before_build(self):
        import sys
        parent=self.repo/'.ci-rag-review'
        parent.mkdir();parent.chmod(0o755)
        command=['build-scan-rag.py','--action','run','--repo',str(self.repo),'--expected-commit',self.sha,
                 '--buildctl',self.args.buildctl,'--trivy',self.args.trivy,
                 '--summary-output','.ci-rag-review/build-17-image.json']
        with mock.patch.object(sys,'argv',command), mock.patch.object(m,'execute') as execute, redirect_stdout(io.StringIO()):
            self.assertEqual(m.main(),2)
            execute.assert_not_called()


if __name__=='__main__':
    unittest.main()
