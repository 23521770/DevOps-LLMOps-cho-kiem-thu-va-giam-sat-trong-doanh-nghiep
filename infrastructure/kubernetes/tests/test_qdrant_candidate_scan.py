"""Không coi scan candidate thành công nếu thiếu provenance hoặc SBOM Rust."""
import copy
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('qdrant_candidate_scan', ROOT / 'infrastructure/kubernetes/qdrant-candidate/scan.py')
candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)


class QdrantCandidateScanTests(unittest.TestCase):
    def setUp(self):
        self.image_id = 'sha256:' + 'a' * 64
        self.report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'ArtifactName': self.image_id,
                       'Metadata': {'ImageID': self.image_id, 'OS': {'Family': 'wolfi'},
                                    'ImageConfig': {'os': 'linux', 'architecture': 'amd64'}},
                       'Results': [{'Class': 'os-pkgs', 'Type': 'wolfi', 'Packages': [{'Name': 'glibc'}]},
                                   {'Class': 'lang-pkgs', 'Type': 'cargo', 'Packages': [{'Name': 'qdrant'}]}]}

    def test_clean_and_high_vulnerability(self):
        self.assertEqual(candidate.validate_candidate(self.report, self.image_id), 0)
        self.report['Results'][1]['Vulnerabilities'] = [{'Severity': 'HIGH'}]
        self.assertEqual(candidate.validate_candidate(self.report, self.image_id), 1)

    def test_reject_missing_rust_sbom_or_wrong_provenance(self):
        for change in ('sbom', 'image_id', 'os', 'target'):
            report = copy.deepcopy(self.report)
            if change == 'sbom': report['Results'][1]['Packages'] = []
            if change == 'image_id': report['Metadata']['ImageID'] = 'sha256:' + 'b' * 64
            if change == 'os': report['Metadata']['OS']['Family'] = 'debian'
            if change == 'target': report['ArtifactName'] = 'sha256:' + 'b' * 64
            with self.subTest(change=change), self.assertRaises(ValueError):
                candidate.validate_candidate(report, self.image_id)


if __name__ == '__main__':
    unittest.main()
