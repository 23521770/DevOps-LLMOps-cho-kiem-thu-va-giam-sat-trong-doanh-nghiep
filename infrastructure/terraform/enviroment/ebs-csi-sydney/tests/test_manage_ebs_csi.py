"""Fixture kiểm phạm vi Terraform; không gọi AWS."""
import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

path=Path(__file__).resolve().parents[1]/'scripts/manage_ebs_csi.py'
spec=importlib.util.spec_from_file_location('manage_reader',path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class EbsCsiPlanTests(unittest.TestCase):
    def test_policy_must_match_reviewed_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            policy={'Version':'2012-10-17','Statement':[]}
            canonical=json.dumps(policy,sort_keys=True,separators=(',',':')).encode()
            (root/'policy-contract.json').write_text(json.dumps({'canonical_sha256':hashlib.sha256(canonical).hexdigest()}))
            item={'address':'aws_iam_user_policy.controller','change':{'actions':['create'],'after':{'policy':json.dumps(policy)}}}
            with patch.object(module,'ROOT',root):
                self.assertEqual(module.inspect_plan({'resource_changes':[item]}),['aws_iam_user_policy.controller'])
                item['change']['after']['policy']=json.dumps({'Version':'2012-10-17','Statement':[{'Action':'*'}]})
                with self.assertRaisesRegex(ValueError,'khác contract'): module.inspect_plan({'resource_changes':[item]})
    def plan(self,address,actions):
        return {'resource_changes':[{'address':address,'mode':'managed','change':{'actions':actions}}]}

    def test_create_and_noop_only(self):
        self.assertEqual(module.inspect_plan(self.plan('aws_iam_user.controller',['create'])),['aws_iam_user.controller'])
        self.assertEqual(module.inspect_plan(self.plan('aws_iam_user.controller',['no-op'])),[])

    def test_unknown_delete_and_replace_are_rejected(self):
        for address,actions in [('aws_iam_access_key.reader',['create']),('aws_secretsmanager_secret.rag_provider',['delete']),('aws_iam_user.controller',['delete','create'])]:
            with self.subTest(address=address,actions=actions),self.assertRaises(ValueError):
                module.inspect_plan(self.plan(address,actions))

    def test_saved_plan_replay_and_source_drift_block_apply(self):
        class FakeRunner:
            def __init__(self,folder): self.folder=folder; self.applies=0
            def tf(self,*args,log=None):
                if args[0]=='plan':
                    Path(next(a.split('=',1)[1] for a in args if a.startswith('-out='))).write_bytes(b'fixture-plan')
                    return ''
                if args[0]=='show': return json.dumps({'resource_changes':[{'address':'aws_iam_user.controller','change':{'actions':['create']}}]})
                if args[0]=='apply': self.applies+=1; return ''
                raise AssertionError(args)
        with tempfile.TemporaryDirectory() as tmp, patch.object(module,'outside',side_effect=lambda p:p), patch.object(module,'snapshot',return_value={'fixture':'v1'}):
            runner=FakeRunner(Path(tmp)); report=module.plan(runner); folder=Path(report['plan_dir'])
            module.apply(runner,folder)
            self.assertEqual(runner.applies,1)
            with self.assertRaises(FileExistsError): module.apply(runner,folder)
            self.assertEqual(runner.applies,1)
            with patch.object(module,'snapshot',return_value={'fixture':'v2'}):
                with self.assertRaisesRegex(ValueError,'source'): module.receipt_for(folder)


if __name__=='__main__': unittest.main()
