#!/usr/bin/env python3
"""Quét snapshot PR bằng Gitleaks cố định, không dùng cấu hình từ PR."""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("snapshot_unpack", Path(__file__).with_name("unpack_pr_snapshot.py"))
unpack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(unpack)
SHA = re.compile(r"[0-9a-f]{64}")
RULE = re.compile(r"[A-Za-z0-9_.-]{1,120}")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def scan(archive, archive_sha, scanner, scanner_sha, report, *, run=subprocess.run):
    if not SHA.fullmatch(archive_sha) or not SHA.fullmatch(scanner_sha):
        raise ValueError("SHA-256 không hợp lệ")
    if scanner.is_symlink() or not scanner.is_file() or digest(scanner) != scanner_sha:
        raise ValueError("Binary Gitleaks không khớp SHA")
    parent = report.parent.resolve(strict=True)
    result_path = parent / report.name
    if not report.name or result_path.exists() or result_path.is_symlink():
        raise ValueError("Report đã tồn tại")
    # Caller đặt báo cáo ngoài source, không dùng cấu hình hoặc ignore từ PR.
    with tempfile.TemporaryDirectory(prefix="nt548-pr-secret-scan-") as temp:
        workspace = Path(temp)
        source = workspace / "source"
        unpack.unpack(archive, archive_sha, source)
        config, ignore, raw = workspace / "scanner.toml", workspace / "empty-ignore", workspace / "raw.json"
        config.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        ignore.write_text("", encoding="utf-8")
        env = {"HOME": str(workspace), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
               "AWS_EC2_METADATA_DISABLED": "true", "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
               "AWS_CONFIG_FILE": os.devnull}
        version = run([str(scanner), "version"], cwd=workspace, env=env,
                      capture_output=True, text=True, timeout=30)
        if version.returncode or version.stdout.strip().removeprefix("v") != "8.24.2":
            raise ValueError("Cần Gitleaks 8.24.2")
        result = run([str(scanner), "dir", str(source), "--config", str(config),
                      "--gitleaks-ignore-path", str(ignore), "--ignore-gitleaks-allow",
                      "--redact=100", "--no-banner", "--no-color", "--exit-code", "10",
                      "--report-format", "json", "--report-path", str(raw)],
                     cwd=workspace, env=env, capture_output=True, text=True, timeout=180)
        if result.returncode not in (0, 10) or not raw.is_file():
            raise ValueError("Gitleaks lỗi hoặc thiếu report")
        findings = json.loads(raw.read_text(encoding="utf-8"))
        if not isinstance(findings, list) or any(not isinstance(item, dict) for item in findings):
            raise ValueError("Report Gitleaks không hợp lệ")
        if bool(findings) != (result.returncode == 10):
            raise ValueError("Exit code và report Gitleaks không khớp")
        safe = []
        for item in findings:
            rule = item.get("RuleID")
            start, end = item.get("StartLine"), item.get("EndLine")
            if not isinstance(rule, str) or not RULE.fullmatch(rule) or type(start) is not int or type(end) is not int:
                raise ValueError("Metadata finding không hợp lệ")
            # Không chép Match, Secret hay File: đường dẫn cũng có thể chứa thông tin nhạy cảm.
            safe.append({"rule": rule, "start_line": start, "end_line": end})
        summary = {"status": "PR_SNAPSHOT_SECRET_SCAN_PASS" if not safe else "PR_SNAPSHOT_SECRET_SCAN_FAIL",
                   "archive_sha256": archive_sha, "scanner_sha256": scanner_sha,
                   "findings": safe, "source_executed": False, "history_scanned": False}
        fd = os.open(result_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(summary, stream, ensure_ascii=False)
        except BaseException:
            result_path.unlink(missing_ok=True)
            raise
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "scanner", "report"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--scanner-sha256", required=True)
    args = parser.parse_args()
    result = scan(args.archive, args.archive_sha256, args.scanner, args.scanner_sha256, args.report)
    print(json.dumps({"status": result["status"], "findings": len(result["findings"]),
                      "archive_sha256": result["archive_sha256"], "source_executed": False,
                      "history_scanned": False}))
    return 0 if not result["findings"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"[ERROR] Không thể quét snapshot: {exc}", file=sys.stderr)
        sys.exit(2)