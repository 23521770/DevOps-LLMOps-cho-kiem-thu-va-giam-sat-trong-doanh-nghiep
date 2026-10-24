"""Kiểm flow runtime bằng Ansible thật, modules giả; không APT/SSH/AWS thật."""

import copy
from pathlib import Path
import re
import unittest

from test_node_os import FIXTURE_ACTION, NodeOsFixture, SOURCE


VERSION = "2.3.6-1~ubuntu.24.04~noble"
CONFIG = "/etc/containerd/config.toml"
CACHE = "/var/cache/nt548/containerd.io_2.3.6-1~ubuntu.24.04~noble_amd64.deb"

# Lớp kế thừa giữ nguyên fixture OS; chỉ bổ sung các thao tác runtime đã whitelist.
RUNTIME_ACTION = r'''

class ActionModule(BaseAction):
    def run(self, tmp=None, task_vars=None):
        import tomllib
        args = dict(self._task.args)
        module = args.pop("fixture_module")
        runtime_command = module == "command" and args["argv"][0] in {
            "/usr/bin/dpkg-query", "/usr/bin/systemctl", "/usr/bin/ctr", "/usr/bin/containerd",
        }
        runtime_service = module == "systemd_service" and args.get("name") == "containerd"
        if module not in {"package_facts", "file", "get_url", "apt", "dpkg_selections", "template"} and not runtime_command and not runtime_service:
            return super().run(tmp, task_vars)
        path = Path(os.environ["NT548_OS_FIXTURE"])
        state = json.loads(path.read_text())
        host = task_vars["inventory_hostname"]
        node = state["nodes"][host]
        entry = {"host": host, "module": module, "args": args}
        state["calls"].append(entry)
        result = {"changed": False}
        config = "/etc/containerd/config.toml"
        if module == "package_facts":
            result["ansible_facts"] = {"packages": node["packages"]}
        elif module == "file":
            result["changed"] = args["path"] not in node["files"]
            node["files"][args["path"]] = "DIRECTORY"
        elif module == "get_url":
            if args.get("validate_certs") is not True or not args["checksum"].startswith("sha256:"):
                raise AssertionError("TLS/checksum phai duoc bat")
            if node.get("download_fail"):
                result.update(failed=True, msg="fixture checksum/download error")
            else:
                result["changed"] = args["dest"] not in node["files"]
                node["files"][args["dest"]] = "VERIFIED_DEB"
        elif module == "apt":
            if node.get("apt_fail"):
                result.update(failed=True, msg="fixture apt error")
            else:
                if node["files"].get(args["deb"]) != "VERIFIED_DEB":
                    raise AssertionError("Khong cai deb chua duoc verify")
                node["packages"]["containerd.io"] = [{"version": "2.3.6-1~ubuntu.24.04~noble"}]
                node["files"].setdefault(config, "VENDOR_CONFIG_KEEP")
                node["service_active"] = True
                result["changed"] = True
        elif module == "dpkg_selections":
            result["changed"] = not node["held"]
            node["held"] = True
        elif module == "template":
            content = Path(os.environ["NT548_RUNTIME_TEMPLATE"]).read_text()
            parsed = tomllib.loads(content)
            if parsed["version"] != 3:
                raise AssertionError("Can TOML v3")
            if node.get("invalid_template"):
                result.update(failed=True, msg="fixture parser rejects template")
            else:
                result["changed"] = node["files"].get(config) != content
                node["files"][config] = content
        elif runtime_service:
            if args["state"] == "restarted":
                node["restarts"] += 1
                node["service_active"] = True
                result["changed"] = True
            elif args["state"] == "started":
                result["changed"] = not node["service_active"] or not node["service_enabled"]
                node["service_active"] = True
                node["service_enabled"] = True
            else:
                raise AssertionError("Service action khong duoc ho tro")
        elif runtime_command:
            argv = args["argv"]
            result.update(rc=0, stdout="", stderr="")
            if argv[0] == "/usr/bin/dpkg-query":
                result["stdout"] = node["packages"]["containerd.io"][0]["version"]
            elif argv == ["/usr/bin/systemctl", "is-active", "containerd"]:
                result["stdout"] = "active" if node["service_active"] else "inactive"
                result["failed"] = not node["service_active"]
            elif argv[-1:] == ["version"]:
                server = "2.4.0" if node.get("wrong_server_version") else "2.3.6"
                result["stdout"] = "Client:\n  Version: v2.3.6\nServer:\n  Version: v" + server + "\n"
            elif argv[-2:] == ["config", "dump"]:
                result["stdout"] = node["files"][config]
                if node.get("dump_wrong_cgroup"):
                    result["stdout"] = result["stdout"].replace("SystemdCgroup = true", "SystemdCgroup = false")
            elif argv[-2:] == ["plugins", "ls"]:
                status = "error" if node.get("bad_plugins") else "ok"
                result["stdout"] = "io.containerd.cri.v1 images - ok\nio.containerd.cri.v1 runtime linux/amd64 " + status + "\n"
            else:
                raise AssertionError("Runtime command khong duoc whitelist: " + repr(argv))
        entry["changed"] = result.get("changed", False)
        path.write_text(json.dumps(state))
        return result
'''


