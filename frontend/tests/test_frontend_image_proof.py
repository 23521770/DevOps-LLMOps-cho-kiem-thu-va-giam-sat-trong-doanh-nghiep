"""Kiểm liên kết digest/source/scan bằng archive giả, không dùng cloud."""
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import frontend_image_proof as proof


def digest(raw):
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


def encoded(obj):
    return json.dumps(obj, separators=(',', ':')).encode()


class ProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name); self.revision = 'a' * 40
        layer = b'fixture layer'
        config = encoded({'os': 'linux', 'architecture': 'amd64', 'config': {'Labels': {'org.opencontainers.image.revision': self.revision}}})
        manifest = encoded({'schemaVersion': 2, 'config': {'digest': digest(config), 'size': len(config)},
                            'layers': [{'digest': digest(layer), 'size': len(layer)}]})
        self.image = digest(manifest)
        index = encoded({'manifests': [{'mediaType': 'application/vnd.oci.image.manifest.v1+json', 'digest': self.image, 'size': len(manifest)}]})
        self.archive = self.path / 'image.tar'
        with tarfile.open(self.archive, 'w') as tar:
            for name, content in [('index.json', index), ('blobs/sha256/' + self.image[7:], manifest),
                                  ('blobs/sha256/' + digest(config)[7:], config), ('blobs/sha256/' + digest(layer)[7:], layer)]:
                info = tarfile.TarInfo(name); info.size = len(content); tar.addfile(info, io.BytesIO(content))
        now = datetime.now(timezone.utc)
        self.report = self.path / 'report.json'; self.db = self.path / 'db.json'
        self.report_data = {'CreatedAt': now.isoformat(), 'ArtifactType': 'container_image', 'Metadata': {'ImageID': self.image},
                            'Results': [{'Class': 'os-pkgs', 'Type': 'alpine', 'Vulnerabilities': []}]}
        self.db_data = {'UpdatedAt': (now - timedelta(minutes=1)).isoformat()}
        self.save()

    def save(self):
        self.report.write_text(json.dumps(self.report_data), encoding='utf-8')
        self.db.write_text(json.dumps(self.db_data), encoding='utf-8')

    def test_valid_source_and_clean_scan(self):
        data = proof.image_proof(self.archive, self.revision)
        self.assertEqual(data['manifest_digest'], self.image)
        self.assertEqual(proof.scan_proof(self.report, self.db, self.image)['report_sha256'], proof.sha_file(self.report))

    def test_wrong_revision_or_digest_is_rejected(self):
        with self.assertRaises(ValueError): proof.image_proof(self.archive, 'b' * 40)
        self.report_data['Metadata']['ImageID'] = 'sha256:' + '0' * 64; self.save()
        with self.assertRaises(ValueError): proof.scan_proof(self.report, self.db, self.image)

    def test_findings_or_missing_os_or_old_database_is_rejected(self):
        self.report_data['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}]; self.save()
        with self.assertRaises(ValueError): proof.scan_proof(self.report, self.db, self.image)
        self.report_data['Results'] = []; self.save()
        with self.assertRaises(ValueError): proof.scan_proof(self.report, self.db, self.image)
        self.report_data['Results'] = [{'Class': 'os-pkgs', 'Type': 'alpine'}]
        self.db_data['UpdatedAt'] = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat(); self.save()
        with self.assertRaises(ValueError): proof.scan_proof(self.report, self.db, self.image)

    def test_tampered_blob_is_rejected(self):
        raw = self.archive.read_bytes().replace(b'fixture layer', b'fixture lAyer')
        self.archive.write_bytes(raw)
        with self.assertRaises(ValueError): proof.image_proof(self.archive, self.revision)


if __name__ == '__main__':
    unittest.main()
