"""Plan/Apply/Verify AppProject và Application cho observability; không Sync workload."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as common

REPO = common.REPO
FILES = (
    "gitops/bootstrap/observability-project.yaml",
    "gitops/bootstrap/observability-application.yaml",
    "gitops/platform/observability/kustomization.yaml",
    "gitops/platform/observability/namespace.yaml",
    "gitops/platform/observability/prometheus.yaml",
    "gitops/platform/observability/node-exporter.yaml",
    "gitops/platform/observability/phoenix.yaml",
    "gitops/platform/observability/grafana.yaml",
    "gitops/platform/observability/network-policy.yaml",
    "infrastructure/kubernetes/ansible/scripts/manage_observability_bootstrap.py",
    "infrastructure/kubernetes/ansible/playbooks/90-bootstrap-observability.yml",
)


def prepare(root, helper_sha):
    git = common.git_reader(root)
    common.require(git("remote", "get-url", "origin").strip() in (REPO, common.HTTPS_REPO), "Sai repo Git.")
    remote = git("ls-remote", "origin", "refs/heads/main").split()
    common.require(len(remote) == 2 and re.fullmatch(r"[a-f0-9]{40}", remote[0]), "Không đọc được origin/main.")
    revision = remote[0]
    if git("cat-file", "-e", revision + "^{commit}", allow_missing=True) is None:
        git("fetch", "--no-tags", "origin", revision)
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), "Thiếu source: " + name)
        files[name] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    docs = [yaml.safe_load(files[FILES[0]]), yaml.safe_load(files[FILES[1]])]
    validate(docs)
    missing = [name for name, value in files.items() if git("show", revision + ":" + name, allow_missing=True) != value]
    return {"docs": docs, "revision": revision, "published": not missing, "missing": missing,
            "helper_sha": helper_sha, "source_sha": common.checksum({"files": files, "helper_sha": helper_sha})}


def validate(docs):
    common.require(len(docs) == 2, "Cần đúng Project và Application.")
    common.require({common.identity(x) for x in docs} == {"AppProject/nt548-platform-observability", "Application/platform-observability"}, "Sai bootstrap objects.")
    project, app = docs
    for obj in docs:
        meta = obj.get("metadata", {})
        common.require(obj.get("apiVersion") == "argoproj.io/v1alpha1" and meta.get("namespace") == "argocd", "Sai API/namespace bootstrap.")
        common.require(meta.get("labels", {}).get("app.kubernetes.io/managed-by") == "nt548-bootstrap" and not meta.get("ownerReferences") and not meta.get("finalizers"), "Sai owner bootstrap.")
    spec = project["spec"]
    common.require(spec["sourceRepos"] == [REPO] and spec["destinations"] == [{"server": "https://kubernetes.default.svc", "namespace": "observability"}], "Project ngoài phạm vi.")
    common.require(spec["clusterResourceWhitelist"] == [{"group": "", "kind": "Namespace"}], "Whitelist cluster sai.")
    common.require(app["spec"]["project"] == "nt548-platform-observability" and app["spec"]["destination"] == {"server": "https://kubernetes.default.svc", "namespace": "observability"}, "Application sai destination.")
    source = app["spec"]["source"]
    common.require(source == {"repoURL": REPO, "targetRevision": "main", "path": "gitops/platform/observability"}, "Application sai Git source.")
    common.require(app["spec"]["syncPolicy"] == {"syncOptions": ["FailOnSharedResource=true"]}, "Application không được tự Sync.")
    return docs


def state_hash(states):
    return common.checksum([None if x is None else {"kind": x["kind"], "name": x["metadata"]["name"], "uid": x["metadata"].get("uid"), "spec": x["spec"], "owner": x["metadata"].get("labels", {}).get("app.kubernetes.io/managed-by")} for x in states])


def get_object(run, obj):
    raw = run(["-n", "argocd", "get", obj["kind"], obj["metadata"]["name"], "--ignore-not-found=true", "-o", "json"])
    return json.loads(raw) if raw.strip() else None


def operate(action, bundle, run=common.kubectl, helper_sha="", expected_source="", expected_state=""):
    common.require(action in ("plan", "apply", "verify"), "Sai action.")
    docs = validate(bundle["docs"])
    common.require(bundle["helper_sha"] == helper_sha and re.fullmatch(r"[a-f0-9]{64}", bundle["source_sha"]), "Helper/source hash sai.")
    if action != "plan":
        common.require(bundle["published"], "Source observability chưa lên origin/main.")
    common.require(run(["get", "--raw=/readyz"]).strip() == "ok", "Kubernetes API chưa ready.")
    nodes = json.loads(run(["get", "nodes", "-o", "json"]))["items"]
    common.require({x["metadata"]["name"] for x in nodes} == {"control-plane", "worker-1", "worker-2"} and all(any(c["type"] == "Ready" and c["status"] == "True" for c in x["status"]["conditions"]) for x in nodes), "Cần ba node Ready.")
    run(["-n", "argocd", "get", "secret", "repo-nt548-github", "-o", "name"])
    states = [get_object(run, obj) for obj in docs]
    for current in states:
        common.owned(current)
    current_sha = state_hash(states)
    operations = [{"object": common.identity(desired), "operation": "CREATE" if current is None else "NO_CHANGE" if current["spec"] == desired["spec"] else "UPDATE"} for desired, current in zip(docs, states)]
    result = {"status": "OBSERVABILITY_BOOTSTRAP_PLAN", "changed": False, "source_sha256": bundle["source_sha"], "cluster_state_sha256": current_sha, "source_revision": bundle["revision"], "source_published": bundle["published"], "unpublished_paths": bundle["missing"], "operations": operations, "sync_requested": False}
    if action == "verify":
        common.require(all(x["operation"] == "NO_CHANGE" for x in operations), "Bootstrap chưa khớp source.")
        return dict(result, status="OBSERVABILITY_BOOTSTRAP_VERIFIED")
    run(["apply", "--server-side", "--dry-run=server", "--field-manager=nt548-gitops-bootstrap", "-f", "-", "-o", "name"], {"apiVersion": "v1", "kind": "List", "items": docs})
    if action == "plan":
        return result
    common.require(expected_source == bundle["source_sha"] and expected_state == current_sha and re.fullmatch(r"[a-f0-9]{64}", expected_source or "") and re.fullmatch(r"[a-f0-9]{64}", expected_state or ""), "Plan source/state đã đổi; Plan lại.")
    applied = []
    for desired, before, step in zip(docs, states, operations):
        if step["operation"] == "NO_CHANGE":
            continue
        current = get_object(run, desired)
        common.owned(current)
        common.require(state_hash([current]) == state_hash([before]), "Object đổi sau Plan; dừng.")
        obj = copy.deepcopy(desired)
        if current is None:
            run(["create", "--field-manager=nt548-gitops-bootstrap", "-f", "-", "-o", "name"], obj)
        else:
            obj["metadata"]["resourceVersion"] = current["metadata"]["resourceVersion"]
            run(["apply", "--server-side", "--field-manager=nt548-gitops-bootstrap", "-f", "-", "-o", "name"], obj)
        applied.append(common.identity(desired))
    return dict(result, status="OBSERVABILITY_BOOTSTRAP_APPLIED", changed=bool(applied), applied_objects=applied)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--expected-source-sha", default="")
    parser.add_argument("--expected-state-sha", default="")
    args = parser.parse_args()
    helper_sha = globals().get("_observability_source_sha") or hashlib.sha256(Path(__file__).read_text(encoding="utf-8").replace("\r\n", "\n").encode()).hexdigest()
    if args.prepare:
        result = prepare(Path(__file__).resolve().parents[4], helper_sha)
    else:
        common.require(os.geteuid() == 0, "Cần chạy trên control plane qua Ansible become.")
        result = operate(args.action, json.load(sys.stdin), helper_sha=helper_sha, expected_source=args.expected_source_sha, expected_state=args.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("status") != "PARTIAL_APPLY_REVIEW_REQUIRED" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error), "changed": False}, ensure_ascii=False))
        sys.exit(1)
