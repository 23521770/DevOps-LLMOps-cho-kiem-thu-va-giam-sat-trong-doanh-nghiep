"""Kiểm xử lý key bằng dữ liệu giả; không gọi IAM thật."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1]/'ansible/scripts/create_eso_reader_key.py'
spec = importlib.util.spec_from_file_location('eso_reader_key', PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
spec_verify = importlib.util.spec_from_file_location('verify_eso_reader_key', PATH.with_name('verify_eso_reader_key.py'))
verify = importlib.util.module_from_spec(spec_verify)
spec_verify.loader.exec_module(verify)


class ReaderKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)
        self.directory=self.home/'reader'
        self.directory.mkdir(mode=0o700)
        self.output=self.directory/'key.json'
        self.calls=[]
        self.attached=[]
        self.arn=f'arn:aws:secretsmanager:ap-southeast-2:{module.ACCOUNT}:secret:nt548/rag/dev/provider-fixture'
        self.mock=patch.object(module,'aws',side_effect=self.aws)
        self.mock.start(); self.addCleanup(self.mock.stop)
        self.mockhome=patch.object(Path,'home',return_value=self.home)
        self.mockhome.start(); self.addCleanup(self.mockhome.stop)

    def aws(self,cli,args,env):
        self.calls.append(args)
        if args[:2]==['sts','get-caller-identity']: return {'Account':module.ACCOUNT}
        if args[:2]==['iam','get-user']: return {'User':{'Arn':module.ARN}}
        if args[:2]==['iam','list-attached-user-policies']: return {'AttachedPolicies':self.attached}
        if args[:2]==['iam','list-groups-for-user']: return {'Groups':[]}
        if args[:2]==['iam','list-user-policies']: return {'PolicyNames':['read-only-rag-dev-provider']}
        if args[:2]==['iam','get-user-policy']: return {'PolicyDocument':{'Version':'2012-10-17','Statement':[{'Effect':'Allow','Action':['secretsmanager:DescribeSecret','secretsmanager:GetSecretValue'],'Resource':self.arn}]}}
        if args[:2]==['secretsmanager','describe-secret']: return {'ARN':self.arn}
        if args[:2]==['iam','list-access-keys']: return {'AccessKeyMetadata':[]}
        if args[:2]==['iam','create-access-key']: return {'AccessKey':{'UserName':module.USER,'AccessKeyId':'AKIA'+'A'*16,'SecretAccessKey':'dummy-fixture'}}
        raise AssertionError(args)

    def test_create_protected_file_without_logging_or_revoking(self):
        result=module.create(self.output,'aws','fixture',{})
        self.assertEqual(result['status'],'KEY_FILE_CREATED')
        self.assertEqual(self.output.stat().st_mode & 0o777,0o600)
        self.assertEqual(set(json.loads(self.output.read_text())),{'access-key-id','secret-access-key'})
        self.assertNotIn('dummy-fixture',str(result))
        self.assertFalse(any('delete-access-key' in a for a in self.calls))
        with self.assertRaises(ValueError): module.create(self.output,'aws','fixture',{})

    def test_broad_permissions_are_blocked_before_key_creation(self):
        self.attached=[{'PolicyArn':'fixture'}]
        with self.assertRaisesRegex(ValueError,'quyền|Quyền'): module.create(self.output,'aws','fixture',{})
        self.assertFalse(self.output.exists())
        self.assertFalse(any('create-access-key' in a for a in self.calls))

    def test_git_directory_is_blocked(self):
        (self.home/'.git').mkdir()
        with self.assertRaisesRegex(ValueError,'Git'): module.create(self.output,'aws','fixture',{})
        self.assertFalse(self.calls)

    def test_unknown_create_result_stops_without_retry_or_deleting_old(self):
        original=self.aws
        def uncertain(cli,args,env):
            if args[:2]==['iam','create-access-key']:
                self.calls.append(args)
                raise ValueError('fixture timeout')
            return original(cli,args,env)
        with patch.object(module,'aws',side_effect=uncertain):
            with self.assertRaisesRegex(ValueError,'chưa rõ'): module.create(self.output,'aws','fixture',{})
        self.assertTrue(self.output.exists())
        with self.assertRaises(ValueError): module.create(self.output,'aws','fixture',{})
        self.assertEqual(sum('create-access-key' in args for args in self.calls),1)
        self.assertFalse(any('delete-access-key' in args for args in self.calls))

    def test_verify_uses_reader_identity_and_never_gets_secret_value(self):
        self.output.write_text(json.dumps({'access-key-id':'AKIA'+'A'*16,'secret-access-key':'dummy-fixture'}))
        self.output.chmod(0o600)
        calls=[]
        class Result:
            returncode=0
            stdout=''
        def run(args,**kwargs):
            calls.append(args)
            result=Result()
            result.stdout=json.dumps({'Account':module.ACCOUNT,'Arn':module.ARN} if args[1]=='sts' else {'ARN':self.arn})
            self.assertNotIn('dummy-fixture',str(args))
            return result
        with patch.object(verify.subprocess,'run',side_effect=run):
            result=verify.verify(self.output,'aws',{})
        self.assertEqual(result['status'],'READER_IDENTITY_AND_DESCRIBE_OK')
        self.assertFalse(result['get_secret_value_verified'])
        self.assertFalse(any('get-secret-value' in args for args in calls))


if __name__=='__main__': unittest.main()
