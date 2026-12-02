"""Kiểm đối chiếu OCI offline bằng fixture, không gọi registry hoặc AWS."""
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "prepare-frontend-oci.py"
SPEC = importlib.util.spec_from_file_location("frontend_oci", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def descriptor(media, data):
    return {"mediaType": media, "digest": sha(data), "size": len(data)}


class OciProofTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-oci-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "input"
        self.source.mkdir(mode=0o700)
        self.output = self.root / "output"
        self.output.mkdir(mode=0o700)
        self.layer = b"fixture layer"
        self.config = {"architecture": "amd64", "os": "linux",
                       "config": {"Cmd": ["nginx", "-g", "daemon off;"], "flag": True},
                       "rootfs": {"type": "layers", "diff_ids": [sha(self.layer)]}}
        self.original_config = json.dumps(self.config, separators=(",", ":")).encode()
        self.config_name = "blobs/sha256/" + sha(self.original_config)[7:]
        self.source_image = self.source / "image.tar"
        with tarfile.open(self.source_image, "w") as tar:
            for name, data in (("manifest.json", json.dumps([{"Config": self.config_name}]).encode()),
                               (self.config_name, self.original_config)):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        self.path = self.root / "candidate.tar"
        self.write_oci()

    def write_oci(self, config=None, layer=None, corrupt_layer=False, duplicate=False):
        config = self.config if config is None else config
        layer = self.layer if layer is None else layer
        config_bytes = json.dumps(config, indent=2, sort_keys=True).encode()
        compressed = gzip.compress(layer, mtime=0)
        config_desc = descriptor("application/vnd.oci.image.config.v1+json", config_bytes)
        layer_desc = descriptor("application/vnd.oci.image.layer.v1.tar+gzip", compressed)
        manifest_bytes = json.dumps({"schemaVersion": 2, "mediaType": MODULE.OCI_MANIFEST,
                                     "config": config_desc, "layers": [layer_desc]}).encode()
        manifest_desc = descriptor(MODULE.OCI_MANIFEST, manifest_bytes)
        index = json.dumps({"schemaVersion": 2, "manifests": [manifest_desc]}).encode()
        entries = [("oci-layout", b'{"imageLayoutVersion":"1.0.0"}'), ("index.json", index),
                   ("blobs/sha256/" + manifest_desc["digest"][7:], manifest_bytes),
                   ("blobs/sha256/" + config_desc["digest"][7:], config_bytes),
                   ("blobs/sha256/" + layer_desc["digest"][7:], b"tampered" if corrupt_layer else compressed)]
        if duplicate:
            entries.append(entries[1])
        with tarfile.open(self.path, "w") as tar:
            for name, data in entries:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        self.expected_manifest = manifest_desc["digest"]
        self.oci_config = config_desc["digest"]

    def test_equivalent_config_with_different_serialization_passes(self):
        result = MODULE.check_oci(self.path, MODULE.docker_config(self.source_image))
        self.assertEqual(result["oci_manifest_digest"], self.expected_manifest)
        self.assertEqual(result["oci_config_digest"], self.oci_config)
        self.assertNotEqual(self.oci_config, sha(self.original_config))
        self.assertEqual(result["layers"], 1)

    def test_changed_runtime_config_and_boolean_type_rejected(self):
        for value in (False, 1):
            altered = json.loads(json.dumps(self.config))
            altered["config"]["flag"] = value
            self.write_oci(config=altered)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "config OCI"):
                MODULE.check_oci(self.path, self.config)

    def test_layer_hash_and_diff_id_changes_rejected(self):
        self.write_oci(corrupt_layer=True)
        with self.assertRaisesRegex(ValueError, "Kích thước blob|Hash blob"):
            MODULE.check_oci(self.path, self.config)
        self.write_oci(layer=b"different uncompressed layer")
        with self.assertRaisesRegex(ValueError, "Diff ID"):
            MODULE.check_oci(self.path, self.config)

    def test_duplicate_archive_entry_and_duplicate_json_keys_rejected(self):
        self.write_oci(duplicate=True)
        with self.assertRaisesRegex(ValueError, "trùng"):
            MODULE.check_oci(self.path, self.config)
        with self.assertRaisesRegex(ValueError, "key trùng"):
            MODULE.unique_json(b'{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError, "không hợp lệ"):
            MODULE.unique_json(b'{"a":NaN}')

    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "Cần Linux user thường.")
    def test_prepare_writes_new_private_artifact_without_aws(self):
        proof = {"archive_sha256": "sha256:" + "a"*64, "config_digest": sha(self.original_config),
                 "summary_sha256": "sha256:" + "b"*64, "report_sha256": "sha256:" + "c"*64,
                 "db_metadata_sha256": "sha256:" + "d"*64, "scanned_at": "fixture", "db_updated_at": "fixture"}
        def fake_copy(args, **kwargs):
            self.assertFalse(any(k.startswith("AWS_") for k in kwargs["env"]))
            target = Path(args[-1].removeprefix("oci-archive:").removesuffix(":frontend"))
            target.write_bytes(self.path.read_bytes())
            return subprocess.CompletedProcess(args, 0, "", "")
        with mock.patch.object(MODULE.PROOF, "verify", return_value=proof), \
             mock.patch.object(MODULE, "check_tool", return_value=Path("/usr/bin/skopeo")), \
             mock.patch.object(MODULE.subprocess, "run", side_effect=fake_copy):
            result = MODULE.prepare(self.source, self.output, "e"*40)
        self.assertFalse(result["pushed"])
        self.assertFalse(result["aws_called"])
        self.assertFalse(result["jenkins_success_verified"])
        self.assertTrue(result["config_content_equal"])
        self.assertEqual(result["high_critical"], 0)
        self.assertEqual(result["source_run_dir"], str(self.source))
        self.assertEqual(result["oci_manifest_digest"], self.expected_manifest)
        out = Path(result["candidate_dir"])
        self.assertEqual(out.stat().st_mode & 0o777, 0o700)
        self.assertEqual((out / "proof.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual((out / "image.oci.tar").stat().st_mode & 0o777, 0o600)

    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "Cần Linux user thường.")
    def test_failed_conversion_removes_only_created_directory(self):
        proof = {"archive_sha256": "sha256:" + "a"*64}
        existing = self.output / "existing"
        existing.mkdir()
        with mock.patch.object(MODULE.PROOF, "verify", return_value=proof),              mock.patch.object(MODULE, "check_tool", return_value=Path("/usr/bin/skopeo")),              mock.patch.object(MODULE.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")):
            with self.assertRaisesRegex(ValueError, "convert"):
                MODULE.prepare(self.source, self.output, "e"*40)
        self.assertEqual(list(self.output.iterdir()), [existing])

    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "Cần Linux user thường.")
    def test_output_directory_must_be_private(self):
        self.output.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "thư mục riêng"):
            MODULE.prepare(self.source, self.output, "e"*40)
    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "Cần Linux user thường.")
    def test_changed_source_proof_cleans_only_new_output(self):
        proof = {"archive_sha256": "sha256:" + "a"*64, "config_digest": sha(self.original_config),
                 "summary_sha256": "sha256:" + "b"*64, "report_sha256": "sha256:" + "c"*64,
                 "db_metadata_sha256": "sha256:" + "d"*64, "scanned_at": "fixture", "db_updated_at": "fixture"}
        after = dict(proof, report_sha256="sha256:" + "f"*64)
        def fake_copy(args, **kwargs):
            target = Path(args[-1].removeprefix("oci-archive:").removesuffix(":frontend"))
            target.write_bytes(self.path.read_bytes())
            return subprocess.CompletedProcess(args, 0, "", "")
        keep = self.output / "existing"
        keep.mkdir()
        with mock.patch.object(MODULE.PROOF, "verify", side_effect=[proof, after]), \
             mock.patch.object(MODULE, "check_tool", return_value=Path("/usr/bin/skopeo")), \
             mock.patch.object(MODULE.subprocess, "run", side_effect=fake_copy):
            with self.assertRaisesRegex(ValueError, "đổi"):
                MODULE.prepare(self.source, self.output, "e"*40)
        self.assertEqual(list(self.output.iterdir()), [keep])


if __name__ == "__main__":
    unittest.main()