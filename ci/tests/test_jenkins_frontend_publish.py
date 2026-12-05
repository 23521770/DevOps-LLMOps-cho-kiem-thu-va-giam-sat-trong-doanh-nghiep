"""Kiểm kết nối Jenkins/publisher bằng fixture; không gọi AWS hay Skopeo thật."""
import copy
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / 'jenkins-frontend-publish.py'
SPEC = importlib.util.spec_from_file_location('jenkins_publication', SOURCE)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Cần Linux user thường.')
class JenkinsPublicationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='jenkins-publication-fixture-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.repo, self.agent = self.base / 'repo', self.base / 'agent'
        self.repo.mkdir(mode=0o700)
        self.agent.mkdir(mode=0o700)
        (self.repo / '.ci-frontend-publication').mkdir(mode=0o700)
        self.env = {'JOB_NAME': 'ci-root-tests', 'BUILD_NUMBER': '14', 'WORKSPACE': str(self.repo),
                    'CI_SOURCE_COMMIT': 'a' * 40, 'CI_SOURCE_BRANCH': 'origin/main', 'CI_SOURCE_URL': m.REPOS[0]}
        self.summary = {'status': 'PASS', 'scope': 'frontend_build_scan_only', 'source_commit': 'a' * 40,
                        'high_critical': 0, 'artifacts': '/var/lib/jenkins-agent/frontend-image-reviews/run-fixture'}
        self.result = {'status': 'FRONTEND_ECR_MANIFEST_VERIFIED', 'registry_digest': 'sha256:' + '1' * 64,
                       'tag': 'frontend-' + 'a' * 12, 'jenkins_job_success_verified': False, 'deployed': False}
        self.env_patch = mock.patch.dict(os.environ, self.env, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        patches = [mock.patch.object(m, 'ROOT', self.repo), mock.patch.object(m, 'AGENT', self.agent),
                   mock.patch.object(m, 'RECEIPT', re.compile(re.escape(str(self.agent)) + r'/frontend-publish-source-jenkins-[A-Za-z0-9_-]+/publish-plan.json')),
                   mock.patch.object(m.PUBLISH.PLAN, 'git', return_value=(0, m.REPOS[0])),
                   mock.patch.object(m.PUBLISH.PLAN, 'source_proof'),
                   mock.patch.object(m.PUBLISH.PLAN, 'session_from_instance_role'),
                   mock.patch.object(m.PUBLISH.OCI, 'prepare', return_value={'candidate_dir': str(self.base / 'oci')}),
                   mock.patch.object(m.PUBLISH, 'prepare', side_effect=self.fake_plan),
                   mock.patch.object(m.PUBLISH, 'execute', return_value=self.result)]
        self.root_patch, self.agent_patch, self.receipt_patch, self.git, self.proof, self.identity, self.oci, self.planner, self.publisher = [x.start() for x in patches]
        for patcher in patches:
            self.addCleanup(patcher.stop)
        self.ctx = m.context()
        self.paths = m.paths(self.ctx)
        self.save_build()

    def save_build(self):
        os.environ['CI_FRONTEND_BUILD_RESULT'] = json.dumps(self.summary)

    def fake_plan(self, session, inputs, receipt):
        plan = {'schema_version': 1, 'inputs': inputs,
                'planned_at': datetime.now(timezone.utc).isoformat(), 'binding': {}}
        expected = m.PUBLISH.digest(plan)
        m.PUBLISH.write_receipt(receipt, {'plan': plan, 'plan_sha256': expected, 'state': 'ready'}, create=True)
        return {'plan_sha256': expected, 'tag': self.result['tag'], 'registry_digest': self.result['registry_digest']}

    def test_plan_preserves_private_receipt_and_does_not_publish(self):
        state = m.prepare()
        self.assertFalse(state['pushed'])
        self.assertFalse(state['jenkins_job_success_verified'])
        self.publisher.assert_not_called()
        receipt = Path(state['receipt'])
        self.assertFalse(receipt.is_relative_to(self.repo))
        self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.paths['state'].stat().st_mode & 0o777, 0o600)
        text = m.review_text(state)
        self.assertIn(state['plan_sha256'], text)
        self.assertIn(state['registry_digest'], text)
        self.assertIn('chưa phải kết quả cuối', text)

    def test_bad_build_report_stops_before_oci_or_aws(self):
        for update in ({'status': 'FAIL'}, {'high_critical': 1}, {'source_commit': 'b' * 40},
                       {'scope': 'other'}, {'artifacts': '/tmp/run-fixture'}):
            with self.subTest(update=update):
                before = copy.deepcopy(self.summary)
                self.summary.update(update)
                self.save_build()
                with self.assertRaises(ValueError): m.prepare()
                self.summary = before
        self.oci.assert_not_called()
        self.identity.assert_not_called()
        self.publisher.assert_not_called()

    def test_wrong_job_pr_tag_branch_or_workspace_stops_before_aws(self):
        for key, value in [('JOB_NAME', 'untrusted'), ('CHANGE_ID', '8'), ('TAG_NAME', 'v1'),
                           ('BRANCH_NAME', 'feature/x'), ('CI_SOURCE_BRANCH', 'origin/feature/x'),
                           ('CI_SOURCE_COMMIT', 'bad'), ('BUILD_NUMBER', '../14'),
                           ('CI_SOURCE_URL', 'https://example.invalid/repo.git'), ('WORKSPACE', '')]:
            with self.subTest(key=key), mock.patch.dict(os.environ, {key: value}):
                with self.assertRaises(ValueError): m.prepare()
        self.identity.assert_not_called()

    def test_source_drift_stops_before_aws(self):
        with mock.patch.object(m.PUBLISH.PLAN, 'source_proof', side_effect=ValueError('main changed')):
            with self.assertRaises(ValueError): m.prepare()
        self.identity.assert_not_called()

    def test_symlinked_build_metadata_is_rejected(self):
        target = self.base / 'elsewhere.json'
        target.write_text(json.dumps(self.summary))
        self.paths['build'].symlink_to(target)
        with self.assertRaises(ValueError): m.prepare()
        self.identity.assert_not_called()

    def test_missing_or_duplicate_key_build_metadata_is_rejected(self):
        for raw in ('', '{"status":"PASS","status":"FAIL"}'):
            with self.subTest(raw=raw), mock.patch.dict(os.environ, {'CI_FRONTEND_BUILD_RESULT': raw}):
                with self.assertRaises(ValueError): m.prepare()
        self.identity.assert_not_called()

    def test_second_plan_never_recreates_receipt(self):
        m.prepare()
        saved = self.paths['state'].read_bytes()
        with self.assertRaises(ValueError): m.prepare()
        self.assertEqual(self.planner.call_count, 1)
        self.assertEqual(self.paths['state'].read_bytes(), saved)

    def test_apply_and_verify_reuse_exact_approved_plan(self):
        state = m.prepare()
        for action in ('apply', 'verify'):
            result = m.execute(action, state['plan_sha256'])
            self.assertFalse(result['jenkins_job_success_verified'])
            self.assertFalse(result['deployed'])
            self.assertEqual(result['context'], self.ctx)
        self.assertEqual([call.args[-1] for call in self.publisher.call_args_list], ['apply', 'verify'])
        self.assertEqual(self.planner.call_count, 1)

    def test_wrong_approval_hash_does_not_call_publisher(self):
        m.prepare()
        with self.assertRaises(ValueError): m.execute('apply', 'f' * 64)
        self.publisher.assert_not_called()

    def test_state_moved_to_another_build_is_rejected(self):
        state = m.prepare()
        changed = copy.deepcopy(state)
        changed['context']['build'] = '15'
        m.write_json(self.paths['state'], changed)
        with self.assertRaises(ValueError): m.execute('apply', state['plan_sha256'])
        self.publisher.assert_not_called()

    def test_receipt_tampering_or_wrong_commit_blocks_publish(self):
        state = m.prepare()
        receipt = Path(state['receipt'])
        saved = json.loads(receipt.read_text())
        saved['plan']['inputs']['candidate'] = 'b' * 40
        m.PUBLISH.write_receipt(receipt, saved)
        with self.assertRaises(ValueError): m.execute('apply', state['plan_sha256'])
        self.publisher.assert_not_called()

    def test_receipt_outside_namespace_blocks_publish(self):
        state = m.prepare()
        state['receipt'] = '/tmp/publish-plan.json'
        m.write_json(self.paths['state'], state)
        with self.assertRaises(ValueError): m.execute('apply', state['plan_sha256'])
        self.publisher.assert_not_called()

    def test_registry_digest_mismatch_cannot_be_reported_as_success(self):
        state = m.prepare()
        self.publisher.return_value = dict(self.result, registry_digest='sha256:' + '2' * 64)
        with self.assertRaises(ValueError): m.execute('verify', state['plan_sha256'])
        self.assertFalse(self.paths['result'].exists())

    def test_cli_review_first_line_is_the_saved_plan_hash(self):
        output = io.StringIO()
        with mock.patch.object(m.sys, 'argv', ['runner', '--action', 'plan', '--output', 'review']), redirect_stdout(output):
            self.assertEqual(m.main(), 0)
        state = m.read_json(self.paths['state'])
        sha, review = output.getvalue().split('\n', 1)
        self.assertEqual(sha, state['plan_sha256'])
        self.assertIn(state['registry_digest'], review)
        self.publisher.assert_not_called()

    def test_cli_does_not_log_sensitive_sdk_exception_text(self):
        output, error = io.StringIO(), io.StringIO()
        self.identity.side_effect = RuntimeError('fixture-sensitive-value-do-not-log')
        with mock.patch.object(m.sys, 'argv', ['runner', '--action', 'plan']), redirect_stdout(output), redirect_stderr(error):
            self.assertEqual(m.main(), 1)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(json.loads(error.getvalue())['error'], 'RuntimeError')
        self.assertNotIn('fixture-sensitive-value-do-not-log', error.getvalue())
        self.publisher.assert_not_called()


if __name__ == '__main__':
    unittest.main()
