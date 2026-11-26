import hashlib
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from unittest.mock import MagicMock

scripts = Path(__file__).resolve().parents[1] / 'ansible' / 'scripts'
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location('manage_ebs_smoke', scripts / 'manage_ebs_smoke.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
from test_ebs_smoke_contract import fixture


class RunnerTests(unittest.TestCase):
    def test_simulated_full_persistence_and_retained_volume_cleanup(self):
        run, ns, pvc, pv, volume, _ = fixture()

        class Fake:
            def __init__(self):
                self.namespace = self.claim = self.pod = None
                self.pv = copy.deepcopy(pv)
                self.volume = copy.deepcopy(volume)
                self.counter = 0
                self.data = ''

            def get(self, kind, name, namespace=None, optional=False):
                return {'namespace': self.namespace, 'pvc': self.claim, 'pod': self.pod, 'pv': self.pv}[kind]

            def create(self, obj):
                kind = obj['kind']
                if kind == 'Namespace': self.namespace = copy.deepcopy(ns); return self.namespace
                if kind == 'PersistentVolumeClaim': self.claim = copy.deepcopy(pvc); return self.claim
                self.counter += 1
                self.pod = {'metadata': {'name': 'probe', 'uid': 'pod-' + str(self.counter), 'resourceVersion': '9'}, 'spec': {'nodeName': 'worker-1'}}
                return self.pod

            def kube(self, args, payload=None, timeout=90):
                if 'exec' in args and 'cat' in args: return self.data
                if 'exec' in args: self.data = run; return ''
                if 'pods' in args: return json.dumps({'items': [self.pod] if self.pod else []})
                if 'pvc' in args: return json.dumps({'items': [self.claim] if self.claim else []})
                raise AssertionError(args)

            def wait(self, args, timeout=360): pass

            def delete_uid(self, resource, name, uid, namespace=None):
                if resource == 'pods':
                    assert self.pod['metadata']['uid'] == uid
                    self.pod = None
                elif resource == 'persistentvolumeclaims':
                    assert self.claim['metadata']['uid'] == uid
                    self.claim = None
                elif resource == 'persistentvolumes':
                    assert self.pv['metadata']['uid'] == uid
                    self.pv = None
                else: raise AssertionError(resource)

            def aws(self, args):
                if args[0] == 'sts': return {'Account': m.contract.ACCOUNT}
                if args[1] == 'delete-volume': self.volume = None; return {}
                if args[1] == 'describe-volumes': return {'Volumes': [self.volume] if self.volume else []}
                raise AssertionError(args)

        ops = Fake()

        def snapshot(fake, run_id):
            vol = copy.deepcopy(fake.volume)
            vol['Attachments'] = [{'InstanceId': m.contract.WORKERS['worker-1']}] if fake.pod else []
            vol['State'] = 'in-use' if fake.pod else 'available'
            return m.contract.cleanup_snapshot(run_id, fake.namespace, fake.claim, fake.pv, vol, m.contract.ACCOUNT), vol

        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'identity', return_value={'stable': True}), patch.object(m, 'read_cleanup_snapshot', side_effect=snapshot):
            folder = Path(tmp)
            create = m.plan(ops, run, folder)
            result = m.create_test(ops, run, folder, create['plan_sha256'])
            self.assertEqual(result['status'], 'PERSISTENCE_OK')
            self.assertEqual(ops.counter, 2)
            clean = m.cleanup_plan(ops, run, folder)
            ops.volume['Attachments'] = []
            ops.volume['State'] = 'available'
            self.assertEqual(m.cleanup(ops, run, folder, clean['plan_sha256'])['status'], 'DELETE_REQUESTED')
            self.assertEqual(m.cleanup_verify(ops, run, folder)['status'], 'CLEANUP_VERIFIED')
            self.assertIsNotNone(ops.namespace)

    def test_review_hash_and_expiry_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / 'create-plan.json'
            path.write_text(json.dumps({'schema': 1, 'run_id': '123456abcdef', 'created': time.time()}))
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(m.checked_plan(folder, path.name, '123456abcdef', sha)['schema'], 1)
            path.write_text(path.read_text() + ' ')
            with self.assertRaises(ValueError):
                m.checked_plan(folder, path.name, '123456abcdef', sha)
            path.write_text(json.dumps({'schema': 1, 'run_id': '123456abcdef', 'created': time.time() - 7201}))
            with self.assertRaises(ValueError):
                m.checked_plan(folder, path.name, '123456abcdef', hashlib.sha256(path.read_bytes()).hexdigest())

    def test_journal_is_exclusive_to_prevent_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'started.json'
            m.write_new(path, {'a': 1})
            with self.assertRaises(FileExistsError):
                m.write_new(path, {'a': 2})
            self.assertEqual(json.loads(path.read_text()), {'a': 1})

    def test_exec_global_options_are_before_separator(self):
        ops = object.__new__(m.Transport)
        ops.ssh = ['ssh', 'host']
        with patch.object(ops, 'call', return_value='ok') as call:
            ops.kube(['exec', 'probe', '--', 'cat', '/data/nt548-smoke'])
        command = call.call_args.args[0][-1]
        self.assertLess(command.index('--request-timeout=30s'), command.index(' exec '))
        self.assertFalse(command.endswith('--request-timeout=30s'))

    def test_empty_successful_aws_response_is_not_failure(self):
        ops = object.__new__(m.Transport)
        ops.aws_cli, ops.profile = 'aws', 'nt548-new'
        with patch.object(ops, 'call', return_value=''):
            self.assertEqual(ops.aws(['ec2', 'delete-volume', '--volume-id', 'vol-12345678']), {})

    def test_unreviewed_cleanup_cannot_mutate(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'cleanup-plan.json').write_text('{}')
            class NoMutations:
                def __getattr__(self, key):
                    raise AssertionError('Bất ngờ truy cập API: ' + key)
            with self.assertRaises(ValueError):
                m.cleanup(NoMutations(), '123456abcdef', folder, 'wrong-hash')

    def test_apply_rejects_state_change_before_creating_anything(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ops = MagicMock()
            ops.get.return_value = None
            with patch.object(m, 'identity', return_value={'cluster': 'reviewed'}):
                result = m.plan(ops, '123456abcdef', folder)
            with patch.object(m, 'identity', return_value={'cluster': 'changed'}):
                with self.assertRaises(ValueError):
                    m.create_test(ops, '123456abcdef', folder, result['plan_sha256'])
            ops.create.assert_not_called()
            self.assertFalse((folder / 'create-started.json').exists())

    def test_verify_does_not_claim_success_while_volume_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            volume = 'vol-1234567890abcdef0'
            (folder / 'cleanup-plan.json').write_text(json.dumps({'run_id': '123456abcdef', 'snapshot': {'volume_id': volume, 'pv_name': 'pvc-test'}}))
            (folder / 'cleanup-result.json').write_text(json.dumps({'status': 'DELETE_REQUESTED', 'volume_id': volume}))
            ops = MagicMock()
            ops.get.return_value = None
            ops.aws.side_effect = [{'Account': m.contract.ACCOUNT}, {'Volumes': [{'VolumeId': volume}]}]
            with patch.object(m, 'identity', return_value={}):
                with self.assertRaises(ValueError):
                    m.cleanup_verify(ops, '123456abcdef', folder)
            self.assertFalse((folder / 'cleanup-verified.json').exists())

    def test_cleanup_stops_before_pvc_if_new_pod_appears(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            run = '123456abcdef'
            snapshot = {'namespace': m.contract.PREFIX + run, 'namespace_uid': 'ns', 'pvc_uid': 'pvc', 'pv_uid': 'pv', 'pv_name': 'pvc-test', 'volume_id': 'vol-1234567890abcdef0'}
            source = m.contract.digest({'runner': Path(m.__file__).read_text(), 'contract': Path(m.contract.__file__).read_text()})
            plan = {'schema': 1, 'run_id': run, 'created': time.time(), 'snapshot': snapshot, 'pod_uid': 'pod', 'pod_version': '1', 'source_sha': source}
            path = folder / 'cleanup-plan.json'
            path.write_text(json.dumps(plan))
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            ops = MagicMock()
            ops.kube.side_effect = [json.dumps({'items': [{'metadata': {'uid': 'pod', 'resourceVersion': '1'}}]}), json.dumps({'items': [{'metadata': {'uid': 'pvc'}}]}), json.dumps({'items': [{'metadata': {'uid': 'foreign'}}]})]
            detached = {'State': 'available', 'Attachments': []}
            with patch.object(m, 'read_cleanup_snapshot', side_effect=[(snapshot, detached), (snapshot, detached)]):
                with self.assertRaises(ValueError):
                    m.cleanup(ops, run, folder, sha)
            self.assertEqual(ops.delete_uid.call_count, 1)
            self.assertEqual(ops.delete_uid.call_args.args[0], 'pods')
            ops.aws.assert_not_called()


if __name__ == '__main__':
    unittest.main()
