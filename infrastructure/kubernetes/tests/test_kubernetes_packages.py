"""Flow package/CRI thật trong Ansible với modules giả; không APT/SSH/image pull thật."""

import copy
import unittest

from test_container_runtime import ContainerRuntimeFixture, CONFIG, SOURCE


PACKAGES_ACTION = r'''

class ActionModule(RuntimeBaseAction):
    def run(self, tmp=None, task_vars=None):
        from jinja2 import Template
        args = dict(self._task.args)
        module = args.pop("fixture_module")
        package_apt = module == "apt" and "name" in args
        package_hold = module == "dpkg_selections" and args["name"] != "containerd.io"
        kubelet_service = module == "systemd_service" and args.get("name") == "kubelet"
        package_template = module == "template" and args["dest"] != "/etc/containerd/config.toml"
        package_key = module == "get_url" and args["dest"].endswith("nt548-kubernetes.asc")
        package_command = module == "command" and args["argv"][0] in {
            "/usr/bin/kubeadm", "/usr/bin/kubelet", "/usr/bin/kubectl", "/usr/bin/crictl",
        }
        if not any((package_apt, package_hold, kubelet_service, package_template, package_key, package_command)):
            return super().run(tmp, task_vars)
        path = Path(os.environ["NT548_OS_FIXTURE"])
        state = json.loads(path.read_text())
        host = task_vars["inventory_hostname"]
        node = state["nodes"][host]
        entry = {"host": host, "module": module, "args": args}
        state["calls"].append(entry)
        result = {"changed": False}
        if package_key:
            if args.get("validate_certs") is not True or not args["checksum"].startswith("sha256:"):
                raise AssertionError("Khong duoc tat TLS/checksum")
            if node.get("key_fail"):
                result.update(failed=True, msg="fixture signing key failure")
            else:
                content = "VERIFIED_PUBLIC_KEY"
                result["changed"] = node["files"].get(args["dest"]) != content
                node["files"][args["dest"]] = content
        elif package_template:
            template = Path(os.environ["NT548_PACKAGES_TEMPLATES"]) / args["src"]
            content = Template(template.read_text()).render(task_vars)
            result["changed"] = node["files"].get(args["dest"]) != content
            node["files"][args["dest"]] = content
        elif package_apt:
            if node.get("k8s_apt_fail"):
                result.update(failed=True, msg="fixture signed apt install failure")
            else:
                if args.get("policy_rc_d") != 101 or args.get("allow_unauthenticated") is not False:
                    raise AssertionError("Can chan auto-start va giu xac thuc APT")
                for spec in args["name"]:
                    name, version = spec.split("=", 1)
                    node["packages"][name] = [{"version": version}]
                if node.get("wrong_installed_version"):
                    node["packages"]["kubelet"][0]["version"] = "0.0.0"
                result["changed"] = True
        elif package_hold:
            result["changed"] = args["name"] not in node["k8s_holds"]
            if result["changed"]:
                node["k8s_holds"].append(args["name"])
        elif kubelet_service:
            if args["state"] != "stopped" or args["enabled"] is not True:
                raise AssertionError("Kubelet phai dung truoc init")
            result["changed"] = node["kubelet_active"] or not node["kubelet_enabled"]
            node["kubelet_active"] = False
            node["kubelet_enabled"] = True
        elif package_command:
            argv = args["argv"]
            result.update(rc=0, stdout="", stderr="")
            if argv[0] == "/usr/bin/kubeadm":
                if argv[1] == "version":
                    result["stdout"] = "v1.36.5"
                elif argv[1:4] == ["config", "images", "list"]:
                    image = "registry.k8s.io/pause:0.0" if node.get("pause_mismatch") else "registry.k8s.io/pause:3.10.2"
                    result["stdout"] = "registry.k8s.io/kube-apiserver:v1.36.5\n" + image + "\n"
                else:
                    raise AssertionError("Fixture khong cho kubeadm init/join/reset")
            elif argv[0] == "/usr/bin/kubelet":
                result["stdout"] = "Kubernetes v1.36.5"
            elif argv[0] == "/usr/bin/kubectl":
                if "--client" not in argv:
                    raise AssertionError("Khong goi API server")
                result["stdout"] = json.dumps({"clientVersion": {"gitVersion": "v1.36.5"}})
            elif argv == ["/usr/bin/crictl", "--version"]:
                result["stdout"] = "crictl version v1.36.0"
            elif argv[-1] == "version":
                api = "v1alpha2" if node.get("wrong_cri_api") else "v1"
                result["stdout"] = "Version: 0.1.0\nRuntimeName: containerd\nRuntimeVersion: 2.3.6\nRuntimeApiVersion: " + api + "\n"
            elif argv[-1] == "runtime-config":
                driver = "CGROUPFS" if node.get("wrong_live_driver") else "SYSTEMD"
                result["stdout"] = "cgroup driver:  " + driver + "\n"
            elif "info" in argv:
                if node.get("bad_status_json"):
                    result["stdout"] = "INVALID_JSON"
                else:
                    result["stdout"] = json.dumps({"status": {"conditions": [
                        {"type": "RuntimeReady", "status": not node.get("runtime_not_ready", False)},
                        {"type": "NetworkReady", "status": False},
                    ]}})
            elif "images" in argv:
                images = [{"repoTags": ["registry.k8s.io/pause:3.10.2"], "id": "sha256:" + "a"*64}] if node["pause_cached"] else []
                result["stdout"] = json.dumps({"images": images})
            elif "pull" in argv:
                node["pull_count"] += 1
                if node.get("pull_fail"):
                    result.update(rc=1, failed=True, stderr="fixture registry pull failure")
                else:
                    if not node.get("pull_without_cache"):
                        node["pause_cached"] = True
                    result["changed"] = True
                    result["stdout"] = "sha256:" + "a"*64
            else:
                raise AssertionError("CRI command chua whitelist: " + repr(argv))
        entry["changed"] = result.get("changed", False)
        path.write_text(json.dumps(state))
        return result
'''


