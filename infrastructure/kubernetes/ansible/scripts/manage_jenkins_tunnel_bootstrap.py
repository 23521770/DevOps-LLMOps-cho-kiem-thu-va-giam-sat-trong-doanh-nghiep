"""Plan/Apply/Verify AppProject và Application Cloudflare Tunnel; không Sync."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

import yaml
import manage_ebs_csi_bootstrap as common

NAMESPACE = "jenkins"
CLUSTER_UID = "c1c0d4ed-b339-4705-acbc-cbc2993a07c6"
SCRIPT = "infrastructure/kubernetes/ansible/scripts/"
PLAYBOOK = "infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml"
TEST = "infrastructure/kubernetes/tests/test_jenkins_tunnel_bootstrap.py"
COMMON_FILES = (
    SCRIPT + "manage_jenkins_tunnel_bootstrap.py",
    SCRIPT + "manage_ebs_csi_bootstrap.py",
    PLAYBOOK,
    TEST,
)


class Tunnel(NamedTuple):
    application: str
    description: str
    secret: str
    ca_configmap: str
    certificates: tuple

    @property
    def project(self):
        return "nt548-" + self.application

    @property
    def platform_path(self):
        return "gitops/platform/" + self.application

    @property
    def bootstrap_files(self):
        prefix = "gitops/bootstrap/" + self.application
        return (prefix + "-project.yaml", prefix + "-application.yaml")

    @property
    def files(self):
        platform_files = ("deployment.yaml", "kustomization.yaml", *self.certificates)
        return self.bootstrap_files + tuple(self.platform_path + "/" + name for name in platform_files) + COMMON_FILES


TUNNELS = {
    "webhook": Tunnel(
        "jenkins-webhook-tunnel",
        "Connector Cloudflare Tunnel chi danh cho webhook Jenkins",
        "jenkins-webhook-tunnel-token",
        "jenkins-webhook-origin-ca",
        ("jenkins-origin-ca.crt",),
    ),
    "admin-ui": Tunnel(
        "admin-ui-tunnel",
        "Connector Cloudflare cho giao diện quản trị Jenkins và Argo CD",
        "nt548-admin-ui-tunnel-token",
        "admin-ui-origin-ca",
        ("jenkins-origin-ca.crt", "argocd-origin-ca.crt"),
    ),
}


def digest(value):
    return hashlib.sha256(value.replace("\r\n", "\n").encode()).hexdigest()


def prepare(root, helper_sha, common_sha, target="webhook"):
    tunnel = TUNNELS[target]
    git = common.git_reader(root)
    common.require(git("remote", "get-url", "origin").strip() in (common.REPO, common.HTTPS_REPO), "Sai repo Git.")
    remote = git("ls-remote", "origin", "refs/heads/main").split()
    common.require(len(remote) == 2 and re.fullmatch(r"[a-f0-9]{40}", remote[0]) and remote[1] == "refs/heads/main", "Không đọc được origin/main.")
    revision = remote[0]
    if git("cat-file", "-e", revision + "^{commit}", allow_missing=True) is None:
        git("fetch", "--no-tags", "origin", revision)
    files = {}
    for name in tunnel.files:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), "Thiếu source hoặc symlink: " + name)
        files[name] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    common.require(digest(files[SCRIPT + "manage_jenkins_tunnel_bootstrap.py"]) == helper_sha, "Helper local sai SHA.")
    common.require(digest(files[SCRIPT + "manage_ebs_csi_bootstrap.py"]) == common_sha, "Helper chung local sai SHA.")
    missing = [name for name, content in files.items() if git("show", revision + ":" + name, allow_missing=True) != content]
    return {
        "docs": [yaml.safe_load(files[name]) for name in tunnel.bootstrap_files],
        "files": files,
        "revision": revision,
        "published": not missing,
        "missing": missing,
        "helper_sha": helper_sha,
        "common_sha": common_sha,
        "source_sha": common.checksum({"files": files, "helper_sha": helper_sha, "common_sha": common_sha}),
    }


def validate(bundle, helper_sha, common_sha, tunnel):
    common.require(set(bundle) == {"docs", "files", "revision", "published", "missing", "helper_sha", "common_sha", "source_sha"}, "Bundle sai schema.")
    common.require(bundle["helper_sha"] == helper_sha and bundle["common_sha"] == common_sha, "Helper khác SHA.")
    common.require(all(re.fullmatch(r"[a-f0-9]{64}", value or "") for value in (helper_sha, common_sha, bundle["source_sha"])), "Hash source sai.")
    files = bundle["files"]
    common.require(set(files) == set(tunnel.files) and bundle["source_sha"] == common.checksum({"files": files, "helper_sha": helper_sha, "common_sha": common_sha}), "Bundle source bị đổi.")
    common.require(re.fullmatch(r"[a-f0-9]{40}", bundle["revision"] or "") and type(bundle["published"]) is bool
                   and isinstance(bundle["missing"], list) and all(name in tunnel.files for name in bundle["missing"])
                   and len(set(bundle["missing"])) == len(bundle["missing"])
                   and bundle["published"] == (bundle["missing"] == []), "Revision/publish không nhất quán.")
    common.require([yaml.safe_load(files[name]) for name in tunnel.bootstrap_files] == bundle["docs"], "Manifest trong bundle không khớp file.")
    project, app = bundle["docs"]
    common.require([common.identity(project), common.identity(app)] == ["AppProject/" + tunnel.project, "Application/" + tunnel.application], "Sai hai object bootstrap.")
    for obj in (project, app):
        metadata = obj["metadata"]
        common.require(obj["apiVersion"] == "argoproj.io/v1alpha1" and metadata.get("namespace") == "argocd", "Sai API hoặc namespace.")
        common.require(metadata.get("labels", {}).get("app.kubernetes.io/managed-by") == "nt548-bootstrap" and not metadata.get("ownerReferences") and not metadata.get("finalizers"), "Sai owner/finalizer.")
    repo = common.REPO
    destination = {"server": "https://kubernetes.default.svc", "namespace": NAMESPACE}
    project_spec = {
        "description": tunnel.description,
        "sourceRepos": [repo],
        "destinations": [destination],
        "clusterResourceWhitelist": [],
        "namespaceResourceWhitelist": [{"group": "", "kind": "ConfigMap"}, {"group": "apps", "kind": "Deployment"}],
    }
    app_spec = {
        "project": tunnel.project,
        "source": {"repoURL": repo, "targetRevision": "main", "path": tunnel.platform_path},
        "destination": destination,
        "syncPolicy": {"syncOptions": ["FailOnSharedResource=true"]},
    }
    common.require(project["spec"] == project_spec, "AppProject mở rộng ngoài ConfigMap/Deployment trong jenkins.")
    common.require(app["spec"] == app_spec, "Application phải theo main, đúng path/namespace và Sync thủ công.")
    return bundle["docs"]


def prerequisites(run, tunnel):
    common.require(run(["get", "--raw=/readyz"]).strip() == "ok", "Kubernetes API chưa sẵn sàng.")
    ns = json.loads(run(["get", "namespace", "kube-system", "-o", "json"]))
    common.require(ns["metadata"].get("uid") == CLUSTER_UID, "Sai cluster Sydney.")
    nodes = json.loads(run(["get", "nodes", "-o", "json"]))["items"]
    expected = {"control-plane", "worker-1", "worker-2"}
    common.require({node["metadata"]["name"] for node in nodes} == expected and all(
        any(condition["type"] == "Ready" and condition["status"] == "True" for condition in node["status"]["conditions"])
        for node in nodes), "Cần đúng ba node Ready.")
    common.require(run(["get", "namespace", NAMESPACE, "-o", "name"]).strip() == "namespace/" + NAMESPACE, "Namespace jenkins chưa có.")
    run(["-n", "argocd", "get", "secret", "repo-nt548-github", "-o", "name"])
    run(["-n", NAMESPACE, "get", "secret", tunnel.secret, "-o", "name"])
    crd = json.loads(run(["get", "crd", "appprojects.argoproj.io", "-o", "json"]))
    schema = next(item for item in crd["spec"]["versions"] if item["name"] == "v1alpha1")["schema"]["openAPIV3Schema"]["properties"]["spec"]["properties"]
    common.require(schema["namespaceResourceWhitelist"]["items"]["properties"]["kind"].get("type") == "string", "Argo CRD thiếu namespace whitelist.")


def operate(action, bundle, helper_sha, common_sha, run=common.kubectl, expected_source="", expected_state="", target="webhook"):
    common.require(action in ("plan", "apply", "verify"), "Sai action.")
    tunnel = TUNNELS[target]
    docs = validate(bundle, helper_sha, common_sha, tunnel)
    if action != "plan":
        common.require(bundle["published"], "Source chưa khớp origin/main; chưa Apply/Verify.")
    prerequisites(run, tunnel)
    states = [common.get_object(run, obj) for obj in docs]
    for state in states:
        common.owned(state)
    if states[1] is None:
        for kind in ("deployment", "serviceaccount", "role", "rolebinding", "networkpolicy"):
            common.require(not run(["-n", NAMESPACE, "get", kind, tunnel.application, "--ignore-not-found=true", "-o", "name"]).strip(), "Connector object đã có trước Application; đối soát owner.")
        configs = run(["-n", NAMESPACE, "get", "configmap", "-o", "name"]).splitlines()
        common.require(not any(line.startswith(f"configmap/{tunnel.ca_configmap}-") or line == f"configmap/{tunnel.ca_configmap}" for line in configs), "ConfigMap CA connector đã có trước Application; đối soát owner.")
    state_sha = common.state_hash(states)
    operations = [{"object": common.identity(desired), "operation": "CREATE" if current is None else "NO_CHANGE" if current["spec"] == desired["spec"] else "UPDATE"} for desired, current in zip(docs, states)]
    result = {
        "status": "JENKINS_TUNNEL_BOOTSTRAP_PLAN",
        "changed": False,
        "source_sha256": bundle["source_sha"],
        "cluster_state_sha256": state_sha,
        "source_revision": bundle["revision"],
        "source_published": bundle["published"],
        "unpublished_paths": bundle["missing"],
        "operations": operations,
        "sync_requested": False,
        "secret_value_read": False,
        "bedrock_called": False,
    }
    if action == "verify":
        common.require(all(item["operation"] == "NO_CHANGE" for item in operations), "Bootstrap khác source hoặc thiếu object.")
        return dict(result, status="JENKINS_TUNNEL_BOOTSTRAP_VERIFIED")
    run(["apply", "--server-side", "--dry-run=server", "--field-manager=nt548-gitops-bootstrap", "-f", "-", "-o", "name"], {"apiVersion": "v1", "kind": "List", "items": docs})
    if action == "plan":
        return result
    common.require(expected_source == bundle["source_sha"] and expected_state == state_sha and all(re.fullmatch(r"[a-f0-9]{64}", value or "") for value in (expected_source, expected_state)), "Source/state khác Plan; lập Plan mới.")
    attempted, applied = [], []
    try:
        for desired, before, step in zip(docs, states, operations):
            if step["operation"] == "NO_CHANGE":
                continue
            current = common.get_object(run, desired)
            common.owned(current)
            common.require(common.state_hash([current]) == common.state_hash([before]), "Object đổi sau Plan; dừng.")
            payload = copy.deepcopy(desired)
            attempted.append(common.identity(desired))
            if current is None:
                run(["create", "--field-manager=nt548-gitops-bootstrap", "-f", "-", "-o", "name"], payload)
            else:
                payload["metadata"]["resourceVersion"] = current["metadata"]["resourceVersion"]
                run(["apply", "--server-side", "--field-manager=nt548-gitops-bootstrap", "-f", "-", "-o", "name"], payload)
            applied.append(common.identity(desired))
        for desired in docs:
            current = common.get_object(run, desired)
            common.owned(current)
            common.require(current is not None and current["spec"] == desired["spec"], "Apply chưa khớp source; đối soát.")
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        return dict(result, status="PARTIAL_APPLY_REVIEW_REQUIRED", changed=bool(attempted), attempted=attempted, applied=applied, message=str(error))
    return dict(result, status="JENKINS_TUNNEL_BOOTSTRAP_APPLIED", changed=bool(applied), applied=applied)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--target", choices=TUNNELS, default="webhook")
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--expected-source-sha", default="")
    parser.add_argument("--expected-state-sha", default="")
    args = parser.parse_args()
    helper_sha = globals().get("_tunnel_helper_sha") or digest(Path(__file__).read_text(encoding="utf-8"))
    common_sha = globals().get("_common_helper_sha") or digest(Path(common.__file__).read_text(encoding="utf-8"))
    try:
        if args.prepare:
            result = prepare(Path(__file__).resolve().parents[4], helper_sha, common_sha, target=args.target)
        else:
            common.require(os.geteuid() == 0, "Remote helper cần Ansible become trên control plane.")
            result = operate(args.action, json.load(sys.stdin), helper_sha, common_sha,
                             expected_source=args.expected_source_sha, expected_state=args.expected_state_sha, target=args.target)
        print(json.dumps(result, ensure_ascii=False))
        return int(result.get("status") == "PARTIAL_APPLY_REVIEW_REQUIRED")
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error), "changed": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
