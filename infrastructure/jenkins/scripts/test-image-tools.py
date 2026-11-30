#!/usr/bin/env python3
"""Build image nhỏ có RUN rồi quét đúng archive; không publish hoặc gọi model."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid


ADDRESS = "unix:///run/nt548-buildkit/buildkitd.sock"


def digest(path):
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_archive(archive, marker):
    """Đọc tar trong bộ nhớ, không extract file từ image ra host."""
    with tarfile.open(archive, "r:*") as image:
        manifest = json.load(image.extractfile("manifest.json"))
        if not isinstance(manifest, list) or len(manifest) != 1:
            raise ValueError("Archive phải chứa đúng một image")
        config_bytes = image.extractfile(manifest[0]["Config"]).read()
        config = json.loads(config_bytes)
        if config.get("os") != "linux" or config.get("architecture") != "amd64":
            raise ValueError("Image không đúng linux/amd64")
        observed = {}
        for layer_name in manifest[0]["Layers"]:
            with tarfile.open(fileobj=io.BytesIO(image.extractfile(layer_name).read()), mode="r:*") as layer:
                for name in ("proof", "build-uid"):
                    for member_name in (name, "./" + name):
                        try:
                            member = layer.getmember(member_name)
                        except KeyError:
                            continue
                        if not member.isfile() or member.size > 1024:
                            raise ValueError("Marker image không phải file nhỏ")
                        observed[name] = layer.extractfile(member).read().decode().strip()
        if observed != {"proof": marker, "build-uid": "0"}:
            raise ValueError("RUN chưa tạo đúng marker/UID trong image")
        return "sha256:" + hashlib.sha256(config_bytes).hexdigest()


def inspect_scan(report_path, config_digest):
    report = json.loads(report_path.read_text())
    if report.get("SchemaVersion") != 2 or report.get("ArtifactType") != "container_image":
        raise ValueError("Report Trivy không phải report container image hợp lệ")
    if report.get("Metadata", {}).get("ImageID") != config_digest:
        raise ValueError("ImageID trong report không khớp image vừa build")
    results = report.get("Results") or []
    if not isinstance(results, list):
        raise ValueError("Results của Trivy không hợp lệ")
    return sum(
        finding.get("Severity") in {"HIGH", "CRITICAL"}
        for result in results
        for finding in result.get("Vulnerabilities") or []
    )


def run_command(command, log_path, timeout):
    with log_path.open("w") as log:
        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, check=False)
    return result.returncode


def execute(args):
    if os.geteuid() == 0:
        raise ValueError("Chạy bằng user Jenkins, không chạy script bằng root")
    workspace = Path(args.workspace)
    if not workspace.is_absolute() or workspace.is_symlink() or not workspace.is_dir():
        raise ValueError("Workspace phải là thư mục tuyệt đối hiện có, không phải symlink")
    if workspace.stat().st_uid != os.geteuid():
        raise ValueError("User chạy không sở hữu workspace")
    for name in ("buildctl", "trivy", "busybox"):
        binary = Path(getattr(args, name))
        if not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
            raise ValueError("Thiếu executable tuyệt đối: " + name)
    output_root = workspace / "image-tool-smokes"
    if output_root.is_symlink():
        raise ValueError("Thư mục artifact không được là symlink")
    if args.action == "plan":
        return 0, {"status": "PLAN", "scope": "toolchain_smoke_not_rag_release", "output_root": str(output_root)}

    output_root.mkdir(mode=0o700, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=output_root))
    archive = run_dir / "image.tar"
    marker = "nt548-rootless-" + uuid.uuid4().hex
    summary = {"scope": "toolchain_smoke_not_rag_release", "artifacts": str(run_dir)}
    try:
        with tempfile.TemporaryDirectory(prefix="context-", dir=run_dir) as context:
            context_path = Path(context)
            shutil.copyfile(args.busybox, context_path / "busybox")
            (context_path / "busybox").chmod(0o755)
            run = ["/bin/busybox", "sh", "-c", "/bin/busybox id -u > /build-uid; printf '%s\\n' " + marker + " > /proof"]
            (context_path / "Dockerfile").write_text("FROM scratch\nCOPY busybox /bin/busybox\nRUN " + json.dumps(run) + "\n")
            command = [
                args.buildctl, "--addr", ADDRESS, "build", "--frontend", "dockerfile.v0",
                "--local", "context=" + context, "--local", "dockerfile=" + context,
                "--opt", "platform=linux/amd64", "--no-cache", "--progress", "plain",
                "--output", "type=docker,name=nt548-tool-smoke:local,dest=" + str(archive),
                "--metadata-file", str(run_dir / "build-metadata.json"),
            ]
            if run_command(command, run_dir / "build.log", 300) != 0:
                raise ValueError("Build thất bại; xem build.log trong thư mục artifacts")
        config_digest = inspect_archive(archive, marker)
        archive_digest = digest(archive)
        scan_path = run_dir / "trivy.json"
        command = [
            args.trivy, "image", "--input", str(archive), "--scanners", "vuln",
            "--severity", "HIGH,CRITICAL", "--exit-code", "1", "--format", "json",
            "--output", str(scan_path), "--cache-dir", str(workspace / ".cache/trivy"),
            "--timeout", "5m", "--no-progress", "--quiet",
        ]
        scan_rc = run_command(command, run_dir / "scan.log", 360)
        if scan_rc not in (0, 1):
            raise ValueError("Trivy lỗi vận hành; xem scan.log trong thư mục artifacts")
        count = inspect_scan(scan_path, config_digest)
        if digest(archive) != archive_digest:
            raise ValueError("Archive đã đổi trong khi scan")
        if (scan_rc == 0) != (count == 0):
            raise ValueError("Exit code và findings Trivy không khớp")
        summary.update(status="PASS" if count == 0 else "FAIL", high_critical=count,
                       archive_sha256=archive_digest, config_digest=config_digest,
                       run_marker_verified=True)
        code = 0 if count == 0 else 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, tarfile.TarError,
            subprocess.TimeoutExpired) as error:
        summary.update(status="ERROR", error=str(error))
        code = 2
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return code, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "verify"), default="plan")
    parser.add_argument("--buildctl", required=True)
    parser.add_argument("--trivy", required=True)
    parser.add_argument("--busybox", default="/usr/bin/busybox")
    parser.add_argument("--workspace", default="/var/lib/jenkins-agent")
    args = parser.parse_args()
    previous_umask = os.umask(0o077)
    try:
        code, result = execute(args)
    except (OSError, ValueError) as error:
        code, result = 2, {"status": "ERROR", "error": str(error)}
    finally:
        os.umask(previous_umask)
    print(json.dumps(result))
    return code


if __name__ == "__main__":
    sys.exit(main())
