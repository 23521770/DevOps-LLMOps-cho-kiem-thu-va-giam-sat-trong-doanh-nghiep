"""Plan/Apply/Verify riêng cho 11 tài nguyên identity RAG dev, chạy từ Ubuntu WSL."""

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid


ROOT = Path(__file__).resolve().parents[5]
TF_ROOT = ROOT / "infrastructure/terraform/enviroment/secrets"
MODULE = ROOT / "infrastructure/terraform/module/rag-secret-identity"
PUBLIC_HELPER = ROOT / "infrastructure/kubernetes/ansible/scripts/rag_oidc_public.py"
ENDPOINT_CHECKER = TF_ROOT / "scripts/check_oidc_endpoints.py"
TLS_POLICY_ADDRESS = "module.rag_secret_identity.aws_s3_bucket_policy.documents"
BACKEND = {
    "bucket": "uit-nt548-g5-llmops-tfstate-2026-a7c9",
    "key": "nt548/secrets/infrastructure.tfstate",
    "region": "ap-southeast-1", "encrypt": True, "use_lockfile": True,
    "allowed_account_ids": ["682849160611"],
}
EXPECTED = {"module.rag_secret_identity." + name for name in (
    "aws_s3_bucket.oidc", "aws_s3_bucket_ownership_controls.oidc",
    "aws_s3_bucket_public_access_block.oidc", "aws_s3_bucket_server_side_encryption_configuration.oidc",
    "aws_s3_bucket_policy.documents", "aws_s3_object.discovery", "aws_s3_object.jwks",
    "aws_iam_openid_connect_provider.cluster", "aws_secretsmanager_secret.provider",
    "aws_iam_role.eso_dev", "aws_iam_role_policy.read_dev_provider",
)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def outside_git(path):
    require(path.is_absolute() and not path.is_symlink(), "Đường artifact phải tuyệt đối, không symlink.")
    resolved = path.resolve()
    require(not resolved.is_relative_to(ROOT) and not str(resolved).startswith("/mnt/"), "Artifact/plan/JWKS phải ngoài Git và /mnt.")
    return resolved


def source_snapshot():
    files = sorted([*TF_ROOT.glob("*.tf"), *MODULE.glob("*.tf"), TF_ROOT / ".terraform.lock.hcl", Path(__file__).resolve(), PUBLIC_HELPER, ENDPOINT_CHECKER])
    require(all(p.is_file() and not p.is_symlink() for p in files), "Thiếu source/lock hoặc source là symlink.")
    return {str(p.relative_to(ROOT)): sha(p) for p in files}


def inspect_plan(plan, plan_mode="create"):
    require(plan_mode in ("create", "tls-hardening"), "Sai chế độ Plan.")
    changes = []
    for item in plan.get("resource_changes", []):
        if item.get("mode", "managed") != "managed":
            continue
        address = item["address"]
        actions = item["change"]["actions"]
        require(address in EXPECTED, "Plan chạm resource ngoài root identity dev.")
        if plan_mode == "create":
            require(actions in (["create"], ["no-op"]), "Runner giai đoạn đầu không cho update/delete/replace; cần review riêng.")
        elif actions != ["no-op"]:
            require(address == TLS_POLICY_ADDRESS and actions == ["update"], "TLS hardening chỉ cho update một bucket policy; không create/delete/replace.")
            before, after = item["change"]["before"], item["change"]["after"]
            require({k: v for k, v in before.items() if k != "policy"} == {k: v for k, v in after.items() if k != "policy"}, "TLS hardening không được đổi bucket hoặc metadata policy.")
            old = json.loads(before["policy"])
            new = json.loads(after["policy"])
            require(len(old["Statement"]) == 2 and old["Statement"][1]["Sid"] == "DenyHttp", "Policy trước sửa không đúng baseline.")
            require(old["Statement"][1]["Condition"] == {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}}, "Điều kiện HTTP cũ ngoài baseline đã review.")
            expected = copy.deepcopy(old)
            expected["Statement"][1]["Condition"] = {"Bool": {"aws:SecureTransport": "false"}, "BoolIfExists": {"aws:PrincipalIsAWSService": "false"}}
            require(new == expected, "TLS hardening chỉ đổi điều kiện deny HTTP; không đổi quyền public hoặc principal/action/resource.")
        if actions != ["no-op"]:
            changes.append({"address": address, "actions": actions})
    return sorted(changes, key=lambda item: item["address"])


def private_json(path, value):
    text = json.dumps(value, indent=2, sort_keys=True) + "\n"
    if path.exists():
        require(path.is_file() and not path.is_symlink() and path.read_text() == text, "Artifact hiện có khác nội dung; không ghi đè.")
        return
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(text)


