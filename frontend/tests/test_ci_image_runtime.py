"""Kiểm fetch và binding archive runtime bằng fixture, không gọi cloud/Docker."""
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FETCH = load('fetch_ci_image', 'fetch_ci_image.py')
SMOKE = load('runtime_smoke', 'smoke_kubernetes_frontend.py')


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nt548-fetch-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.payload = b'fixture archive only'
        self.output = self.root / 'candidate.tar'
        self.args = argparse.Namespace(host='192.0.2.1', host_alias='192.0.2.2',
            known_hosts='/home/test/known_hosts', key='/home/test/id', agent_sock='/home/test/agent.sock',
            remote_file='/var/lib/jenkins-agent/frontend-image-reviews/run-fixture_1/image.tar',
            output=str(self.output), sha256='sha256:' + hashlib.sha256(self.payload).hexdigest(),
            expected_bytes=len(self.payload))

    def fake_ssh(self, *args, stdout, **kwargs):
        stdout.write(self.payload)
        return subprocess.CompletedProcess(args[0], 0)

    def test_fetch_validates_bytes_and_hash(self):
        with mock.patch.object(FETCH.subprocess, 'run', side_effect=self.fake_ssh):
            result = FETCH.fetch(self.args)
        self.assertEqual(result['status'], 'CI_FRONTEND_ARCHIVE_FETCHED')
        self.assertEqual(self.output.read_bytes(), self.payload)

    def test_hash_size_and_ssh_failure_remove_only_new_file(self):
        for mode in ('hash', 'size', 'ssh'):
            with self.subTest(mode=mode):
                old_hash, old_size = self.args.sha256, self.args.expected_bytes
                if mode == 'hash': self.args.sha256 = 'sha256:' + '0'*64
                if mode == 'size': self.args.expected_bytes += 1
                fake = self.fake_ssh if mode != 'ssh' else lambda *a, **kw: subprocess.CompletedProcess(a[0], 1)
                with mock.patch.object(FETCH.subprocess, 'run', side_effect=fake):
                    with self.assertRaises(ValueError): FETCH.fetch(self.args)
                self.assertFalse(self.output.exists())
                self.args.sha256, self.args.expected_bytes = old_hash, old_size

    def test_existing_output_and_unsafe_remote_path_rejected(self):
        self.output.write_bytes(b'keep me')
        with self.assertRaises(ValueError): FETCH.fetch(self.args)
        self.assertEqual(self.output.read_bytes(), b'keep me')
        self.output.unlink()
        self.args.remote_file = '/var/lib/jenkins-agent/frontend-image-reviews/run-x/../../secret'
        with self.assertRaises(ValueError): FETCH.fetch(self.args)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nt548-runtime-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / 'candidate.tar'
        self.tag = 'nt548-frontend:review-fixture'
        self.config = json.dumps({'os':'linux', 'architecture':'amd64'}).encode()
        self.config_sha = 'sha256:' + hashlib.sha256(self.config).hexdigest()
        self.write_archive('blobs/sha256/' + hashlib.sha256(self.config).hexdigest())

    def write_archive(self, config_name):
        manifest = json.dumps([{'Config':config_name, 'RepoTags':[self.tag], 'Layers':[]}]).encode()
        with tarfile.open(self.archive, 'w') as tar:
            for name, data in [('manifest.json', manifest), (config_name, self.config)]:
                item = tarfile.TarInfo(name); item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
        self.archive_sha = 'sha256:' + hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def test_valid_oci_and_docker_config_paths(self):
        SMOKE.archive_config(self.archive, self.tag, self.archive_sha, self.config_sha)
        self.write_archive('config.json')
        SMOKE.archive_config(self.archive, self.tag, self.archive_sha, self.config_sha)

    def test_wrong_archive_config_and_tag_are_rejected(self):
        for tag, archive_sha, config_sha in [(self.tag, 'sha256:'+'0'*64, self.config_sha),
                                             (self.tag, self.archive_sha, 'sha256:'+'0'*64),
                                             ('other:tag', self.archive_sha, self.config_sha)]:
            with self.subTest(tag=tag, archive_sha=archive_sha, config_sha=config_sha):
                with self.assertRaises(ValueError): SMOKE.archive_config(self.archive, tag, archive_sha, config_sha)

    def test_existing_matching_image_is_reused_without_load(self):
        calls = []
        def fake(*args):
            calls.append(args)
            if args[:2] == ('image', 'ls'): return self.tag
            if args[:2] == ('image', 'save'):
                shutil.copyfile(self.archive, args[args.index('--output')+1])
            return 'linux'
        with mock.patch.object(SMOKE, 'run', side_effect=fake):
            SMOKE.ensure_archive_image(self.archive, self.tag, self.archive_sha, self.config_sha)
        self.assertFalse(any(x[:2] == ('image', 'load') for x in calls))

    def test_new_image_loaded_once_then_config_verified(self):
        calls = []
        def fake(*args):
            calls.append(args)
            if args[:2] == ('image', 'ls'): return ''
            if args[:2] == ('image', 'save'):
                shutil.copyfile(self.archive, args[args.index('--output')+1])
            return 'linux'
        with mock.patch.object(SMOKE, 'run', side_effect=fake):
            SMOKE.ensure_archive_image(self.archive, self.tag, self.archive_sha, self.config_sha)
        self.assertEqual(sum(x[:2] == ('image', 'load') for x in calls), 1)

    def test_existing_different_image_is_rejected_without_overwrite(self):
        other = self.root / 'different.tar'
        manifest = json.dumps([{'Config':'config.json', 'RepoTags':[self.tag], 'Layers':[]}]).encode()
        with tarfile.open(other, 'w') as tar:
            for name, data in [('manifest.json', manifest), ('config.json', b'{"os":"linux","architecture":"amd64","different":true}')]:
                item = tarfile.TarInfo(name); item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
        calls = []
        def fake(*args):
            calls.append(args)
            if args[:2] == ('image', 'ls'): return self.tag
            if args[:2] == ('image', 'save'):
                shutil.copyfile(other, args[args.index('--output')+1])
            return 'linux'
        with mock.patch.object(SMOKE, 'run', side_effect=fake):
            with self.assertRaisesRegex(ValueError, 'Config digest'):
                SMOKE.ensure_archive_image(self.archive, self.tag, self.archive_sha, self.config_sha)
        self.assertFalse(any(x[:2] == ('image', 'load') for x in calls))


if __name__ == '__main__':
    unittest.main()
