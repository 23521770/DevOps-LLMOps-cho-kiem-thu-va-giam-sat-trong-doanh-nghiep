"""Kiểm guard bundle, không gọi Docker, Jenkins hay AWS."""

import hashlib
import importlib.util
import io
import pathlib
import tarfile
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/build-plugin-image.py'
spec = importlib.util.spec_from_file_location('plugin_image', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BundleGuards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.archive = pathlib.Path(self.temp.name) / 'candidate.tar'

    def bundle(self, filename='git.jpi', payload=b'plugin'):
        with tarfile.open(self.archive, 'w') as tar:
            item = tarfile.TarInfo(filename)
            item.size = len(payload)
            tar.addfile(item, io.BytesIO(payload))
        return {'archive_sha256': module.digest(self.archive), 'plugins': [
            {'name': 'git', 'sha256': hashlib.sha256(b'plugin').hexdigest()}]}

    def test_valid_bundle(self):
        lock = self.bundle()
        self.assertEqual(module.validate(self.archive, lock), {'git.jpi': lock['plugins'][0]['sha256']})

    def test_archive_and_plugin_hash_are_checked(self):
        lock = self.bundle(payload=b'other')
        with self.assertRaisesRegex(ValueError, 'plugin'):
            module.validate(self.archive, lock)
        lock['archive_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'archive'):
            module.validate(self.archive, lock)

    def test_unsafe_or_unexpected_entry_is_rejected(self):
        lock = self.bundle(filename='../git.jpi')
        with self.assertRaisesRegex(ValueError, 'không khớp'):
            module.validate(self.archive, lock)

    def test_duplicate_lock_name_rejected(self):
        lock = self.bundle()
        lock['plugins'].append(lock['plugins'][0])
        with self.assertRaisesRegex(ValueError, 'trùng'):
            module.validate(self.archive, lock)


if __name__ == '__main__':
    unittest.main()
