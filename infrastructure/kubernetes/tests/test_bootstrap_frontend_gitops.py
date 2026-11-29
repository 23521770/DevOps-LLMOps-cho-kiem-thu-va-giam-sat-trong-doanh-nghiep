"""Kiểm bootstrap frontend bằng kubectl giả, không ghi cluster."""
import copy
import json
from pathlib import Path
import sys
import unittest

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import bootstrap_frontend_gitops as m

HASHES = {'helper': 'a' * 64, 'common': 'b' * 64}


def fixture(published=True):
    files = {n: (ROOT / n).read_text(encoding='utf-8').replace('\r\n', '\n') for n in m.FILES}
    return {'files': files, 'docs': [yaml.safe_load(files[n]) for n in m.BOOT], 'revision': 'f' * 40,
            'published': published, 'missing': [] if published else ['local'], 'hashes': HASHES,
            'source_sha': m.common.checksum({'files': files, 'hashes': HASHES})}


class Fake:
    def __init__(self):
        self.objects, self.calls, self.foreign, self.uid, self.fail_create = {}, [], False, m.UID, False

    def __call__(self, args, payload=None):
        self.calls.append((args, payload))
        if '--raw=/readyz' in args: return 'ok'
        if args[:3] == ['get', 'namespace', 'kube-system']: return json.dumps({'metadata': {'uid': self.uid}})
        if 'nodes' in args: return json.dumps({'items': [{'metadata': {'name': n}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for n in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:3] == ['get', 'namespace', 'rag-dev']: return 'namespace/rag-dev'
        if 'repo-nt548-github' in args: return 'secret/repo-nt548-github'
        if '--dry-run=server' in args: return 'dry-run'
        if args[:3] == ['-n', 'argocd', 'get']:
            return json.dumps(self.objects[args[4]]) if args[4] in self.objects else ''
        if args[:3] == ['-n', 'rag-dev', 'get']:
            return 'deployment.apps/rag-frontend' if self.foreign else ''
        if 'create' in args or 'apply' in args:
            if self.fail_create: raise OSError('timeout')
            obj = copy.deepcopy(payload)
            obj['metadata'].update(uid='id-' + obj['metadata']['name'], resourceVersion='1')
            self.objects[obj['metadata']['name']] = obj
            return obj['kind'] + '/' + obj['metadata']['name']
        raise AssertionError(args)


def call(action, bundle, fake, **kwargs):
    return m.operate(action, bundle, HASHES, run=fake, **kwargs)


class BootstrapTests(unittest.TestCase):
    def test_plan_apply_verify_and_no_sync(self):
        fake, bundle = Fake(), fixture()
        plan = call('plan', bundle, fake)
        self.assertFalse(plan['changed'])
        result = call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'FRONTEND_BOOTSTRAP_APPLIED')
        self.assertEqual(call('verify', bundle, fake)['status'], 'FRONTEND_BOOTSTRAP_VERIFIED')
        self.assertFalse(any('patch' in args for args, _ in fake.calls))

    def test_unpublished_or_changed_plan_cannot_apply(self):
        for published, wrong_state in [(False, False), (True, True)]:
            fake, bundle = Fake(), fixture(published)
            plan = call('plan', bundle, fake)
            with self.assertRaises(ValueError):
                call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state='0' * 64 if wrong_state else plan['cluster_state_sha256'])
            self.assertFalse(fake.objects)

    def test_wrong_cluster_and_foreign_workload_stop(self):
        for wrong in ('uid', 'foreign'):
            fake, bundle = Fake(), fixture()
            if wrong == 'uid': fake.uid = 'different'
            else: fake.foreign = True
            with self.assertRaises(ValueError): call('plan', bundle, fake)
            self.assertFalse(fake.objects)

    def test_tamper_and_foreign_owner_stop(self):
        fake, bundle = Fake(), fixture()
        bundle['files'][m.BOOT[0]] += '\n# tamper'
        with self.assertRaises(ValueError): call('plan', bundle, fake)
        fake, bundle = Fake(), fixture()
        foreign = copy.deepcopy(bundle['docs'][0]); foreign['metadata']['labels'] = {}
        fake.objects[m.PROJECT] = foreign
        with self.assertRaises(ValueError): call('plan', bundle, fake)

    def test_uncertain_create_never_retries(self):
        fake, bundle = Fake(), fixture()
        plan = call('plan', bundle, fake)
        fake.fail_create = True
        result = call('apply', bundle, fake, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(result['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertEqual(len([args for args, _ in fake.calls if 'create' in args]), 1)


if __name__ == '__main__':
    unittest.main()