class Runner:
    def __init__(self, terraform, folder, profile=None, ca_bundle=None):
        require(os.name == "posix", "Chạy runner bằng Python trong Ubuntu WSL.")
        for key, value in os.environ.items():
            if value and (key.startswith("TF_CLI_ARGS") or key.startswith("TF_LOG") or key == "TF_DATA_DIR" or key.startswith("AWS_ENDPOINT_URL")):
                raise ValueError("Bỏ biến override/log Terraform hoặc AWS endpoint trước khi chạy.")
        require(os.environ.get("TF_WORKSPACE", "default") == "default", "Chỉ dùng workspace default.")
        self.folder = outside_git(folder)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.env = os.environ.copy()
        self.env["TF_DATA_DIR"] = str(self.folder / "terraform-data")
        workspace = Path(self.env["TF_DATA_DIR"]) / "environment"
        require(not workspace.exists() or workspace.read_text().strip() == "default", "Data dir đang chọn workspace khác default.")
        self.env["TF_IN_AUTOMATION"] = "1"
        self.env["TF_INPUT"] = "0"
        self.env["AWS_DEFAULT_REGION"] = "ap-southeast-1"
        if profile:
            self.env["AWS_PROFILE"] = profile
        if ca_bundle:
            require(ca_bundle.is_file(), "Không có CA bundle tin cậy.")
            self.env["AWS_CA_BUNDLE"] = str(ca_bundle.resolve())
        self.terraform = str(terraform)
        version = self.call([self.terraform, "version", "-json"])
        require(json.loads(version)["terraform_version"] == "1.16.6", "Cần Terraform 1.16.6.")

    def call(self, argv, log=None, allow=(0,)):
        result = subprocess.run(argv, cwd=TF_ROOT, env=self.env, capture_output=True, text=True, timeout=600)
        if not log and result.returncode not in allow:
            log = self.folder / ("error-" + uuid.uuid4().hex[:8] + ".txt")
        if log:
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(result.stdout + "\n" + result.stderr)
        require(result.returncode in allow, f"CLI thất bại exit {result.returncode}; xem {log}, không bật TF_LOG.")
        return result.stdout

    def tf(self, *args, log=None):
        return self.call([self.terraform, f"-chdir={TF_ROOT}", *args], log=log)

    def init(self):
        backend_file = self.folder / "backend.hcl"
        text = "\n".join(f"{key} = {json.dumps(value)}" for key, value in BACKEND.items()) + "\n"
        if backend_file.exists():
            require(backend_file.read_text() == text, "Backend ngoài Git đã đổi; không tự reconfigure.")
        else:
            fd = os.open(backend_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(text)
        self.tf("init", "-input=false", "-no-color", f"-backend-config={backend_file}", "-lockfile=readonly")
        self.tf("validate", "-no-color")


def check_live_public_files(jwks, runner):
    helper = importlib.util.spec_from_file_location("rag_oidc_public", PUBLIC_HELPER)
    module = importlib.util.module_from_spec(helper)
    helper.loader.exec_module(module)
    module.public_keys(json.loads(jwks.read_text()))
    env = runner.env.copy()
    env["ANSIBLE_CONFIG"] = str(ROOT / "infrastructure/kubernetes/ansible/ansible.cfg")
    cli = Path.home() / ".local/share/nt548/ansible-venv/bin/ansible-playbook"
    result = subprocess.run([str(cli), str(ROOT / "infrastructure/kubernetes/ansible/playbooks/73-prepare-rag-oidc-public.yml"), "-e", json.dumps({"rag_oidc_action": "verify", "rag_oidc_output_dir": str(jwks.parent)})], cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
    require(result.returncode == 0, "Public docs không còn khớp cluster hoặc SSH/preflight chưa đạt; chạy lại playbook 73 Verify.")


def do_plan(runner, jwks, plan_mode="create"):
    check_live_public_files(jwks, runner)
    directory = runner.folder / (datetime.now(timezone.utc).strftime("plan-%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8])
    directory.mkdir(mode=0o700)
    private_json(directory / "inputs.tfvars.json", {"public_jwks_path": str(jwks)})
    runner.tf("plan", "-input=false", "-no-color", "-lock-timeout=60s", f"-var-file={directory / 'inputs.tfvars.json'}", f"-out={directory / 'identity.tfplan'}", log=directory / "plan.txt")
    plan = json.loads(runner.tf("show", "-json", str(directory / "identity.tfplan")))
    changes = inspect_plan(plan, plan_mode)
    receipt = {
        "schema": "nt548-rag-identity-plan/v1", "created_at": time.time(), "backend": BACKEND,
        "source": source_snapshot(), "plan_mode": plan_mode, "jwks_path": str(jwks), "jwks_sha256": sha(jwks),
        "plan_sha256": sha(directory / "identity.tfplan"), "inputs_sha256": sha(directory / "inputs.tfvars.json"), "changes": changes,
    }
    private_json(directory / "receipt.json", receipt)
    counts = {"create_count": sum(x["actions"] == ["create"] for x in changes), "update_count": sum(x["actions"] == ["update"] for x in changes)}
    private_json(directory / "summary.json", {"backend_key": BACKEND["key"], "plan_mode": plan_mode, "changes": changes, **counts, "provider_secret_value_managed": False, "api_server_changed": False})
    print(json.dumps({"status": "PLAN_READY", "plan_mode": plan_mode, **counts, "plan_dir": str(directory), "changes": changes}, ensure_ascii=False), flush=True)
    return directory


def load_receipt(directory):
    directory = outside_git(directory)
    receipt = json.loads((directory / "receipt.json").read_text())
    require(receipt.get("schema") == "nt548-rag-identity-plan/v1" and receipt["backend"] == BACKEND, "Receipt/backend không khớp.")
    require(0 <= time.time() - receipt["created_at"] < 86400, "Plan đã quá 24 giờ; cần Plan mới.")
    require(receipt["source"] == source_snapshot(), "Source/lock đã đổi sau Plan; cần Plan mới.")
    require((directory / "identity.tfplan").is_file() and not (directory / "identity.tfplan").is_symlink(), "Saved plan thiếu hoặc là symlink.")
    require(sha(directory / "identity.tfplan") == receipt["plan_sha256"], "Saved plan đã đổi.")
    require(sha(directory / "inputs.tfvars.json") == receipt["inputs_sha256"], "Inputs đã đổi sau Plan.")
    jwks = outside_git(Path(receipt["jwks_path"]))
    require(jwks.is_file() and sha(jwks) == receipt["jwks_sha256"], "Public JWKS đã đổi sau Plan.")
    return receipt, jwks


def do_apply(runner, directory):
    receipt, jwks = load_receipt(directory)
    require(bool(receipt["changes"]), "Plan không có thay đổi để Apply.")
    marker = directory / "apply-started.json"
    require(not marker.exists(), "Plan đã bắt đầu Apply; không replay. Dùng Verify hoặc Plan mới để đối soát partial progress.")
    check_live_public_files(jwks, runner)
    require(inspect_plan(json.loads(runner.tf("show", "-json", str(directory / "identity.tfplan"))), receipt.get("plan_mode", "create")) == receipt["changes"], "Actions của saved plan không khớp receipt.")
    private_json(marker, {"plan_sha256": receipt["plan_sha256"], "started_at": time.time()})
    runner.tf("apply", "-input=false", "-no-color", str(directory / "identity.tfplan"), log=directory / "apply.txt")
    print(json.dumps({"status": "APPLY_FINISHED", "plan_dir": str(directory), "next": "verify; chưa đổi API server hoặc cấp key thật"}, ensure_ascii=False))


def do_verify(runner, directory):
    receipt, jwks = load_receipt(directory)
    name = "verify-" + uuid.uuid4().hex[:8]
    runner.tf("plan", "-input=false", "-no-color", "-lock-timeout=60s", f"-var-file={directory / 'inputs.tfvars.json'}", f"-out={directory / (name + '.tfplan')}", log=directory / (name + ".txt"))
    plan = json.loads(runner.tf("show", "-json", str(directory / (name + ".tfplan"))))
    require(not inspect_plan(plan, receipt.get("plan_mode", "create")), "AWS/state chưa no-change; chưa được coi Verify đạt.")
    print(json.dumps({"status": "AWS_NO_CHANGE", "plan_dir": str(directory), "sts_federation_verified": False}, ensure_ascii=False))


def main(argv=None):
    if os.name == "posix":
        os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--plan-mode", choices=("create", "tls-hardening"), default="create")
    parser.add_argument("--jwks-file", type=Path, default=Path.home() / ".local/share/nt548/rag-oidc-dev/public-jwks.json")
    parser.add_argument("--artifact-dir", type=Path, default=Path.home() / ".local/share/nt548/rag-secret-infrastructure")
    parser.add_argument("--terraform", type=Path, default=Path.home() / ".local/share/nt548/terraform/1.16.6/terraform")
    parser.add_argument("--plan-dir", type=Path)
    parser.add_argument("--aws-profile")
    parser.add_argument("--ca-bundle", type=Path)
    args = parser.parse_args(argv)
    require(args.action == "plan" or args.plan_dir is not None, "Apply/Verify bắt buộc --plan-dir đã review, không tự chọn plan.")
    require(args.action == "plan" or args.plan_mode == "create", "Chế độ chỉ chọn ở Plan; Apply/Verify dùng chế độ trong receipt.")
    runner = Runner(args.terraform, args.artifact_dir, args.aws_profile, args.ca_bundle)
    runner.init()
    if args.action == "plan":
        jwks = outside_git(args.jwks_file)
        require(jwks.is_file(), "Thiếu public JWKS; dùng playbook 73 Export/Verify trước.")
        do_plan(runner, jwks, args.plan_mode)
    elif args.action == "apply":
        do_apply(runner, outside_git(args.plan_dir))
    else:
        do_verify(runner, outside_git(args.plan_dir))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error)}, ensure_ascii=False))
        sys.exit(1)
