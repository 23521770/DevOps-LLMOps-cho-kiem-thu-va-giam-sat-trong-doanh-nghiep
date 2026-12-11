"""Fixture API Jenkins clone; không cần password hay Docker thật."""

import importlib.util
import os
import pathlib
import tempfile
import unittest
from unittest import mock

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/verify-clone-plugins.py'
spec = importlib.util.spec_from_file_location('clone_plugins', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PluginAPI(unittest.TestCase):
    def setUp(self):
        self.lock = {'plugins': [{'name': 'git', 'version': '1'}, {'name': 'other', 'version': '2'}]}
        self.payload = {'plugins': [{'shortName': 'git', 'version': '1', 'active': True, 'enabled': True},
                                    {'shortName': 'other', 'version': '2', 'active': True, 'enabled': True}]}

    def test_all_plugins_active(self):
        self.assertEqual(module.check_plugins(self.payload, self.lock), 2)

    def test_missing_inactive_and_wrong_version_fail(self):
        self.payload['plugins'].pop()
        with self.assertRaises(ValueError):
            module.check_plugins(self.payload, self.lock)
        self.payload['plugins'].append({'shortName': 'other', 'version': '2', 'active': False, 'enabled': True})
        with self.assertRaises(ValueError):
            module.check_plugins(self.payload, self.lock)
        self.payload['plugins'][1].update(active=True, version='3')
        with self.assertRaises(ValueError):
            module.check_plugins(self.payload, self.lock)

    def test_password_requires_private_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'password'
            path.write_bytes(b'fixture-secret\n')
            path.chmod(0o600)
            self.assertEqual(module.password_from_file(path), b'fixture-secret')
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                module.password_from_file(path)
            link = pathlib.Path(tmp) / 'link'
            link.symlink_to(path)
            with self.assertRaises(OSError):
                module.password_from_file(link)

    def test_auth_passes_via_stdin_not_command_args(self):
        with mock.patch.object(module.subprocess, 'run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b'{"plugins": []}'
            module.api_get('nt548-jenkins-restore-123', b'fixture-base64', '/api/json')
            self.assertNotIn('fixture-base64', str(run.call_args.args[0]))
            self.assertIn(b'fixture-base64', run.call_args.kwargs['input'])

    def test_reject_networked_clone(self):
        with mock.patch.object(module.subprocess, 'run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = '"bridge" {}\n'
            with self.assertRaises(ValueError):
                module.check_isolation('nt548-jenkins-restore-123')


if __name__ == '__main__':
    unittest.main()
