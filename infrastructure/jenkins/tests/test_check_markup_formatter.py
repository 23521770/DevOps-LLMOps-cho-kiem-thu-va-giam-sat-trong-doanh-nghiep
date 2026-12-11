"""Fixture phân tích trang Jenkins, không cần credential hoặc kết nối thật."""

import importlib.util
import pathlib
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/check-markup-formatter.py'
spec = importlib.util.spec_from_file_location('markup_check', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class FormatterPage(unittest.TestCase):
    def parse(self, selected):
        parser = module.MarkupParser()
        parser.feed('<div class="jenkins-form-label help-sibling">Markup Formatter <a>?</a></div>'
                    '<div><select><option ' + ('selected="true"' if selected == 'plain' else '') + '>'
                    'Plain text</option><option ' + ('selected="true"' if selected == 'html' else '') + '>'
                    'Safe HTML</option></select></div>')
        return parser.results

    def test_plain_text_and_safe_html(self):
        self.assertEqual(self.parse('plain'), ['Plain text'])
        self.assertEqual(self.parse('html'), ['Safe HTML'])

    def test_missing_or_ambiguous_selection_does_not_guess(self):
        self.assertEqual(self.parse('none'), [])
        parser = module.MarkupParser()
        parser.feed('<div class="jenkins-form-label">Markup Formatter</div>'
                    '<select><option selected>Plain text</option><option selected>Safe HTML</option></select>')
        self.assertEqual(len(parser.results), 2)

    def test_redirect_is_not_followed(self):
        self.assertIsNone(module.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://elsewhere.invalid'))

    def test_password_requires_private_file_and_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'password'
            path.write_bytes(b'fixture-secret\n')
            path.chmod(0o600)
            self.assertEqual(module.read_password(path), b'fixture-secret')
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                module.read_password(path)
            link = pathlib.Path(tmp) / 'link'
            link.symlink_to(path)
            with self.assertRaises(OSError):
                module.read_password(link)


if __name__ == '__main__':
    unittest.main()
