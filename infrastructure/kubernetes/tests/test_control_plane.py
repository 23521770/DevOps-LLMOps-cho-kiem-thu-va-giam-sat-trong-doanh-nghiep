"""Kiểm luồng init/rerun bằng Ansible thật và EC2/API giả; không SSH/AWS/init thật."""

import copy
import importlib.util
import shutil
import unittest

from test_node_os import HAS_ANSIBLE, NodeOsFixture, SOURCE

if HAS_ANSIBLE:
    from ansible.errors import AnsibleFilterError


CLUSTER_ACTION = r'''
import base64
import hashlib
import json
import os
from pathlib import Path
import yaml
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
        elif module == "package_facts":
            result["ansible_facts"] = {"packages": node["packages"]}
        elif module == "stat":
            name = args["path"]
            exists = name in node["files"]
            result["stat"] = {"exists": exists}
            if exists:
                result["stat"].update(islnk=False, mode=node["modes"].get(name, "0600"), uid=0)
                if args.get("get_checksum"):
                    result["stat"]["checksum"] = hashlib.sha256(node["files"][name].encode()).hexdigest()
        elif module == "slurp":
            result["content"] = base64.b64encode(node["files"][args["src"]].encode()).decode()
        elif module in {"file", "copy", "template"}:
            if module == "file":
                dest, content = args["path"], "DIRECTORY"
            elif module == "copy":
                dest, content = args["dest"], args["content"]
            else:
                dest, content = args["dest"], task_vars["expected_init_config"]
                if args["validate"] != "/usr/bin/kubeadm config validate --config %s":
                    raise AssertionError("Phai validate schema truoc khi ghi")
                if node.get("schema_fail"):
                    result.update(failed=True, msg="fixture schema failure")
            if not result.get("failed"):
                result["changed"] = node["files"].get(dest) != content or node["modes"].get(dest) != args["mode"]
                node["files"][dest] = content
                node["modes"][dest] = args["mode"]
        elif module == "command":
            argv = args["argv"]
            result.update(rc=0, stdout="", stderr="")
            if argv == ["/usr/bin/id", "-u"]:
                result["stdout"] = "0"
            elif argv == ["/usr/sbin/ip", "-j", "-4", "route", "show"]:
                result["stdout"] = json.dumps(state["routes"])
            elif argv == ["/usr/bin/systemctl", "is-active", "containerd"]:
                result["stdout"] = "active"
                if node.get("runtime_down"):
                    result.update(rc=3, failed=True)
            elif argv == ["/usr/sbin/sysctl", "-n", "net.ipv4.ip_forward"]:
                result["stdout"] = str(node["forwarding"])
            elif argv == ["/usr/sbin/swapon", "--show", "--noheadings"]:
                result["stdout"] = "/swapfile" if node.get("swap_on") else ""
            elif argv[:3] == ["/usr/bin/crictl", "--config", "/etc/crictl.yaml"]:
                if argv[-1] == "runtime-config":
                    result["stdout"] = "cgroup driver: " + ("CGROUPFS" if node.get("bad_cgroup") else "SYSTEMD")
                else:
                    result["stdout"] = json.dumps({"status": {"conditions": [
                        {"type": "RuntimeReady", "status": not node.get("bad_cri", False)},
                        {"type": "NetworkReady", "status": False},
                    ]}})
            elif argv[:2] == ["/usr/bin/kubeadm", "init"]:
                if host != "control-plane" or "--skip-token-print" not in argv or not self._task.no_log:
                    raise AssertionError("Init dung mot control plane va phai giau log")
                node["init_count"] += 1
                docs = list(yaml.safe_load_all(node["files"]["/etc/kubernetes/nt548-init.yaml"]))
                node["actual_config"] = next(doc for doc in docs if doc["kind"] == "ClusterConfiguration")
                for name in (
                    "/etc/kubernetes/admin.conf", "/etc/kubernetes/kubelet.conf", "/etc/kubernetes/pki/ca.crt",
                    "/etc/kubernetes/pki/ca.key", "/etc/kubernetes/manifests/kube-apiserver.yaml",
                    "/etc/kubernetes/manifests/kube-controller-manager.yaml",
                    "/etc/kubernetes/manifests/kube-scheduler.yaml", "/etc/kubernetes/manifests/etcd.yaml",
                    "/var/lib/etcd/member",
                ):
                    node["files"][name] = "FIXTURE_ARTIFACT_NOT_A_CREDENTIAL"
                if node.get("init_fail"):
                    result.update(rc=1, failed=True, stderr="fixture partial init")
                else:
                    node["kubelet_active"] = True
            elif argv[0] == "/usr/bin/kubectl":
                if "--insecure-skip-tls-verify" in argv:
                    raise AssertionError("Khong duoc tat TLS")
                if "--raw=/readyz" in argv:
                    result["stdout"] = "ok"
                    if node.get("api_fail"):
                        result.update(rc=1, failed=True, stdout="not ready")
                elif "configmap" in argv:
                    config = dict(node["actual_config"])
                    if node.get("wrong_cluster"):
                        config["clusterName"] = "FOREIGN_CLUSTER"
                    result["stdout"] = json.dumps({"data": {"ClusterConfiguration": yaml.safe_dump(config)}})
                elif "pods" in argv:
                    result["stdout"] = json.dumps({"items": [
                        {"status": {"phase": "Running", "containerStatuses": [{"ready": not node.get("bad_pods", False)}]}}
                        for _ in range(4)
                    ]})
                elif "nodes" in argv:
                    item = {
                        "metadata": {"name": "control-plane", "labels": {"node-role.kubernetes.io/control-plane": ""}},
                        "spec": {"taints": [{"key": "node-role.kubernetes.io/control-plane", "effect": "NoSchedule"}]},
                        "status": {"addresses": [{"type": "InternalIP", "address": task_vars["node_private_ip"]}],
                                   "nodeInfo": {"kubeletVersion": "v1.36.5"},
                                   "conditions": [{"type": "Ready", "status": "False"}]},
                    }
                    if node.get("wrong_node"):
                        item["status"]["addresses"][0]["address"] = "10.50.0.99"
                    result["stdout"] = json.dumps({"items": [item] * (2 if node.get("extra_node") else 1)})
                else:
                    raise AssertionError("Kubectl command chua whitelist")
            else:
                raise AssertionError("Command chua whitelist: " + repr(argv))
        else:
            raise AssertionError("Module chua whitelist: " + module)
        entry["changed"] = result.get("changed", False)
        path.write_text(json.dumps(state))
        return result
'''


