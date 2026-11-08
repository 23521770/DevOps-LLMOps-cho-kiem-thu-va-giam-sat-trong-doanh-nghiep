"""Kiểm bài smoke pull ECR bằng Ansible thật và kubectl giả; không chạm cluster/AWS."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[3]
PLAYBOOK = ROOT / "infrastructure/kubernetes/ansible/playbooks/69-smoke-ecr-image-pull.yml"
ACCOUNT = "123456789012"
DIGEST = "sha256:" + "a" * 64
IMAGE = f"{ACCOUNT}.dkr.ecr.ap-southeast-1.amazonaws.com/nt548-g5-rag-api@{DIGEST}"


FAKE_KUBECTL = r'''import json, os, pathlib, sys, yaml
state_path = pathlib.Path(os.environ["NT548_ECR_SMOKE_STATE"])
state = json.loads(state_path.read_text())
args = sys.argv[1:]
state["calls"].append(args)

def finish(code=0, output=""):
    state_path.write_text(json.dumps(state))
    if output:
        print(output if isinstance(output, str) else json.dumps(output))
    sys.exit(code)

if any("insecure" in value or value == "--force" for value in args):
    finish(98, "forbidden kubectl option")

if "wait" in args and any(value.startswith("node/") for value in args):
    finish()

if "create" in args:
    obj = yaml.safe_load(sys.stdin.read())
    kind = obj["kind"]
    if kind == "Namespace":
        if state["namespace"]:
            finish(96, "fixture namespace already exists")
        name = "nt548-ecr-pull-abc123"
        state["namespace"] = name
        state["namespace_labels"] = obj["metadata"]["labels"]
        obj["metadata"]["name"] = name
        obj["metadata"].pop("generateName", None)
        finish(output=obj)
    if kind == "NetworkPolicy":
        if obj["metadata"]["namespace"] != state["namespace"]:
            finish(95, "wrong NetworkPolicy namespace")
        if obj["spec"] != {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}:
            finish(95, "NetworkPolicy is not deny-all")
        state["network_policy"] = True
        finish(output="networkpolicy.networking.k8s.io/deny-all created")
    if kind == "Pod":
        spec = obj["spec"]
        container = spec["containers"][0]
        if obj["metadata"]["namespace"] != state["namespace"]:
            finish(95, "wrong Pod namespace")
        if container["image"] != os.environ["NT548_ECR_SMOKE_IMAGE"]:
            finish(95, "wrong image")
        if container["imagePullPolicy"] != "Always" or spec.get("imagePullSecrets"):
            finish(95, "pull contract is not strict")
        if spec.get("automountServiceAccountToken") is not False:
            finish(95, "service account token must be disabled")
        security = container["securityContext"]
        pod_security = spec["securityContext"]
        if (security.get("allowPrivilegeEscalation") is not False
                or not security.get("readOnlyRootFilesystem")
                or security.get("runAsNonRoot") is not True
                or security.get("runAsUser") != 65532
                or security.get("capabilities", {}).get("drop") != ["ALL"]
                or pod_security.get("seccompProfile", {}).get("type") != "RuntimeDefault"):
            finish(95, "container security context is weak")
        name = obj["metadata"]["name"]
        pod = {
            "metadata": {"name": name},
            "spec": spec,
            "status": {
                "phase": "Running",
                "containerStatuses": [{"name": "probe", "ready": True,
                                       "imageID": os.environ["NT548_ECR_SMOKE_IMAGE"]}],
            },
        }
        state["pods"][name] = pod
        state["created_pods"].append(pod)
        finish(output=f"pod/{name} created")
    finish(94, "unexpected manifest kind")

if "wait" in args and any(value.startswith("pod/") for value in args):
    if state["mode"] == "pull_fail":
        finish(1, "timed out waiting for image pull")
    finish(output="condition met")

if "get" in args:
    resource = args[args.index("get") + 1]
    if resource == "pods" and "-o" in args:
        finish(output={"items": list(state["pods"].values())})
    if resource == "pods":
        finish(output="fixture pod diagnostics")
    if resource == "events":
        finish(output="Warning Failed pull access denied")

if "delete" in args and "namespace" in args:
    if state["mode"] == "cleanup_fail":
        finish(1, "fixture namespace cleanup failed")
    if args[args.index("namespace") + 1] != state["namespace"]:
        finish(95, "refuse to delete foreign namespace")
    state["deleted_namespace"] = state["namespace"]
    state["namespace"] = None
    state["pods"] = {}
    finish(output="namespace deleted")

finish(97, "unexpected kubectl command: " + repr(args))
'''


class EcrImagePullSmokeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="nt548-ecr-smoke-")
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        playbooks = base / "repo/infrastructure/kubernetes/ansible/playbooks"
        playbooks.mkdir(parents=True)

        fake = base / "kubectl"
        fake.write_text("#!" + sys.executable + "\n" + FAKE_KUBECTL)
        fake.chmod(0o700)

        # Preflight đã có suite riêng; ở đây chỉ cô lập play smoke để không gọi SSH thật.
        play = yaml.safe_load(PLAYBOOK.read_text())[1]
        play["become"] = False
        play.pop("vars_files")
        play["vars"].update(
            kubectl_argv=[str(fake), "--kubeconfig", "/fixture/admin.conf"],
            ecr_pull_repository="nt548-g5-rag-api",
            ecr_registry=f"{ACCOUNT}.dkr.ecr.ap-southeast-1.amazonaws.com",
        )
        self.playbook = playbooks / "69-smoke.yml"
        self.playbook.write_text(yaml.safe_dump([play], sort_keys=False, allow_unicode=True))

        self.inventory = base / "hosts.yml"
        self.inventory.write_text(yaml.safe_dump({
            "all": {"children": {
                "kubernetes": {
                    "vars": {"ecr_account_id": ACCOUNT, "ecr_region": "ap-southeast-1"},
                    "children": {
                        "control_plane": {"hosts": {"control-plane": {
                            "ansible_connection": "local", "ansible_python_interpreter": sys.executable,
                        }}},
                        "workers": {"hosts": {"worker-1": {}, "worker-2": {}}},
                    },
                },
            }},
        }, sort_keys=False))
        self.config = base / "ansible.cfg"
        self.config.write_text("[defaults]\nhost_key_checking=True\nretry_files_enabled=False\n")
        self.state_path = base / "state.json"
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("ANSIBLE_", "AWS_", "TF_"))}
        self.env.update(
            ANSIBLE_CONFIG=str(self.config),
            ANSIBLE_NOCOLOR="1",
            NT548_ECR_SMOKE_STATE=str(self.state_path),
            NT548_ECR_SMOKE_IMAGE=IMAGE,
        )

    @staticmethod
    def initial_state(mode="normal"):
        return {
            "mode": mode,
            "calls": [],
            "namespace": None,
            "namespace_labels": {},
            "network_policy": False,
            "pods": {},
            "created_pods": [],
            "deleted_namespace": None,
        }

    def run_play(self, *, action=None, digest=DIGEST, mode="normal", check=False):
        self.state_path.write_text(json.dumps(self.initial_state(mode)))
        command = [
            sys.executable, "-m", "ansible.cli.playbook", "-i", str(self.inventory),
            str(self.playbook), "-e", json.dumps({"ecr_smoke_image_digest": digest}),
        ]
        if action is not None:
            command += ["-e", json.dumps({"ecr_image_pull_smoke_action": action})]
        if check:
            command.append("--check")
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=60)
        return result, json.loads(self.state_path.read_text())

    def test_default_plan_is_read_only(self):
        result, state = self.run_play()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(state["calls"])
        self.assertTrue(all("wait" in call and any(value.startswith("node/") for value in call)
                            for call in state["calls"]))
        self.assertIsNone(state["namespace"])
        self.assertIn("Chưa tạo Pod", result.stdout)

    def test_run_creates_two_hardened_pods_and_always_cleans_namespace(self):
        result, state = self.run_play(action="run")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(state["deleted_namespace"], "nt548-ecr-pull-abc123")
        self.assertIsNone(state["namespace"])
        self.assertTrue(state["network_policy"])
        self.assertEqual({pod["spec"]["nodeName"] for pod in state["created_pods"]},
                         {"worker-1", "worker-2"})
        self.assertEqual({pod["spec"]["containers"][0]["image"] for pod in state["created_pods"]}, {IMAGE})
        self.assertIn("ĐẠT: worker-1 và worker-2", result.stdout)

    def test_pull_failure_reports_diagnostics_and_cleans_namespace(self):
        result, state = self.run_play(action="run", mode="pull_fail")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["deleted_namespace"], "nt548-ecr-pull-abc123")
        self.assertIsNone(state["namespace"])
        self.assertIn("Bài thử ECR chưa đạt", result.stdout)
        self.assertIn("Failed pull access denied", result.stdout)

    def test_cleanup_failure_never_reports_success(self):
        result, state = self.run_play(action="run", mode="cleanup_fail")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["namespace"], "nt548-ecr-pull-abc123")
        self.assertIsNone(state["deleted_namespace"])
        self.assertNotIn("ĐẠT: worker-1 và worker-2", result.stdout)

    def test_invalid_inputs_stop_before_kubectl(self):
        cases = [
            {"action": "apply", "digest": DIGEST, "check": False},
            {"action": "run", "digest": "sha256:short", "check": False},
            {"action": "run", "digest": DIGEST, "check": True},
        ]
        for case in cases:
            with self.subTest(case=case):
                result, state = self.run_play(**case)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(state["calls"])


if __name__ == "__main__":
    unittest.main()
