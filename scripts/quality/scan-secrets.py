"""Gate source tại HEAD; không đọc credentials hoặc gọi dịch vụ cloud."""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile


VERSION = "8.24.2"


class GateError(Exception):
    pass


def run(args, *, cwd=None, env=None):
    # Không chuyển stdout/stderr từ Git/scanner vào console vì có thể chứa secret.
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=120)


def git(repo, *args):
    result = run(["git", "-C", str(repo), *args])
    if result.returncode:
        raise GateError("Git checkout/đọc HEAD lỗi; kiểm lại Checkout trước khi chạy lại.")
    return result.stdout


def scan(repo, scanner, report):
    root = Path(git(repo, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    if root != repo.resolve():
        raise GateError("--repo phải là thư mục gốc của Git checkout.")
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    report = report.resolve()
    if report.is_relative_to(root):
        raise GateError("Report phải nằm ngoài repository.")
    if report.exists():
        raise GateError("Report đã tồn tại; chọn đường dẫn mới để tránh nhầm kết quả cũ.")
    executable = shutil.which(scanner)
    if not executable:
        raise GateError(f"Thiếu Gitleaks {VERSION}; cài bằng scripts/quality/install-gitleaks.py.")
    executable = str(Path(executable).resolve())
    version = run([executable, "version"])
    if version.returncode or version.stdout.decode().strip().removeprefix("v") != VERSION:
        raise GateError(f"Cần đúng Gitleaks {VERSION}; kiểm lại bộ cài đã xác minh checksum.")

    with tempfile.TemporaryDirectory(prefix="nt548-secret-source-") as temp:
        workspace = Path(temp)
        source = workspace / "source"
        source.mkdir()
        # Đọc blob theo object ID để không phụ thuộc shallow history, file local,
        # .gitignore hoặc thuộc tính export-ignore của git archive.
        entries = git(root, "ls-tree", "-rz", "--full-tree", head).split(b"\0")
        count = 0
        for entry in filter(None, entries):
            meta, raw_path = entry.split(b"\t", 1)
            mode, kind, oid = meta.split()
            if kind != b"blob" or mode not in (b"100644", b"100755", b"120000"):
                raise GateError("Checkout có submodule/kiểu object chưa hỗ trợ; không bỏ qua source.")
            name = PurePosixPath(os.fsdecode(raw_path))
            if name.is_absolute() or ".." in name.parts or "\\" in str(name) or ":" in str(name):
                raise GateError("Đường dẫn source không an toàn trên nền tảng hiện tại.")
            target = source.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise GateError("Đường dẫn source trùng trên filesystem hiện tại; không ghi đè rồi bỏ sót file.")
            # Symlink được quét như nội dung blob, không đi theo link ra ngoài repo.
            target.write_bytes(git(root, "cat-file", "blob", oid.decode()))
            count += 1
        if not count:
            raise GateError("HEAD không có file để quét.")
        config = workspace / "scanner.toml"
        config.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        ignore = workspace / "empty-ignore"
        ignore.write_text("", encoding="utf-8")
        raw_report = workspace / "redacted.json"
        env = {key: value for key, value in os.environ.items() if not key.startswith("GITLEAKS_")}
        result = run([
            executable, "dir", str(source), "--config", str(config),
            "--gitleaks-ignore-path", str(ignore), "--ignore-gitleaks-allow",
            "--redact=100", "--no-banner", "--no-color", "--exit-code", "10",
            "--report-format", "json", "--report-path", str(raw_report),
        ], cwd=workspace, env=env)
        if result.returncode not in (0, 10) or not raw_report.is_file():
            raise GateError("Gitleaks scan lỗi; không có kết quả hợp lệ, gate dừng.")
        findings = json.loads(raw_report.read_text(encoding="utf-8"))
        if not isinstance(findings, list) or any(not isinstance(item, dict) for item in findings):
            raise GateError("Report Gitleaks không hợp lệ.")
        if bool(findings) != (result.returncode == 10):
            raise GateError("Exit code và report Gitleaks không khớp.")
        # Chỉ lưu vị trí/rule; bỏ cả Match, Secret và metadata tự do khỏi report bàn giao.
        safe_findings = [
            {key: item.get(key) for key in ("RuleID", "File", "StartLine", "EndLine")}
            for item in findings
        ]
        report.parent.mkdir(parents=True, exist_ok=True)
        with report.open("x", encoding="utf-8") as stream:
            json.dump({"commit": head, "scope": "tracked HEAD snapshot", "version": VERSION,
                       "findings": safe_findings}, stream, indent=2)
        print(f"{'FAIL' if findings else 'PASS'}: {len(findings)} finding(s); {count} file(s).")
        print(f"Report đã loại Match/Secret: {report}")
        return 1 if findings else 0


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--gitleaks", default="gitleaks", help="Executable/path Gitleaks đã xác minh")
    parser.add_argument("--report", type=Path, help="JSON mới, ngoài repository")
    args = parser.parse_args()
    try:
        report = args.report or Path(tempfile.mkdtemp(prefix="nt548-secret-report-")) / "report.json"
        return scan(args.repo, args.gitleaks, report)
    except (GateError, OSError, ValueError, subprocess.SubprocessError) as error:
        message = str(error) if isinstance(error, GateError) else "Lỗi I/O, timeout hoặc report; gate dừng."
        print(f"ERROR: {message}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
