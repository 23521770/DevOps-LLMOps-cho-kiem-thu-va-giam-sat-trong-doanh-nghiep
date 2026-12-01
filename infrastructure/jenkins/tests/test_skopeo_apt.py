"""Fixture guard APT; không cài gói hoặc gọi AWS."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'scripts' / 'check-skopeo-apt.py'
spec = importlib.util.spec_from_file_location('skopeo_apt', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AptPlanTests(unittest.TestCase):
    def setUp(self):
        self.meta = f'Package: skopeo\nVersion: {module.VERSION}\nSHA256: {module.SHA256}\n'
        self.lines = [f'Inst {name} ({version} Ubuntu:24.04/noble [amd64])'
                      for name, version in module.EXPECTED.items()]
        self.summary = '0 upgraded, 4 newly installed, 0 to remove and 14 not upgraded.'

    def test_expected_dependencies(self):
        plan = module.inspect(self.meta, self.summary + '\n' + '\n'.join(self.lines))
        self.assertEqual(plan['new_packages'], module.EXPECTED)
        self.assertEqual((plan['upgrades'], plan['removals']), (0, 0))

    def test_already_installed_is_no_change(self):
        plan = module.inspect(self.meta, '0 upgraded, 0 newly installed, 0 to remove and 14 not upgraded.')
        self.assertEqual(plan['new_packages'], {})

    def test_metadata_or_summary_changed_fails(self):
        with self.assertRaises(ValueError): module.inspect(self.meta.replace(module.SHA256, 'bad'), self.summary)
        with self.assertRaises(ValueError): module.inspect(self.meta, '1 upgraded, 4 newly installed, 0 to remove and 0 not upgraded.')
        with self.assertRaises(ValueError): module.inspect(self.meta, self.summary + '\nRemv innocent')

    def test_unknown_or_upgraded_dependency_fails(self):
        bad = self.lines.copy(); bad[0] = 'Inst skopeo [old] (new Ubuntu [amd64])'
        with self.assertRaises(ValueError): module.inspect(self.meta, self.summary + '\n' + '\n'.join(bad))
        bad = self.lines.copy(); bad[1] = 'Inst unrelated (1.0 Ubuntu [amd64])'
        with self.assertRaises(ValueError): module.inspect(self.meta, self.summary + '\n' + '\n'.join(bad))

    def test_duplicate_missing_or_wrong_version_fails(self):
        with self.assertRaises(ValueError): module.inspect(self.meta, self.summary + '\n' + '\n'.join(self.lines[:-1]))
        bad = self.lines.copy(); bad[-1] = bad[0]
        with self.assertRaises(ValueError): module.inspect(self.meta, self.summary + '\n' + '\n'.join(bad))
        bad[-1] = 'Inst golang-github-containers-image (999 Ubuntu [amd64])'
        with self.assertRaises(ValueError): module.inspect(self.meta, self.summary + '\n' + '\n'.join(bad))


if __name__ == '__main__':
    unittest.main()
