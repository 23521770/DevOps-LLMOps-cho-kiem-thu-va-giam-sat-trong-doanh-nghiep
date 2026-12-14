#!/usr/bin/env python3
"""Lưu token Cloudflare Tunnel ở WSL, giữ token ngoài Git."""
import argparse
import base64
import binascii
import getpass
import json
import os
import shlex
from pathlib import Path
import stat
import sys
from uuid import UUID

TUNNEL_ID = "963ed11d-97e2-415e-9b6d-10b031db0363"
DESTINATION = Path.home() / ".local/share/nt548/cloudflare-tunnel/jenkins-token"


def validate_token(token, expected_tunnel_id=TUNNEL_ID):
    if not token or len(token) > 8192 or any(ch.isspace() for ch in token):
        raise ValueError("Token trống, quá dài hoặc chứa khoảng trắng; chỉ dán token, không dán cả lệnh.")
    try:
        raw = token.encode("ascii")
        payload = json.loads(base64.b64decode(raw + b"=" * (-len(raw) % 4), altchars=b"-_", validate=True))
    except (ValueError, UnicodeError, binascii.Error, json.JSONDecodeError):
        raise ValueError("Token không đúng định dạng Cloudflare.") from None
    if not isinstance(payload, dict) or payload.get("t") != expected_tunnel_id or not isinstance(payload.get("s"), str) or not payload["s"]:
        raise ValueError("Token không thuộc tunnel đã chọn; kiểm tra lại dashboard.")


def extract_token(value):
    try:
        parts = shlex.split(value)
    except ValueError:
        raise ValueError("Không đọc được lệnh; hãy copy lại từ Cloudflare.") from None
    if len(parts) == 1:
        return parts[0]
    markers = [i for i, part in enumerate(parts) if part == "--token"]
    inline = [part[len("--token="):] for part in parts if part.startswith("--token=")]
    if len(markers) + len(inline) != 1:
        raise ValueError("Không tìm thấy đúng một --token trong lệnh Cloudflare.")
    if inline:
        return inline[0]
    index = markers[0]
    if index + 1 >= len(parts):
        raise ValueError("Lệnh chưa có token sau --token.")
    return parts[index + 1]


def save_token(path, token, expected_tunnel_id=TUNNEL_ID):
    validate_token(token, expected_tunnel_id)
    directory = path.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Thư mục đích phải thuộc user WSL và có quyền riêng 0700.")
    if not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("Chỉ chạy trên Linux/WSL có hỗ trợ O_NOFOLLOW.")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as output:
            output.write(token)
            output.flush()
            os.fsync(output.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-tunnel-id", type=UUID, help="ID riêng của tunnel nt548-admin-ui")
    args = parser.parse_args()
    expected_tunnel_id = str(args.admin_tunnel_id) if args.admin_tunnel_id else TUNNEL_ID
    if args.admin_tunnel_id and expected_tunnel_id == TUNNEL_ID:
        parser.error("Tunnel quản trị cần ID khác tunnel webhook.")
    destination = DESTINATION.with_name("admin-ui-token") if args.admin_tunnel_id else DESTINATION
    if not sys.stdin.isatty():
        raise ValueError("Cần chạy trực tiếp trên terminal WSL.")
    token = extract_token(getpass.getpass("Dán lệnh Docker hoặc tunnel token (không hiện): "))
    save_token(destination, token, expected_tunnel_id)
    print(json.dumps({"status": "TUNNEL_TOKEN_SAVED_LOCAL", "path": str(destination),
                      "cloudflare_connected": False, "kubernetes_changed": False}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        print("[FAIL] " + str(exc), file=sys.stderr)
        sys.exit(1)
