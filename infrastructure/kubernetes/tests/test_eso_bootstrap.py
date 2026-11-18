"""Fixtures bootstrap Argo: không Git network, AWS hoặc Kubernetes thật."""

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("manage_eso_bootstrap", ROOT / "infrastructure/kubernetes/ansible/scripts/manage_eso_bootstrap.py")
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)
HELPER_SHA = "a" * 64


def bundle(published=True):
    return {"manifests": [yaml.safe_load((ROOT / name).read_text()) for name in bootstrap.BOOTSTRAP_FILES],
            "source_sha256": "b" * 64, "helper_sha256": HELPER_SHA, "source_revision": "c" * 40,
            "source_published": published, "unpublished_paths": [] if published else [bootstrap.SOURCE_FILES[2]]}


class FakeKube:
    def __init__(self, payload):
        self.objects = {}
        self.calls = []
        self.fail_write = None
        self.after_write = None
        self.crd_exists = False
        self.issuer = bootstrap.ISSUER
        self.dry_run_error = False
        for doc in payload["manifests"][:2]:
            self.put(doc)
        # Namespace Project trước đây chỉ cho ba môi trường.
        self.objects['AppProject/nt548-platform-namespaces']['spec']['clusterResourceWhitelist'].pop()

    def put(self, doc):
        value = copy.deepcopy(doc)
        value['metadata'].setdefault('uid', 'uid-' + value['metadata']['name'])
        value['metadata']['resourceVersion'] = '12'
        self.objects[bootstrap.identity(value)] = value

    def __call__(self, args, payload=None):
        self.calls.append((args, copy.deepcopy(payload)))
        if '--raw=/readyz' in args:
            return 'ok'
        if '--raw=/.well-known/openid-configuration' in args:
            return json.dumps({'issuer': self.issuer})
        if args[:2] == ['get', 'nodes']:
            return json.dumps({'items': [{'metadata': {'name': name}, 'status': {'conditions': [{'type': 'Ready', 'status': 'True'}]}} for name in ('control-plane', 'worker-1', 'worker-2')]})
        if args[:3] == ['get', 'crd', 'appprojects.argoproj.io']:
            props = {'clusterResourceWhitelist': {'items': {'properties': {'name': {'type': 'string'}}}}}
            return json.dumps({'spec': {'versions': [{'name': 'v1alpha1', 'schema': {'openAPIV3Schema': {'properties': {'spec': {'properties': props}}}}}]}})
        if args[:3] == ['get', 'crd', 'externalsecrets.external-secrets.io']:
            return 'customresourcedefinition/externalsecrets.external-secrets.io' if self.crd_exists else ''
        if args[:4] == ['-n', 'argocd', 'get', 'secret']:
            return 'secret/repo-nt548-github'
        if args[:3] == ['-n', 'argocd', 'get']:
            obj = self.objects.get(args[3] + '/' + args[4])
            return json.dumps(obj) if obj else ''
        if '--dry-run=server' in args:
            if self.dry_run_error:
                raise ValueError('fixture field conflict')
            return 'dry-run objects'
        if args[0] in ('create', 'apply'):
            key = bootstrap.identity(payload)
            if args[0] == 'create':
                if key in self.objects:
                    raise ValueError('fixture AlreadyExists')
            else:
                if payload['metadata']['resourceVersion'] != self.objects[key]['metadata']['resourceVersion']:
                    raise ValueError('fixture Conflict')
            self.put(payload)
            if self.after_write:
                self.after_write(self)
            if self.fail_write == key:
                raise subprocess.TimeoutExpired('kubectl', 45)
            return key
        raise AssertionError(args)

    def writes(self):
        return [(args, payload) for args, payload in self.calls if args[0] in ('create', 'apply') and '--dry-run=server' not in args]


