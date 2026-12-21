"""Offline Azure configuration contract. No cloud, SSH, state or API calls."""
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


class AzureInfrastructureContract(unittest.TestCase):
    def load_yaml(self, path):
        return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))

    def test_inventory_topology(self):
        inv = self.load_yaml("kubernetes/ansible/inventories/azure/hosts.yml.example")
        child = inv["all"]["children"]["kubernetes"]["children"]
        nodes = {**child["control_plane"]["hosts"], **child["workers"]["hosts"]}
        self.assertEqual(
            {key: val["node_private_ip"] for key, val in nodes.items()},
            {"control-plane": "10.0.1.10", "worker-1": "10.0.1.11", "worker-2": "10.0.1.12"},
        )
        for key, val in nodes.items():
            self.assertEqual(val["azure_vm_name"], "nt548-" + key)
            self.assertTrue(val["ansible_host"].startswith("REPLACE_"))
        ci = self.load_yaml("jenkins/ansible/inventories/azure/hosts.yml.example")
        agent = ci["all"]["children"]["ci_agents"]["hosts"]["ci-linux-1"]
        self.assertEqual(agent["ci_private_ip"], nodes["worker-2"]["node_private_ip"])
        self.assertEqual(agent["azure_vm_name"], nodes["worker-2"]["azure_vm_name"])

    def test_disk_opt_in_and_destroy_guard(self):
        text = (ROOT / "terraform/enviroment/azure/ci-disk.tf").read_text()
        for value in ("default     = false", "nt548-worker-2-ci-data", "disk_size_gb         = 64",
                      'storage_account_type = "StandardSSD_LRS"', 'caching            = "None"',
                      "lun                = 0"):
            self.assertIn(value, text)
        self.assertEqual(text.count("prevent_destroy = true"), 2)

    def test_maintenance_uses_only_read_modules(self):
        paths = [
            "kubernetes/ansible/playbooks/90-azure-maintenance.yml",
            "jenkins/ansible/playbooks/30-azure-ci-storage.yml",
            "jenkins/ansible/playbooks/31-azure-agent-maintenance.yml",
            "jenkins/ansible/playbooks/tasks/azure-ci-storage.yml",
            "jenkins/ansible/playbooks/tasks/azure-ci-identity.yml",
        ]
        allowed = {"assert", "command", "uri", "import_tasks"}
        for path in paths:
            parsed = self.load_yaml(path)
            for entry in parsed:
                for task in entry.get("tasks", [entry]):
                    for key in task:
                        if key.startswith("ansible.builtin."):
                            self.assertIn(key.split(".")[-1], allowed, path)
                    if "ansible.builtin.command" in task:
                        self.assertIs(task.get("changed_when"), False, path)
                        self.assertIs(task.get("check_mode"), False, path)

    def test_recovery_requires_explicit_confirmation(self):
        for name in ("32-azure-agent-setup.yml", "33-azure-image-tools-setup.yml", "34-azure-skopeo-setup.yml"):
            text = (ROOT / "jenkins/ansible/playbooks" / name).read_text()
            self.assertIn("azure_rebuild_confirmed | default(false) | bool", text)
            self.assertIn("tasks/azure-ci-identity.yml", text)
            self.assertIn("tasks/azure-ci-storage.yml", text)
            self.assertNotIn("ec2_instance_id", text)
            self.assertNotIn("169.254.169.254/latest/", text)


if __name__ == "__main__":
    unittest.main()
