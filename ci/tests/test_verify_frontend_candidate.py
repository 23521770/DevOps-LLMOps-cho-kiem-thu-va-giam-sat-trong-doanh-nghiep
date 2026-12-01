"""Fixture độc lập cho kiểm tra artifact frontend; không gọi AWS."""
from datetime import datetime, timedelta, timezone
import hashlib
import gzip
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "verify-frontend-candidate.py"
SPEC = importlib.util.spec_from_file_location("candidate_verifier", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CandidateProofTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.commit = "a" * 40
        self.layer = b"fixture layer bytes"
        self.layer_digest = hashlib.sha256(self.layer).hexdigest()
        self.config = json.dumps({
            "os": "linux", "architecture": "amd64",
            "config": {"Cmd": ["nginx", "-g", "daemon off;"]},
            "rootfs": {"type": "layers", "diff_ids": ["sha256:" + self.layer_digest]}
        }).encode()
        self.config_digest = hashlib.sha256(self.config).hexdigest()
        self.manifest = [{"Config": "blobs/sha256/" + self.config_digest,
                          "Layers": ["blobs/sha256/" + self.layer_digest]}]
        self.write_archive()
        now = datetime.now(timezone.utc)
        self.scanned = now.isoformat()
        self.updated = (now - timedelta(hours=1)).isoformat()
        self.report = {"SchemaVersion": 2, "ArtifactType": "container_image", "CreatedAt": self.scanned,
                       "Metadata": {"ImageID": "sha256:" + self.config_digest, "OS": {"Family": "alpine"}},
                       "Results": [{"Class": "os-pkgs", "Type": "alpine",
                                    "Packages": [{"Name": "nginx"}], "Vulnerabilities": []}]}
        self.db = {"Version": "0.76.2", "VulnerabilityDB": {"UpdatedAt": self.updated}}
        self.summary = {"status": "PASS", "scope": "frontend_build_scan_only", "source_commit": self.commit,
                        "config_digest": "sha256:" + self.config_digest, "high_critical": 0,
                        "archive_sha256": MODULE.BUILD.checksum(self.path / "image.tar"),
                        "scanned_at": self.scanned, "db_updated_at": self.updated}
        self.write_json()

    def write_archive(self, layer=None, duplicate=False):
        entries = [("manifest.json", json.dumps(self.manifest).encode()),
                   ("blobs/sha256/" + self.config_digest, self.config),
                   ("blobs/sha256/" + self.layer_digest, self.layer if layer is None else layer)]
        if duplicate:
            entries.append(entries[0])
        with tarfile.open(self.path / "image.tar", "w") as tar:
            for name, content in entries:
                member = tarfile.TarInfo(name)
                member.size = len(content)
                tar.addfile(member, io.BytesIO(content))

    def write_json(self):
        for name, data in (("summary.json", self.summary), ("trivy.json", self.report),
                           ("trivy-db-version.json", self.db)):
            (self.path / name).write_text(json.dumps(data), encoding="utf-8")

    def test_good_candidate_checks_layers_and_does_not_claim_push(self):
        proof = MODULE.verify(self.path, self.commit)
        self.assertEqual(proof["status"], "FRONTEND_CANDIDATE_PROOF_OK")
        self.assertEqual(proof["layers"], 1)
        self.assertFalse(proof["registry_pushed"])
        self.assertFalse(proof["jenkins_success_verified"])

    def test_modified_layer_rejected_even_if_summary_archive_hash_matches(self):
        self.write_archive(layer=b"other")
        self.summary["archive_sha256"] = MODULE.BUILD.checksum(self.path / "image.tar")
        self.write_json()
        with self.assertRaisesRegex(ValueError, "(?i)layer"):
            MODULE.verify(self.path, self.commit)

    def test_gzip_layer_checks_compressed_hash_and_uncompressed_diff_id(self):
        compressed = gzip.compress(self.layer, mtime=0)
        name = "blobs/sha256/" + hashlib.sha256(compressed).hexdigest()
        self.manifest[0]["Layers"] = [name]
        entries = [("manifest.json", json.dumps(self.manifest).encode()),
                   ("blobs/sha256/" + self.config_digest, self.config), (name, compressed)]
        with tarfile.open(self.path / "image.tar", "w") as tar:
            for member_name, content in entries:
                member = tarfile.TarInfo(member_name)
                member.size = len(content)
                tar.addfile(member, io.BytesIO(content))
        self.assertEqual(MODULE.image_proof(self.path / "image.tar")["layers"], 1)
    def test_rejects_duplicate_archive_entry(self):
        self.write_archive(duplicate=True)
        with self.assertRaisesRegex(ValueError, "trùng"):
            MODULE.verify(self.path, self.commit)

    def test_wrong_commit_and_failure_summary_rejected(self):
        with self.assertRaisesRegex(ValueError, "commit"):
            MODULE.verify(self.path, "b" * 40)
        self.summary["status"] = "FAIL"
        self.write_json()
        with self.assertRaisesRegex(ValueError, "PASS"):
            MODULE.verify(self.path, self.commit)

    def test_high_finding_and_stale_scan_rejected(self):
        self.report["Results"][0]["Vulnerabilities"] = [{"Severity": "HIGH"}]
        self.write_json()
        with self.assertRaisesRegex(ValueError, "HIGH"):
            MODULE.verify(self.path, self.commit)
        self.report["Results"][0]["Vulnerabilities"] = []
        self.db["VulnerabilityDB"]["UpdatedAt"] = (datetime.now(timezone.utc) - timedelta(hours=73)).isoformat()
        self.write_json()
        with self.assertRaisesRegex(ValueError, "72"):
            MODULE.verify(self.path, self.commit)

    def test_summary_timestamp_mismatch_rejected(self):
        self.summary["scanned_at"] = self.updated
        self.write_json()
        with self.assertRaisesRegex(ValueError, "Thời điểm"):
            MODULE.verify(self.path, self.commit)

    def test_symlinked_report_rejected(self):
        report = self.path / "trivy.json"
        real = self.path / "real.json"
        report.rename(real)
        report.symlink_to(real)
        with self.assertRaisesRegex(ValueError, "symlink"):
            MODULE.verify(self.path, self.commit)
    def test_report_for_other_image_and_missing_inventory_rejected(self):
        self.report["Metadata"]["ImageID"] = "sha256:" + "0" * 64
        self.write_json()
        with self.assertRaisesRegex(ValueError, "image"):
            MODULE.verify(self.path, self.commit)
        self.report["Metadata"]["ImageID"] = "sha256:" + self.config_digest
        self.report["Results"][0]["Packages"] = []
        self.write_json()
        with self.assertRaisesRegex(ValueError, "inventory"):
            MODULE.verify(self.path, self.commit)


if __name__ == "__main__":
    unittest.main()