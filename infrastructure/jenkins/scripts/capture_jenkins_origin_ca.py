#!/usr/bin/env python3
"""Capture Jenkins' public TLS certificate through an SSH forward for Cloudflare origin trust."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "gitops/platform/jenkins-webhook-tunnel/jenkins-origin-ca.crt"
KEY = Path.home() / ".ssh/nt548-g5-k8s-2026"
ORIGIN = "10.50.0.15"
ORIGIN_PORT = 32080


def inspect_certificate(pem: bytes, origin: str) -> dict:
    if b"PRIVATE KEY" in pem or b"-----BEGIN CERTIFICATE-----" not in pem:
        raise ValueError("Đầu vào phải chỉ chứa public X.509 certificate.")
    with tempfile.NamedTemporaryFile(suffix=".crt") as temp:
        temp.write(pem)
        temp.flush()
        result = subprocess.run(
            ["openssl", "x509", "-in", temp.name, "-noout", "-checkend", "86400",
             "-subject", "-fingerprint", "-sha256", "-ext", "subjectAltName"],
            capture_output=True, text=True, check=False,
        )
    if result.returncode:
        raise ValueError("Chứng chỉ không hợp lệ hoặc hết hạn trong 24 giờ.")
    match = re.search(r"Fingerprint=([A-Fa-f0-9:]+)", result.stdout)
    expected_san = "IP Address:" + origin
    if not match or expected_san not in result.stdout:
        raise ValueError("Chứng chỉ thiếu SAN khớp Jenkins origin.")
    return {"fingerprint": match.group(1), "details": result.stdout.strip()}


def store_certificate(output: Path, pem: bytes, origin: str, replace: bool = False) -> tuple[bool, str]:
    new = inspect_certificate(pem, origin)
    if output.exists():
        old = inspect_certificate(output.read_bytes(), origin)
        if old["fingerprint"] == new["fingerprint"]:
            return False, new["fingerprint"]
        if not replace:
            raise FileExistsError("Cert đã đổi; review rồi chạy lại với --replace.")
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".jenkins-origin-ca.", suffix=".tmp", delete=False) as temp:
            temp.write(pem)
            temp.flush()
            os.fsync(temp.fileno())
            temp_path = Path(temp.name)
        os.chmod(temp_path, 0o644)
        os.replace(temp_path, output)
        return True, new["fingerprint"]
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def capture(control_host: str, origin: str, origin_port: int) -> bytes:
    if not os.environ.get("SSH_AUTH_SOCK"):
        raise RuntimeError("SSH_AUTH_SOCK chưa được nạp.")
    if not KEY.is_file():
        raise RuntimeError("Thiếu SSH key đã cấu hình.")
    if not shutil.which("ssh") or not shutil.which("openssl"):
        raise RuntimeError("Cần openssh-client và openssl trong WSL.")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        local_port = probe.getsockname()[1]
    command = [
        "ssh", "-N", "-T", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
        "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlgorithms=ssh-ed25519",
        "-o", "ConnectTimeout=10", "-o", "IdentitiesOnly=yes", "-i", str(KEY),
        "-L", f"127.0.0.1:{local_port}:{origin}:{origin_port}", f"ubuntu@{control_host}",
    ]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                detail = (process.stderr.read() if process.stderr else "").strip()
                raise RuntimeError("SSH port-forward failed: " + detail[:300])
            try:
                with socket.create_connection(("127.0.0.1", local_port), timeout=1):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            raise TimeoutError("SSH port-forward did not become ready.")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        with socket.create_connection(("127.0.0.1", local_port), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=origin) as tls:
                der = tls.getpeercert(binary_form=True)
        if not der:
            raise RuntimeError("Jenkins did not present a TLS certificate.")
        return ssl.DER_cert_to_PEM_cert(der).encode("ascii")
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        if process.stderr:
            process.stderr.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control-host", required=True, help="Live control-plane public IPv4.")
    parser.add_argument("--origin-address", default=ORIGIN)
    parser.add_argument("--origin-port", type=int, default=ORIGIN_PORT)
    parser.add_argument("--replace", action="store_true", help="Replace an existing different cert after review.")
    args = parser.parse_args()
    try:
        control_host = str(ipaddress.IPv4Address(args.control_host))
        origin = str(ipaddress.IPv4Address(args.origin_address))
        if not 1 <= args.origin_port <= 65535:
            raise ValueError("Port không hợp lệ.")
        pem = capture(control_host, origin, args.origin_port)
        changed, fingerprint = store_certificate(OUTPUT, pem, origin, args.replace)
        print(json.dumps({"status": "CERT_CAPTURED" if changed else "CERT_UNCHANGED",
                          "fingerprint_sha256": fingerprint, "output": str(OUTPUT),
                          "private_key_included": False, "cluster_changed": False}))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "CERT_CAPTURE_FAILED", "message": str(exc),
                          "private_key_included": False, "cluster_changed": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
