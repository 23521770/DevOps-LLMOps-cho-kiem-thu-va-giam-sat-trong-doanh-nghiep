"""Fixture Plan GitOps: không ghi Git, cluster hoặc gọi AWS."""
import ast
import copy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('gitops_rag_plan', ROOT / 'ci/plan-rag-dev-gitops.py')
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.files = {name: (ROOT / name).read_text(encoding='utf-8').replace('\r\n', '\n') for name in plan.FILES}
        self.commit = 'a' * 40
        self.digest = 'sha256:' + 'b' * 64
        self.jenkins = {'source_commit': self.commit, 'image': plan.proof.jenkins.REPOSITORY + '@' + self.digest,
                        'publication_plan_sha256': 'c' * 64, 'oci_config_digest': 'sha256:' + 'd' * 64,
                        'docker_config_digest': 'sha256:' + 'e' * 64}
        self.evidence = {'status': 'RAG_PROMOTION_EVIDENCE_READ_ONLY_VERIFIED', **{
            k: True for k in ('jenkins_success_verified', 'ecr_verified', 'scan_freshness_verified', 'kb_manifest_compatible')},
            **{k: self.jenkins[k] for k in ('source_commit', 'image', 'publication_plan_sha256')}}
        self.baseline = 'rag-config-5h77fgmhk2'

    def test_plan_changes_only_expected_pins(self):
        before = copy.deepcopy(self.files)
        updates, result = plan.propose(self.files, self.evidence, self.jenkins, self.baseline)
        self.assertEqual(self.files, before)
        self.assertTrue(result['changed'])
        self.assertIn('digest: ' + self.digest, updates[plan.KUSTOM])
        self.assertIn('RELEASE_ID=candidate-' + self.commit[:12], updates[plan.CONFIG])
        self.assertEqual(plan.assignment(updates[plan.CANDIDATE], 'REVISION', '[a-f0-9]{40}'), self.commit)
        self.assertEqual(plan.assignment(updates[plan.CANDIDATE], 'ACTIVE_BASELINE_CONFIG', 'rag-config-[a-z0-9]{10}'), self.baseline)
        self.assertIn('ACTIVE_BASELINE_RELEASE_ID = \'candidate-21c16ae2fa37\'', updates[plan.CANDIDATE])
        self.assertIn('@sha256:b3d94ffc87d7e3b0c8caa07615499e339387e8fd6a76ec4a682b853aee88a3aa', updates[plan.CANDIDATE])
        ast.parse(updates[plan.CANDIDATE])

    def test_current_candidate_is_noop(self):
        old = plan.assignment(self.files[plan.CANDIDATE], 'REVISION', '[a-f0-9]{40}')
        old_digest = plan.assignment(self.files[plan.CANDIDATE], 'DIGEST', 'sha256:[a-f0-9]{64}')
        self.evidence.update(source_commit=old, image=plan.proof.jenkins.REPOSITORY + '@' + old_digest)
        self.jenkins.update(source_commit=old, image=self.evidence['image'])
        updates, result = plan.propose(self.files, self.evidence, self.jenkins, self.baseline)
        self.assertFalse(result['changed'])
        self.assertEqual(updates, self.files)

    def test_invalid_evidence_and_mismatched_or_duplicate_pin_rejected(self):
        self.evidence['ecr_verified'] = False
        with self.assertRaises(ValueError): plan.propose(self.files, self.evidence, self.jenkins, self.baseline)
        self.evidence['ecr_verified'] = True
        self.jenkins['source_commit'] = 'b' * 40
        with self.assertRaises(ValueError): plan.propose(self.files, self.evidence, self.jenkins, self.baseline)
        self.jenkins['source_commit'] = self.commit
        self.files[plan.CONFIG] += '\nRELEASE_ID=candidate-000000000000\n'
        with self.assertRaises(ValueError): plan.propose(self.files, self.evidence, self.jenkins, self.baseline)

    def test_main_drift_or_changed_runtime_context_rejected(self):
        main, revision = 'f' * 40, 'a' * 40
        def git(*args):
            mapping = {('remote','get-url','origin'): plan.common.REPO,
                       ('ls-remote','origin','refs/heads/main'): main + ' refs/heads/main',
                       ('rev-parse','HEAD'): main,
                       ('status','--porcelain','--untracked-files=all'): '',
                       ('merge-base',revision,main): revision}
            if args[:2] == ('diff','--name-status'): return ''
            return mapping[args]
        with patch.object(plan.common, 'git_reader', return_value=git):
            self.assertEqual(plan.source_proof(ROOT, revision), main)
        def bad(*args):
            if args[:2] == ('diff','--name-status'): return 'M runtime'
            return git(*args)
        with patch.object(plan.common, 'git_reader', return_value=bad), self.assertRaises(ValueError):
            plan.source_proof(ROOT, revision)


if __name__ == '__main__':
    unittest.main()
