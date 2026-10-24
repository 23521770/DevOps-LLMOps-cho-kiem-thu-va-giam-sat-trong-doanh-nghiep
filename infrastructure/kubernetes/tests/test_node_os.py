"""Chạy flow Ansible thật với modules mô phỏng; không SSH hoặc sửa OS thật."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]
HAS_ANSIBLE = importlib.util.find_spec("ansible") is not None
NODES = ("control-plane", "worker-1", "worker-2")
FSTAB = "/etc/fstab"
MODULES = "/etc/modules-load.d/nt548-kubernetes.conf"
SYSCTL = "/etc/sysctl.d/99-nt548-kubernetes.conf"
INITIAL_FSTAB = "UUID=root / ext4 defaults 0 1\n/swapfile none swap sw 0 0\n/swap2 none swap defaults 0 0\n# /old none swap sw 0 0\n"

# Chỉ fixture copy mới đổi tên modules sang action này; source production không đổi.
# State/log tạm mô phỏng từng EC2. Mọi command được whitelist, không thực thi shell.
FIXTURE_ACTION = r'''
import json
import os
from pathlib import Path
import re
from ansible.plugins.action import ActionBase

class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        path = Path(os.environ["NT548_OS_FIXTURE"])
        state = json.loads(path.read_text())
        host = task_vars["inventory_hostname"]
        node = state["nodes"][host]
        args = dict(self._task.args)
        module = args.pop("fixture_module")
        entry = {"host": host, "module": module, "args": args}
        state["calls"].append(entry)
        result = {"changed": False}
        if module == "ping":
            result["ping"] = "pong"
        elif module == "setup":
            result["ansible_facts"] = {"ansible_" + key: value for key, value in node["facts"].items()}
        elif module == "script":
            result.update(rc=1 if node.get("probe_fail") else 0, stdout="fixture probe", stderr="")
            result["failed"] = result["rc"] != 0
        elif module == "stat":
            result["stat"] = {"exists": node["overlay"] if args["path"] == "/sys/module/overlay" else args["path"] in node["files"]}
        elif module == "command":
            argv = args["argv"]
            result.update(rc=0, stdout="", stderr="")
            if argv == ["/usr/bin/id", "-u"]:
                result["stdout"] = "0"
            elif argv == ["/usr/sbin/modprobe", "overlay"]:
                if node.get("modprobe_fail"):
                    result.update(rc=1, failed=True, stderr="fixture kernel failure")
                else:
                    node["overlay"] = True
                    result["changed"] = True
            elif argv == ["/usr/sbin/sysctl", "-n", "net.ipv4.ip_forward"]:
                result["stdout"] = str(node["forwarding"])
            elif argv == ["/usr/sbin/sysctl", "-w", "net.ipv4.ip_forward=1"]:
                if not node.get("ignore_sysctl_write"):
                    node["forwarding"] = 1
                result["changed"] = True
            elif argv == ["/usr/sbin/swapon", "--show", "--noheadings"]:
                result["stdout"] = "" if not node.get("swap_after") else "/fixture-swap file"
            else:
                raise AssertionError("Command chua duoc whitelist: " + repr(argv))
        elif module == "copy":
            result["changed"] = node["files"].get(args["dest"]) != args["content"]
            node["files"][args["dest"]] = args["content"]
        elif module == "replace":
            before = node["files"][args["path"]]
            after = re.sub(args["regexp"], args["replace"], before, flags=re.MULTILINE)
            result["changed"] = before != after
            node["files"][args["path"]] = after
        elif module == "systemd_service":
            if args != {"daemon_reload": True}:
                raise AssertionError("Fixture khong cho restart/reboot")
        else:
            raise AssertionError("Module chua duoc whitelist: " + module)
        entry["changed"] = result.get("changed", False)
        path.write_text(json.dumps(state))
        return result
'''


@unittest.skipUnless(os.name == "posix" and HAS_ANSIBLE, "Cần Linux và venv Ansible")
class NodeOsFixture(unittest.TestCase):
    fixture_action = FIXTURE_ACTION
    fixture_modules = {"ping", "setup", "script", "stat", "command", "copy", "replace", "systemd_service"}
    playbook_name = "10-prepare-nodes.yml"

    def setUp(self):
        import yaml
        self.yaml = yaml
        self.temp = tempfile.TemporaryDirectory(prefix="nt548 OS fixture ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.domain = self.base / "repo/infrastructure/kubernetes/ansible"
        self.domain.mkdir(parents=True)
        shutil.copyfile(SOURCE / "ansible/ansible.cfg", self.domain / "ansible.cfg")
        self.home = self.base / "home"
        self.home.mkdir()
        self.key = self.home / "dummy-key"
        self.key.write_text("NOT_A_PRIVATE_KEY\n")
        self.key.chmod(0o600)
        self.plugins = self.base / "action_plugins"
        self.plugins.mkdir()
        (self.plugins / "nt548_fixture.py").write_text(self.fixture_action)
        # Copy cả role/handlers; chỉ thay action có thể chạy trên node bằng fixture.
        for source in (SOURCE / "ansible").rglob("*.yml"):
            if source.name == "hosts.yml":
                continue
            destination = self.domain / source.relative_to(SOURCE / "ansible")
            destination.parent.mkdir(parents=True, exist_ok=True)
            data = yaml.safe_load(source.read_text())
            self.replace_actions(data)
            destination.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
        inventory = yaml.safe_load((SOURCE / "ansible/inventories/shared/hosts.yml.example").read_text())
        group = inventory["all"]["children"]["kubernetes"]
        group["vars"]["ansible_ssh_private_key_file"] = str(self.key)
        self.state = {"nodes": {}, "calls": []}
        for index, host in enumerate(NODES, 11):
            child = "control_plane" if host == "control-plane" else "workers"
            group["children"][child]["hosts"][host].update(
                ansible_host=f"192.0.2.{index}", node_private_ip=f"10.50.0.{index}",
                ec2_instance_id=f"i-{index:017x}",
            )
            self.state["nodes"][host] = {
                "facts": {
                    "distribution": "Ubuntu", "distribution_version": "24.04", "architecture": "x86_64",
                    "all_ipv4_addresses": [f"10.50.0.{index}"], "hostname": f"ip-10-50-0-{index}",
                    "default_ipv4": {"macaddress": f"02:00:00:00:00:{index:02x}"},
                    "product_uuid": f"12345678-1234-1234-1234-{index:012x}",
                },
                "files": {FSTAB: INITIAL_FSTAB}, "overlay": False, "forwarding": 0,
            }
        dest = self.domain / "inventories/shared/hosts.yml"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(yaml.safe_dump(inventory))
        self.state_path = self.base / "state.json"
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("AWS_", "TF_", "ANSIBLE_"))
        }
        self.env.update(
            HOME=str(self.home), ANSIBLE_CONFIG=str(self.domain / "ansible.cfg"),
            ANSIBLE_ACTION_PLUGINS=str(self.plugins), ANSIBLE_NOCOLOR="1", ANSIBLE_FORKS="1",
            NT548_OS_FIXTURE=str(self.state_path),
        )

    def replace_actions(self, value):
        if isinstance(value, dict):
            for key in list(value):
                if key.startswith("ansible.builtin.") and key.rsplit(".", 1)[-1] in self.fixture_modules:
                    # Metadata private key dùng stat thật trên file dummy của controller.
                    if key == "ansible.builtin.stat" and value.get("delegate_to") == "localhost":
                        continue
                    args = value.pop(key) or {}
                    value["nt548_fixture"] = dict(args, fixture_module=key.rsplit(".", 1)[-1])
                else:
                    self.replace_actions(value[key])
        elif isinstance(value, list):
            for item in value:
                self.replace_actions(item)

    def run_play(self, *extra, success=True):
        self.state_path.write_text(json.dumps(self.state))
        result = subprocess.run(
            [sys.executable, "-m", "ansible.cli.playbook", str(self.domain / "playbooks" / self.playbook_name), *extra],
            env=self.env, capture_output=True, text=True, timeout=60,
        )
        self.state = json.loads(self.state_path.read_text())
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def assert_no_mutation(self):
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        for node in self.state["nodes"].values():
            self.assertNotIn(MODULES, node["files"])
            self.assertNotIn(SYSCTL, node["files"])
            self.assertEqual(node["files"][FSTAB], INITIAL_FSTAB)


class NodeOsTests(NodeOsFixture):
    def test_apply_preserves_mounts_then_rerun_has_no_changes(self):
        self.run_play()
        for node in self.state["nodes"].values():
            self.assertTrue(node["overlay"])
            self.assertEqual(node["forwarding"], 1)
            self.assertIn("UUID=root / ext4 defaults 0 1", node["files"][FSTAB])
            self.assertIn("# /old none swap sw 0 0", node["files"][FSTAB])
            self.assertEqual(node["files"][FSTAB].count("# NT548:"), 2)
            self.assertEqual(node["files"][MODULES].splitlines()[-1], "overlay")
            self.assertIn("net.ipv4.ip_forward = 1", node["files"][SYSCTL])
        first_mutation = next(i for i, call in enumerate(self.state["calls"]) if call["changed"])
        self.assertEqual({call["host"] for call in self.state["calls"][:first_mutation] if call["module"] == "script"}, set(NODES))
        before = copy.deepcopy(self.state["nodes"])
        self.state["calls"] = []
        result = self.run_play()
        self.assertEqual(before, self.state["nodes"])
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertNotIn("systemd_service", [call["module"] for call in self.state["calls"]])
        self.assertEqual(result.stdout.count("changed=0"), 3)

    def test_probe_failure_on_worker_stops_all_writes(self):
        self.state["nodes"]["worker-2"]["probe_fail"] = True
        self.run_play(success=False)
        self.assert_no_mutation()

    def test_duplicate_identity_stops_all_writes(self):
        for field in ("hostname", "default_ipv4", "product_uuid"):
            with self.subTest(field=field):
                original = copy.deepcopy(self.state)
                self.state["nodes"]["worker-1"]["facts"][field] = self.state["nodes"]["control-plane"]["facts"][field]
                self.run_play(success=False)
                self.assert_no_mutation()
                self.state = original

    def test_existing_cluster_stops_all_writes(self):
        self.state["nodes"]["worker-2"]["files"]["/var/lib/kubelet/config.yaml"] = "EXISTING_KEEP"
        self.run_play(success=False)
        self.assert_no_mutation()
        self.assertEqual(self.state["nodes"]["worker-2"]["files"]["/var/lib/kubelet/config.yaml"], "EXISTING_KEEP")

    def test_incomplete_invocations_are_rejected(self):
        for args in (("--check",), ("--limit", "control-plane"), ("--tags", "inventory"), ("--skip-tags", "connection")):
            with self.subTest(args=args):
                self.run_play(*args, success=False)
                self.assert_no_mutation()

    def test_kernel_failure_and_false_sysctl_success_do_not_pass(self):
        original = copy.deepcopy(self.state)
        for failure in ("modprobe_fail", "ignore_sysctl_write", "swap_after"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-1"][failure] = True
                self.run_play(success=False)

    def test_rerun_repairs_live_forwarding_drift(self):
        self.run_play()
        self.state["nodes"]["worker-1"]["forwarding"] = 0
        self.state["calls"] = []
        self.run_play()
        changes = [call for call in self.state["calls"] if call["changed"]]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["host"], "worker-1")
        self.assertEqual(changes[0]["args"]["argv"], ["/usr/sbin/sysctl", "-w", "net.ipv4.ip_forward=1"])


if __name__ == "__main__":
    unittest.main()
