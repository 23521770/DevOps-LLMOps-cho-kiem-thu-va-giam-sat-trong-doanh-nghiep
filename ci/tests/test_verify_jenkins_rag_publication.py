"""Fixture offline: Jenkins thành công và các trường hợp phải chặn."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('publication_check', Path(__file__).resolve().parents[1] / 'verify-jenkins-rag-publication.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class JenkinsPublicationTests(unittest.TestCase):
    def setUp(self):
        self.commit = 'a' * 40
        self.digest = 'sha256:' + 'b' * 64
        self.image = {'status': 'PASS', 'scope': 'rag_build_scan_only', 'source_commit': self.commit,
                      'high_critical': 0, 'os_family': 'wolfi', 'os_packages': 5, 'python_packages': 5,
                      'archive_sha256': 'sha256:' + 'c' * 64, 'config_digest': 'sha256:' + 'd' * 64}
        self.oci = {'status': 'RAG_OCI_PREPARED', 'image_kind': 'rag', 'source_commit': self.commit,
                    'high_critical': 0, 'config_content_equal': True,
                    'source_archive_sha256': self.image['archive_sha256'],
                    'source_config_digest': self.image['config_digest'], 'oci_manifest_digest': self.digest,
                    'oci_config_digest': 'sha256:' + 'e' * 64}
        self.plan = {'status': 'RAG_PUBLISH_PLAN_READY', 'tag': 'rag-' + self.commit[:12],
                     'registry_digest': self.digest, 'plan_sha256': 'f' * 64}
        self.publication = {'status': 'RAG_ECR_MANIFEST_VERIFIED', 'tag': self.plan['tag'],
                            'registry_digest': self.digest, 'image': check.REPOSITORY + '@' + self.digest,
                            **{key: False for key in ('deployed', 'model_called', 'quality_verified',
                                                     'runtime_smoke_verified', 'release_eligible')}}
        self.info = {'number': 32, 'building': False, 'result': 'SUCCESS',
                     'actions': [{'lastBuiltRevision': {'SHA1': self.commit}},
                                 {'parameters': [{'name': 'BUILD_RAG_IMAGE', 'value': True},
                                                 {'name': 'PUBLISH_RAG_IMAGE', 'value': True}]}],
                     'artifacts': [{'relativePath': f'.ci-rag-review/build-32-{name}.json'}
                                   for name in ('image', 'oci', 'publish-plan', 'publish-verify')]}

    def validate(self):
        return check.validate(32, self.info, self.image, self.oci, self.plan, self.publication)

    def test_valid_build_only_claims_jenkins_evidence(self):
        result = self.validate()
        self.assertTrue(result['jenkins_job_success_verified'])
        self.assertEqual(result['image'], check.REPOSITORY + '@' + self.digest)
        for field in ('ecr_current_verified', 'scan_freshness_verified', 'gitops_compatibility_verified',
                      'quality_verified', 'runtime_smoke_verified', 'release_eligible', 'deployment_verified_in_this_check'):
            self.assertFalse(result[field])

    def test_job_not_success_or_still_building_is_rejected(self):
        for changes in ({'result': 'FAILURE'}, {'building': True}, {'number': 31}):
            original = copy.deepcopy(self.info)
            self.info.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.validate()
            self.info = original

    def test_missing_or_conflicting_commit_and_publish_flags_rejected(self):
        self.info['actions'].append({'lastBuiltRevision': {'SHA1': 'b' * 40}})
        with self.assertRaises(ValueError): self.validate()
        self.info['actions'].pop()
        self.info['actions'][1]['parameters'][1]['value'] = False
        with self.assertRaises(ValueError): self.validate()

    def test_wrong_digest_scan_source_or_missing_artifact_rejected(self):
        for obj, key, wrong in ((self.image, 'high_critical', 1),
                                (self.image, 'source_commit', 'b' * 40),
                                (self.oci, 'source_archive_sha256', 'sha256:' + '0' * 64),
                                (self.plan, 'registry_digest', 'sha256:' + '0' * 64),
                                (self.publication, 'image', 'example.invalid'),
                                (self.publication, 'release_eligible', True)):
            old = obj[key]
            obj[key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError): self.validate()
            obj[key] = old
        self.info['artifacts'].pop()
        with self.assertRaises(ValueError): self.validate()


if __name__ == '__main__':
    unittest.main()
