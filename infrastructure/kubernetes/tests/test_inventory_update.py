"""Kiểm writer bằng YAML/key path giả; không gọi AWS, SSH hoặc đọc key thật."""

import copy
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest


HAS_YAML = importlib.util.find_spec("yaml") is not None
DOMAIN = Path(__file__).resolve().parents[1] / "ansible"


@unittest.skipUnless(HAS_YAML, "Cần PyYAML trong venv Ansible")
class InventoryWriterTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("inventory_writer", DOMAIN / "scripts/update_inventory.py")
        self.writer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.writer)
        self.temp = tempfile.TemporaryDirectory(prefix="nt548 inventory writer ")
        self.addCleanup(self.temp.cleanup)
        self.domain = Path(self.temp.name) / "ansible"
        self.destination = self.domain / "inventories/shared/hosts.yml"
        self.destination.parent.mkdir(parents=True)
        template = DOMAIN / "inventories/shared/hosts.yml.example"
        shutil.copyfile(template, self.destination.with_suffix(".yml.example"))
        self.rows = [dict(Node=name, InstanceId=f"i-{number:017x}", PublicIp=f"192.0.2.{number}", PrivateIp=f"10.50.0.{number}")
                     for number, name in enumerate(self.writer.NAMES, 11)]

    def test_create_rerun_and_changed_addresses(self):
        self.assertEqual(self.writer.update(self.domain, self.rows), "UPDATED")
        first = self.destination.read_bytes()
        self.assertEqual(self.writer.update(self.domain, self.rows), "KEEP")
        self.assertEqual(self.destination.read_bytes(), first)
        self.rows[0]["PublicIp"] = "192.0.2.99"
        self.assertEqual(self.writer.update(self.domain, self.rows), "UPDATED")
        self.assertIn('ansible_host: "192.0.2.99"', self.destination.read_text())

    def test_preserve_comments_key_path_and_custom_fields(self):
        template = self.destination.with_suffix(".yml.example").read_text()
        source = template.replace("REPLACE_CONTROL_PLANE_PUBLIC_IPV4", "192.0.2.8 # Ghi chú của người vận hành")
        source = source.replace("~/.ssh/nt548-g5-k8s-2026", "~/.ssh/key-path-fixture")
        source = source.replace("ansible_user: ubuntu", "ansible_user: ubuntu\n        custom_setting: keep-me")
        self.destination.write_text(source)
        self.writer.update(self.domain, self.rows)
        result = self.destination.read_text()
        self.assertIn('# Ghi chú của người vận hành', result)
        self.assertIn("~/.ssh/key-path-fixture", result)
        self.assertIn("custom_setting: keep-me", result)
        # Ngoài chín scalar cần cập nhật, nội dung giữ nguyên từng ký tự.
        for row in self.rows:
            for field in ("InstanceId", "PublicIp", "PrivateIp"):
                self.assertIn('"' + row[field] + '"', result)

    def test_invalid_live_data_does_not_write(self):
        original = copy.deepcopy(self.rows)
        variants = []
        for field, value in (("PrivateIp", "10.20.0.11"), ("PrivateIp", "10.50.0.2"), ("PublicIp", "999.1.2.3"), ("InstanceId", "wrong")):
            rows = copy.deepcopy(original); rows[0][field] = value; variants.append(rows)
        for field in ("InstanceId", "PublicIp", "PrivateIp"):
            rows = copy.deepcopy(original); rows[0][field] = rows[1][field]; variants.append(rows)
        variants.append(original[:2])
        for rows in variants:
            with self.subTest(rows=rows):
                with self.assertRaises((ValueError, KeyError)):
                    self.writer.update(self.domain, rows)
                self.assertFalse(self.destination.exists())

    def test_invalid_local_yaml_is_preserved(self):
        template = self.destination.with_suffix(".yml.example").read_text()
        variants = ["all: [", template + "unrelated: {}\n", template.replace("workers:", "wrong_group:"),
                    template.replace("ansible_host: REPLACE_CONTROL_PLANE_PUBLIC_IPV4", "ansible_host: [wrong]"),
                    template.replace("node_private_ip: REPLACE_CONTROL_PLANE_PRIVATE_IPV4", "ansible_host: duplicate"),
                    template.replace("ansible_host: REPLACE_CONTROL_PLANE_PUBLIC_IPV4", "ansible_host: &shared IP")]
        for source in variants:
            with self.subTest(source=source):
                self.destination.write_text(source)
                with self.assertRaises((ValueError, KeyError, self.writer.yaml.YAMLError)):
                    self.writer.update(self.domain, self.rows)
                self.assertEqual(self.destination.read_text(), source)
        self.assertEqual(list(self.destination.parent.glob(".inventory-*")), [])

    def test_symlink_destination_is_rejected(self):
        target = self.domain / "must-keep.yml"
        target.write_text("keep-me")
        try:
            self.destination.symlink_to(target)
        except OSError:
            self.skipTest("Cần hệ thống hỗ trợ tạo symlink")
        with self.assertRaises(ValueError):
            self.writer.update(self.domain, self.rows)
        self.assertEqual(target.read_text(), "keep-me")


if __name__ == "__main__":
    unittest.main()
