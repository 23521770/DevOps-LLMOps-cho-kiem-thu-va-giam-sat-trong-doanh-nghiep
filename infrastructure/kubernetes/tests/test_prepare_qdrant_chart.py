import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ansible/scripts'))
import prepare_qdrant_chart as m


class PrepareTests(unittest.TestCase):
    def test_verified_download_and_rerun_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp); data = b'fixture chart'
            with patch.object(Path, 'home', return_value=home), patch.object(m, 'SHA', hashlib.sha256(data).hexdigest()):
                result = m.prepare(home / 'chart', fetch=lambda *_args, **_kwargs: io.BytesIO(data))
                self.assertTrue(result['downloaded'])
                result = m.prepare(home / 'chart', fetch=lambda *_args, **_kwargs: self.fail('Không được tải lại'))
                self.assertFalse(result['downloaded'])

    def test_wrong_download_or_existing_file_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'home', return_value=Path(tmp)):
            folder = Path(tmp) / 'chart'
            with self.assertRaisesRegex(ValueError, 'Checksum'):
                m.prepare(folder, fetch=lambda *_args, **_kwargs: io.BytesIO(b'bad'))
            self.assertFalse((folder / 'qdrant-1.20.1.tgz').exists())
            target = folder / 'qdrant-1.20.1.tgz'
            target.write_bytes(b'keep')
            with self.assertRaisesRegex(ValueError, 'không ghi đè'):
                m.prepare(folder)
            self.assertEqual(target.read_bytes(), b'keep')

    def test_symlink_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'home', return_value=Path(tmp)):
            home = Path(tmp); (home / 'real').mkdir(); (home / 'link').symlink_to(home / 'real')
            with self.assertRaises(ValueError): m.prepare(home / 'link')


if __name__ == '__main__': unittest.main()
