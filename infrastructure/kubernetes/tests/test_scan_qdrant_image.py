"""Guard evidence quét image thật, không gọi registry trong fixture."""
import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('scan_qdrant_image', ROOT / 'infrastructure/kubernetes/ansible/scripts/scan_qdrant_image.py')
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)


class QdrantScanTests(unittest.TestCase):
    def setUp(self):
        self.digest = 'sha256:' + 'a' * 64
        self.reference = 'docker.io/qdrant/qdrant@' + self.digest
        self.report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'ArtifactName': self.reference,
                       'Metadata': {'ImageConfig': {'os': 'linux', 'architecture': 'amd64'}},
                       'Results': [{'Class': 'os-pkgs', 'Packages': [{'Name': 'example'}]}]}

    def test_clean_report_and_high_findings(self):
        self.assertEqual(scan.validate_report(self.report, self.reference), 0)
        self.report['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}, {'Severity': 'CRITICAL'}]
        self.assertEqual(scan.validate_report(self.report, self.reference), 2)

    def test_wrong_digest_architecture_or_missing_os_evidence_rejected(self):
        for change in ('digest', 'architecture', 'packages'):
            report = copy.deepcopy(self.report)
            if change == 'digest': report['ArtifactName'] = 'sha256:' + 'b' * 64
            if change == 'architecture': report['Metadata']['ImageConfig']['architecture'] = 'arm64'
            if change == 'packages': report['Results'][0]['Packages'] = []
            with self.subTest(change=change), self.assertRaises(ValueError):
                scan.validate_report(report, self.reference)

    def test_only_reviewed_repository_and_valid_digest(self):
        c = {'image_tag': 'docker.io/qdrant/qdrant:v1.19.2-unprivileged', 'observed_index_digest': self.digest}
        self.assertEqual(scan.image_reference(c), self.reference)
        c['image_tag'] = 'other/qdrant:v1.19.2-unprivileged'
        with self.assertRaises(ValueError): scan.image_reference(c)
        c['image_tag'] = 'docker.io/qdrant/qdrant:v1.19.2-unprivileged'
        c['observed_index_digest'] = 'latest'
        with self.assertRaises(ValueError): scan.image_reference(c)


if __name__ == '__main__':
    unittest.main()
