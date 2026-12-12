#!/usr/bin/env python3
"""Đối chiếu dependency PR với contract từ Git commit tin cậy; không cài gì."""
import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

FILES = (
    "pyproject.toml",
    "ci/requirements-prototype-tests.txt",
    "infrastructure/kubernetes/ansible/requirements-controller.txt",
    "infrastructure/kubernetes/ansible/requirements-collections.yml",
    "frontend/package.json",
    "frontend/package-lock.json",
)
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
MAX_FILE = 20 * 1024 * 1024


def git(repo, *args):
    excluded = {"GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "KUBECONFIG",
                "GOOGLE_APPLICATION_CREDENTIALS", "DOCKER_CONFIG"}
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("GIT_", "AWS_")) and key.upper() not in excluded}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"})
    return subprocess.run(["git", "-C", str(repo), *args], env=env, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout


def create(repo, commit, output):
    repo = repo.resolve(strict=True)
    if not COMMIT.fullmatch(commit):
        raise ValueError("Cần commit ID đầy đủ")
    resolved = git(repo, "rev-parse", "--verify", commit + "^{commit}").decode("ascii").strip()
    if resolved != commit:
        raise ValueError("Commit không khớp ID")
    top = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel").strip())).resolve()
    parent = output.parent.resolve(strict=True)
    if parent == top or top in parent.parents:
        raise ValueError("Contract phải được ghi ngoài checkout")
    output = parent / output.name
    if output.exists() or output.is_symlink() or not output.name:
        raise ValueError("Contract đầu ra đã tồn tại")
    files = {}
    for name in FILES:
        line = git(repo, "ls-tree", commit, "--", name).decode("utf-8").strip()
        match = re.fullmatch(r"100(?:644|755) blob ([0-9a-f]{40}|[0-9a-f]{64})\t" + re.escape(name), line)
        if not match:
            raise ValueError("Thiếu file thường trong commit: " + name)
        object_id = match.group(1)
        size = int(git(repo, "cat-file", "-s", object_id).decode("ascii").strip())
        if size > MAX_FILE:
            raise ValueError("File dependency quá lớn: " + name)
        data = git(repo, "cat-file", "blob", object_id)
        if len(data) != size:
            raise ValueError("Kích thước Git blob không khớp")
        files[name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": size}
    contract = {"schema": 1, "trusted_commit": commit, "files": files}
    raw = (json.dumps(contract, sort_keys=True, separators=(",", ":")) + "\n").encode()
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {"status": "PR_DEPENDENCY_CONTRACT_CREATED", "trusted_commit": commit,
            "contract_sha256": hashlib.sha256(raw).hexdigest(), "files": len(files),
            "commit_trust_verified": False, "image_binding_verified": False,
            "transitive_dependencies_pinned_verified": False}


def load_contract(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 100_000:
        raise ValueError("Contract không phải file thường")
    contract = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(contract, dict) or set(contract) != {"schema", "trusted_commit", "files"} or contract["schema"] != 1:
        raise ValueError("Schema contract không hợp lệ")
    if not isinstance(contract["trusted_commit"], str) or not COMMIT.fullmatch(contract["trusted_commit"]):
        raise ValueError("Commit contract không hợp lệ")
    files = contract["files"]
    if not isinstance(files, dict) or set(files) != set(FILES):
        raise ValueError("Tập file contract không khớp")
    for entry in files.values():
        if (not isinstance(entry, dict) or set(entry) != {"sha256", "bytes"}
                or not isinstance(entry["sha256"], str) or not SHA256.fullmatch(entry["sha256"])
                or type(entry["bytes"]) is not int or not 0 <= entry["bytes"] <= MAX_FILE):
            raise ValueError("Hash hoặc kích thước contract sai")
    return contract


def inspect(candidate, contract):
    if candidate.is_symlink() or not candidate.is_dir():
        raise ValueError("Source candidate phải là thư mục thật")
    root = candidate.resolve(strict=True)
    differences = []
    for name in FILES:
        path = root
        for part in name.split("/"):
            path = path / part
            try:
                info = path.lstat()
            except FileNotFoundError:
                differences.append({"file": name, "reason": "missing"})
                break
            if stat.S_ISLNK(info.st_mode):
                raise ValueError("Từ chối symlink trong candidate: " + name)
        else:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Dependency không phải file thường: " + name)
            if info.st_size > MAX_FILE:
                raise ValueError("Dependency quá lớn: " + name)
            with path.open("rb") as stream:
                h = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(block)
            entry = contract["files"][name]
            if info.st_size != entry["bytes"] or h.hexdigest() != entry["sha256"]:
                differences.append({"file": name, "reason": "changed"})
    return {"status": "PR_DEPENDENCIES_MATCH" if not differences else "PR_DEPENDENCY_IMAGE_REBUILD_REQUIRED",
            "trusted_commit": contract["trusted_commit"], "differences": differences,
            "image_binding_verified": False, "candidate_identity_verified": False,
            "runtime_tested": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", choices=("create", "check"), required=True)
    p.add_argument("--repo", type=Path)
    p.add_argument("--trusted-commit")
    p.add_argument("--output", type=Path)
    p.add_argument("--contract", type=Path)
    p.add_argument("--candidate", type=Path)
    args = p.parse_args()
    if args.action == "create":
        if not all((args.repo, args.trusted_commit, args.output)) or args.contract or args.candidate:
            raise ValueError("Create cần --repo, --trusted-commit, --output")
        result = create(args.repo, args.trusted_commit, args.output)
    else:
        if not all((args.contract, args.candidate)) or any((args.repo, args.trusted_commit, args.output)):
            raise ValueError("Check cần --contract, --candidate")
        result = inspect(args.candidate, load_contract(args.contract))
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result["status"] == "PR_DEPENDENCY_IMAGE_REBUILD_REQUIRED" else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, UnicodeError, json.JSONDecodeError,
            subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        print(f"[ERROR] Contract dependency không đạt: {exc}", file=sys.stderr)
        sys.exit(2)