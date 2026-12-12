"""Kiểm tái tạo bundle bằng fixture; không tải plugin hay kết nối AWS."""
import hashlib
import importlib.util
import io
import pathlib
import tarfile
import tempfile
import unittest
from unittest import mock

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/rebuild-plugin-bundle.py'
spec = importlib.util.spec_from_file_location('plugin_bundle', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.payload = {'a': b'one', 'b': b'two'}
        self.items = [{'name': name, 'version': '1.0', 'sha256': hashlib.sha256(data).hexdigest()}
                      for name, data in self.payload.items()]
        self.lock = {'archive_sha256': 'a' * 64, 'plugins': list(reversed(self.items))}

    def test_deterministic_order_and_tar_metadata(self):
        entries = module.validate_lock(self.lock)
        paths = [self.root / 'first.tar', self.root / 'second.tar']
        for path in paths:
            module.make_bundle(entries, path, lambda item: self.payload[item['name']])
        self.assertEqual(paths[0].read_bytes(), paths[1].read_bytes())
        with tarfile.open(paths[0]) as tar:
            self.assertEqual([x.name for x in tar], ['a.jpi', 'b.jpi'])
        with tarfile.open(paths[0]) as tar:
            for item in tar:
                self.assertEqual((item.mode, item.uid, item.gid, item.mtime), (0o600, 0, 0, 0))

    def test_sort_uses_archive_filename_not_bare_name(self):
        git = dict(self.items[0], name='git')
        client = dict(self.items[1], name='git-client')
        self.lock['plugins'] = [git, client]
        self.assertEqual([x['name'] for x in module.validate_lock(self.lock)], ['git-client', 'git'])
    def test_tampered_download_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            module.make_bundle(self.items, self.root / 'bad.tar', lambda item: b'tampered')

    def test_duplicate_and_invalid_values_are_rejected(self):
        self.lock['plugins'].append(self.items[0])
        with self.assertRaisesRegex(ValueError, 'trùng'):
            module.validate_lock(self.lock)
        self.lock['plugins'] = [dict(self.items[0], version='..')]
        with self.assertRaisesRegex(ValueError, 'version'):
            module.validate_lock(self.lock)
        self.lock['plugins'] = [dict(self.items[0], name='../evil')]
        with self.assertRaisesRegex(ValueError, 'Tên'):
            module.validate_lock(self.lock)

    def test_incremental_requires_explicit_flag_and_exact_digest(self):
        n, v, d = module.EXPERIMENT
        self.lock['plugins'] = [{'name': n, 'version': v, 'sha256': d}]
        with self.assertRaisesRegex(ValueError, 'opt-in'):
            module.validate_lock(self.lock)
        entries = module.validate_lock(self.lock, True)
        self.assertIn('/incrementals/', module.source_urls(entries[0])[0])
        self.lock['plugins'][0]['sha256'] = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'opt-in'):
            module.validate_lock(self.lock, True)

    def test_output_never_overwrites_or_enters_repository(self):
        dest = self.root / 'out.tar'
        self.assertEqual(module.safe_output(dest), dest)
        dest.write_bytes(b'existing')
        with self.assertRaisesRegex(ValueError, 'tồn tại'):
            module.safe_output(dest)
        self.assertEqual(dest.read_bytes(), b'existing')
        other = self.root / 'other-repo'
        other.mkdir()
        (other / '.git').write_text('gitdir: elsewhere')
        with self.assertRaisesRegex(ValueError, 'ngoài repository'):
            module.safe_output(other / 'new.tar')
        with mock.patch.object(module, 'ROOT', self.root):
            with self.assertRaisesRegex(ValueError, 'ngoài repository'):
                module.safe_output(self.root / 'new.tar')

    def test_failed_download_never_publishes_and_cleans_temp(self):
        import json
        lock_path = self.root / 'lock.json'
        lock_path.write_text(json.dumps(self.lock))
        target = self.root / 'result.tar'
        args = ['rebuild-plugin-bundle.py', '--action', 'build', '--lock', str(lock_path), '--output', str(target)]
        with mock.patch('sys.argv', args), mock.patch.object(module, 'fetch', side_effect=OSError('network down')):
            with self.assertRaisesRegex(OSError, 'network down'):
                module.main()
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob('.plugin-bundle-*')), [])
    def test_fallback_on_network_failure_but_not_hash_mismatch(self):
        failure = module.subprocess.CalledProcessError(22, ['curl'])
        good = mock.Mock(stdout=b'one')
        with mock.patch.object(module.subprocess, 'run', side_effect=[failure, good]) as run:
            self.assertEqual(module.fetch(self.items[0], None), b'one')
            self.assertEqual(run.call_count, 2)
            self.assertIn('/io/jenkins/plugins/', run.call_args.args[0][-1])
        bad = mock.Mock(stdout=b'wrong')
        with mock.patch.object(module.subprocess, 'run', return_value=bad) as run:
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                module.fetch(self.items[0], None)
            self.assertEqual(run.call_count, 1)
    def test_download_url_is_fixed_and_tls_required(self):
        result = mock.Mock(stdout=b'one')
        with mock.patch.object(module.subprocess, 'run', return_value=result) as run:
            self.assertEqual(module.fetch(self.items[0], None), b'one')
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[-1], 'https://repo.jenkins-ci.org/releases/org/jenkins-ci/plugins/a/1.0/a-1.0.hpi')
        self.assertIn('--proto-redir', cmd)
        result.stdout = b'wrong'
        with mock.patch.object(module.subprocess, 'run', return_value=result):
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                module.fetch(self.items[0], None)


if __name__ == '__main__':
    unittest.main()