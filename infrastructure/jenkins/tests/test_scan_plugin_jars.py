"""Kiểm tách JAR an toàn; không tải DB hay quét cloud."""

import importlib.util
import io
import pathlib
import tarfile
import tempfile
import unittest
import zipfile

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/scan-plugin-jars.py'
spec = importlib.util.spec_from_file_location('plugin_scan', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ExtractGuards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.archive = self.root / 'plugins.tar'
        self.dest = self.root / 'jars'
        self.dest.mkdir()

    def bundle(self, member, jar):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as plugin:
            if jar:
                plugin.writestr(jar, b'fake jar')
        raw = data.getvalue()
        with tarfile.open(self.archive, 'w') as tar:
            item = tarfile.TarInfo(member)
            item.size = len(raw)
            tar.addfile(item, io.BytesIO(raw))

    def test_extracts_into_plugin_folder(self):
        self.bundle('git.jpi', 'WEB-INF/lib/test.jar')
        self.assertEqual(module.extract_jars(self.archive, self.dest), 1)
        self.assertEqual((self.dest / 'git/test.jar').read_bytes(), b'fake jar')

    def test_unsafe_member_rejected(self):
        self.bundle('../git.jpi', 'WEB-INF/lib/test.jar')
        with self.assertRaises(ValueError):
            module.extract_jars(self.archive, self.dest)

    def test_empty_scan_rejected(self):
        self.bundle('git.jpi', None)
        with self.assertRaisesRegex(ValueError, 'Không phát hiện'):
            module.extract_jars(self.archive, self.dest)


if __name__ == '__main__':
    unittest.main()
