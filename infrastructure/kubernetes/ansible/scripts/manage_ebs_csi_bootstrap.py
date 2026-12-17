"""Bootstrap Argo Project/Application EBS CSI; không Sync hay đọc Secret data."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml


REPO = "git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git"
HTTPS_REPO = "https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git"
STEMS = ("ebs-csi",)
BOOTSTRAP_FILES = tuple(f"gitops/bootstrap/{stem}-{kind}.yaml" for stem in STEMS for kind in ("project", "application"))
SOURCE_FILES = BOOTSTRAP_FILES + (
    "gitops/platform/ebs-csi/chart-source.json", "gitops/platform/ebs-csi/images.lock.json", "gitops/platform/ebs-csi/values.yaml",
    "gitops/platform/ebs-csi/storage/kustomization.yaml", "gitops/platform/ebs-csi/storage/storage-class.yaml",
    "infrastructure/kubernetes/ansible/scripts/preview_ebs_chart.py",
    "infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py",
    "infrastructure/kubernetes/ansible/playbooks/80-bootstrap-ebs-csi-application.yml",
)
MANAGER = "nt548-gitops-bootstrap"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def identity(obj):
    return obj["kind"] + "/" + obj["metadata"]["name"]


def git_reader(root):
    # Worktree Windows có gitdir C:/... phải dùng Git Windows, không sửa file .git.
    binary = shutil.which("git.exe") if str(root).startswith("/mnt/") else None
    path = str(root)
    if binary:
        path = subprocess.check_output(["wslpath", "-w", path], text=True).strip()
    else:
        binary = shutil.which("git")
    require(binary, "Thiếu Git để đối chiếu main; chưa ghi cluster.")

    def read(*args, allow_missing=False):
        result = subprocess.run([binary, "-C", path, *args], capture_output=True, text=True, timeout=90)
        if allow_missing and result.returncode:
            return None
        require(result.returncode == 0, "Git không đọc được origin/main; kiểm đăng nhập/CA tại laptop, không tắt TLS.")
        return result.stdout.replace("\r\n", "\n")

    return read


def prepare(root, read_git, helper_sha):
    files = {}
    for name in SOURCE_FILES:
        path = root / name
        require(path.is_file() and not path.is_symlink(), "Thiếu source hoặc là symlink: " + name)
        files[name] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    chart = json.loads(files["gitops/platform/ebs-csi/chart-source.json"])
    require(chart.get("chart") == "aws-ebs-csi-driver" and chart.get("chart_version") == "2.68.1"
            and chart.get("repository") == "https://kubernetes-sigs.github.io/aws-ebs-csi-driver", "Sai contract chart CSI.")
    require(read_git("remote", "get-url", "origin").strip() in (REPO, HTTPS_REPO), "Sai repository origin; không dùng repo đồ án khác.")
    remote = read_git("ls-remote", "origin", "refs/heads/main").split()
    require(len(remote) == 2 and re.fullmatch(r"[a-f0-9]{40}", remote[0]) and remote[1] == "refs/heads/main", "Không xác định được remote main.")
    revision = remote[0]
    if read_git("cat-file", "-e", revision + "^{commit}", allow_missing=True) is None:
        read_git("fetch", "--no-tags", "origin", revision)
    missing = [name for name, content in files.items() if read_git("show", revision + ":" + name, allow_missing=True) != content]
    return {"manifests": [yaml.safe_load(files[name]) for name in BOOTSTRAP_FILES],
            "source_sha256": checksum({"files": files, "helper_sha256": helper_sha}),
            "helper_sha256": helper_sha, "source_revision": revision,
            "source_published": not missing, "unpublished_paths": missing}


def validate(bundle):
    require(set(bundle) == {"manifests", "source_sha256", "helper_sha256", "source_revision", "source_published", "unpublished_paths"}, "Bundle không đúng schema.")
    for name in ("source_sha256", "helper_sha256"):
        require(re.fullmatch(r"[a-f0-9]{64}", bundle[name] or ""), "Thiếu source/helper SHA.")
    require(re.fullmatch(r"[a-f0-9]{40}", bundle["source_revision"] or ""), "Thiếu Git revision.")
    require(type(bundle["source_published"]) is bool and bundle["source_published"] == (bundle["unpublished_paths"] == []), "Trạng thái publish không nhất quán.")
    docs = bundle["manifests"]
    expected = {f"{kind}/{prefix}{stem}" for stem in STEMS for kind, prefix in (("AppProject", "nt548-platform-"), ("Application", "platform-"))}
    require(len(docs) == 2 and {identity(x) for x in docs} == expected, "Chỉ bootstrap đúng Project/Application CSI.")
    for obj in docs:
        meta, spec = obj["metadata"], obj["spec"]
        require(obj["apiVersion"] == "argoproj.io/v1alpha1" and meta.get("namespace") == "argocd", "Sai API/namespace bootstrap.")
        require(meta.get("labels", {}).get("app.kubernetes.io/managed-by") == "nt548-bootstrap" and not meta.get("ownerReferences") and not meta.get("finalizers"), "Sai owner hoặc cascade finalizer bootstrap.")
        if obj["kind"] == "Application":
            require(not spec.get("syncPolicy", {}).get("automated") and "automated" not in spec.get("syncPolicy", {}), "Chỉ manual Sync.")
            require(spec["project"] == "nt548-" + meta["name"], "Application dùng sai Project.")
            sources = spec.get("sources", [spec.get("source")])
            require(all(x and x.get("repoURL") in (REPO, "https://kubernetes-sigs.github.io/aws-ebs-csi-driver") for x in sources), "Nguồn Application ngoài allowlist.")
            require(all(x.get("targetRevision") == ("2.68.1" if x.get("chart") else "main") for x in sources), "Application chưa pin đúng nguồn.")
            require(spec["destination"] == {"server": "https://kubernetes.default.svc", "namespace": "kube-system"}, "Sai cluster/namespace.")
    return docs


def kubectl(args, payload=None):
    result = subprocess.run(["/usr/bin/kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf", "--request-timeout=30s", *args],
                            input=json.dumps(payload) if payload is not None else None,
                            capture_output=True, text=True, timeout=45)
    require(result.returncode == 0, "kubectl thất bại tại " + " ".join(args[:3]) + "; chưa tự force/rollback. Đối soát objects và chạy Plan lại.")
    return result.stdout


def get_object(run, obj):
    raw = run(["-n", "argocd", "get", obj["kind"], obj["metadata"]["name"], "--ignore-not-found=true", "-o", "json"])
    return json.loads(raw) if raw.strip() else None


def owned(current):
    if current:
        meta = current["metadata"]
        require(meta.get("labels", {}).get("app.kubernetes.io/managed-by") == "nt548-bootstrap", "Không tiếp quản bootstrap object có owner khác: " + identity(current))
        require(not meta.get("ownerReferences") and not meta.get("finalizers") and not meta.get("annotations", {}).get("argocd.argoproj.io/tracking-id") and not meta.get("labels", {}).get("argocd.argoproj.io/instance"), "Bootstrap object đã có owner/finalizer khác.")
        if current["kind"] == "Application":
            policy = current.get("spec", {}).get("syncPolicy", {})
            allowed_dev_autosync = (meta.get("name") == "rag-api-dev" and meta.get("namespace") == "argocd"
                                    and policy.get("automated") == {"prune": True, "selfHeal": True}
                                    and policy.get("syncOptions") == ["FailOnSharedResource=true", "RespectIgnoreDifferences=true", "PruneLast=true"])
            require(("automated" not in policy or allowed_dev_autosync) and not current.get("operation"), "Application có auto-sync/operation đang chạy; cần đối soát trước.")


def state_hash(states):
    # Không dùng status/resourceVersion thay đổi liên tục của Argo trong hash Plan.
    return checksum([None if x is None else {"kind": x["kind"], "name": x["metadata"]["name"], "uid": x["metadata"].get("uid"), "spec": x["spec"], "owner": x["metadata"].get("labels", {}).get("app.kubernetes.io/managed-by")} for x in states])


def operate(action, bundle, run=kubectl, expected_source="", expected_state="", helper_sha=""):
    require(action in ("plan", "apply", "verify"), "Sai action bootstrap.")
    docs = validate(bundle)
    require(helper_sha == bundle["helper_sha256"], "Helper local/remote không cùng SHA; chuẩn bị source lại.")
    if action != "plan":
        require(bundle["source_published"], "Source chưa khớp origin/main; review/publish trước, không bootstrap từ file local đơn lẻ.")
    require(run(["get", "--raw=/readyz"]).strip() == "ok", "API chưa ready.")
    nodes = json.loads(run(["get", "nodes", "-o", "json"]))["items"]
    require({x["metadata"]["name"] for x in nodes} == {"control-plane", "worker-1", "worker-2"} and all(any(c["type"] == "Ready" and c["status"] == "True" for c in x["status"]["conditions"]) for x in nodes), "Cần đúng ba Node Ready.")
    crd = json.loads(run(["get", "crd", "appprojects.argoproj.io", "-o", "json"]))
    schema = next(x for x in crd["spec"]["versions"] if x["name"] == "v1alpha1")["schema"]["openAPIV3Schema"]["properties"]["spec"]["properties"]
    require(schema["clusterResourceWhitelist"]["items"]["properties"].get("name", {}).get("type") == "string", "AppProject CRD thiếu whitelist theo tên.")
    run(["-n", "argocd", "get", "secret", "repo-nt548-github", "-o", "name"])
    states = [get_object(run, x) for x in docs]
    for current in states:
        owned(current)
    if states[1] is None:
        existing = (("csidriver", "ebs.csi.aws.com"), ("storageclass", "nt548-ebs-gp3-retain"),
                    ("clusterrole", "ebs-external-attacher-role"), ("clusterrole", "ebs-csi-node-role"),
                    ("clusterrole", "ebs-external-provisioner-role"), ("clusterrole", "ebs-external-resizer-role"),
                    ("clusterrole", "ebs-external-snapshotter-role"), ("clusterrolebinding", "ebs-csi-attacher-binding"),
                    ("clusterrolebinding", "ebs-csi-node-getter-binding"), ("clusterrolebinding", "ebs-csi-provisioner-binding"),
                    ("clusterrolebinding", "ebs-csi-resizer-binding"), ("clusterrolebinding", "ebs-csi-snapshotter-binding"))
        for kind, name in existing:
            require(not run(["get", kind, name, "--ignore-not-found=true", "-o", "name"]).strip(),
                    "Đã có object CSI trước Application; dừng để đối chiếu owner.")
        for kind, name in (("serviceaccount", "ebs-csi-controller-sa"), ("serviceaccount", "ebs-csi-node-sa"),
                           ("deployment", "ebs-csi-controller"), ("daemonset", "ebs-csi-node"),
                           ("role", "ebs-csi-leases-role"), ("rolebinding", "ebs-csi-leases-rolebinding"),
                           ("poddisruptionbudget", "ebs-csi-controller")):
            require(not run(["-n", "kube-system", "get", kind, name, "--ignore-not-found=true", "-o", "name"]).strip(),
                    "Đã có object CSI trước Application; dừng để đối chiếu owner.")
    state_sha = state_hash(states)
    operations = [{"object": identity(desired), "operation": "CREATE" if actual is None else "NO_CHANGE" if actual["spec"] == desired["spec"] else "UPDATE"} for desired, actual in zip(docs, states)]
    report = {"status": "BOOTSTRAP_PLAN", "action": action, "changed": False,
              "source_sha256": bundle["source_sha256"], "cluster_state_sha256": state_sha,
              "source_revision": bundle["source_revision"], "source_published": bundle["source_published"],
              "unpublished_paths": bundle["unpublished_paths"], "operations": operations,
              "sync_requested": False, "token_created": False, "secret_value_read": False, "runtime_verified": False}
    if action == "verify":
        require(all(x["operation"] == "NO_CHANGE" for x in operations), "Bootstrap khác source hoặc thiếu object; chưa Verify.")
        return dict(report, status="BOOTSTRAP_VERIFIED")
    # Server dry-run kiểm CRD/schema/field ownership; không ghi objects thật.
    run(["apply", "--server-side", "--dry-run=server", "--field-manager=" + MANAGER, "-f", "-", "-o", "name"], {"apiVersion": "v1", "kind": "List", "items": docs})
    if action == "plan":
        return report
    require(expected_source == bundle["source_sha256"] and re.fullmatch(r"[a-f0-9]{64}", expected_source or ""), "Source đã đổi/thiếu SHA từ Plan; Plan lại.")
    require(expected_state == state_sha and re.fullmatch(r"[a-f0-9]{64}", expected_state or ""), "Cluster bootstrap đã đổi/thiếu state SHA; Plan lại.")
    applied, attempted = [], []
    try:
        for desired, before, step in zip(docs, states, operations):
            if step["operation"] == "NO_CHANGE":
                continue
            current = get_object(run, desired)
            owned(current)
            require(state_hash([current]) == state_hash([before]), "Object đổi sau Plan; dừng trước ghi.")
            document = copy.deepcopy(desired)
            attempted.append(identity(desired))
            if current is None:
                # Create thất bại nếu có object khác xuất hiện sau lần đọc owner.
                run(["create", "--field-manager=" + MANAGER, "-f", "-", "-o", "name"], document)
            else:
                document["metadata"]["resourceVersion"] = current["metadata"]["resourceVersion"]
                run(["apply", "--server-side", "--field-manager=" + MANAGER, "-f", "-", "-o", "name"], document)
            applied.append(identity(desired))
        for desired in docs:
            current = get_object(run, desired)
            owned(current)
            require(current is not None and current["spec"] == desired["spec"], "Object sau Apply chưa khớp source.")
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        # Không tự xóa project/app hoặc rollback quyền khi Apply đã đi được một phần.
        return dict(report, status="PARTIAL_APPLY_REVIEW_REQUIRED", changed=bool(attempted), applied_objects=applied, attempted_objects=attempted, message=str(error))
    return dict(report, status="BOOTSTRAP_APPLIED", changed=bool(applied), applied_objects=applied)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--expected-source-sha", default="")
    parser.add_argument("--expected-state-sha", default="")
    args = parser.parse_args()
    source = sys.orig_argv[2] if "-c" in sys.orig_argv[:2] else Path(__file__).read_text(encoding="utf-8")
    # WSL đọc text chuẩn hóa CRLF; nội dung truyền qua Ansible có thể giữ CRLF.
    helper_sha = hashlib.sha256(source.replace('\r\n', '\n').encode()).hexdigest()
    if args.prepare:
        root = Path(__file__).resolve().parents[4]
        report = prepare(root, git_reader(root), helper_sha)
    else:
        require(os.geteuid() == 0, "Remote helper phải chạy qua Ansible become trên control plane.")
        report = operate(args.action, json.load(sys.stdin), expected_source=args.expected_source_sha, expected_state=args.expected_state_sha, helper_sha=helper_sha)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report.get("status") == "PARTIAL_APPLY_REVIEW_REQUIRED" else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error), "changed": False}, ensure_ascii=False))
        sys.exit(1)
