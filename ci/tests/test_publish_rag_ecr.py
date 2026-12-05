"""Kiểm publisher RAG bằng AWS/Skopeo giả; không push, deploy hoặc gọi model."""
from contextlib import redirect_stderr, redirect_stdout
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RAG = load('rag_publisher_under_test', HERE.parent / 'publish-rag-ecr.py')
FRAME = load('rag_publish_fixture', HERE / 'test_publish_frontend_ecr.py')


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Cần Linux user thường.')
class RagPublishTests(unittest.TestCase):
    def setUp(self):
        self.engine = RAG.ENGINE
        swap = mock.patch.object(FRAME, 'MODULE', self.engine)
        swap.start(); self.addCleanup(swap.stop)
        self.case = FRAME.PublishTests('runTest')
        self.case.setUp(); self.addCleanup(self.case.doCleanups)
        self.case.inputs['image_kind'] = 'rag'
        self.case.binding.update(image_kind='rag', tag='rag-' + 'a' * 12)

    def prepare(self):
        return self.engine.prepare(self.case.session, self.case.inputs, self.case.path, image_kind='rag')

    def execute(self, sha, action='apply'):
        return self.engine.execute(self.case.session, self.case.path, sha, action, image_kind='rag')

    def test_plan_is_private_bound_to_rag_and_does_not_request_auth(self):
        result = self.prepare()
        self.assertEqual(result['status'], 'RAG_PUBLISH_PLAN_READY')
        self.assertFalse(result['pushed'])
        self.assertEqual(self.case.path.stat().st_mode & 0o777, 0o600)
        receipt = self.engine.read_receipt(self.case.path, result['plan_sha256'])
        self.assertEqual(receipt['plan']['inputs']['image_kind'], 'rag')
        self.assertEqual(receipt['plan']['binding']['image_kind'], 'rag')
        self.case.ecr.get_authorization_token.assert_not_called()
        with self.assertRaises(FileExistsError):self.prepare()

    def test_frontend_and_rag_receipts_cannot_be_interchanged(self):
        sha = self.prepare()['plan_sha256']
        with self.assertRaisesRegex(ValueError, 'loại image'):
            self.engine.execute(self.case.session, self.case.path, sha, 'apply')
        self.case.ecr.get_authorization_token.assert_not_called()

    def test_wrong_inputs_or_binding_kind_is_rejected_before_plan(self):
        self.case.inputs['image_kind'] = 'frontend'
        with self.assertRaisesRegex(ValueError, 'loại image'):self.prepare()
        self.case.inputs['image_kind'] = 'rag'
        self.case.binding['image_kind'] = 'frontend'
        with self.assertRaisesRegex(ValueError, 'binding'):self.prepare()
        self.assertFalse(self.case.path.exists())

    def test_apply_then_rerun_only_copies_once_and_preserves_release_limits(self):
        sha = self.prepare()['plan_sha256']
        def publish(*args):self.case.tag = self.case.expected
        with mock.patch.object(self.engine, 'copy_once', side_effect=publish) as send:
            result = self.execute(sha)
            self.execute(sha)
            self.assertEqual(send.call_count, 1)
        self.assertEqual(result['status'], 'RAG_ECR_MANIFEST_VERIFIED')
        self.assertEqual(result['registry_digest'], self.case.expected)
        for key in ('deployed','quality_verified','runtime_smoke_verified','release_eligible','model_called','jenkins_job_success_verified'):
            self.assertIs(result[key], False)

    def test_verify_missing_tag_is_read_only(self):
        sha = self.prepare()['plan_sha256']
        with mock.patch.object(self.engine, 'copy_once') as send:
            with self.assertRaises(ValueError):self.execute(sha, 'verify')
            send.assert_not_called()
        self.assertEqual(self.engine.read_receipt(self.case.path, sha)['state'], 'ready')

    def test_timeout_after_registry_commit_reconciles_without_duplicate_push(self):
        sha = self.prepare()['plan_sha256']
        def uncertain(*args):
            self.case.tag = self.case.expected
            raise subprocess.TimeoutExpired('fixture-copy', 1)
        with mock.patch.object(self.engine, 'copy_once', side_effect=uncertain) as send:
            with self.assertRaises(subprocess.TimeoutExpired):self.execute(sha)
            self.assertEqual(self.engine.read_receipt(self.case.path, sha)['state'], 'needs_reconcile')
            self.execute(sha)
            self.assertEqual(send.call_count, 1)

    def test_failed_copy_does_not_retry_when_tag_is_still_absent(self):
        sha = self.prepare()['plan_sha256']
        with mock.patch.object(self.engine, 'copy_once', side_effect=ValueError('fixture failure')) as send:
            for _ in range(2):
                with self.assertRaises(ValueError):self.execute(sha)
            self.assertEqual(send.call_count, 1)

    def test_wrong_sha_changed_artifact_or_expired_plan_blocks_copy(self):
        sha = self.prepare()['plan_sha256']
        with mock.patch.object(self.engine, 'copy_once') as send:
            with self.assertRaises(ValueError):self.execute('0' * 64)
            self.case.binding['artifact']['report_sha256'] = 'e' * 64
            with self.assertRaises(ValueError):self.execute(sha)
            self.case.binding['artifact']['report_sha256'] = 'c' * 64
            receipt = self.engine.read_receipt(self.case.path, sha)
            receipt['plan']['planned_at'] = (datetime.now(timezone.utc)-timedelta(hours=3)).isoformat()
            receipt['plan_sha256'] = self.engine.digest(receipt['plan'])
            self.engine.write_receipt(self.case.path, receipt)
            with self.assertRaisesRegex(ValueError, 'hai giờ'):self.execute(receipt['plan_sha256'])
            send.assert_not_called()

    def test_multiple_ecr_records_for_one_digest_verify_every_record(self):
        self.case.tag = self.case.expected
        sha = self.prepare()['plan_sha256']
        images = self.case.ecr.batch_get_image.return_value['images']
        images.append(copy.deepcopy(images[0]))
        for image, tag in zip(images, ('rag-old', self.case.binding['tag'])):image['imageId']['imageTag']=tag
        with mock.patch.object(self.engine, 'copy_once') as send:
            self.assertEqual(self.execute(sha, 'verify')['registry_digest'], self.case.expected)
            images[1]['repositoryName'] = 'other'
            with self.assertRaises(ValueError):self.execute(sha, 'verify')
            send.assert_not_called()

    def test_rag_copy_uses_right_reference_and_cleans_private_token_on_all_exits(self):
        for code in (0, 1, 'timeout'):
            paths = []
            def run(args, **kwargs):
                self.assertTrue(args[-2].endswith(':rag'))
                self.assertEqual(args[-1], 'docker://' + self.engine.PLAN.URI + ':' + self.case.binding['tag'])
                self.assertIn('--preserve-digests', args)
                self.assertNotIn(self.case.token, ' '.join(args))
                self.assertFalse(any(key.startswith('AWS_') for key in kwargs['env']))
                auth=Path(args[args.index('--authfile')+1]);paths.append(auth)
                self.assertEqual(auth.stat().st_mode & 0o777, 0o600)
                self.assertEqual(auth.parent.stat().st_mode & 0o777, 0o700)
                self.assertIn(self.case.token, auth.read_text())
                if code == 'timeout':raise subprocess.TimeoutExpired('fixture', 600)
                return subprocess.CompletedProcess(args, code, b'', b'')
            with self.subTest(code=code), mock.patch.object(self.engine.subprocess, 'run', side_effect=run):
                if code == 0:self.engine.copy_once(self.case.session, Path('/usr/bin/skopeo'), self.case.root/'image', self.case.binding, self.case.root)
                else:
                    with self.assertRaises((ValueError,subprocess.TimeoutExpired)):
                        self.engine.copy_once(self.case.session, Path('/usr/bin/skopeo'), self.case.root/'image', self.case.binding, self.case.root)
            self.assertTrue(paths)
            self.assertFalse(paths[0].parent.exists())

    def test_wrong_tag_kind_rejects_before_registry_login(self):
        self.case.binding['tag'] = 'frontend-' + 'a' * 12
        with self.assertRaisesRegex(ValueError, 'tag'):
            self.engine.copy_once(self.case.session, Path('/usr/bin/skopeo'), self.case.root/'image', self.case.binding, self.case.root)
        self.case.ecr.get_authorization_token.assert_not_called()

    def test_observe_dispatches_to_full_rag_plan_without_frontend_verifier(self):
        self.case.observer_patch.stop()
        repo, oci = Path(self.case.inputs['repo']), Path(self.case.inputs['oci_dir'])
        repo.mkdir(mode=0o700);oci.mkdir(mode=0o700)
        (oci/'image.oci.tar').write_bytes(b'fixture');(oci/'image.oci.tar').chmod(0o600)
        current={'status':'RAG_ECR_READ_ONLY_PLAN','existing_registry_digest':None,
                 'source':self.case.binding['source'],'artifact':dict(self.case.binding['artifact'],verified_at='dynamic'),
                 'oci':self.case.binding['oci'],'repository':self.engine.PLAN.URI,'tag':self.case.binding['tag']}
        rag=SimpleNamespace(plan=mock.Mock(return_value=current))
        with mock.patch.object(self.engine,'SOURCE_ROOT',repo), \
             mock.patch.object(self.engine,'load',return_value=rag), \
             mock.patch.object(self.engine.PLAN,'plan') as front, \
             mock.patch.object(self.engine.OCI,'check_tool',return_value=Path('/usr/bin/skopeo')):
            binding, existing, _ = self.engine.observe(self.case.session,self.case.inputs)
        rag.plan.assert_called_once_with(self.case.session,repo,Path(self.case.inputs['run_dir']),oci,'a'*40,'b'*40)
        front.assert_not_called()
        self.assertEqual(binding['image_kind'],'rag')
        self.assertNotIn('verified_at',binding['artifact'])
        self.assertIsNone(existing)

    def test_cli_plan_selects_rag_and_does_not_publish(self):
        args=['publish-rag-ecr.py','--action','plan','--receipt',str(self.case.path),
              '--repo',self.case.inputs['repo'],'--run-dir',self.case.inputs['run_dir'],
              '--oci-dir',self.case.inputs['oci_dir'],'--candidate-commit','a'*40,'--main-commit','b'*40]
        output=io.StringIO()
        with mock.patch.object(sys,'argv',args), mock.patch.object(self.engine.PLAN,'session_from_instance_role',return_value=self.case.session), redirect_stdout(output):
            self.assertEqual(RAG.main(),0)
        self.assertEqual(json.loads(output.getvalue())['status'],'RAG_PUBLISH_PLAN_READY')
        self.case.ecr.get_authorization_token.assert_not_called()

    def test_cli_rejects_frontend_receipt_without_printing_sdk_secrets(self):
        self.case.inputs.pop('image_kind');self.case.binding.pop('image_kind')
        self.case.binding['tag']='frontend-'+'a'*12
        sha=self.engine.prepare(self.case.session,self.case.inputs,self.case.path)['plan_sha256']
        args=['publish-rag-ecr.py','--action','apply','--receipt',str(self.case.path),'--plan-sha',sha]
        output=io.StringIO()
        with mock.patch.object(sys,'argv',args), mock.patch.object(self.engine.PLAN,'session_from_instance_role',return_value=self.case.session), redirect_stderr(output):
            self.assertEqual(RAG.main(),1)
        self.assertEqual(json.loads(output.getvalue())['status'],'RAG_PUBLISH_ERROR')
        self.assertNotIn(self.case.token,output.getvalue())
        self.case.ecr.get_authorization_token.assert_not_called()


if __name__ == '__main__':
    unittest.main()
