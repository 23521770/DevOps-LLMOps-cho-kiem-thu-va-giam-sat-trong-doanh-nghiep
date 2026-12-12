#!/usr/bin/env python3
"""Preview admission cho Pod CI; server-dry-run không lưu resource."""
import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[3]
DIR = ROOT / "gitops/platform/jenkins-pr/admission"
BOOT = ROOT / "gitops/bootstrap"
NAME = "nt548-jenkins-pr-pod-guard"
REPO = "git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git"
spec = importlib.util.spec_from_file_location("audit", Path(__file__).with_name("audit_pr_agent_rbac.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

EXPRESSIONS = [
    "object.spec.serviceAccountName == 'jenkins-pr-agent'",
    "has(object.spec.automountServiceAccountToken) && object.spec.automountServiceAccountToken == false",
    "!has(object.spec.imagePullSecrets) || size(object.spec.imagePullSecrets) == 0",
    "!has(object.spec.volumes) || object.spec.volumes.all(v, has(v.emptyDir))",
    "!has(object.spec.ephemeralContainers) || size(object.spec.ephemeralContainers) == 0",
    "object.spec.containers.all(c, (!has(c.envFrom) || size(c.envFrom) == 0) && (!has(c.env) || c.env.all(e, !has(e.valueFrom))))",
    "!has(object.spec.initContainers) || object.spec.initContainers.all(c, (!has(c.envFrom) || size(c.envFrom) == 0) && (!has(c.env) || c.env.all(e, !has(e.valueFrom))))",
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(kustomization, policy, binding, project, app):
    require(kustomization == {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
            "resources": ["pod-guard.yaml", "pod-guard-binding.yaml"]}, "Kustomization admission sai")
    spec = policy["spec"]
    require(policy.get("apiVersion") == "admissionregistration.k8s.io/v1"
            and policy.get("kind") == "ValidatingAdmissionPolicy"
            and policy["metadata"]["name"] == NAME and spec["failurePolicy"] == "Fail"
            and set(spec) == {"failurePolicy", "matchConstraints", "validations"},
            "Policy sai loại, tên hoặc failurePolicy")
    require(spec["matchConstraints"] == {"resourceRules": [{"apiGroups": [""], "apiVersions": ["v1"],
            "operations": ["CREATE", "UPDATE"], "resources": ["pods", "pods/ephemeralcontainers"]}]},
            "Phạm vi admission sai")
    require([item["expression"] for item in spec["validations"]] == EXPRESSIONS
            and all(set(item) == {"expression", "message"} for item in spec["validations"]),
            "CEL khác nội dung được review")
    require(binding.get("apiVersion") == "admissionregistration.k8s.io/v1"
            and binding.get("kind") == "ValidatingAdmissionPolicyBinding"
            and binding["metadata"]["name"] == NAME
            and binding["spec"] == {"policyName": NAME, "validationActions": ["Deny"],
            "matchResources": {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "jenkins-pr-ci"}}}},
            "Binding phải chỉ Deny trong namespace CI")
    ps = project["spec"]
    require(project["kind"] == "AppProject" and project["metadata"]["name"] == "nt548-jenkins-pr-admission"
            and ps["clusterResourceWhitelist"] == [
                {"group": "admissionregistration.k8s.io", "kind": "ValidatingAdmissionPolicy"},
                {"group": "admissionregistration.k8s.io", "kind": "ValidatingAdmissionPolicyBinding"}]
            and ps["namespaceResourceWhitelist"] == []
            and ps["namespaceResourceBlacklist"] == [{"group": "*", "kind": "*"}]
            and ps["sourceRepos"] == [REPO]
            and project["metadata"]["namespace"] == "argocd"
            and ps["destinations"] == [{"server": "https://kubernetes.default.svc", "namespace": "jenkins-pr-ci"}],
            "Phạm vi AppProject admission sai")
    a = app["spec"]
    require(app["kind"] == "Application" and app["metadata"]["name"] == "jenkins-pr-admission"
            and a["project"] == "nt548-jenkins-pr-admission"
            and app["metadata"]["namespace"] == "argocd"
            and a["source"] == {"repoURL": REPO, "targetRevision": "main",
                                "path": "gitops/platform/jenkins-pr/admission"}
            and a["source"]["targetRevision"] == "main"
            and a["source"]["path"] == "gitops/platform/jenkins-pr/admission"
            and a["destination"] == ps["destinations"][0]
            and a["syncPolicy"] == {"syncOptions": ["FailOnSharedResource=true"]},
            "Application phải đúng source và Sync thủ công")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", choices=("plan", "server-dry-run"), required=True)
    p.add_argument("--host")
    p.add_argument("--host-alias")
    p.add_argument("--known-hosts", type=Path)
    args = p.parse_args()
    files = [DIR / "kustomization.yaml", DIR / "pod-guard.yaml", DIR / "pod-guard-binding.yaml",
             BOOT / "jenkins-pr-admission-project.yaml", BOOT / "jenkins-pr-admission-application.yaml"]
    raw = [path.read_bytes() for path in files]
    items = [yaml.safe_load(content) for content in raw]
    validate(*items)
    result = {"status": "PR_ADMISSION_SOURCE_PLAN", "changed": False,
              "files_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(data).hexdigest()
                               for path, data in zip(files, raw)},
              "server_dry_run": False, "cel_behavior_verified": False, "deployed": False}
    if args.action == "server-dry-run":
        if not all((args.host, args.host_alias, args.known_hosts)):
            raise ValueError("Server dry-run cần --host, --host-alias, --known-hosts")
        command = audit.ssh_command(args.host, args.host_alias, args.known_hosts)
        command += ["create", "--dry-run=server", "--validate=strict", "-f", "-", "-o", "name"]
        payload = b"\n---\n".join(raw[1:]) + b"\n"
        proc = subprocess.run(command, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=50)
        if proc.returncode:
            raise RuntimeError("Server dry-run thất bại: " + proc.stderr.decode(errors="replace")[:1200])
        names = proc.stdout.decode().splitlines()
        expected = {"validatingadmissionpolicy.admissionregistration.k8s.io/" + NAME,
                    "validatingadmissionpolicybinding.admissionregistration.k8s.io/" + NAME,
                    "appproject.argoproj.io/nt548-jenkins-pr-admission",
                    "application.argoproj.io/jenkins-pr-admission"}
        if set(names) != expected or proc.stderr.strip():
            raise RuntimeError("Server dry-run trả kết quả hoặc cảnh báo không mong đợi")
        result.update(status="PR_ADMISSION_SERVER_DRY_RUN_OK", server_dry_run=True)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, RuntimeError, yaml.YAMLError, subprocess.TimeoutExpired) as exc:
        print(f"[ERROR] Preview admission không đạt: {exc}", file=sys.stderr)
        sys.exit(1)