"""Regression checks cho Plan/Apply Secret tunnel; không kết nối cluster."""
from pathlib import Path
import unittest

import yaml

PLAYBOOK = Path(__file__).resolve().parents[1] / "ansible/playbooks/90-bootstrap-jenkins-tunnel-secret.yml"


class TunnelSecretPlaybookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plays = yaml.safe_load(PLAYBOOK.read_text(encoding="utf-8"))
        cls.tasks = cls.plays[1]["tasks"]

    def test_assertions_are_string_expressions(self):
        for task in self.tasks:
            assertion = task.get("ansible.builtin.assert")
            if assertion:
                with self.subTest(task=task["name"]):
                    self.assertTrue(all(isinstance(x, str) for x in assertion["that"]))

    def test_secret_operations_do_not_log(self):
        sensitive = ("Kiểm token vẫn", "Nạp token", "Đọc Secret đích",
                     "Giữ trạng thái Secret", "Không tiếp quản", "Chỉ tạo Secret",
                     "Đọc lại Secret", "Xác nhận owner")
        for prefix in sensitive:
            task = next(item for item in self.tasks if item["name"].startswith(prefix))
            with self.subTest(task=task["name"]):
                self.assertIs(task.get("no_log"), True)

    def test_create_only_when_apply_and_absent(self):
        task = next(item for item in self.tasks if item["name"].startswith("Chỉ tạo Secret"))
        self.assertIn("tunnel_action == 'apply'", task["when"])
        self.assertIn("current_secret == {}", task["when"])
        self.assertIn("'create'", task["ansible.builtin.command"]["argv"])
        self.assertIn("stdin", task["ansible.builtin.command"])


if __name__ == "__main__":
    unittest.main()
