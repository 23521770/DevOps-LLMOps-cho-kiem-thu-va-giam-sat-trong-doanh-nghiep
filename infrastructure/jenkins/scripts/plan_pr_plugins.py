#!/usr/bin/env python3
"""Plan dependency plugin Jenkins bằng Plugin Manager, không tải/cài plugin."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PINNED = ("kubernetes:4560.vc25b_83890c34",
          "github-branch-source:1989.v8b_98b_d4859b_7")
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
SHA = re.compile(r"[a-f0-9]{64}")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def lock_plugins(lock, proposed=()):
    entries = lock.get("plugins")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 300:
        raise ValueError("Lock không có danh sách plugin hợp lệ")
    plugins = []
    names = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Mục plugin sai định dạng")
        name, version, sha = (entry.get(key, "") for key in ("name", "version", "sha256"))
        if not all(isinstance(v, str) for v in (name, version, sha)) or not NAME.fullmatch(name) or not VERSION.fullmatch(version) or not SHA.fullmatch(sha) or name in names:
            raise ValueError("Plugin trong lock trùng hoặc sai tên/version/SHA")
        names.add(name)
        plugins.append(f"{name}:{version}")
    if {"kubernetes", "github-branch-source"} & names:
        raise ValueError("Lock đã có plugin mục tiêu; cần review lại trước khi plan")
    changed = set()
    for proposal in proposed:
        name, sep, version = proposal.partition(":")
        if not sep or not NAME.fullmatch(name) or not VERSION.fullmatch(version) or name in changed or name in ("kubernetes", "github-branch-source"):
            raise ValueError("Đề xuất version không hợp lệ hoặc trùng")
        changed.add(name)
        replacement = f"{name}:{version}"
        for index, item in enumerate(plugins):
            if item.split(":", 1)[0] == name:
                plugins[index] = replacement
                break
        else:
            plugins.append(replacement)
    return plugins + list(PINNED)


def plan(java, manager, manager_sha, war, war_sha, lock_file, truststore=None, proposed=()):
    for path, expected in ((manager, manager_sha), (war, war_sha)):
        if not SHA.fullmatch(expected) or digest(path) != expected:
            raise ValueError("SHA-256 WAR hoặc Plugin Manager không khớp")
    plugins = lock_plugins(json.loads(lock_file.read_text(encoding="utf-8-sig")), proposed)
    if truststore is not None and not truststore.is_file():
        raise ValueError("Truststore không tồn tại")
    with tempfile.TemporaryDirectory(prefix="nt548-plugin-plan-") as tmp:
        args = [str(java), f"-Duser.home={tmp}"]
        if truststore:
            args.append(f"-Djavax.net.ssl.trustStore={truststore}")
        args += ["-jar", str(manager), "--war", str(war), "--plugin-download-directory", tmp,
                 "--latest", "false", "--no-download", "--list", "--plugins", *plugins]
        env = os.environ.copy()
        env.pop("JAVA_TOOL_OPTIONS", None)
        env.pop("_JAVA_OPTIONS", None)
        env.pop("JDK_JAVA_OPTIONS", None)
        for key in ("JENKINS_UC", "JENKINS_UC_EXPERIMENTAL", "JENKINS_UC_DOWNLOAD", "JENKINS_PLUGIN_INFO", "JENKINS_INCREMENTALS_REPO_MIRROR"):
            env.pop(key, None)
        proc = subprocess.run(args, text=True, encoding="utf-8", errors="replace",
                              capture_output=True, timeout=180, env=env)
        output = proc.stdout + "\n" + proc.stderr
    relevant = [line.strip() for line in output.splitlines()
                if "depends on " in line or "SECURITY-" in line or
                "Unable to retrieve JSON" in line or "Error getting update center" in line]
    return {"status": "PLUGIN_DEPENDENCIES_RESOLVED" if proc.returncode == 0 else "PLUGIN_PLAN_BLOCKED",
            "manager_sha256": manager_sha, "war_sha256": war_sha,
            "lock_sha256": digest(lock_file), "pinned_plugins": list(PINNED),
            "proposed_versions": list(proposed), "proposal_only_not_a_lock": True,
            "exit_code": proc.returncode, "notices": relevant[:80],
            "installed": False, "runtime_verified": False,
            "security_scan_verified": False, "security_review_required": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", required=True, type=Path)
    parser.add_argument("--manager", required=True, type=Path)
    parser.add_argument("--manager-sha256", required=True)
    parser.add_argument("--war", required=True, type=Path)
    parser.add_argument("--war-sha256", required=True)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--truststore", type=Path,
                        help="Truststore CA tùy chọn, không chứa private key")
    parser.add_argument("--propose", action="append", default=[],
                        help="Đề xuất tên:version để phân tích; chưa tạo lock hay cài")
    args = parser.parse_args()
    result = plan(args.java, args.manager, args.manager_sha256, args.war,
                  args.war_sha256, args.lock, args.truststore, args.propose)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["exit_code"] == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        print(f"[ERROR] Plan plugin không đạt: {exc}", file=sys.stderr)
        sys.exit(2)