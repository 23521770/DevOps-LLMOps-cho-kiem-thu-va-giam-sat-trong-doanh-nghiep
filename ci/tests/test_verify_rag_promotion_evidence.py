"""Kiểm nối Jenkins với receipt/scan/KB bằng fixture; không gọi AWS thật."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/tests'))
from test_rag_api_candidate import scan_fixture

spec = importlib.util.spec_from_file_location('promotion_check', ROOT / 'ci/verify-rag-promotion-evidence.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class PromotionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve()
        self.scan = scan_fixture()
        for filename, data in (('publication.json', json.dumps(self.scan['publication'])),
                               ('trivy-report.json', self.scan['report']),
                               ('trivy-db-metadata.json', self.scan['db'])):
            (self.directory / filename).write_text(data, encoding='utf-8')
        target = check.candidate
        self.jenkins = {'status': 'JENKINS_RAG_PUBLICATION_EVIDENCE_VERIFIED',
                        'jenkins_job_success_verified': True, 'build': 32,
                        'source_commit': target.REVISION, 'image': target.IMAGE,
                        'publication_plan_sha256': self.scan['publication']['plan_sha256'],
                        'oci_config_digest': target.CONFIG, 'docker_config_digest': target.DOCKER_CONFIG}

    def verify(self):
        with patch.object(check.candidate, 'check_ecr', return_value=self.scan['ecr']):
            return check.verify(self.jenkins, self.directory, Path('/aws'), 'test', Path('/ca'))

    def test_verified_evidence_does_not_claim_main_quality_or_deployment(self):
        result = self.verify()
        self.assertEqual(result['status'], 'RAG_PROMOTION_EVIDENCE_READ_ONLY_VERIFIED')
        for key in ('jenkins_success_verified', 'ecr_verified', 'scan_freshness_verified', 'kb_manifest_compatible'):
            self.assertTrue(result[key])
        for key in ('remote_main_freshness_verified', 'cluster_verified', 'quality_verified',
                    'runtime_smoke_verified', 'release_eligible', 'deployed_in_this_step', 'bedrock_called'):
            self.assertFalse(result[key])

    def test_different_jenkins_candidate_is_rejected_by_receipt_binding(self):
        for field, bad in (('source_commit', 'a' * 40),
                           ('publication_plan_sha256', 'a' * 64),
                           ('image', check.jenkins.REPOSITORY + '@sha256:' + 'a' * 64),
                           ('oci_config_digest', 'sha256:' + 'a' * 64),
                           ('docker_config_digest', 'sha256:' + 'a' * 64),
                           ('jenkins_job_success_verified', False)):
            original = self.jenkins[field]
            self.jenkins[field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify()
            self.jenkins[field] = original

    def test_tampered_report_is_rejected(self):
        path = self.directory / 'trivy-report.json'
        path.write_text(self.scan['report'] + ' ', encoding='utf-8')
        with self.assertRaises(ValueError): self.verify()


if __name__ == '__main__':
    unittest.main()
