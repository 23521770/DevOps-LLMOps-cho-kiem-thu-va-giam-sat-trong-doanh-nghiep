import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
scripts = root / 'ansible/scripts'
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location('scan_ebs_csi_images', scripts / 'scan_ebs_csi_images.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class EbsImageScanTests(unittest.TestCase):
    def test_lock_requires_six_unique_pinned_public_images(self):
        images = [f'public.ecr.aws/csi/image{i}:v1@sha256:' + str(i) * 64 for i in range(6)]
        self.assertEqual(len(module.references({'images': images})), 6)
        for bad in (images[:-1], images[:5] + [images[0]], images[:5] + ['example:v1']):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                module.references({'images': bad})

    def test_report_requires_identity_os_go_and_counts_findings(self):
        ref = 'public.ecr.aws/csi/image@sha256:' + 'a' * 64
        report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'ArtifactName': ref,
                  'Metadata': {'ImageConfig': {'os': 'linux', 'architecture': 'amd64'}},
                  'Results': [{'Class': 'os-pkgs', 'Type': 'amazon', 'Packages': [{}]},
                              {'Class': 'lang-pkgs', 'Type': 'gobinary', 'Packages': [{}]}]}
        self.assertEqual(module.validate_report(report, ref), 0)
        report['Results'][1]['Vulnerabilities'] = [{'Severity': 'HIGH'}]
        self.assertEqual(module.validate_report(report, ref), 1)
        report['Results'][1]['Packages'] = []
        with self.assertRaises(ValueError): module.validate_report(report, ref)
        report['ArtifactName'] = 'wrong'
        with self.assertRaises(ValueError): module.validate_report(report, ref)

    def test_database_hash_detects_changed_database(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / 'db'; db.mkdir(); file = db / 'trivy.db'
            file.write_bytes(b'first'); before = module.db_hash(Path(folder))
            file.write_bytes(b'second'); self.assertNotEqual(before, module.db_hash(Path(folder)))


if __name__ == '__main__': unittest.main()
