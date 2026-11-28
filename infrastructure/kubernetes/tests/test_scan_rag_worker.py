"""Fixture bảo vệ scanner; không SSH, AWS hoặc tải DB thật."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import scan_rag_worker as scan


def report():
    return {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'Metadata': {'ImageID': scan.CONFIG, 'ImageConfig': {'os': 'linux', 'architecture': 'amd64'}},
            'Results': [{'Class': 'os-pkgs', 'Type': 'wolfi'}, {'Class': 'lang-pkgs', 'Type': 'python-pkg'}]}


class Tests(unittest.TestCase):
    def test_manifest_is_hashed(self):
        raw = '{"schemaVersion":2}'
        digest = 'sha256:' + hashlib.sha256(raw.encode()).hexdigest()
        self.assertEqual(scan.manifest({'images': [{'imageId': {'imageDigest': digest}, 'imageManifest': raw}]}, digest)['schemaVersion'], 2)
        with self.assertRaises(ValueError): scan.manifest({'images': [{'imageId': {'imageDigest': digest}, 'imageManifest': raw + ' '}]}, digest)

    def test_image_binding_rejects_wrong_child_or_arch(self):
        index = {'manifests': [{'digest': scan.CHILD, 'platform': {'os': 'linux', 'architecture': 'amd64'}}]}
        child = {'config': {'digest': scan.CONFIG}}
        scan.image_binding(index, child)
        index['manifests'][0]['digest'] = 'sha256:wrong'
        with self.assertRaises(ValueError): scan.image_binding(index, child)

    def test_report_identity_and_findings(self):
        r = report()
        self.assertEqual(scan.report_check(r), {'HIGH': 0, 'CRITICAL': 0})
        r['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}, {'Severity': 'CRITICAL'}]
        self.assertEqual(scan.report_check(r), {'HIGH': 1, 'CRITICAL': 1})
        r['Metadata']['ImageID'] = 'sha256:wrong'
        with self.assertRaises(ValueError): scan.report_check(r)

    def test_existing_output_never_mutates_remote(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(scan, 'remote') as remote:
                with self.assertRaises(ValueError): scan.run_scan(None, Path('/not/used'), Path(d), {})
                remote.assert_not_called()

    def test_bad_remote_path_stops_before_transfer(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(scan, 'remote', return_value='/var/tmp/other') as remote:
                with self.assertRaises(ValueError): scan.run_scan(None, Path('/not/used'), Path(d) / 'out', {})
                self.assertEqual(remote.call_count, 1)

    def test_remote_error_is_not_retried(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(scan, 'remote', side_effect=['/var/tmp/nt548-rag-scan.ABC12345', ValueError('disconnected')]) as remote:
                with self.assertRaises(ValueError): scan.run_scan(None, Path('/not/used'), Path(d) / 'out', {})
                self.assertEqual(remote.call_count, 2)

    def test_complete_scan_keeps_raw_report_and_blocks_gate_assumption(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []
            def fake(ops, argv, source=None, target=None, timeout=90):
                calls.append(argv)
                if 'mktemp' in argv: return '/var/tmp/nt548-rag-scan.ABC12345'
                if 'sha256sum' in argv: return scan.TRIVY_SHA + '  /tmp/trivy'
                if target:
                    data = report() if argv[-1].endswith('/report.json') else {'UpdatedAt': datetime.now(timezone.utc).isoformat()}
                    target.write_text(json.dumps(data))
                return ''
            with patch.object(scan, 'remote', side_effect=fake):
                output = Path(d) / 'out'
                self.assertEqual(scan.run_scan(None, Path('/not/used'), output, {}), 0)
                summary = json.loads((output / 'summary.json').read_text())
                self.assertFalse(summary['gate_compatible'])
                self.assertEqual(json.loads((output / 'trivy-report.json').read_text())['Metadata']['ImageID'], scan.CONFIG)
                self.assertEqual(sum('systemd-run' in c for c in calls), 1)

    def test_cleanup_requires_owned_receipt_and_exact_report(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d); report_path = out / 'trivy-report.json'; report_path.write_bytes(b'report')
            summary = {'account': scan.ACCOUNT, 'instance': scan.INSTANCE, 'index': scan.INDEX, 'child': scan.CHILD,
                       'status': 'PASS', 'remote_dir': '/var/tmp/nt548-rag-scan.ABC12345', 'report_sha256': scan.hash_file(report_path)}
            (out / 'summary.json').write_text(json.dumps(summary))
            def fake(ops, argv, **kwargs):
                compile(argv[4], '<remote cleanup>', 'exec')
                self.assertEqual(argv[5], summary['remote_dir'])
                return 'TEMP_SCAN_CACHE_REMOVED'
            with patch.object(scan, 'remote', side_effect=fake) as remote:
                scan.cleanup(None, out)
                self.assertEqual(remote.call_count, 1)
                self.assertTrue((out / 'cleanup.json').is_file())
                with self.assertRaises(ValueError): scan.cleanup(None, out)

    def test_cleanup_rejects_tampered_report_before_remote(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d); (out / 'trivy-report.json').write_bytes(b'changed')
            (out / 'summary.json').write_text(json.dumps({'account': scan.ACCOUNT, 'instance': scan.INSTANCE, 'index': scan.INDEX, 'child': scan.CHILD,
                'status': 'PASS', 'remote_dir': '/var/tmp/nt548-rag-scan.ABC12345', 'report_sha256': '0' * 64}))
            with patch.object(scan, 'remote') as remote:
                with self.assertRaises(ValueError): scan.cleanup(None, out)
                remote.assert_not_called()


if __name__ == '__main__': unittest.main()
