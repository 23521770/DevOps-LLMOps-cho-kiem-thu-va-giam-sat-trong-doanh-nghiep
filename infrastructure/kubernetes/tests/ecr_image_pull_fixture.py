"""Fixture cho playbook 69: Ansible thật, modules giả trên node; không SSH, IMDS, ECR hay AWS thật."""

import shutil

from test_node_os import FIXTURE_ACTION, NodeOsFixture, SOURCE


ACCOUNT = "123456789012"
REGISTRY = f"{ACCOUNT}.dkr.ecr.ap-southeast-1.amazonaws.com"
PROFILE = f"arn:aws:iam::{ACCOUNT}:instance-profile/nt548-g5-worker-ecr-pull"
BIN = "/usr/local/libexec/kubelet/credential-providers/ecr-credential-provider"
CONFIG = "/etc/kubernetes/credential-providers/ecr.yaml"
ENV = "/etc/default/kubelet"
DROPIN = "/usr/lib/systemd/system/kubelet.service.d/10-kubeadm.conf"
SECRET = "FIXTURE-ECR-PASSWORD-MUST-NOT-PRINT"
ENV_DEFAULT = "KUBELET_EXTRA_ARGS=\n"
BASE_ARGS = ["--config=/var/lib/kubelet/config.yaml", "--node-ip=10.50.0.12"]
DROPIN_CONTENT = (
    "[Service]\nEnvironmentFile=-/var/lib/kubelet/kubeadm-flags.env\nEnvironmentFile=-/etc/default/kubelet\n"
    "ExecStart=\nExecStart=/usr/bin/kubelet $KUBELET_CONFIG_ARGS $KUBELET_KUBEADM_ARGS $KUBELET_EXTRA_ARGS\n"
)

# Mỗi thao tác trên node được mô phỏng bằng state JSON; command lạ hoặc tham số sai làm test lỗi ngay.
ECR_ACTION = r'''

class ActionModule(BaseAction):
    def run(self, tmp=None, task_vars=None):
        import base64
        import hashlib
        args = dict(self._task.args)
        module = args.pop("fixture_module")
        ours = module in {"stat", "slurp", "uri", "get_url", "file", "copy"} or (
            module == "command" and args["argv"] != ["/usr/bin/id", "-u"]) or (
            module == "systemd_service" and args.get("name") == "kubelet")
        if not ours:
            return super().run(tmp, task_vars)
        path = Path(os.environ["NT548_OS_FIXTURE"])
        state = json.loads(path.read_text())
        host = task_vars["inventory_hostname"]
        node = state["nodes"][host]
        files, modes = node["files"], node["modes"]
        entry = {"host": host, "module": module, "args": args}
        state["calls"].append(entry)
        result = {"changed": False}
        pinned = os.environ["NT548_ECR_SHA256"]
        if module == "stat":
            content = files.get(args["path"])
            if content is None:
                result["stat"] = {"exists": False}
            else:
                directory = content == "DIRECTORY"
                result["stat"] = {"exists": True, "isreg": not directory, "isdir": directory,
                                  "islnk": args["path"] in node.get("symlinks", []),
                                  "mode": modes.get(args["path"], "0644"), "pw_name": "root"}
                if args.get("get_checksum") and not directory:
                    if args.get("checksum_algorithm") != "sha256":
                        raise AssertionError("Checksum phai dung sha256")
                    real = hashlib.sha256(content.encode()).hexdigest()
                    result["stat"]["checksum"] = pinned if content == "VERIFIED_PROVIDER" else real
        elif module == "slurp":
            if args["src"] not in files:
                result.update(failed=True, msg="file not found: " + args["src"])
            else:
                result.update(encoding="base64", content=base64.b64encode(files[args["src"]].encode()).decode())
        elif module == "uri" and args["url"] == "http://127.0.0.1:10248/healthz":
            if node.get("kubelet_down"):
                result.update(failed=True, status=-1, msg="fixture connection refused")
            else:
                result.update(status=200, content="ok")
        elif module == "uri":
            headers = args.get("headers") or {}
            if node.get("imds_down"):
                result.update(failed=True, status=-1, msg="fixture IMDS unreachable")
            elif args["url"] == "http://169.254.169.254/latest/api/token":
                if args.get("method") != "PUT" or "X-aws-ec2-metadata-token-ttl-seconds" not in headers:
                    raise AssertionError("Can IMDSv2 PUT token")
                result.update(status=200, content="IMDS-TOKEN")
            elif args["url"] == "http://169.254.169.254/latest/meta-data/iam/info":
                if headers.get("X-aws-ec2-metadata-token") != "IMDS-TOKEN":
                    raise AssertionError("Phai dung token IMDSv2")
                if node["profile"]:
                    result.update(status=200, content=json.dumps({"Code": "Success", "InstanceProfileArn": node["profile"]}))
                else:
                    result.update(status=404, content="")
            else:
                raise AssertionError("URL chua duoc whitelist: " + args["url"])
        elif module == "get_url":
            if args.get("validate_certs") is not True or args.get("checksum") != "sha256:" + pinned:
                raise AssertionError("Phai bat TLS va checksum da pin")
            if node.get("download_fail"):
                result.update(failed=True, msg="fixture checksum mismatch")
            else:
                result["changed"] = files.get(args["dest"]) != "VERIFIED_PROVIDER"
                files[args["dest"]], modes[args["dest"]] = "VERIFIED_PROVIDER", args["mode"]
        elif module == "file":
            if args["state"] == "directory":
                result["changed"] = files.get(args["path"]) != "DIRECTORY"
                files[args["path"]] = "DIRECTORY"
            elif args["state"] == "absent":
                result["changed"] = files.pop(args["path"], None) is not None
            else:
                raise AssertionError("File state khong duoc ho tro")
        elif module == "copy":
            result["changed"] = files.get(args["dest"]) != args["content"]
            files[args["dest"]], modes[args["dest"]] = args["content"], args["mode"]
        elif module == "systemd_service":
            if args.get("state") != "restarted":
                raise AssertionError("Chi cho restart kubelet")
            line = [x for x in files.get("/etc/default/kubelet", "").splitlines() if x.startswith("KUBELET_EXTRA_ARGS=")]
            node["running_args"] = node["base_args"] + (line[0].split("=", 1)[1].strip('"').split() if line else [])
            node["restarts"] += 1
            result["changed"] = True
        else:
            argv = args["argv"]
            result.update(rc=0, stdout="", stderr="")
            if argv == ["/usr/bin/systemctl", "show", "kubelet", "--property=MainPID,NRestarts,ActiveState,SubState"]:
                # Crash loop: sau khi được restart, systemd tự khởi động lại kubelet giữa hai lần đọc.
                if node.get("crash_loop") and node["restarts"] > 0:
                    node["auto_restarts"] += 1
                down = node.get("kubelet_down")
                result["stdout"] = "MainPID={}\nNRestarts={}\nActiveState={}\nSubState={}\n".format(
                    0 if down else 4242 + node["auto_restarts"], node["auto_restarts"],
                    "activating" if down else "active", "auto-restart" if down else "running")
            elif argv == ["/usr/bin/ps", "-o", "args=", "-p", str(4242 + node["auto_restarts"])]:
                result["stdout"] = " ".join(["/usr/bin/kubelet"] + node["running_args"]) + "\n"
            elif argv[0] == "/usr/bin/kubectl" and argv[2:4] == ["get", "node"]:
                ready = state["nodes"][argv[4]]["ready"]
                result["stdout"] = json.dumps({"status": {"conditions": [{"type": "Ready", "status": str(ready)}]}})
            elif argv == [os.environ["NT548_ECR_BIN"]]:
                request = json.loads(args["stdin"])
                if request["image"] != os.environ["NT548_ECR_IMAGE"]:
                    raise AssertionError("Provider nhan sai image: " + request["image"])
                if files.get(argv[0]) != "VERIFIED_PROVIDER":
                    result.update(rc=127, stderr="binary missing")
                elif node.get("provider_denied") or not node["profile"]:
                    result.update(rc=1, stderr="AccessDeniedException: not authorized to perform ecr:GetAuthorizationToken")
                else:
                    auth = {os.environ["NT548_ECR_REGISTRY"]: {"username": "AWS", "password": os.environ["NT548_ECR_SECRET"]}}
                    result["stdout"] = json.dumps({"cacheKeyType": "Registry", "auth": auth})
            else:
                raise AssertionError("Command chua duoc whitelist: " + repr(argv))
        entry["changed"] = result.get("changed", False)
        path.write_text(json.dumps(state))
        return result
'''


