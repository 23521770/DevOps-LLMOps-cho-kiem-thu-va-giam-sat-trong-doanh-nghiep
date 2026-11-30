"""Kiểm provenance và fail-closed bằng Git/CLI fixture, không gọi cloud."""
import argparse
from datetime import datetime, timedelta, timezone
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

SOURCE = Path(__file__).resolve().parents[1] / 'build-scan-frontend.py'
SPEC = importlib.util.spec_from_file_location('frontend_build_scan', SOURCE)
MODULE = None
if os.name == 'posix':
    MODULE = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(MODULE)


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Chạy fixture WSL bằng user thường')
class FrontendBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nt548-frontend-build-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        front = self.repo / 'frontend'
        (front / 'src').mkdir(parents=True)
        for name in MODULE.REQUIRED:
            path = front / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture\n')
        (front / 'Dockerfile').write_text('FROM node:22@sha256:' + '1'*64 + ' AS builder\n'
                                          'FROM nginx:alpine@sha256:' + '2'*64 + '\n')
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('add', 'frontend')
        self.git('commit', '-qm', 'fixture')
        self.commit = self.git('rev-parse', 'HEAD').strip()
        for name in ('buildctl', 'trivy'):
            binary = self.root / name
            binary.write_text('fixture')
            binary.chmod(0o755)
        self.args = argparse.Namespace(action='run', repo=str(self.repo), expected_commit=self.commit,
                                       workspace=str(self.workspace), buildctl=str(self.root/'buildctl'),
                                       trivy=str(self.root/'trivy'))
        self.calls = []
        self.build_fail = self.scan_error = self.finding = self.empty_inventory = False
        self.wrong_image = self.tamper_archive = False
        self.stale_db = self.future_db = self.stale_scan = self.invalid_date = self.missing_db = False
        self.bad_trivy_version = self.wrong_os = self.wrong_package_type = False
        self.patcher = mock.patch.object(MODULE, 'command', side_effect=self.fake_command)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], text=True)

    def fake_command(self, argv, log, cwd, env, timeout):
        self.calls.append(argv)
        self.assertFalse(any(k.startswith(('AWS_', 'TRIVY_')) for k in env))
        if argv[0] == self.args.buildctl:
            if self.build_fail:
                return 1
            path = Path(next(x.split('dest=', 1)[1] for x in argv if x.startswith('type=docker,')))
            config = json.dumps({'os':'linux', 'architecture':'amd64',
                                 'config':{'Cmd':['nginx', '-g', 'daemon off;']}}).encode()
            self.image_id = 'sha256:' + hashlib.sha256(config).hexdigest()
            manifest = json.dumps([{'Config':'config.json', 'Layers':[]}]).encode()
            with tarfile.open(path, 'w') as out:
                for name, data in [('manifest.json', manifest), ('config.json', config)]:
                    info = tarfile.TarInfo(name); info.size = len(data)
                    out.addfile(info, io.BytesIO(data))
            self.archive = path
            return 0
        if '--version' in argv:
            if self.missing_db:
                return 2
            updated = datetime.now(timezone.utc) + timedelta(hours=1) if self.future_db else (
                datetime.now(timezone.utc) - timedelta(hours=73 if self.stale_db else 1))
            log.write_text(json.dumps({'Version': 'wrong' if self.bad_trivy_version else '0.76.2',
                                       'VulnerabilityDB': {'UpdatedAt': 'invalid' if self.invalid_date else updated.isoformat()}}))
            return 0
        if self.scan_error:
            return 2
        report = {'SchemaVersion':2, 'ArtifactType':'container_image',
                  'CreatedAt':(datetime.now(timezone.utc) - timedelta(hours=73 if self.stale_scan else 0)).isoformat(),
                  'Metadata':{'ImageID':'wrong' if self.wrong_image else self.image_id,
                              'OS':{'Family':'unknown' if self.wrong_os else 'alpine'}},
                  'Results':[{'Class':'os-pkgs', 'Type':'wrong' if self.wrong_package_type else 'alpine',
                              'Packages':[] if self.empty_inventory else [{'Name':'nginx'}],
                              'Vulnerabilities':[{'Severity':'HIGH', 'VulnerabilityID':'CVE-fixture'}] if self.finding else []}]}
        Path(argv[argv.index('--output')+1]).write_text(json.dumps(report))
        if self.tamper_archive:
            with self.archive.open('ab') as f: f.write(b'tampered')
        return 1 if self.finding else 0

    def test_plan_reads_commit_only_and_writes_no_artifacts(self):
        self.args.action = 'plan'
        rc, result = MODULE.execute(self.args)
        self.assertEqual((rc, result['status']), (0, 'PLAN'))
        self.assertEqual(self.calls, [])
        self.assertFalse((self.workspace/'frontend-image-reviews').exists())

    def test_success_scans_correct_image_and_cleans_context(self):
        rc, result = MODULE.execute(self.args)
        self.assertEqual((rc, result['status']), (0, 'PASS'))
        self.assertEqual(result['os_packages'], 1)
        self.assertTrue(result['db_updated_at'])
        self.assertEqual(result['archive_sha256'], MODULE.checksum(self.archive))
        self.assertEqual(self.calls[1][self.calls[1].index('--input')+1], str(self.archive))
        self.assertFalse(list(Path(result['artifacts']).glob('context-*')))

    def test_build_failure_never_scans(self):
        self.build_fail = True
        rc, result = MODULE.execute(self.args)
        self.assertEqual((rc, result['status']), (2, 'ERROR'))
        self.assertEqual(len(self.calls), 1)

    def test_low_disk_stops_before_build_even_in_plan(self):
        self.args.action = 'plan'
        with mock.patch.object(MODULE.shutil, 'disk_usage', return_value=mock.Mock(free=1024)):
            with self.assertRaisesRegex(ValueError, 'disk trống'):
                MODULE.execute(self.args)
        self.assertFalse(self.calls)

    def test_vulnerability_fails_gate(self):
        self.finding = True
        rc, result = MODULE.execute(self.args)
        self.assertEqual((rc, result['status'], result['high_critical']), (1, 'FAIL', 1))

    def test_scanner_error_empty_inventory_or_wrong_digest_is_not_pass(self):
        for field in ('scan_error', 'empty_inventory', 'wrong_image', 'tamper_archive',
                      'stale_db', 'future_db', 'stale_scan', 'invalid_date', 'missing_db', 'bad_trivy_version',
                      'wrong_os', 'wrong_package_type'):
            with self.subTest(field=field):
                setattr(self, field, True)
                rc, result = MODULE.execute(self.args)
                self.assertEqual((rc, result['status']), (2, 'ERROR'))
                setattr(self, field, False)

    def test_wrong_commit_and_tracked_env_are_rejected(self):
        self.args.expected_commit = '0'*40
        with self.assertRaisesRegex(ValueError, 'HEAD'):
            MODULE.execute(self.args)
        self.args.expected_commit = self.commit
        (self.repo/'frontend/.env').write_text('fixture-only')
        self.git('add', '-f', 'frontend/.env')
        self.git('commit', '-qm', 'bad context')
        self.args.expected_commit = self.git('rev-parse', 'HEAD').strip()
        with self.assertRaisesRegex(ValueError, 'nhạy cảm'):
            MODULE.execute(self.args)
        self.assertEqual(self.calls, [])

    def test_unpinned_base_and_symlink_are_rejected(self):
        (self.repo/'frontend/Dockerfile').write_text('FROM nginx:latest\n')
        self.git('add', 'frontend/Dockerfile'); self.git('commit', '-qm', 'bad base')
        self.args.expected_commit = self.git('rev-parse', 'HEAD').strip()
        with self.assertRaisesRegex(ValueError, 'pin SHA'):
            MODULE.execute(self.args)
        (self.repo/'frontend/link').symlink_to('/etc/passwd')
        self.git('add', 'frontend/link'); self.git('commit', '-qm', 'symlink')
        self.args.expected_commit = self.git('rev-parse', 'HEAD').strip()
        with self.assertRaisesRegex(ValueError, 'symlink'):
            MODULE.execute(self.args)


if __name__ == '__main__':
    unittest.main()
