"""Fixture init plugin, không đụng Jenkins home thực."""

import hashlib
import os
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'plugin-image/prepare-plugins.sh'


class PluginInit(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = pathlib.Path(self.temp.name)
        self.source, self.target, self.home = (root / n for n in ('source', 'target', 'home'))
        for path in (self.source, self.target, self.home):
            path.mkdir()
        (self.home / 'initialization-completed').touch()
        (self.source / 'git.jpi').write_bytes(b'plugin')
        self.sha = root / 'plugins.sha256'
        self.sha.write_text(hashlib.sha256(b'plugin').hexdigest() + '  git.jpi\n')
        self.env = dict(os.environ, NT548_PLUGIN_SOURCE=str(self.source),
                        NT548_PLUGIN_TARGET=str(self.target), NT548_JENKINS_HOME=str(self.home),
                        NT548_PLUGIN_CHECKSUMS=str(self.sha))

    def run_init(self):
        return subprocess.run(['sh', str(SCRIPT)], env=self.env, capture_output=True, text=True)

    def test_copy_and_rerun(self):
        self.assertEqual(self.run_init().returncode, 0)
        self.assertEqual((self.target / 'git.jpi').read_bytes(), b'plugin')
        self.assertEqual(self.run_init().returncode, 0)
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), ['initialization-completed'])

    def test_missing_marker_and_tampered_source_stop_before_copy(self):
        (self.home / 'initialization-completed').unlink()
        self.assertNotEqual(self.run_init().returncode, 0)
        (self.home / 'initialization-completed').touch()
        (self.source / 'git.jpi').write_bytes(b'bad')
        self.assertNotEqual(self.run_init().returncode, 0)
        self.assertFalse((self.target / 'git.jpi').exists())

    def test_unknown_file_and_symlink_are_rejected(self):
        (self.target / 'unknown').write_text('do not touch')
        self.assertNotEqual(self.run_init().returncode, 0)
        (self.target / 'unknown').unlink()
        (self.target / 'git.jpi').symlink_to(self.source / 'git.jpi')
        self.assertNotEqual(self.run_init().returncode, 0)


if __name__ == '__main__':
    unittest.main()