class EcrImagePullFixture(NodeOsFixture):
    fixture_action = FIXTURE_ACTION.replace("class ActionModule(ActionBase):", "class BaseAction(ActionBase):") + ECR_ACTION
    fixture_modules = NodeOsFixture.fixture_modules | {"slurp", "uri", "get_url", "file"}
    playbook_name = "69-configure-ecr-image-pull.yml"

    def setUp(self):
        super().setUp()
        # Role render template bằng lookup trên controller nên cần copy file .j2 thật.
        templates = SOURCE / "ansible/roles/ecr_credential_provider/templates"
        for source in templates.glob("*.j2"):
            destination = self.domain / "roles/ecr_credential_provider/templates" / source.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        inventory_path = self.domain / "inventories/shared/hosts.yml"
        inventory = self.yaml.safe_load(inventory_path.read_text())
        inventory["all"]["children"]["kubernetes"]["vars"]["ecr_account_id"] = ACCOUNT
        inventory_path.write_text(self.yaml.safe_dump(inventory))
        variables = self.yaml.safe_load((SOURCE / "ansible/vars/ecr-image-pull.yml").read_text())
        self.env.update(
            NT548_ECR_SHA256=variables["ecr_credential_provider_sha256"], NT548_ECR_BIN=BIN,
            NT548_ECR_REGISTRY=REGISTRY, NT548_ECR_IMAGE=f"{REGISTRY}/nt548-g5-rag-api:verify", NT548_ECR_SECRET=SECRET,
        )
        for host, node in self.state["nodes"].items():
            # Gói kubelet của pkgs.k8s.io cài sẵn file môi trường với nội dung mặc định.
            node["files"].update({"/etc/kubernetes/kubelet.conf": "KUBECONFIG", DROPIN: DROPIN_CONTENT, ENV: ENV_DEFAULT})
            node.update(profile=None if host == "control-plane" else PROFILE, modes={}, restarts=0, auto_restarts=0,
                        ready=True, base_args=list(BASE_ARGS), running_args=list(BASE_ARGS))

    def run_play(self, *extra, success=True):
        # Bỏ khoảng theo dõi 20 giây và delay healthz để suite chạy nhanh; logic so PID/NRestarts giữ nguyên.
        timing = ("-e", "ecr_kubelet_stable_seconds=0", "-e", "ecr_kubelet_health_delay=0", "-e", "ecr_kubelet_health_retries=2")
        return super().run_play(*extra, *timing, success=success)

    def apply(self, success=True):
        return self.run_play("-e", "ecr_image_pull_action=apply", success=success)

    def assert_no_ecr_mutation(self):
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        for node in self.state["nodes"].values():
            self.assertEqual(node["restarts"], 0)
            for path in (BIN, CONFIG):
                self.assertNotIn(path, node["files"])