class EsoBootstrapTests(unittest.TestCase):
    def plan(self, payload, kube):
        return bootstrap.operate('plan', payload, run=kube, helper_sha=HELPER_SHA)

    def apply(self, payload, kube, plan):
        return bootstrap.operate('apply', payload, run=kube, helper_sha=HELPER_SHA,
                                 expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])

    def test_plan_unpublished_is_readonly_and_lists_exact_scope(self):
        payload = bundle(False)
        kube = FakeKube(payload)
        report = self.plan(payload, kube)
        self.assertFalse(report['source_published'])
        self.assertEqual([x['operation'] for x in report['operations']], ['UPDATE', 'NO_CHANGE', 'CREATE', 'CREATE', 'CREATE', 'CREATE'])
        self.assertFalse(report['changed'])
        self.assertEqual(kube.writes(), [])

    def test_apply_unpublished_is_blocked_before_kubernetes(self):
        payload = bundle(False)
        kube = FakeKube(payload)
        with self.assertRaisesRegex(ValueError, 'origin/main'):
            self.apply(payload, kube, {'source_sha256': 'b' * 64, 'cluster_state_sha256': 'd' * 64})
        self.assertEqual(kube.calls, [])

    def test_source_or_helper_change_blocks_write(self):
        for kind in ('source', 'helper'):
            payload = bundle()
            kube = FakeKube(payload)
            plan = self.plan(payload, kube)
            payload[kind + '_sha256'] = 'd' * 64
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.apply(payload, kube, plan)
            self.assertEqual(kube.writes(), [])

    def test_cluster_state_or_uid_change_blocks_write(self):
        for field in ('spec', 'uid'):
            payload = bundle()
            kube = FakeKube(payload)
            plan = self.plan(payload, kube)
            obj = kube.objects['AppProject/nt548-platform-namespaces']
            if field == 'spec': obj['spec']['description'] = 'changed by other operator'
            else: obj['metadata']['uid'] = 'recreated'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'state SHA'):
                self.apply(payload, kube, plan)
            self.assertEqual(kube.writes(), [])

    def test_foreign_owner_finalizer_auto_sync_or_active_operation_block(self):
        for field in ('owner', 'finalizer', 'automated', 'operation'):
            payload = bundle()
            kube = FakeKube(payload)
            obj = kube.objects['Application/platform-namespaces']
            if field == 'owner': obj['metadata']['labels']['app.kubernetes.io/managed-by'] = 'someone-else'
            elif field == 'finalizer': obj['metadata']['finalizers'] = ['resources-finalizer.argocd.argoproj.io']
            elif field == 'automated': obj['spec']['syncPolicy']['automated'] = {}
            else: obj['operation'] = {'sync': {}}
            with self.subTest(field=field), self.assertRaises(ValueError): self.plan(payload, kube)
            self.assertEqual(kube.writes(), [])

    def test_existing_eso_without_application_is_not_adopted(self):
        payload = bundle()
        kube = FakeKube(payload)
        kube.crd_exists = True
        with self.assertRaisesRegex(ValueError, 'tiếp quản'): self.plan(payload, kube)

    def test_dry_run_failure_never_applies(self):
        payload = bundle()
        kube = FakeKube(payload)
        plan = self.plan(payload, kube)
        kube.dry_run_error = True
        with self.assertRaisesRegex(ValueError, 'conflict'): self.apply(payload, kube, plan)
        self.assertEqual(kube.writes(), [])

    def test_apply_verify_and_rerun_without_sync(self):
        payload = bundle()
        kube = FakeKube(payload)
        report = self.apply(payload, kube, self.plan(payload, kube))
        self.assertEqual(report['status'], 'BOOTSTRAP_APPLIED')
        self.assertEqual(len(kube.writes()), 5)
        update = kube.writes()[0]
        self.assertEqual(update[1]['metadata']['resourceVersion'], '12')
        self.assertNotIn('--force-conflicts', update[0])
        self.assertFalse(report['sync_requested'])
        verified = bootstrap.operate('verify', payload, run=kube, helper_sha=HELPER_SHA)
        self.assertEqual(verified['status'], 'BOOTSTRAP_VERIFIED')
        rerun = self.apply(payload, kube, self.plan(payload, kube))
        self.assertFalse(rerun['changed'])
        self.assertEqual(len(kube.writes()), 5)

    def test_ambiguous_timeout_reports_possible_write_without_rollback(self):
        payload = bundle()
        kube = FakeKube(payload)
        kube.fail_write = 'AppProject/nt548-platform-namespaces'
        report = self.apply(payload, kube, self.plan(payload, kube))
        self.assertEqual(report['status'], 'PARTIAL_APPLY_REVIEW_REQUIRED')
        self.assertTrue(report['changed'])
        self.assertEqual(report['applied_objects'], [])
        self.assertEqual(report['attempted_objects'], ['AppProject/nt548-platform-namespaces'])
        self.assertEqual(len(kube.writes()), 1)
        self.assertFalse(any(args[0] == 'delete' for args, _ in kube.calls))

    def test_verify_detects_missing_or_drifted_object(self):
        payload = bundle()
        kube = FakeKube(payload)
        with self.assertRaisesRegex(ValueError, 'khác source'):
            bootstrap.operate('verify', payload, run=kube, helper_sha=HELPER_SHA)
        self.assertEqual(kube.writes(), [])

    def test_issuer_or_bundle_scope_drift_is_blocked(self):
        for kind in ('issuer', 'extra', 'repo', 'auto'):
            payload = bundle()
            kube = FakeKube(payload)
            if kind == 'issuer': kube.issuer = 'https://kubernetes.default.svc.cluster.local'
            elif kind == 'extra': payload['manifests'].append(copy.deepcopy(payload['manifests'][0]))
            elif kind == 'repo': payload['manifests'][1]['spec']['source']['repoURL'] = 'git@github.com:other/repo.git'
            else: payload['manifests'][1]['spec']['syncPolicy']['automated'] = {}
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.plan(payload, kube)
            self.assertEqual(kube.writes(), [])

    def test_publication_checks_content_of_every_file_not_branch_name(self):
        calls = []
        changed = bootstrap.SOURCE_FILES[-1]
        def read(*args, allow_missing=False):
            calls.append(args)
            if args[:2] == ('remote', 'get-url'): return bootstrap.HTTPS_REPO + '\n'
            if args[0] == 'ls-remote': return 'c' * 40 + '\trefs/heads/main\n'
            if args[0] == 'cat-file': return ''
            if args[0] == 'show':
                name = args[1].split(':', 1)[1]
                return 'stale content' if name == changed else (ROOT / name).read_text()
            raise AssertionError(args)
        report = bootstrap.prepare(ROOT, read, HELPER_SHA)
        self.assertFalse(report['source_published'])
        self.assertEqual(report['unpublished_paths'], [changed])
        self.assertEqual(sum(x[0] == 'show' for x in calls), 17)


if __name__ == '__main__':
    unittest.main()
