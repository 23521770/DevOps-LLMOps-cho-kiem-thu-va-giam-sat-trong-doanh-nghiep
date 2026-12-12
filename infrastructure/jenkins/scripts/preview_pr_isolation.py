#!/usr/bin/env python3
"""Preview offline nền cách ly PR; không kết nối hay thay đổi cluster."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "gitops/platform/jenkins-pr/access"
BOOT = ROOT / "gitops/bootstrap"
NS = "jenkins-pr-ci"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate(objects, namespaces, project, application):
    by_kind = {obj.get("kind"): obj for obj in objects}
    require(len(objects) == 2 and set(by_kind) == {"ServiceAccount", "NetworkPolicy"},
            "Render phải có đúng ServiceAccount và NetworkPolicy")
    sa, net = by_kind["ServiceAccount"], by_kind["NetworkPolicy"]
    require(sa["metadata"] == {"name": "jenkins-pr-agent", "namespace": NS}
            and sa.get("automountServiceAccountToken") is False,
            "ServiceAccount sai danh tính hoặc tự mount token")
    dns = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
           "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}
    controller = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "jenkins"}},
                  "podSelector": {"matchLabels": {
                      "app.kubernetes.io/name": "jenkins",
                      "app.kubernetes.io/instance": "nt548-jenkins",
                      "app.kubernetes.io/component": "jenkins-controller"}}}
    expected = [
        {"to": [dns], "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}]},
        {"to": [controller], "ports": [{"protocol": "TCP", "port": 8080}]},
        {"to": [{"ipBlock": {"cidr": "10.50.0.15/32"}}],
         "ports": [{"protocol": "TCP", "port": 32080}]},
    ]
    require(net["metadata"] == {"name": "jenkins-pr-default-isolation", "namespace": NS}
            and net["spec"] == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"],
                                 "ingress": [], "egress": expected},
            "NetworkPolicy khác allowlist được review")
    selected = [n for n in namespaces if n and n.get("metadata", {}).get("name") == NS]
    require(len(selected) == 1 and selected[0].get("kind") == "Namespace",
            "Không có đúng một namespace CI")
    labels = selected[0]["metadata"]["labels"]
    require(labels.get("pod-security.kubernetes.io/enforce") == "restricted"
            and labels.get("pod-security.kubernetes.io/enforce-version") == "v1.36",
            "Namespace thiếu Pod Security restricted/version")
    spec = project["spec"]
    require(project["kind"] == "AppProject" and project["metadata"]["name"] == "nt548-jenkins-pr-access"
            and spec.get("clusterResourceWhitelist") == []
            and spec.get("namespaceResourceWhitelist") == [
                {"group": "", "kind": "ServiceAccount"},
                {"group": "networking.k8s.io", "kind": "NetworkPolicy"}]
            and spec.get("destinations") == [{"server": "https://kubernetes.default.svc", "namespace": NS}],
            "Phạm vi AppProject không đúng")
    a = application["spec"]
    require(application["kind"] == "Application"
            and application["metadata"]["name"] == "jenkins-pr-access"
            and a["project"] == "nt548-jenkins-pr-access"
            and a["source"]["targetRevision"] == "main"
            and a["source"]["path"] == "gitops/platform/jenkins-pr/access"
            and a["source"]["repoURL"] in spec["sourceRepos"]
            and a["destination"] == spec["destinations"][0]
            and a["syncPolicy"] == {"syncOptions": ["FailOnSharedResource=true"]},
            "Application phải đúng nguồn, namespace và Sync thủ công")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=["plan"], default="plan")
    parser.add_argument("--kubectl", default="kubectl")
    args = parser.parse_args()
    files = [BASE / "kustomization.yaml", BASE / "service-account.yaml",
             BASE / "network-policy.yaml", ROOT / "gitops/platform/namespaces/namespaces.yaml",
             BOOT / "jenkins-pr-project.yaml", BOOT / "jenkins-pr-application.yaml"]
    source = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    rendered = subprocess.run([args.kubectl, "kustomize", str(BASE)], check=True,
                              capture_output=True, text=True, encoding="utf-8")
    objects = list(yaml.safe_load_all(rendered.stdout))
    namespaces = list(yaml.safe_load_all(files[3].read_text(encoding="utf-8-sig")))
    project, application = (yaml.safe_load(p.read_text(encoding="utf-8-sig")) for p in files[4:])
    validate(objects, namespaces, project, application)
    print(json.dumps({"status": "PR_CI_ISOLATION_SOURCE_PLAN", "files_sha256": source,
                      "changed": False, "cluster_checked": False, "agent_created": False,
                      "network_enforcement_verified": False, "internet_access_configured": False},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
        print(f"[ERROR] Preview không đạt: {exc}", file=sys.stderr)
        sys.exit(1)