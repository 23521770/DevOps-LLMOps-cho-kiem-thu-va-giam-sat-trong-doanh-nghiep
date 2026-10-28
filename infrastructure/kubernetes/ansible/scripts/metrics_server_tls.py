#!/usr/bin/env python3
"""Chuẩn bị Secret TLS riêng cho Metrics Server; không in private key."""

import argparse
import base64
import binascii
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


NAMESPACE = "kube-system"
SECRET = "metrics-server-serving-tls"
OWNER = "nt548-bootstrap"
DNS_NAMES = (
    "metrics-server.kube-system.svc",
    "metrics-server.kube-system.svc.cluster.local",
)


def run(argv, *, input_text=None):
    result = subprocess.run(
        argv, input=input_text, text=True, capture_output=True, check=False
    )
    if result.returncode:
        # Tránh đưa nội dung Secret/khóa từ stderr của công cụ vào log Ansible.
        raise RuntimeError(f"Lệnh {Path(argv[0]).name} thất bại (rc={result.returncode}).")
    return result.stdout


def read_object(kubectl, kubeconfig, kind, name, namespace=None):
    argv = [kubectl, f"--kubeconfig={kubeconfig}"]
    if namespace:
        argv += ["-n", namespace]
    argv += ["get", kind, name, "--ignore-not-found=true", "-o", "json"]
    output = run(argv).strip()
    return json.loads(output) if output else None


def verify_secret(secret):
    if secret.get("type") != "kubernetes.io/tls":
        raise RuntimeError("Secret hiện có sai type; không tiếp quản.")
    if secret.get("metadata", {}).get("labels", {}).get("app.kubernetes.io/managed-by") != OWNER:
        raise RuntimeError("Secret hiện có không thuộc bootstrap NT548; không tiếp quản.")
    data = secret.get("data", {})
    if set(data) != {"tls.crt", "tls.key", "ca.crt"}:
        raise RuntimeError("Secret thiếu hoặc thừa trường TLS; cần đối soát thủ công.")
    old_umask = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix="nt548-metrics-tls-") as tmp:
            paths = {}
            for key, value in data.items():
                path = Path(tmp) / key
                path.write_bytes(base64.b64decode(value, validate=True))
                paths[key] = path
            for dns in DNS_NAMES:
                run(["openssl", "verify", "-CAfile", str(paths["ca.crt"]),
                     "-verify_hostname", dns, str(paths["tls.crt"])])
            # So sánh public key của cert và private key; không in nội dung key.
            cert_public = run(["openssl", "x509", "-in", str(paths["tls.crt"]),
                               "-pubkey", "-noout"])
            key_public = run(["openssl", "pkey", "-in", str(paths["tls.key"]),
                              "-pubout"])
            if cert_public != key_public:
                raise RuntimeError("Private key không khớp chứng chỉ Metrics Server.")
            run(["openssl", "x509", "-in", str(paths["tls.crt"]),
                 "-checkend", "604800", "-noout"])
    finally:
        os.umask(old_umask)


def create_secret(kubectl, kubeconfig):
    # Khóa CA chỉ sống trong thư mục tạm root-only rồi bị xóa; không lưu vào Git.
    old_umask = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix="nt548-metrics-tls-") as tmp:
            base = Path(tmp)
            ca_key, ca_cert = base / "ca.key", base / "ca.crt"
            key, csr, cert = base / "tls.key", base / "tls.csr", base / "tls.crt"
            run(["openssl", "req", "-x509", "-newkey", "rsa:3072", "-sha256",
                 "-nodes", "-days", "365", "-keyout", str(ca_key), "-out", str(ca_cert),
                 "-subj", "/CN=nt548-metrics-server-ca",
                 "-addext", "basicConstraints=critical,CA:TRUE",
                 "-addext", "keyUsage=critical,keyCertSign,cRLSign"])
            run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes",
                 "-keyout", str(key), "-out", str(csr),
                 "-subj", f"/CN={DNS_NAMES[0]}"])
            ext = base / "extensions.cnf"
            ext.write_text("[server]\nbasicConstraints=critical,CA:FALSE\n"
                           "keyUsage=critical,digitalSignature,keyEncipherment\n"
                           "extendedKeyUsage=serverAuth\n"
                           f"subjectAltName=DNS:{DNS_NAMES[0]},DNS:{DNS_NAMES[1]}\n")
            run(["openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca_cert),
                 "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(cert),
                 "-days", "365", "-sha256", "-extfile", str(ext), "-extensions", "server"])
            for dns in DNS_NAMES:
                run(["openssl", "verify", "-CAfile", str(ca_cert),
                     "-verify_hostname", dns, str(cert)])
            manifest = run([kubectl, f"--kubeconfig={kubeconfig}", "-n", NAMESPACE,
                            "create", "secret", "generic", SECRET,
                            "--type=kubernetes.io/tls", f"--from-file=tls.crt={cert}",
                            f"--from-file=tls.key={key}", f"--from-file=ca.crt={ca_cert}",
                            "--dry-run=client", "-o", "json"])
            obj = json.loads(manifest)
            obj["metadata"].setdefault("labels", {})["app.kubernetes.io/managed-by"] = OWNER
            run([kubectl, f"--kubeconfig={kubeconfig}", "-n", NAMESPACE,
                 "create", "-f", "-"], input_text=json.dumps(obj))
    finally:
        os.umask(old_umask)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--kubectl", default="/usr/bin/kubectl")
    parser.add_argument("--kubeconfig", default="/etc/kubernetes/admin.conf")
    args = parser.parse_args()
    try:
        existing = read_object(args.kubectl, args.kubeconfig, "secret", SECRET, NAMESPACE)
        if existing:
            verify_secret(existing)
            print("READY: Secret TLS hợp lệ; không thay đổi.")
            return 0
        if args.action == "verify":
            raise RuntimeError("Chưa có Secret TLS Metrics Server.")
        # Không chen vào bộ Metrics Server do nguồn khác triển khai.
        if (read_object(args.kubectl, args.kubeconfig, "deployment", "metrics-server", NAMESPACE)
                or read_object(args.kubectl, args.kubeconfig, "apiservice",
                               "v1beta1.metrics.k8s.io")):
            raise RuntimeError("Đã có Metrics Server/APIService nhưng thiếu Secret NT548; dừng đối soát.")
        if args.action == "plan":
            print("WOULD_CREATE: kube-system/metrics-server-serving-tls; chưa tạo Secret.")
            return 0
        create_secret(args.kubectl, args.kubeconfig)
        verify_secret(read_object(args.kubectl, args.kubeconfig, "secret", SECRET, NAMESPACE))
        print("CREATED: Secret TLS Metrics Server đã tạo và kiểm chứng chỉ.")
        return 0
    except (RuntimeError, ValueError, KeyError, TypeError, OSError, binascii.Error) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
