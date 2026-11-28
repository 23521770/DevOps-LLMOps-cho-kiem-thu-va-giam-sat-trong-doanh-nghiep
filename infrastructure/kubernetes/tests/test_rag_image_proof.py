"""Đối chiếu Trivy config digest với OCI index bằng fixture, không gọi AWS."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import rag_image_proof as oci
import stage_kb_bundle as stage


class ProofTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = 'sha256:' + 'b' * 64
        child = json.dumps({'config': {'digest': self.config}})
        self.child_digest = 'sha256:' + hashlib.sha256(child.encode()).hexdigest()
        index = json.dumps({'manifests': [{'digest': self.child_digest, 'platform': {'os': 'linux', 'architecture': 'amd64'}}]})
        index_digest = 'sha256:' + hashlib.sha256(index.encode()).hexdigest()
        self.proof = {'schema_version': 1, 'index_manifest': index, 'child_manifest': child}
        for name, value in [('INDEX', index_digest), ('CHILD', self.child_digest), ('CONFIG', self.config)]:
            p = patch.object(oci, name, value); p.start(); self.addCleanup(p.stop)
        p = patch.object(stage, 'IMAGE_DIGEST', index_digest); p.start(); self.addCleanup(p.stop)
        self.proof_path = self.root / 'proof.json'; self.write_proof()
        self.report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'ArtifactName': oci.REPOSITORY + '@' + self.child_digest,
                       'Metadata': {'ImageID': self.config, 'ImageConfig': {'os': 'linux', 'architecture': 'amd64'}},
                       'CreatedAt': datetime.now(timezone.utc).isoformat(),
                       'Results': [{'Class': 'os-pkgs', 'Type': 'wolfi'}, {'Class': 'lang-pkgs', 'Type': 'python-pkg'}]}
        self.report_path = self.root / 'report.json'; self.write_report()
        self.db_path = self.root / 'db.json'
        self.db_path.write_text(json.dumps({'UpdatedAt': datetime.now(timezone.utc).isoformat()}))

    def write_proof(self): self.proof_path.write_text(json.dumps(self.proof), encoding='utf-8')
    def write_report(self): self.report_path.write_text(json.dumps(self.report), encoding='utf-8')

    def test_proof_allows_exact_config_report(self):
        self.assertTrue(oci.verify(self.proof))
        self.assertEqual(len(stage.check_scan(self.report_path, proof_path=self.proof_path, db_metadata_path=self.db_path)), 64)

    def test_proof_is_required(self):
        with self.assertRaises(ValueError): stage.check_scan(self.report_path)

    def test_modified_manifest_rejected(self):
        self.proof['child_manifest'] += ' '; self.write_proof()
        with self.assertRaises(ValueError): stage.check_scan(self.report_path, proof_path=self.proof_path, db_metadata_path=self.db_path)

    def test_wrong_platform_rejected_even_with_matching_hash(self):
        index = json.dumps({'manifests': [{'digest': self.child_digest, 'platform': {'os': 'linux', 'architecture': 'arm64'}}]})
        self.proof['index_manifest'] = index
        with patch.object(oci, 'INDEX', 'sha256:' + hashlib.sha256(index.encode()).hexdigest()):
            with self.assertRaises(ValueError): oci.verify(self.proof)

    def test_wrong_artifact_or_architecture_rejected(self):
        self.report['ArtifactName'] = 'other'; self.write_report()
        with self.assertRaises(ValueError): stage.check_scan(self.report_path, proof_path=self.proof_path, db_metadata_path=self.db_path)
        self.report['ArtifactName'] = oci.REPOSITORY + '@' + self.child_digest
        self.report['Metadata']['ImageConfig']['architecture'] = 'arm64'; self.write_report()
        with self.assertRaises(ValueError): stage.check_scan(self.report_path, proof_path=self.proof_path, db_metadata_path=self.db_path)

    def test_high_finding_is_still_blocked(self):
        self.report['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}]; self.write_report()
        with self.assertRaises(ValueError): stage.check_scan(self.report_path, proof_path=self.proof_path, db_metadata_path=self.db_path)

    def test_db_metadata_required_and_fresh(self):
        with self.assertRaises(ValueError): stage.check_scan(self.report_path, proof_path=self.proof_path)
        self.db_path.write_text(json.dumps({'UpdatedAt': (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()}))
        with self.assertRaises(ValueError): stage.check_scan(self.report_path, proof_path=self.proof_path, db_metadata_path=self.db_path)


if __name__ == '__main__': unittest.main()
