"""Fixture gate scan; không mạng, AWS hoặc scanner thật."""
import copy
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ansible/scripts'))
import reloader_image as image

NOW = dt.datetime(2026, 12, 6, 6, tzinfo=dt.timezone.utc)


def packet():
    config = 'sha256:' + 'a' * 64
    manifest = json.dumps({'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json', 'config': {'digest': config}, 'layers': [{'digest': 'sha256:' + 'b' * 64}]})
    reference = 'ghcr.io/stakater/reloader@sha256:' + image.sha(manifest.encode())
    report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'ArtifactName': reference, 'Trivy': {'Version': '0.76.2'}, 'CreatedAt': '2026-12-06T05:00:00Z',
              'Metadata': {'ImageID': config, 'RepoDigests': [reference], 'OS': {'Family': 'debian'}, 'ImageConfig': {'os': 'linux', 'architecture': 'amd64'}},
              'Results': [{'Class': 'os-pkgs', 'Type': 'debian', 'Packages': [{'Name': 'libc6'}]}, {'Class': 'lang-pkgs', 'Type': 'gobinary', 'Packages': [{'Name': 'go'}]}]}
    return {'report': json.dumps(report), 'manifest': manifest, 'db_metadata': {'Version': 2, 'UpdatedAt': '2026-12-06T04:00:00Z'}, 'db_sha256': 'c' * 64}, reference


class ImageGateTests(unittest.TestCase):
    def setUp(self): self.packet, self.reference = packet()

    def verify(self):
        with patch.object(image, 'IMAGE', self.reference): return image.validate(self.packet, NOW)

    def change_report(self, edit):
        report = json.loads(self.packet['report']); edit(report); self.packet['report'] = json.dumps(report)

    def test_complete_inventory_is_bound_to_manifest_and_db(self):
        result = self.verify()
        self.assertEqual(result['packages'], {'debian': 1, 'gobinary': 1})
        self.assertEqual(result['high_critical'], 0)
        self.assertEqual(result['report_sha256'], image.sha(self.packet['report'].encode()))

    def test_manifest_byte_tamper_rejected(self):
        self.packet['manifest'] += '\n'
        with self.assertRaises(ValueError): self.verify()

    def test_wrong_artifact_config_arch_version_or_os_rejected(self):
        original = copy.deepcopy(self.packet)
        changes = [lambda r: r.update(ArtifactName='other'), lambda r: r['Metadata'].update(ImageID='sha256:' + 'f' * 64),
                   lambda r: r['Metadata']['ImageConfig'].update(architecture='arm64'), lambda r: r['Trivy'].update(Version='0.1'),
                   lambda r: r['Metadata']['OS'].update(EOSL=True)]
        for change in changes:
            self.packet = copy.deepcopy(original); self.change_report(change)
            with self.subTest(change=change), self.assertRaises(ValueError): self.verify()

    def test_high_critical_unfixed_and_unknown_severity_block(self):
        for severity in ('HIGH', 'CRITICAL', 'UNKNOWN', None):
            self.change_report(lambda r: r['Results'][0].update(Vulnerabilities=[{'VulnerabilityID': 'fixture', 'Severity': severity}]))
            with self.subTest(severity=severity), self.assertRaises(ValueError): self.verify()

    def test_empty_or_partial_inventory_not_pass(self):
        original = copy.deepcopy(self.packet)
        for rows in ([], [{'Class': 'os-pkgs', 'Type': 'debian', 'Packages': [{'Name': 'libc6'}]}], [{'Class': 'lang-pkgs', 'Type': 'gobinary', 'Packages': [{'Name': 'go'}]}]):
            self.packet = copy.deepcopy(original); self.change_report(lambda r: r.update(Results=rows))
            with self.subTest(rows=rows), self.assertRaises(ValueError): self.verify()

    def test_stale_future_or_newer_db_rejected(self):
        for updated in ('2026-12-01T00:00:00Z', '2026-12-06T05:30:00Z', '2026-12-07T00:00:00Z'):
            self.packet['db_metadata']['UpdatedAt'] = updated
            with self.subTest(updated=updated), self.assertRaises(ValueError): self.verify()
        self.packet, _ = packet(); self.change_report(lambda r: r.update(CreatedAt='2026-12-01T00:00:00Z'))
        with self.assertRaises(ValueError): self.verify()

    def test_scanner_error_or_missing_db_hash_rejected(self):
        self.change_report(lambda r: r['Results'][0].update(Error='fixture failure'))
        with self.assertRaises(ValueError): self.verify()
        self.packet, _ = packet(); self.packet['db_sha256'] = ''
        with self.assertRaises(ValueError): self.verify()

    def test_scan_refuses_root_before_any_process(self):
        fake_lock = types.SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *_: None)
        with patch.dict(sys.modules, fcntl=fake_lock), patch.object(image.os, 'geteuid', return_value=0, create=True), patch.object(image.subprocess, 'run') as process:
            with self.assertRaises(ValueError): image.scan()
        process.assert_not_called()

    def test_scan_lock_contention_never_starts_process(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root / 'frontend-image-reviews').mkdir()
            tool = MagicMock(); tool.is_file.return_value = True; tool.is_symlink.return_value = False
            tool.stat.return_value = types.SimpleNamespace(st_uid=0, st_mode=0o100755)
            def busy(*_): raise BlockingIOError('fixture builder owns lock')
            fake_lock = types.SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=busy)
            with patch.dict(sys.modules, fcntl=fake_lock), patch.object(image, 'WORKSPACE', root), patch.object(image, 'TRIVY', tool), patch.object(image.os, 'geteuid', return_value=1000, create=True), patch.object(image.subprocess, 'run') as process:
                with self.assertRaises(BlockingIOError): image.scan()
            process.assert_not_called()


if __name__ == '__main__': unittest.main()