class ControlPlaneTests(NodeOsFixture):
    fixture_action = CLUSTER_ACTION
    fixture_modules = NodeOsFixture.fixture_modules | {"package_facts", "slurp", "file", "template"}
    playbook_name = "40-init-control-plane.yml"

    def setUp(self):
        super().setUp()
        shutil.copytree(SOURCE / "ansible/filter_plugins", self.domain / "filter_plugins")
        shutil.copytree(SOURCE / "ansible/roles/control_plane/templates", self.domain / "roles/control_plane/templates")
        versions = self.yaml.safe_load((SOURCE / "ansible/vars/bootstrap-versions.yml").read_text())
        pins = versions["kubernetes_package_pins"] | {"containerd.io": versions["containerd_package_version"]}
        self.state["routes"] = [{"dst": "default", "gateway": "172.18.192.1"}, {"dst": "172.18.192.0/20"}]
        for node in self.state["nodes"].values():
            node.update(packages={name: [{"version": version}] for name, version in pins.items()},
                        modes={}, init_count=0, kubelet_active=False, forwarding=1)

    def replace_actions(self, value):
        super().replace_actions(value)
        # Rút thời gian poll ở fixture; production giữ retry/delay đầy đủ.
        if isinstance(value, dict) and "retries" in value:
            value.update(retries=1, delay=0)

    def assert_no_writes(self):
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertTrue(all(node["init_count"] == 0 for node in self.state["nodes"].values()))

    def test_init_only_control_plane_then_rerun_checks_live_api_without_changes(self):
        self.run_play()
        cp = self.state["nodes"]["control-plane"]
        self.assertEqual(cp["init_count"], 1)
        self.assertTrue(cp["kubelet_active"])
        self.assertIn("/etc/kubernetes/nt548-bootstrap.json", cp["files"])
        self.assertEqual(cp["modes"]["/etc/kubernetes/nt548-init.yaml"], "0600")
        for host in ("worker-1", "worker-2"):
            self.assertEqual(self.state["nodes"][host]["init_count"], 0)
        before = copy.deepcopy(self.state["nodes"])
        self.state["calls"] = []
        result = self.run_play()
        self.assertEqual(self.state["nodes"], before)
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertIn("--raw=/readyz", str(self.state["calls"]))
        self.assertEqual(result.stdout.count("changed=0"), 3)

    def test_bad_runtime_package_or_worker_cluster_stops_before_writes(self):
        original = copy.deepcopy(self.state)
        for failure in ("runtime_down", "bad_cri", "bad_cgroup", "swap_on", "version", "joined"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                node = self.state["nodes"]["worker-2"]
                if failure == "version":
                    node["packages"]["kubelet"][0]["version"] = "0.0.0"
                elif failure == "joined":
                    node["files"]["/etc/kubernetes/kubelet.conf"] = "FOREIGN_CLUSTER"
                else:
                    node[failure] = True
                result = self.run_play(success=False)
                target = {"runtime_down": "Kiểm containerd vẫn active", "version": "Yêu cầu đủ công cụ đúng pin",
                          "joined": "Chặn worker đã có dấu vết cluster"}.get(failure, "Chặn OS hoặc runtime chưa sẵn sàng")
                self.assertIn(target, result.stdout)
                self.assert_no_writes()

    def test_management_route_collision_stops_before_writes(self):
        self.state["routes"].append({"dst": "10.0.0.0/8"})
        result = self.run_play(success=False)
        self.assertIn("trùng Pod hoặc Service CIDR", result.stdout)
        self.assert_no_writes()

    def test_partial_init_is_not_reset_or_retried(self):
        cp = self.state["nodes"]["control-plane"]
        cp["init_fail"] = True
        result = self.run_play(success=False)
        self.assertIn("Init chưa hoàn tất", result.stdout)
        self.assertNotIn("/etc/kubernetes/nt548-bootstrap.json", self.state["nodes"]["control-plane"]["files"])
        self.state["calls"] = []
        result = self.run_play(success=False)
        self.assertIn("Có dấu vết cluster dở", result.stdout)
        self.assertEqual(self.state["nodes"]["control-plane"]["init_count"], 1)
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))

    def test_schema_failure_does_not_start_init(self):
        self.state["nodes"]["control-plane"]["schema_fail"] = True
        result = self.run_play(success=False)
        self.assertIn("Init chưa hoàn tất", result.stdout)
        self.assertEqual(self.state["nodes"]["control-plane"]["init_count"], 0)

    def test_api_failure_or_wrong_cluster_cannot_write_success_receipt(self):
        original = copy.deepcopy(self.state)
        for failure in ("api_fail", "wrong_cluster", "wrong_node", "extra_node", "bad_pods"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                self.state["nodes"]["control-plane"][failure] = True
                result = self.run_play(success=False)
                target = {"api_fail": "Kiểm API ready", "bad_pods": "Kiểm bốn Pod control plane"}.get(failure, "Xác nhận đúng cluster")
                self.assertIn(target, result.stdout)
                self.assertEqual(self.state["nodes"]["control-plane"]["init_count"], 1)
                self.assertNotIn("/etc/kubernetes/nt548-bootstrap.json", self.state["nodes"]["control-plane"]["files"])

    def test_existing_config_or_receipt_drift_stops_before_changes(self):
        self.run_play()
        original = copy.deepcopy(self.state)
        for filename in ("nt548-init.yaml", "nt548-bootstrap.json"):
            with self.subTest(filename=filename):
                self.state = copy.deepcopy(original)
                self.state["calls"] = []
                self.state["nodes"]["control-plane"]["files"]["/etc/kubernetes/" + filename] = "DRIFT"
                result = self.run_play(success=False)
                self.assertIn("Yêu cầu danh tính, cấu hình và quyền file không đổi", result.stdout)
                self.assertFalse(any(call["changed"] for call in self.state["calls"]))
                self.assertEqual(self.state["nodes"]["control-plane"]["init_count"], 1)


@unittest.skipUnless(HAS_ANSIBLE, "Cần venv Ansible để nạp filter plugin")
class NetworkContractTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("cluster_network", SOURCE / "ansible/filter_plugins/cluster_network.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.check = module.cluster_contract
        self.network = {"vpc_cidr": "10.50.0.0/16", "pod_cidr": "10.244.0.0/16",
                        "service_cidr": "10.96.0.0/12", "cni_plan": "calico-vxlan"}
        self.ips = ["10.50.0.11", "10.50.0.12", "10.50.0.13"]

    def test_nonoverlapping_contract_and_default_route(self):
        self.assertEqual(self.check(self.network, self.ips, [{"dst": "default"}])["pod_cidr"], "10.244.0.0/16")

    def test_overlap_noncanonical_duplicate_and_management_cidr_are_rejected(self):
        cases = [dict(pod_cidr="10.50.0.0/16"), dict(service_cidr="10.244.0.0/16"),
                 dict(pod_cidr="10.244.0.1/16"), dict(additional_management_cidrs=["10.0.0.0/8"])]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(AnsibleFilterError):
                self.check(self.network | change, self.ips, [])
        with self.assertRaises(AnsibleFilterError):
            self.check(self.network, [self.ips[0]] * 3, [])


if __name__ == "__main__":
    unittest.main()
