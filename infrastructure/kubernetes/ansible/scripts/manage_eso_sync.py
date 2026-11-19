"""Sync namespaces hoặc chart ESO qua Argo; không Sync binding/provider Secret."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import yaml
import manage_eso_bootstrap as boot


APPS = {"namespaces": "platform-namespaces", "eso": "platform-external-secrets", "eso-rbac": "platform-external-secrets"}
NAMESPACES = {"rag-dev": "dev", "rag-staging": "staging", "rag-production": "production", "external-secrets": "dev"}
CERT_ROLE = ("rbac.authorization.k8s.io", "ClusterRole", "", "nt548-eso-dev-cert-metadata")


def resource(obj):
    version = obj["apiVersion"]
    return {"group": version.split("/")[0] if "/" in version else "", "kind": obj["kind"],
            "namespace": obj["metadata"].get("namespace", ""), "name": obj["metadata"]["name"]}


def key(obj):
    return tuple(obj.get(field, "") for field in ("group", "kind", "namespace", "name"))


def prepare(root, artifact, bootstrap_sha, sync_sha):
    import preview_eso_chart as preview
    bundle = boot.prepare(root, boot.git_reader(root), bootstrap_sha)
    contract = json.loads((root / "gitops/platform/external-secrets/chart-source.json").read_text())
    # Preview chạy ngay trước bước này; chỉ chuyển danh tính object, bỏ mọi data Secret.
    rendered = artifact / "rendered-combined.yaml"
    boot.require(rendered.is_file() and not rendered.is_symlink(), "Thiếu render đã kiểm trên laptop.")
    chart = [obj for obj in yaml.safe_load_all(rendered.read_text()) if obj]
    preview.inspect_documents(chart, contract)
    namespaces = [obj for obj in yaml.safe_load_all((root / "gitops/platform/namespaces/namespaces.yaml").read_text()) if obj]
    return {"bootstrap": bundle, "resources": {"namespaces": [resource(obj) for obj in namespaces], "eso": [resource(obj) for obj in chart]}, "sync_helper_sha256": sync_sha}


def metadata(run, item):
    kind = item["kind"] + ("." + item["group"] if item["group"] else "")
    args = (["-n", item["namespace"]] if item["namespace"] else []) + ["get", kind, item["name"], "--ignore-not-found=true", "-o", "jsonpath-as-json={.metadata}"]
    text = run(args)
    if not text.strip():
        return None
    result = json.loads(text)
    boot.require(isinstance(result, list) and len(result) == 1 and isinstance(result[0], dict), "Metadata projection không đúng schema.")
    return result[0]


def check_owner(meta, item, app):
    if meta is None:
        return None
    token = app + ":" + item["group"] + "/" + item["kind"] + ":" + item["namespace"] + "/" + item["name"]
    annotation = meta.get("annotations", {}).get("argocd.argoproj.io/tracking-id")
    labels = meta.get("labels", {})
    label = labels.get("argocd.argoproj.io/instance", labels.get("app.kubernetes.io/instance"))
    tokens = {token}
    if key(item) == CERT_ROLE and app == "platform-external-secrets":
        # Argo điền destination namespace trong tracking ID của ClusterRole này.
        tokens.add(app + ":" + item["group"] + "/" + item["kind"] + ":external-secrets/" + item["name"])
    boot.require(annotation in tokens if annotation else label == app, "Resource có owner khác hoặc chưa có Argo tracking: " + item["kind"] + "/" + item["name"])
    return {"uid": meta["uid"], "tracking": annotation, "instance": label}


def read_app(run, desired):
    current = boot.get_object(run, desired)
    boot.require(current is not None and current["spec"] == desired["spec"], "Application khác source; Verify bootstrap trước.")
    meta = current["metadata"]
    boot.require(meta.get("labels", {}).get("app.kubernetes.io/managed-by") == "nt548-bootstrap" and not meta.get("ownerReferences") and not meta.get("finalizers"), "Sai owner/finalizer Application.")
    boot.require("automated" not in current["spec"].get("syncPolicy", {}), "Chỉ manual Sync.")
    errors = [x["type"] for x in current.get("status", {}).get("conditions", []) if x["type"].endswith("Error") or x["type"] == "RepeatedResourceWarning"]
    boot.require(not errors, "Argo comparison chưa đạt: " + ",".join(errors))
    return current


def revisions(app):
    sync = app.get("status", {}).get("sync", {})
    return sync.get("revisions", []) if "sources" in app["spec"] else [sync.get("revision")]


def healthy(app):
    status = app.get("status", {})
    return not app.get("operation") and status.get("sync", {}).get("status") == "Synced" and status.get("health", {}).get("status") == "Healthy"


def verify_namespace_bootstrap(docs, run):
    """Chỉ kiểm bootstrap namespace; không phụ thuộc identity của ESO."""
    boot.require(run(["get", "--raw=/readyz"]).strip() == "ok", "API chưa ready.")
    nodes = json.loads(run(["get", "nodes", "-o", "json"]))["items"]
    boot.require({x["metadata"]["name"] for x in nodes} == {"control-plane", "worker-1", "worker-2"} and all(any(c["type"] == "Ready" and c["status"] == "True" for c in x["status"]["conditions"]) for x in nodes), "Cần đúng ba Node Ready.")
    crd = json.loads(run(["get", "crd", "appprojects.argoproj.io", "-o", "json"]))
    schema = next(x for x in crd["spec"]["versions"] if x["name"] == "v1alpha1")["schema"]["openAPIV3Schema"]["properties"]["spec"]["properties"]
    boot.require(schema["clusterResourceWhitelist"]["items"]["properties"].get("name", {}).get("type") == "string", "AppProject CRD thiếu whitelist theo tên.")
    run(["-n", "argocd", "get", "secret", "repo-nt548-github", "-o", "name"])
    desired = [x for x in docs if boot.identity(x) in {"AppProject/nt548-platform-namespaces", "Application/platform-namespaces"}]
    boot.require(len(desired) == 2, "Thiếu bootstrap namespace.")
    states = [boot.get_object(run, x) for x in desired]
    for current, expected in zip(states, desired):
        boot.owned(current)
        boot.require(current is not None and current["spec"] == expected["spec"], "Bootstrap namespace khác source hoặc thiếu object.")
    return {"cluster_state_sha256": boot.state_hash(states)}


def can_i(args):
    result = subprocess.run(["/usr/bin/kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf", "auth", "can-i", *args, "--request-timeout=20s"], capture_output=True, text=True, timeout=30)
    boot.require(result.returncode in (0, 1) and result.stdout.strip() in ("yes", "no"), "Không kiểm được RBAC qua API.")
    return result.stdout.strip() == "yes"


def verify_runtime(component, resources, run, can):
    if component == "namespaces":
        for name, environment in NAMESPACES.items():
            obj = json.loads(run(["get", "namespace", name, "-o", "json"]))
            boot.require(obj.get("status", {}).get("phase") == "Active" and obj["metadata"].get("labels", {}).get("environment") == environment, "Namespace chưa Active/đúng environment: " + name)
        return {"active_namespaces": 4}
    deployments = [x for x in resources if x["kind"] == "Deployment"]
    boot.require({x["name"] for x in deployments} == {"nt548-eso-dev", "nt548-eso-dev-webhook", "nt548-eso-dev-cert-controller"}, "Sai ba Deployment ESO.")
    for item in deployments:
        obj = json.loads(run(["-n", "external-secrets", "get", "deployment", item["name"], "-o", "json"]))
        status = obj.get("status", {})
        boot.require(obj["spec"].get("replicas") == 1 and status.get("observedGeneration", 0) >= obj["metadata"]["generation"] and status.get("updatedReplicas", 0) == 1 and status.get("readyReplicas", 0) == 1 and status.get("availableReplicas", 0) == 1, "Deployment chưa rollout đủ: " + item["name"])
    crds = [x for x in resources if x["kind"] == "CustomResourceDefinition"]
    boot.require(len(crds) == 20, "Sai số CRD chart đã review.")
    for item in crds:
        obj = json.loads(run(["get", "crd", item["name"], "-o", "json"]))
        boot.require(any(x["type"] == "Established" and x["status"] == "True" for x in obj.get("status", {}).get("conditions", [])), "CRD chưa Established.")
    main = "--as=system:serviceaccount:external-secrets:nt548-eso-dev"
    cert = "--as=system:serviceaccount:external-secrets:nt548-eso-dev-cert-controller"
    checks = [
        (["get", "secrets", "-n", "rag-dev", main], True),
        (["get", "secrets", "-n", "rag-production", main], False),
        (["list", "secrets", "--all-namespaces", main], False),
        (["create", "serviceaccounts/eso-aws-reader", "--subresource=token", "-n", "rag-dev", main], False),
        (["get", "secrets/nt548-eso-dev-webhook", "-n", "external-secrets", cert], True),
        (["get", "secrets", "-n", "rag-dev", cert], False),
        (["list", "endpointslices.discovery.k8s.io", "--all-namespaces", cert], True),
        (["watch", "endpointslices.discovery.k8s.io", "--all-namespaces", cert], True),
        (["patch", "endpointslices.discovery.k8s.io", "--all-namespaces", cert], False),
        (["list", "secrets", "--all-namespaces", cert], False),
    ]
    for args, expected in checks:
        boot.require(can(args) == expected, "RBAC impersonation không đúng giới hạn dự kiến.")
    return {"ready_deployments": 3, "established_crds": 20, "rbac_impersonation_checks": len(checks), "sts_verified": False}


def operate(action, component, payload, run=boot.kubectl, can=can_i, expected_source="", expected_state="", sync_sha="", bootstrap_sha="", wait_seconds=300):
    boot.require(action in ("plan", "apply", "verify") and component in APPS, "Chỉ namespaces/eso/eso-rbac; không nhận Application tùy ý hoặc binding dev.")
    boot.require(0 <= wait_seconds <= 600, "Wait phải trong 0..600 giây.")
    boot.require(set(payload) == {"bootstrap", "resources", "sync_helper_sha256"}, "Sai sync bundle schema.")
    bundle = payload["bootstrap"]
    docs = boot.validate(bundle)
    boot.require(payload["sync_helper_sha256"] == sync_sha and bundle["helper_sha256"] == bootstrap_sha and bundle["source_published"], "Helper/source chưa khớp hoặc nguồn chưa publish.")
    app_name = APPS[component]
    desired = next(x for x in docs if x["kind"] == "Application" and x["metadata"]["name"] == app_name)
    app = read_app(run, desired)
    if action == "verify":
        deadline = time.monotonic() + wait_seconds
        while not healthy(app):
            phase = app.get("status", {}).get("operationState", {}).get("phase")
            boot.require(phase not in ("Failed", "Error"), "Argo Sync đã lỗi; không tự force/retry hoặc rollback.")
            boot.require(time.monotonic() < deadline, "Hết thời gian Verify; đối soát trạng thái, không tự gửi lại Sync.")
            time.sleep(5)
            app = read_app(run, desired)
    boot.require(not app.get("operation"), "Application đang có operation; không gửi Sync chồng.")
    bootstrap_report = (verify_namespace_bootstrap(docs, run) if component == "namespaces"
                        else boot.operate("verify", bundle, run=run, helper_sha=bootstrap_sha))
    wanted = [bundle["source_revision"]] if component == "namespaces" else ["2.15.0", bundle["source_revision"], bundle["source_revision"]]
    boot.require(revisions(app) == wanted, "Argo chưa compare đúng revision main; chờ refresh rồi Plan lại.")
    resources = payload["resources"]["eso" if component == "eso-rbac" else component]
    wanted_keys = {key(x) for x in resources}
    boot.require(len(resources) == (4 if component == "namespaces" else 38) and len(wanted_keys) == len(resources), "Sai/trùng số resource dự kiến.")
    if component == "namespaces":
        boot.require(wanted_keys == {("", "Namespace", "", name) for name in NAMESPACES}, "Không được Sync Namespace ngoài danh mục.")
    else:
        project = next(x for x in docs if x["kind"] == "AppProject" and x["metadata"]["name"] == "nt548-platform-external-secrets")
        cluster = {(x["group"], x["kind"], "", x["name"]) for x in project["spec"]["clusterResourceWhitelist"]}
        boot.require({x for x in wanted_keys if not x[2]} == cluster and all(x[2] in ("", "external-secrets", "rag-dev") for x in wanted_keys), "Resource ngoài Project ESO.")
        allowed_kinds = {(x["group"], x["kind"]) for x in project["spec"]["namespaceResourceWhitelist"]}
        boot.require(all(x[:2] in allowed_kinds for x in wanted_keys if x[2]), "Kind namespaced ngoài Project ESO.")
        boot.require(all(x[1] not in ("ExternalSecret", "SecretStore") for x in wanted_keys) and {x for x in wanted_keys if x[1] == "Secret"} == {("", "Secret", "external-secrets", "nt548-eso-dev-webhook")}, "Không Sync provider Secret/store/binding ở bước cài chart.")
        ns_app = read_app(run, next(x for x in docs if x["kind"] == "Application" and x["metadata"]["name"] == APPS["namespaces"]))
        boot.require(healthy(ns_app) and revisions(ns_app) == [bundle["source_revision"]], "Sync/Verify namespaces trước ESO.")
        verify_runtime("namespaces", [], run, can)
    actual = app.get("status", {}).get("resources", [])
    boot.require(len(actual) == len(resources) and {key(x) for x in actual} == wanted_keys, "Resource inventory Argo khác bản render đã review.")
    targets = [item for item in resources if key(item) == CERT_ROLE] if component == "eso-rbac" else resources
    if component == "eso-rbac":
        boot.require(len(targets) == 1, "Thiếu hoặc trùng ClusterRole cert đã review.")
    metas = [metadata(run, item) for item in targets]
    owners = [check_owner(meta, item, app_name) for meta, item in zip(metas, targets)]
    if component == "eso-rbac":
        boot.require(owners[0] is not None and bool(owners[0]["tracking"]), "ClusterRole cert cần tracking ID; không nhận object mới hoặc chỉ có label.")
        boot.require(bool(metas[0].get("resourceVersion")), "ClusterRole cert thiếu resourceVersion; không thể kiểm thay đổi sau Plan.")
        owners[0]["resourceVersion"] = metas[0]["resourceVersion"]
    source_sha = boot.checksum({"bootstrap_source": bundle["source_sha256"], "sync_helper": sync_sha, "component": component, "resources": targets})
    state_sha = boot.checksum({"bootstrap": bootstrap_report["cluster_state_sha256"], "application_uid": app["metadata"]["uid"], "revisions": wanted, "resource_owners": owners})
    report = {"action": action, "component": component, "application": app_name, "status": "WOULD_SYNC_APPLICATION", "source_sha256": source_sha,
              "cluster_state_sha256": state_sha, "source_revision": bundle["source_revision"], "resource_count": len(targets), "changed": False,
              "sync_requested": False, "prune": False, "force": False, "provider_secret_synced": False, "secret_value_read": False, "sts_verified": False}
    if action == "verify" or healthy(app):
        checks = verify_runtime(component, resources, run, can)
        return dict(report, status="SYNC_RUNTIME_VERIFIED", runtime_verified=True, **checks)
    sync = {"prune": False, "resources": targets, "syncOptions": desired["spec"]["syncPolicy"]["syncOptions"], "syncStrategy": {"apply": {}}}
    sync.update({"revision": wanted[0]} if component == "namespaces" else {"revisions": wanted})
    operation = {"initiatedBy": {"username": "nt548-operator", "automated": False}, "sync": sync}
    fresh = read_app(run, desired)
    boot.require(fresh["metadata"]["uid"] == app["metadata"]["uid"] and revisions(fresh) == wanted and not fresh.get("operation"), "Application đổi hoặc có operation trong lúc kiểm; Plan lại.")
    patch = [{"op": "test", "path": "/metadata/resourceVersion", "value": fresh["metadata"]["resourceVersion"]}, {"op": "add", "path": "/operation", "value": operation}]
    args = ["-n", "argocd", "patch", "application", app_name, "--type=json", "-p", json.dumps(patch), "-o", "name"]
    run(args + ["--dry-run=server"])
    if action == "plan":
        return report
    boot.require(expected_source == source_sha and expected_state == state_sha, "Source/state đã đổi hoặc thiếu hai SHA từ Plan; Plan lại.")
    try:
        run(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(report, status="SYNC_REQUEST_UNCERTAIN", changed=True, sync_requested=True, message="Có thể đã gửi operation; đọc Argo/Verify trước khi cân nhắc lại, không retry tự động.")
    return dict(report, status="SYNC_REQUESTED", changed=True, sync_requested=True, runtime_verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--component", choices=tuple(APPS), default="namespaces")
    parser.add_argument("--expected-source-sha", default="")
    parser.add_argument("--expected-state-sha", default="")
    parser.add_argument("--wait-seconds", type=int, default=300)
    parser.add_argument("--artifact-dir", type=Path, default=Path.home()/".local/share/nt548/eso-chart-preview")
    args = parser.parse_args()
    if "_sync_source_sha" in globals():
        sync_sha, bootstrap_sha = _sync_source_sha, _bootstrap_source_sha
    else:
        sync_sha = hashlib.sha256(Path(__file__).read_text().encode()).hexdigest()
        bootstrap_sha = hashlib.sha256(Path(boot.__file__).read_text().encode()).hexdigest()
    if args.prepare:
        result = prepare(Path(__file__).resolve().parents[4], args.artifact_dir, bootstrap_sha, sync_sha)
    else:
        boot.require(os.geteuid() == 0, "Helper remote phải chạy bằng Ansible become.")
        result = operate(args.action, args.component, json.load(sys.stdin), expected_source=args.expected_source_sha,
                         expected_state=args.expected_state_sha, sync_sha=sync_sha, bootstrap_sha=bootstrap_sha, wait_seconds=args.wait_seconds)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get("status") == "SYNC_REQUEST_UNCERTAIN" else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error), "changed": False}, ensure_ascii=False))
        sys.exit(1)
