#!/usr/bin/env python3
"""Chạy một phần kiểm thử PR sau khi xác minh handoff; yêu cầu Pod cách ly riêng."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


unpack = load("unpack_pr_snapshot")
contract = load("pr_dependency_contract")


def json_file(path, expected):
    if not contract.SHA256.fullmatch(expected):
        raise ValueError("SHA không hợp lệ")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 100000:
        raise ValueError("JSON không phải file thường hoặc quá lớn")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("SHA JSON không khớp")
    return json.loads(data)


def check_handoff(receipt_path, receipt_sha, report_path, contract_path):
    receipt = json_file(receipt_path, receipt_sha)
    if not isinstance(receipt, dict) or receipt.get("status") != "PR_SNAPSHOT_PREPARED":
        raise ValueError("Receipt không hợp lệ")
    if receipt.get("github_head_base_checked_twice") is not True or receipt.get("secret_findings") != 0:
        raise ValueError("Receipt chưa qua kiểm PR hoặc scan")
    archive_sha = receipt.get("snapshot_sha256", "")
    report_sha = receipt.get("secret_report_sha256", "")
    contract_sha = receipt.get("contract_sha256", "")
    scanner_sha = receipt.get("scanner_sha256", "")
    if any(not isinstance(value, str) or not contract.SHA256.fullmatch(value)
           for value in (archive_sha, report_sha, contract_sha, scanner_sha)):
        raise ValueError("Receipt thiếu SHA hợp lệ")
    report = json_file(report_path, report_sha)
    if (not isinstance(report, dict) or report.get("status") != "PR_SNAPSHOT_SECRET_SCAN_PASS"
            or report.get("archive_sha256") != archive_sha or report.get("scanner_sha256") != scanner_sha
            or report.get("findings") != [] or report.get("source_executed") is not False):
        raise ValueError("Báo cáo scan không khớp receipt")
    image_contract = json_file(contract_path, contract_sha)
    # Dùng parser chặt chẽ hiện có; SHA được kiểm trước.
    if contract.load_contract(contract_path) != image_contract:
        raise ValueError("Contract không hợp lệ")
    return receipt, image_contract


def validate_tools(python, node, npm, modules):
    for item in (python, node, npm):
        if not item.is_absolute() or not item.is_file() or not os.access(item, os.X_OK):
            raise ValueError("Cần executable toolchain từ image")
    if node.parent != npm.parent:
        raise ValueError("Node và npm phải thuộc cùng toolchain")
    if not modules.is_absolute() or modules.is_symlink() or not modules.is_dir():
        raise ValueError("Cần node_modules dựng sẵn từ image")


def commands(python, npm):
    return (
        ("root-python", [str(python), "-m", "pytest", "-q", "tests"], "."),
        ("rag-python", [str(python), "-m", "pytest", "-q", "llmops-model-eval-db-design/rag_prototype/tests"], "."),
        ("frontend-lint", [str(npm), "run", "lint"], "frontend"),
        ("frontend-test", [str(npm), "test", "--", "--run"], "frontend"),
        ("frontend-typecheck", [str(npm), "run", "typecheck"], "frontend"),
        ("frontend-build", [str(npm), "run", "build"], "frontend"),
    )


def run_checks(archive, receipt_path, receipt_sha, report, contract_path,
               python, node, npm, modules, *, runner=subprocess.run):
    receipt, expected = check_handoff(receipt_path, receipt_sha, report, contract_path)
    validate_tools(python, node, npm, modules)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise ValueError("Runner phải chạy bằng user không phải root")
    with tempfile.TemporaryDirectory(prefix="nt548-pr-checks-") as temporary:
        temp = Path(temporary)
        source, home = temp / "source", temp / "home"
        home.mkdir(mode=0o700)
        unpack.unpack(archive, receipt["snapshot_sha256"], source)
        if contract.inspect(source, expected)["status"] != "PR_DEPENDENCIES_MATCH":
            raise ValueError("Dependency PR đã đổi; cần image mới")
        dest = source / "frontend" / "node_modules"
        if dest.exists() or dest.is_symlink():
            raise ValueError("Source PR không được mang node_modules")
        shutil.copytree(modules, dest, symlinks=True)
        env = {
            "PATH": os.pathsep.join((str(node.parent), str(python.parent), "/usr/bin", "/bin")),
            "HOME": str(home), "LANG": "C.UTF-8", "CI": "true",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONPATH": os.pathsep.join((str(source / "src"), str(source / "llmops-model-eval-db-design"))),
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "AWS_CONFIG_FILE": os.devnull, "npm_config_audit": "false",
            "npm_config_fund": "false", "npm_config_offline": "true",
        }
        completed = []
        for name, command, cwd in commands(python, npm):
            print("[RUN] " + name, flush=True)
            try:
                result = runner(command, cwd=str(source / cwd), env=env, check=False, timeout=900)
            except subprocess.TimeoutExpired:
                return {"status": "PR_SOURCE_CHECKS_TIMEOUT", "failed": name, "completed": completed}
            if result.returncode:
                return {"status": "PR_SOURCE_CHECKS_FAILED", "failed": name,
                        "exit_code": result.returncode, "completed": completed}
            completed.append(name)
        return {"status": "PR_SOURCE_CHECKS_PASS", "checks": completed,
                "head_sha": receipt["head_sha"], "snapshot_sha256": receipt["snapshot_sha256"],
                "full_ci_verified": False, "image_binding_verified": False,
                "network_isolation_verified": False, "jenkins_job_verified": False,
                "merge_commit_tested": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("archive", "receipt", "report", "contract", "python", "node", "npm", "modules"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args()
    result = run_checks(args.archive, args.receipt, args.receipt_sha256, args.report,
                        args.contract, args.python, args.node, args.npm, args.modules)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "PR_SOURCE_CHECKS_PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, json.JSONDecodeError):
        print("[ERROR] Không đủ điều kiện chạy source PR.", file=sys.stderr)
        sys.exit(2)
