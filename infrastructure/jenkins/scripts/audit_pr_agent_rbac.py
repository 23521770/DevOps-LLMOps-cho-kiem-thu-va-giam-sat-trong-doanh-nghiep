#!/usr/bin/env python3
"""Kiểm tra RBAC namespace CI dự kiến qua SSH; chỉ đọc."""
import argparse
import concurrent.futures
import ipaddress
import json
import subprocess
import sys
from pathlib import Path

NS = "jenkins-pr-ci"
AGENT = "system:serviceaccount:jenkins-pr-ci:jenkins-pr-agent"
OTHER = "system:serviceaccount:nt548-untrusted-check:probe"
CONTROLLER = "system:serviceaccount:jenkins:nt548-jenkins"
CHECKS = (
    ("agent_get_pods", AGENT, "get", "pods", False),
    ("agent_list_pods", AGENT, "list", "pods", False),
    ("agent_watch_pods", AGENT, "watch", "pods", False),
    ("agent_create_pods", AGENT, "create", "pods", False),
    ("agent_get_secrets", AGENT, "get", "secrets", False),
    ("agent_exec_pods", AGENT, "create", "pods/exec", False),
    ("other_get_pods", OTHER, "get", "pods", False),
    ("other_list_pods", OTHER, "list", "pods", False),
    ("controller_create_pods", CONTROLLER, "create", "pods", None),
)


def ssh_command(host, alias, known_hosts):
    ipaddress.IPv4Address(host)
    ipaddress.IPv4Address(alias)
    if not known_hosts.is_file() or known_hosts.is_symlink():
        raise ValueError("known_hosts phải là file thường")
    return ["ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12",
            "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlgorithms=ssh-ed25519",
            "-o", "GlobalKnownHostsFile=/dev/null", "-o", "HostKeyAlias=" + alias,
            "-o", "UserKnownHostsFile=" + str(known_hosts), "ubuntu@" + host,
            "sudo", "-n", "kubectl", "--kubeconfig=/etc/kubernetes/admin.conf"]


def one(prefix, check):
    label, principal, verb, resource, expected = check
    subject_ns = principal.split(":")[2]
    args = prefix + ["auth", "can-i", verb, resource, "-n", NS, "--as=" + principal,
                     "--as-group=system:serviceaccounts",
                     "--as-group=system:serviceaccounts:" + subject_ns,
                     "--as-group=system:authenticated"]
    p = subprocess.run(args, text=True, encoding="utf-8", errors="replace",
                       capture_output=True, timeout=35)
    if p.returncode not in (0, 1) or p.stdout.strip() not in ("yes", "no") or p.stderr.strip():
        raise RuntimeError("Không đọc được quyền " + label + ": " + p.stderr.strip()[:300])
    allowed = p.stdout.strip() == "yes"
    if (p.returncode == 0) != allowed:
        raise RuntimeError("Kết quả RBAC không nhất quán: " + label)
    return label, allowed, expected


def evaluate(rows):
    result = {label: allowed for label, allowed, _ in rows}
    if len(rows) != len(CHECKS) or set(result) != {x[0] for x in CHECKS}:
        raise ValueError("Thiếu hoặc trùng bài kiểm RBAC")
    unexpected = [label for label, allowed, expected in rows if expected is False and allowed]
    return {"status": "PR_AGENT_RBAC_READ_ONLY_PASS" if not unexpected else "PR_AGENT_RBAC_DENIED",
            "checks": result, "unexpected_allowed": unexpected, "changed": False,
            "namespace_exists_verified": False, "admission_verified": False,
            "network_policy_verified": False, "all_users_audited": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", required=True)
    p.add_argument("--host-alias", required=True)
    p.add_argument("--known-hosts", required=True, type=Path)
    args = p.parse_args()
    prefix = ssh_command(args.host, args.host_alias, args.known_hosts)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda check: one(prefix, check), CHECKS))
    result = evaluate(rows)
    print(json.dumps(result))
    return 0 if result["status"] == "PR_AGENT_RBAC_READ_ONLY_PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"[ERROR] Không hoàn thành audit RBAC: {exc}", file=sys.stderr)
        sys.exit(2)