class ContainerRuntimeFixture(NodeOsFixture):
    fixture_action = FIXTURE_ACTION.replace("class ActionModule(ActionBase):", "class BaseAction(ActionBase):") + RUNTIME_ACTION
    fixture_modules = NodeOsFixture.fixture_modules | {"package_facts", "file", "get_url", "apt", "dpkg_selections", "template"}
    playbook_name = "20-install-containerd.yml"

    def setUp(self):
        super().setUp()
        self.env["NT548_RUNTIME_TEMPLATE"] = str(SOURCE / "ansible/roles/container_runtime/templates/config.toml.j2")
        # Đầu vào đã đạt cụm B giống phiên lab hiện tại, không cần sửa lại OS.
        os_tasks = self.yaml.safe_load((SOURCE / "ansible/roles/node_os/tasks/main.yml").read_text())
        for node in self.state["nodes"].values():
            node.update(packages={}, held=False, service_active=False, service_enabled=False, restarts=0, overlay=True, forwarding=1)
            swap_task = os_tasks[0]["ansible.builtin.replace"]
            node["files"]["/etc/fstab"] = re.sub(
                swap_task["regexp"], swap_task["replace"], node["files"]["/etc/fstab"], flags=re.MULTILINE,
            )
            for task in os_tasks:
                if "ansible.builtin.copy" in task:
                    args = task["ansible.builtin.copy"]
                    node["files"][args["dest"]] = args["content"]

    def assert_no_runtime_mutation(self):
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        for node in self.state["nodes"].values():
            self.assertNotIn(CACHE, node["files"])


class ContainerRuntimeTests(ContainerRuntimeFixture):
    def test_install_then_rerun_does_not_restart_or_download(self):
        self.run_play()
        for node in self.state["nodes"].values():
            self.assertEqual(node["packages"]["containerd.io"][0]["version"], VERSION)
            self.assertTrue(node["held"] and node["service_active"] and node["service_enabled"])
            self.assertEqual(node["restarts"], 1)
            self.assertIn("SystemdCgroup = true", node["files"][CONFIG])
        before = copy.deepcopy(self.state["nodes"])
        self.state["calls"] = []
        result = self.run_play()
        self.assertEqual(before, self.state["nodes"])
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertNotIn("get_url", [call["module"] for call in self.state["calls"]])
        self.assertEqual(result.stdout.count("changed=0"), 3)

    def test_conflicting_package_or_wrong_pin_stops_all_runtime_writes(self):
        original = copy.deepcopy(self.state)
        for package, version in (("docker-ce", "1"), ("containerd.io", "2.2.0-1")):
            with self.subTest(package=package):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-2"]["packages"][package] = [{"version": version}]
                self.run_play(success=False)
                self.assert_no_runtime_mutation()

    def test_manual_binary_or_unmanaged_config_stops_all_runtime_writes(self):
        original = copy.deepcopy(self.state)
        for path in ("/usr/local/bin/containerd", CONFIG):
            with self.subTest(path=path):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-1"]["files"][path] = "KEEP_MANUAL"
                self.run_play(success=False)
                self.assert_no_runtime_mutation()
                self.assertEqual(self.state["nodes"]["worker-1"]["files"][path], "KEEP_MANUAL")

    def test_download_error_prevents_package_install(self):
        self.state["nodes"]["worker-2"]["download_fail"] = True
        self.run_play(success=False)
        self.assertFalse(any(node["packages"] for node in self.state["nodes"].values()))
        self.assertNotIn("apt", [call["module"] for call in self.state["calls"]])

    def test_install_or_validation_failure_is_not_hidden(self):
        original = copy.deepcopy(self.state)
        for failure in ("apt_fail", "invalid_template"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-1"][failure] = True
                self.run_play(success=False)
                if failure == "invalid_template":
                    self.assertEqual(self.state["nodes"]["worker-1"]["files"][CONFIG], "VENDOR_CONFIG_KEEP")

    def test_wrong_server_version_plugin_or_cgroup_cannot_pass(self):
        original = copy.deepcopy(self.state)
        for failure in ("wrong_server_version", "bad_plugins", "dump_wrong_cgroup"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-2"][failure] = True
                self.run_play(success=False)

    def test_stopped_service_is_repaired_without_config_restart(self):
        self.run_play()
        self.state["calls"] = []
        self.state["nodes"]["worker-1"]["service_active"] = False
        self.run_play()
        changes = [call for call in self.state["calls"] if call["changed"]]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["host"], "worker-1")
        self.assertEqual(changes[0]["args"]["state"], "started")
        self.assertTrue(all(node["restarts"] == 1 for node in self.state["nodes"].values()))


if __name__ == "__main__":
    unittest.main()
