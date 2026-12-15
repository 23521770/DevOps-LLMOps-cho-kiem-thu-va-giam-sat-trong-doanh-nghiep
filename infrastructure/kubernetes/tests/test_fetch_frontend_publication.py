"""Kiểm lấy publication/report qua SSH giả, không đọc key hay gọi cloud."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / 'ansible/scripts/fetch_frontend_publication.py'
SPEC = importlib.util.spec_from_file_location('fetch_frontend_publication', SOURCE)
m = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(m)


@unittest.skipUnless(os.name == 'posix', 'Chạy trong Ubuntu WSL.')
class FetchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nt548-publication-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.report, self.db = b'{"fixture":"report"}', b'{"fixture":"db"}'
        self.run = '/var/lib/jenkins-agent/frontend-image-reviews/run-fixture_1'
        self.receipt = {'state': 'verified', 'plan': {'inputs': {'run_dir': self.run}, 'binding': {'artifact': {
            'report_sha256': m.checksum(self.report), 'db_metadata_sha256': m.checksum(self.db)}}}}
        self.receipt['plan_sha256'] = m.plan_hash(self.receipt['plan'])
        self.args = argparse.Namespace(host='192.0.2.1', host_alias='192.0.2.2', known_hosts='/home/test/known_hosts',
            key='/home/test/key', agent_sock='/home/test/agent.sock', output=str(self.root/'evidence'),
            remote_receipt='/var/lib/jenkins-agent/frontend-publish-source-fixture/publish-plan.json',
            plan_sha=self.receipt['plan_sha256'])

    def read(self, args, path, limit):
        replies = {self.args.remote_receipt: json.dumps(self.receipt).encode(),
                   self.run + '/trivy.json': self.report, self.run + '/trivy-db-version.json': self.db}
        return replies[path]

    def test_budget_plan_receipt_with_rag_evidence(self):
        self.args.image_kind = 'rag'
        self.args.remote_receipt = '/var/lib/jenkins-agent/rag-budget-publish-plan-6yobsu9v/publish-plan.json'
        self.run = '/var/lib/jenkins-agent/rag-image-reviews/run-fixture'
        self.receipt['plan']['inputs'].update(run_dir=self.run, image_kind='rag')
        self.receipt['plan']['binding']['image_kind'] = 'rag'
        self.args.plan_sha = self.receipt['plan_sha256'] = m.plan_hash(self.receipt['plan'])
        with mock.patch.object(m, 'read_remote', side_effect=self.read):
            result = m.fetch(self.args)
        self.assertEqual(result['status'], 'RAG_PUBLICATION_EVIDENCE_FETCHED')
        self.assertEqual((Path(self.args.output) / 'trivy-report.json').read_bytes(), self.report)

    def test_jenkins_rag_receipt_with_verified_plan_and_reports(self):
        self.args.image_kind = 'rag'
        self.args.remote_receipt = '/var/lib/jenkins-agent/rag-image-reviews/publish-plan-jenkins-32.json'
        self.run = '/var/lib/jenkins-agent/rag-image-reviews/run-fixture'
        self.receipt['plan']['inputs'].update(run_dir=self.run, image_kind='rag')
        self.receipt['plan']['binding']['image_kind'] = 'rag'
        self.args.plan_sha = self.receipt['plan_sha256'] = m.plan_hash(self.receipt['plan'])
        with mock.patch.object(m, 'read_remote', side_effect=self.read):
            result = m.fetch(self.args)
        self.assertEqual(result['status'], 'RAG_PUBLICATION_EVIDENCE_FETCHED')
        self.assertEqual((Path(self.args.output) / 'trivy-report.json').read_bytes(), self.report)

    def test_jenkins_receipt_rejects_invalid_names_before_ssh(self):
        self.args.image_kind = 'rag'
        for suffix in ('0', '01', '-1', '1234567890', '32.json/../../secret', '32x'):
            self.args.remote_receipt = '/var/lib/jenkins-agent/rag-image-reviews/publish-plan-jenkins-' + suffix + '.json'
            with self.subTest(suffix=suffix), mock.patch.object(m, 'read_remote') as read:
                with self.assertRaises(ValueError):
                    m.fetch(self.args)
                read.assert_not_called()
            self.assertFalse(Path(self.args.output).exists())

    def test_jenkins_receipt_rejects_wrong_kind_and_unverified_state(self):
        self.args.image_kind = 'rag'
        self.args.remote_receipt = '/var/lib/jenkins-agent/rag-image-reviews/publish-plan-jenkins-32.json'
        self.run = '/var/lib/jenkins-agent/rag-image-reviews/run-fixture'
        self.receipt['plan']['inputs'].update(run_dir=self.run, image_kind='rag')
        self.receipt['plan']['binding']['image_kind'] = 'rag'
        self.args.plan_sha = self.receipt['plan_sha256'] = m.plan_hash(self.receipt['plan'])
        self.receipt['state'] = 'ready'
        with mock.patch.object(m, 'read_remote', side_effect=self.read):
            with self.assertRaises(ValueError):
                m.fetch(self.args)
        self.receipt['state'] = 'verified'
        self.args.image_kind = 'frontend'
        with mock.patch.object(m, 'read_remote') as read:
            with self.assertRaises(ValueError):
                m.fetch(self.args)
            read.assert_not_called()
        self.assertFalse(Path(self.args.output).exists())
    def test_rag_requires_explicit_kind_and_private_rag_namespace(self):
        self.args.image_kind = 'rag'
        self.args.remote_receipt = '/var/lib/jenkins-agent/rag-publish-reviewed-fixture/publish-plan.json'
        self.run = '/var/lib/jenkins-agent/rag-image-reviews/run-fixture'
        self.receipt['plan']['inputs'].update(run_dir=self.run, image_kind='rag')
        self.receipt['plan']['binding']['image_kind'] = 'rag'
        self.args.plan_sha = self.receipt['plan_sha256'] = m.plan_hash(self.receipt['plan'])
        with mock.patch.object(m, 'read_remote', side_effect=self.read):
            result = m.fetch(self.args)
        self.assertEqual(result['status'], 'RAG_PUBLICATION_EVIDENCE_FETCHED')

    def test_cross_kind_receipt_is_rejected_before_report_reads(self):
        self.args.image_kind = 'rag'
        self.args.remote_receipt = '/var/lib/jenkins-agent/rag-publish-reviewed-fixture/publish-plan.json'
        with mock.patch.object(m, 'read_remote', side_effect=self.read) as read:
            with self.assertRaises(ValueError): m.fetch(self.args)
            self.assertEqual(read.call_count, 1)
        self.assertFalse(Path(self.args.output).exists())

    def test_three_private_files_match_receipt(self):
        with mock.patch.object(m, 'read_remote', side_effect=self.read):
            result = m.fetch(self.args)
        directory = Path(result['directory'])
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(len(list(directory.iterdir())), 3)
        self.assertEqual((directory/'trivy-report.json').read_bytes(), self.report)
        self.assertTrue(all(x.stat().st_mode & 0o777 == 0o600 for x in directory.iterdir()))

    def test_existing_output_is_preserved(self):
        output = Path(self.args.output); output.mkdir(); (output/'keep').write_text('keep')
        with mock.patch.object(m, 'read_remote') as read:
            with self.assertRaises(ValueError): m.fetch(self.args)
            read.assert_not_called()
        self.assertEqual((output/'keep').read_text(), 'keep')

    def test_wrong_plan_or_unverified_receipt_does_not_create_output(self):
        for issue in ('hash', 'state'):
            with self.subTest(issue=issue):
                if issue == 'hash': self.receipt['plan_sha256'] = '0' * 64
                else:
                    self.receipt['plan_sha256'] = self.args.plan_sha
                    self.receipt['state'] = 'ready'
                with mock.patch.object(m, 'read_remote', side_effect=self.read):
                    with self.assertRaises(ValueError): m.fetch(self.args)
                self.assertFalse(Path(self.args.output).exists())

    def test_bad_remote_path_is_rejected_before_ssh(self):
        for field, value in (('remote_receipt', '/etc/passwd'), ('key', str(m.ROOT/'leaked.key')),
                             ('key', '/mnt/c/Users/test/key')):
            original = getattr(self.args, field)
            setattr(self.args, field, value)
            with self.subTest(field=field, value=value), mock.patch.object(m, 'read_remote') as read:
                with self.assertRaises(ValueError): m.fetch(self.args)
                read.assert_not_called()
            setattr(self.args, field, original)

    def test_unsafe_run_path_rejected_even_with_matching_hash(self):
        self.receipt['plan']['inputs']['run_dir'] = self.run + '/../../secret'
        self.args.plan_sha = self.receipt['plan_sha256'] = m.plan_hash(self.receipt['plan'])
        with mock.patch.object(m, 'read_remote', side_effect=self.read):
            with self.assertRaises(ValueError): m.fetch(self.args)
        self.assertFalse(Path(self.args.output).exists())

    def test_bad_report_hash_or_ssh_failure_cleans_only_new_output(self):
        for failure in (b'{"changed":true}', OSError('fixture SSH error')):
            def read(args, path, limit):
                if path == args.remote_receipt: return json.dumps(self.receipt).encode()
                if isinstance(failure, Exception): raise failure
                return failure
            with self.subTest(failure=type(failure).__name__), mock.patch.object(m, 'read_remote', side_effect=read):
                with self.assertRaises((OSError, ValueError)): m.fetch(self.args)
            self.assertFalse(Path(self.args.output).exists())

    def test_transport_pins_host_and_runs_as_unprivileged_jenkins(self):
        def run(command, **kwargs):
            self.assertIn('StrictHostKeyChecking=yes', command)
            self.assertIn('HostKeyAlgorithms=ssh-ed25519', command)
            self.assertIn('sudo -n -u jenkins', command[-1])
            self.assertEqual(kwargs['env']['SSH_AUTH_SOCK'], self.args.agent_sock)
            self.assertFalse(any(key.startswith('AWS_') for key in kwargs['env']))
            return type('Result', (), {'returncode': 0, 'stdout': b'{}'})()
        with mock.patch.object(m.subprocess, 'run', side_effect=run):
            self.assertEqual(m.read_remote(self.args, self.args.remote_receipt, 1024), b'{}')


if __name__ == '__main__':
    unittest.main()
