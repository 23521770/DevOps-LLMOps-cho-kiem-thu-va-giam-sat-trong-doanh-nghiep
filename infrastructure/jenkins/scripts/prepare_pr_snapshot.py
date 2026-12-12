#!/usr/bin/env python3
"""Chuẩn bị snapshot PR tin cậy để bàn giao; không chạy code hoặc tạo Pod."""
import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


identity = load("verify_pr_identity")
pack = load("package_pr_snapshot")
unpack = load("unpack_pr_snapshot")
contract = load("pr_dependency_contract")
scanner = load("scan_pr_snapshot")


def prepare(repo, number, head, base, base_ref, token, ca_file, contract_file,
            contract_sha, scanner_file, scanner_sha, output):
    repo = repo.resolve(strict=True)
    if not identity.SHA.fullmatch(head) or not identity.SHA.fullmatch(base):
        raise ValueError("Head/base phải là SHA đầy đủ")
    parent = output.parent.resolve(strict=True)
    if parent == repo or repo in parent.parents or any((part / ".git").exists() for part in (parent, *parent.parents)):
        raise ValueError("Thư mục bàn giao phải nằm ngoài Git")
    target = parent / output.name
    if not output.name or target.exists() or target.is_symlink():
        raise ValueError("Thư mục bàn giao đã tồn tại")
    if not contract.SHA256.fullmatch(contract_sha) or scanner.digest(contract_file) != contract_sha:
        raise ValueError("Contract không khớp SHA tin cậy")
    image_contract = contract.load_contract(contract_file)
    first = identity.fetch(number, token, ca_file)
    identity.evaluate(first, number, head, base, base_ref)
    with tempfile.TemporaryDirectory(prefix=".pr-prepare-", dir=parent) as tmp:
        tmp = Path(tmp)
        contract.create(repo, base, tmp / "base-contract.json")
        current_base = contract.load_contract(tmp / "base-contract.json")
        if current_base["files"] != image_contract["files"]:
            raise ValueError("Dependency của base khác contract image; cần chuẩn bị image mới")
        snapshot = pack.package(repo, head, tmp / "source.tar")
        scan = scanner.scan(tmp / "source.tar", snapshot["archive_sha256"],
                            scanner_file, scanner_sha, tmp / "secret-report.json")
        if scan["status"] != "PR_SNAPSHOT_SECRET_SCAN_PASS":
            raise ValueError("Snapshot có finding secret; chưa bàn giao")
        with tempfile.TemporaryDirectory(prefix="source-check-", dir=tmp) as source_tmp:
            source = Path(source_tmp) / "source"
            unpack.unpack(tmp / "source.tar", snapshot["archive_sha256"], source)
            deps = contract.inspect(source, image_contract)
            if deps["status"] != "PR_DEPENDENCIES_MATCH":
                raise ValueError("PR đổi dependency; cần chuẩn bị image mới")
        last = identity.fetch(number, token, ca_file)
        identity.evaluate(last, number, head, base, base_ref)
        result = {"status": "PR_SNAPSHOT_PREPARED", "pr": number, "head_sha": head,
                  "base_sha": base, "base_ref": base_ref, "mode": "head",
                  "snapshot_sha256": snapshot["archive_sha256"],
                  "contract_sha256": contract_sha, "scanner_sha256": scanner_sha,
                  "secret_report_sha256": scanner.digest(tmp / "secret-report.json"),
                  "secret_findings": 0,
                  "github_head_base_checked_twice": True, "post_check_race_possible": True,
                  "image_binding_verified": False, "pod_transfer_verified": False,
                  "merge_commit_tested": False, "source_executed": False}
        result_path = tmp / "result.json"
        fd = os.open(result_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
        os.mkdir(target, 0o700)
        created = []
        try:
            for name in ("source.tar", "secret-report.json", "result.json"):
                os.link(tmp / name, target / name)
                created.append(target / name)
        except BaseException:
            for file in created:
                file.unlink(missing_ok=True)
            try:
                target.rmdir()
            except OSError:
                pass
            raise
        result["output"] = str(target)
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--base-ref", required=True)
    p.add_argument("--ca-file", type=Path)
    p.add_argument("--contract", type=Path, required=True)
    p.add_argument("--contract-sha256", required=True)
    p.add_argument("--scanner", type=Path, required=True)
    p.add_argument("--scanner-sha256", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--token-stdin", action="store_true", help="Đọc token từ stdin, không truyền argv")
    args = p.parse_args()
    token = sys.stdin.readline(4098).rstrip("\r\n") if args.token_stdin else os.environ.get("GITHUB_TOKEN", "")
    result = prepare(args.repo, args.pr, args.head, args.base, args.base_ref, token, args.ca_file,
                     args.contract, args.contract_sha256, args.scanner, args.scanner_sha256, args.output)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except json.JSONDecodeError:
        print("[ERROR] Dữ liệu JSON không hợp lệ; chưa bàn giao snapshot.", file=sys.stderr)
        sys.exit(1)
    except ValueError as exc:
        # Chỉ lỗi guard do code đặt; không in token hay response GitHub.
        print(f"[ERROR] Chưa bàn giao snapshot: {exc}", file=sys.stderr)
        sys.exit(1)
    except (OSError, KeyError, RuntimeError, subprocess.SubprocessError):
        # Không in exception GitHub/HTTP: có thể chứa thông tin ngoài phạm vi.
        print("[ERROR] Không kiểm được GitHub/Git/scanner; chưa bàn giao snapshot.", file=sys.stderr)
        sys.exit(2)