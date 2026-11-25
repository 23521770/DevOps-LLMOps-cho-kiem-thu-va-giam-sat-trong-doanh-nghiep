"""Kiểm simulator không bỏ qua kết quả deny/allow sai."""
import importlib.util
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('simulate_ebs_policy', SCRIPTS/'simulate_ebs_policy.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SimulationGuardTests(unittest.TestCase):
    def test_bad_decision_is_rejected(self):
        module.check_decision('owned', 'allowed', True)
        module.check_decision('other', 'implicitDeny', False)
        with self.assertRaises(ValueError): module.check_decision('untagged', 'allowed', False)
        with self.assertRaises(ValueError): module.check_decision('owned', 'implicitDeny', True)
        with self.assertRaises(ValueError): module.check_decision('unknown', 'unexpected', False)

    def test_important_negative_cases_exist(self):
        names = {case[0] for case in module.cases()}
        self.assertTrue({'create_without_project', 'tag_existing_volume', 'attach_untagged_volume',
                         'attach_control_plane', 'delete_untagged', 'create_iam_key'} <= names)


if __name__ == '__main__': unittest.main()
