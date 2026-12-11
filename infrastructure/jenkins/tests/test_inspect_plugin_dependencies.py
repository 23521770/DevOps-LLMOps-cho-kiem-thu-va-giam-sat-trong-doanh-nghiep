"""Kiểm cách đọc Java plugin manifest; không tải plugin hay truy cập mạng."""

import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/inspect-plugin-dependencies.py'
spec = importlib.util.spec_from_file_location('plugin_deps', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ManifestParsing(unittest.TestCase):
    def test_continuation_lines(self):
        data = b'Short-Name: demo\r\nPlugin-Dependencies: prism-api:123,\r\n antisamy-markup-formatter:456\r\n'
        parsed = module.parse_manifest(data)
        self.assertEqual(parsed['Plugin-Dependencies'], 'prism-api:123,antisamy-markup-formatter:456')
        self.assertEqual(parsed['Short-Name'], 'demo')

    def test_no_dependencies(self):
        self.assertNotIn('Plugin-Dependencies', module.parse_manifest(b'Short-Name: demo\n'))


if __name__ == '__main__':
    unittest.main()