class KubernetesPackagesTests(ContainerRuntimeFixture):
    fixture_action = ContainerRuntimeFixture.fixture_action.replace(
        "class ActionModule(BaseAction):", "class RuntimeBaseAction(BaseAction):",
    ) + PACKAGES_ACTION
    playbook_name = "30-install-kubernetes-tools.yml"

    def setUp(self):
        super().setUp()
        self.env["NT548_PACKAGES_TEMPLATES"] = str(SOURCE / "ansible/roles/kubernetes_packages/templates")
        config = (SOURCE / "ansible/roles/container_runtime/templates/config.toml.j2").read_text()
        # Giống lúc C1 đã hoàn tất: không cài/restart containerd khi chuẩn bị công cụ.
        for node in self.state["nodes"].values():
            node.update(held=True, service_active=True, service_enabled=True,
                        k8s_holds=[], kubelet_active=False, kubelet_enabled=False,
                        pause_cached=False, pull_count=0)
            node["packages"]["containerd.io"] = [{"version": "2.3.6-1~ubuntu.24.04~noble"}]
            node["files"].update({CONFIG: config, "/var/cache/nt548": "DIRECTORY", "/etc/containerd": "DIRECTORY"})

    def test_install_cri_pull_then_rerun_is_unchanged(self):
        result = self.run_play()
        self.assertIn("pulled_this_run=True", result.stdout)
        for node in self.state["nodes"].values():
            self.assertEqual(node["packages"]["kubeadm"][0]["version"], "1.36.5-1.1")
            self.assertEqual(len(node["k8s_holds"]), 5)
            self.assertTrue(node["kubelet_enabled"])
            self.assertFalse(node["kubelet_active"])
            self.assertEqual(node["restarts"], 0)
            self.assertEqual(node["pull_count"], 1)
            self.assertIn("Signed-By: /etc/apt/keyrings/nt548-kubernetes.asc", node["files"]["/etc/apt/sources.list.d/nt548-kubernetes.sources"])
            self.assertIn("runtime-endpoint: unix:///run/containerd/containerd.sock", node["files"]["/etc/crictl.yaml"])
        before = copy.deepcopy(self.state["nodes"])
        self.state["calls"] = []
        result = self.run_play()
        self.assertEqual(before, self.state["nodes"])
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertEqual(result.stdout.count("changed=0"), 3)
        self.assertIn("pulled_this_run=False", result.stdout)

    def test_wrong_existing_pin_or_manual_binary_stops_before_writes(self):
        original = copy.deepcopy(self.state)
        for case in ("version", "manual"):
            with self.subTest(case=case):
                self.state = copy.deepcopy(original)
                node = self.state["nodes"]["worker-2"]
                if case == "version":
                    node["packages"]["kubeadm"] = [{"version": "1.35.0-1.1"}]
                else:
                    node["files"]["/usr/local/bin/crictl"] = "KEEP_MANUAL"
                self.run_play(success=False)
                self.assertFalse(any(call["changed"] for call in self.state["calls"]))
                self.assertEqual(node["pull_count"], 0)

    def test_key_or_apt_failure_cannot_report_success(self):
        original = copy.deepcopy(self.state)
        for failure in ("key_fail", "k8s_apt_fail", "wrong_installed_version"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-1"][failure] = True
                self.run_play(success=False)
                self.assertTrue(all(node["pull_count"] == 0 for node in self.state["nodes"].values()))

    def test_cri_api_cgroup_and_status_failures_stop_before_pull(self):
        original = copy.deepcopy(self.state)
        for failure in ("wrong_cri_api", "wrong_live_driver", "runtime_not_ready", "bad_status_json"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-2"][failure] = True
                self.run_play(success=False)
                self.assertTrue(all(node["pull_count"] == 0 for node in self.state["nodes"].values()))

    def test_pause_mismatch_stops_before_pull(self):
        self.state["nodes"]["worker-1"]["pause_mismatch"] = True
        self.run_play(success=False)
        self.assertTrue(all(node["pull_count"] == 0 for node in self.state["nodes"].values()))

    def test_pull_failure_or_false_success_is_rejected(self):
        original = copy.deepcopy(self.state)
        for failure in ("pull_fail", "pull_without_cache"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["worker-1"][failure] = True
                self.run_play(success=False)
                self.assertFalse(self.state["nodes"]["worker-1"]["pause_cached"])

    def test_preexisting_cached_image_is_not_claimed_as_new_pull(self):
        for node in self.state["nodes"].values():
            node["pause_cached"] = True
        result = self.run_play()
        self.assertIn("pulled_this_run=False", result.stdout)
        self.assertTrue(all(node["pull_count"] == 0 for node in self.state["nodes"].values()))


if __name__ == "__main__":
    unittest.main()
