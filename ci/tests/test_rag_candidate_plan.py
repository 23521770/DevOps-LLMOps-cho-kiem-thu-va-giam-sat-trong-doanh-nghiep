"""Artifact/OCI/Git/role/ECR giả cho Plan RAG; không registry hoặc model thật."""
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

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FRONT = load('rag_archive_fixture', HERE / 'test_verify_frontend_candidate.py')
OCI_FIXTURE = load('rag_oci_fixture', HERE / 'test_prepare_frontend_oci.py')
REGISTRY_FIXTURE = load('rag_registry_fixture', HERE / 'test_plan_frontend_ecr.py')
RAG = PLAN = None
if os.name == 'posix':
    RAG = load('rag_candidate_under_test', HERE.parent / 'verify-rag-candidate.py')
    PLAN = load('rag_plan_under_test', HERE.parent / 'plan-rag-ecr.py')


def rag_fixture(owner):
    fixture = FRONT.CandidateProofTests('runTest')
    fixture.setUp()
    owner.addCleanup(fixture.doCleanups)
    fixture.config = json.dumps({'os':'linux','architecture':'amd64',
        'config':{'Cmd':RAG.RAG.CMD,'Labels':{RAG.RAG.LABEL:fixture.commit}},
        'rootfs':{'type':'layers','diff_ids':['sha256:'+fixture.layer_digest]}}).encode()
    fixture.config_digest = hashlib.sha256(fixture.config).hexdigest()
    fixture.manifest[0]['Config'] = 'blobs/sha256/' + fixture.config_digest
    fixture.write_archive()
    identity = 'sha256:' + fixture.config_digest
    fixture.report['Metadata'] = {'ImageID':identity,'OS':{'Family':'wolfi'}}
    fixture.report['Results'] = [{'Class':'os-pkgs','Type':'wolfi','Packages':[{'Name':'python-3.11'}]},
                                 {'Class':'lang-pkgs','Type':'python-pkg','Packages':[{'Name':'torch'}]}]
    fixture.summary.update(scope='rag_build_scan_only',config_digest=identity,
        archive_sha256=RAG.ARCHIVE.BUILD.checksum(fixture.path/'image.tar'),os_packages=1,python_packages=1,
        published=False,model_called=False,quality_verified=False,runtime_smoke_verified=False,
        context_files=len(RAG.RAG.REQUIRED),context_bytes=0)
    fixture.source = {'source_commit':fixture.commit,'files':{name:{'sha256':'f'*64,'bytes':0} for name in RAG.RAG.REQUIRED}}
    (fixture.path/'source-manifest.json').write_text(json.dumps(fixture.source))
    fixture.write_json()
    return fixture


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Cần Linux user thường.')
class RagArtifactTests(unittest.TestCase):
    def setUp(self):
        self.fixture = rag_fixture(self)

    def verify(self):
        return RAG.verify(self.fixture.path,self.fixture.commit)

    def test_rag_layers_source_and_python_inventory_pass_without_release_claims(self):
        proof = self.verify()
        self.assertEqual(proof['status'],'RAG_CANDIDATE_PROOF_OK')
        self.assertEqual(proof['python_packages'],1)
        for key in ('registry_pushed','jenkins_success_verified','quality_verified','runtime_smoke_verified'):
            self.assertIs(proof[key],False)

    def test_wrong_command_revision_or_credential_env_rejected(self):
        for change in ('command','revision','credential'):
            fixture = rag_fixture(self)
            config = json.loads(fixture.config)
            if change == 'command':config['config']['Cmd']=['nginx','-g','daemon off;']
            elif change == 'revision':config['config']['Labels'][RAG.RAG.LABEL]='b'*40
            else:config['config']['Env']=['AWS_BEARER_TOKEN_BEDROCK=fixture-only']
            fixture.config=json.dumps(config).encode()
            fixture.config_digest=hashlib.sha256(fixture.config).hexdigest()
            fixture.manifest[0]['Config']='blobs/sha256/'+fixture.config_digest
            fixture.write_archive()
            with self.subTest(change=change),self.assertRaises(ValueError):
                RAG.verify(fixture.path,fixture.commit)

    def test_tampered_layer_is_rejected_even_with_updated_archive_checksum(self):
        self.fixture.write_archive(layer=b'modified')
        self.fixture.summary['archive_sha256']=RAG.ARCHIVE.BUILD.checksum(self.fixture.path/'image.tar')
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'(?i)layer'):
            self.verify()

    def test_missing_python_or_wrong_image_report_is_rejected(self):
        self.fixture.report['Results'].pop()
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'Python'):
            self.verify()
        self.fixture.report['Metadata']['ImageID']='sha256:'+'0'*64
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'image'):
            self.verify()

    def test_high_finding_and_stale_database_block_candidate(self):
        self.fixture.report['Results'][1]['Vulnerabilities']=[{'Severity':'HIGH'}]
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'HIGH'):
            self.verify()
        self.fixture.report['Results'][1]['Vulnerabilities']=[]
        self.fixture.db['VulnerabilityDB']['UpdatedAt']=(datetime.now(timezone.utc)-timedelta(hours=73)).isoformat()
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'72'):
            self.verify()

    def test_source_count_commit_and_extra_release_claim_are_rejected(self):
        self.fixture.source['source_commit']='b'*40
        (self.fixture.path/'source-manifest.json').write_text(json.dumps(self.fixture.source))
        with self.assertRaisesRegex(ValueError,'manifest'):
            self.verify()
        self.fixture.source['source_commit']=self.fixture.commit
        (self.fixture.path/'source-manifest.json').write_text(json.dumps(self.fixture.source))
        self.fixture.summary['context_files']+=1
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'count'):
            self.verify()
        self.fixture.summary['context_files']-=1
        self.fixture.summary['quality_verified']=True
        self.fixture.write_json()
        with self.assertRaisesRegex(ValueError,'claim'):
            self.verify()

    def test_rag_oci_preserves_config_and_dispatches_rag_verifier(self):
        fixture=OCI_FIXTURE.OciProofTests('runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.config=json.loads(self.fixture.config)
        fixture.layer=self.fixture.layer
        fixture.write_oci()
        def fake_copy(args,**kwargs):
            self.assertTrue(args[-1].endswith(':rag'))
            self.assertFalse(any(key.startswith('AWS_') for key in kwargs['env']))
            Path(args[-1].removeprefix('oci-archive:').removesuffix(':rag')).write_bytes(fixture.path.read_bytes())
            return subprocess.CompletedProcess(args,0,'','')
        with mock.patch.object(PLAN.OCI,'check_tool',return_value=Path('/usr/bin/skopeo')), \
             mock.patch.object(PLAN.OCI.subprocess,'run',side_effect=fake_copy):
            result=PLAN.OCI.prepare(self.fixture.path,fixture.output,self.fixture.commit,image_kind='rag')
        self.assertEqual(result['status'],'RAG_OCI_PREPARED')
        self.assertIs(result['pushed'],False)
        self.assertIs(result['quality_verified'],False)
        self.assertEqual(result['source_manifest_sha256'],self.verify()['source_manifest_sha256'])

    def test_symlinked_scan_is_rejected(self):
        path=self.fixture.path/'trivy.json'
        target=self.fixture.path/'other.json';path.rename(target);path.symlink_to(target)
        with self.assertRaisesRegex(ValueError,'bằng chứng'):
            self.verify()


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Cần Linux user thường.')
class RagRegistryPlanTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.repo=self.root/'repo';self.repo.mkdir()
        self.git('init','-q');self.git('config','user.name','Fixture');self.git('config','user.email','fixture@example.invalid')
        for name in RAG.RAG.REQUIRED:
            path=self.repo/RAG.RAG.PREFIX/name
            path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
        (self.repo/RAG.RAG.PREFIX/'rag_prototype/Dockerfile').write_text('FROM base@sha256:'+'1'*64+'\n')
        self.commit()
        self.candidate=self.git('rev-parse','HEAD');self.main=self.candidate
        self.git('update-ref','refs/remotes/origin/main',self.main)
        context=PLAN.source_proof(self.repo,self.candidate,self.main)['context']
        self.run=self.root/'run';self.run.mkdir(mode=0o700)
        (self.run/'source-manifest.json').write_text(json.dumps({'source_commit':self.candidate,'files':context}))
        self.oci=self.root/'oci';self.oci.mkdir(mode=0o700)
        (self.oci/'image.oci.tar').write_bytes(b'fixture');(self.oci/'image.oci.tar').chmod(0o600)
        self.proof={key:'sha256:'+'a'*64 for key in ('archive_sha256','config_digest','summary_sha256','source_manifest_sha256','report_sha256','db_metadata_sha256')}
        self.converted={'oci_manifest_digest':'sha256:'+'c'*64,'oci_config_digest':'sha256:'+'a'*64,'oci_archive_sha256':'sha256:'+'d'*64,'layers':1}
        self.receipt={'status':'RAG_OCI_PREPARED','image_kind':'rag','source_commit':self.candidate,
            'source_run_dir':str(self.run),'candidate_dir':str(self.oci),**self.converted,
            'source_archive_sha256':self.proof['archive_sha256'],'source_config_digest':self.proof['config_digest'],
            **{key:value for key,value in self.proof.items() if key.endswith('_sha256') and key!='archive_sha256'}}
        self.write_receipt()
        for patcher in (mock.patch.object(PLAN.PROOF,'verify',return_value=self.proof),
                        mock.patch.object(PLAN.OCI,'docker_config',return_value={}),
                        mock.patch.object(PLAN.OCI,'check_oci',return_value=self.converted)):
            patcher.start();self.addCleanup(patcher.stop)
        self.session=REGISTRY_FIXTURE.FakeSession()

    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.repo),*args],text=True).strip()

    def commit(self):
        self.git('add','-A');self.git('commit','-qm','fixture')

    def write_receipt(self):
        path=self.oci/'proof.json';path.write_text(json.dumps(self.receipt));path.chmod(0o600)

    def plan(self):
        return PLAN.plan(self.session,self.repo,self.run,self.oci,self.candidate,self.main)

    def test_read_only_plan_binds_oci_and_only_calls_read_aws_methods(self):
        result=self.plan()
        self.assertEqual(result['status'],'RAG_ECR_READ_ONLY_PLAN')
        self.assertEqual(result['tag'],'rag-'+self.candidate[:12])
        self.assertEqual(result['oci']['oci_manifest_digest'],self.converted['oci_manifest_digest'])
        self.assertEqual([call[0] for call in self.session.calls],['client','client','describe_repositories','describe_images'])
        for key in ('pushed','deployed','model_called','release_eligible','jenkins_job_success_verified'):
            self.assertIs(result[key],False)

    def test_changed_dockerfile_corpus_ignore_or_new_file_rejects_old_image_before_aws(self):
        for name in ('rag_prototype/Dockerfile','datasets_raw/bidding_knowledge_corpus.jsonl','.dockerignore','rag_prototype/new.py'):
            path=self.repo/RAG.RAG.PREFIX/name
            original=path.read_bytes() if path.exists() else None
            path.write_text('new file')
            self.commit();self.main=self.git('rev-parse','HEAD');self.git('update-ref','refs/remotes/origin/main',self.main)
            with self.subTest(name=name),self.assertRaises(ValueError):self.plan()
            if original is None:path.unlink()
            else:path.write_bytes(original)
            self.commit();self.main=self.git('rev-parse','HEAD');self.git('update-ref','refs/remotes/origin/main',self.main)
        self.assertFalse(self.session.calls)

    def test_changed_source_manifest_or_oci_receipt_is_rejected(self):
        path=self.run/'source-manifest.json';original=path.read_bytes()
        path.write_text(json.dumps({'files':{}}))
        with self.assertRaisesRegex(ValueError,'manifest'):self.plan()
        path.write_bytes(original)
        self.receipt['image_kind']='frontend';self.write_receipt()
        with self.assertRaisesRegex(ValueError,'receipt'):self.plan()
        self.assertFalse(self.session.calls)

    def test_wrong_role_static_credential_or_mutable_repository_is_rejected(self):
        for key,value in (('method','env'),('account','000000000000'),('arn','wrong-role'),('mutability','MUTABLE')):
            old=getattr(self.session,key);setattr(self.session,key,value)
            with self.subTest(key=key),self.assertRaises(ValueError):self.plan()
            setattr(self.session,key,old)

    def test_existing_same_digest_is_reported_and_conflicting_tag_blocks(self):
        self.session.digest=self.converted['oci_manifest_digest']
        self.assertTrue(self.plan()['tag_exists'])
        self.session.digest='sha256:'+'f'*64
        with self.assertRaisesRegex(ValueError,'digest khác'):self.plan()

    def test_dirty_checkout_and_public_oci_directory_block_before_aws(self):
        path=self.repo/'untracked';path.write_text('fixture')
        with self.assertRaisesRegex(ValueError,'sạch'):self.plan()
        path.unlink();self.oci.chmod(0o755)
        with self.assertRaisesRegex(ValueError,'quyền riêng'):self.plan()
        self.assertFalse(self.session.calls)

    def test_same_context_ancestor_allows_automation_only_main_commit(self):
        (self.repo/'ci').mkdir();(self.repo/'ci/new-helper.py').write_text('fixture')
        self.commit();self.main=self.git('rev-parse','HEAD');self.git('update-ref','refs/remotes/origin/main',self.main)
        result=self.plan()
        self.assertEqual(result['source']['candidate_commit'],self.candidate)
        self.assertEqual(result['source']['local_main_commit'],self.main)

    def test_changed_oci_or_receipt_hash_rejected_before_registry(self):
        self.receipt['summary_sha256']='sha256:'+'b'*64;self.write_receipt()
        with self.assertRaisesRegex(ValueError,'artifact'):self.plan()
        self.receipt['summary_sha256']=self.proof['summary_sha256'];self.write_receipt()
        self.converted['oci_archive_sha256']='sha256:'+'e'*64
        with self.assertRaisesRegex(ValueError,'OCI đã đổi'):self.plan()
        self.assertFalse(self.session.calls)

    def test_source_change_during_heavy_verification_blocks_before_aws(self):
        def changed(*args,**kwargs):
            (self.repo/'untracked-during-check').write_text('fixture')
            return self.converted
        with mock.patch.object(PLAN.OCI,'check_oci',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'sạch'):self.plan()
        self.assertFalse(self.session.calls)


if __name__=='__main__':
    unittest.main()
