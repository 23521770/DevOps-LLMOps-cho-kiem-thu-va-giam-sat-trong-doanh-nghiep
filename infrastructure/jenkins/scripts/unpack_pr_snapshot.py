#!/usr/bin/env python3
"""Kiểm digest và giải nén snapshot Git vào thư mục mới, không chạy source."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

MAX_FILES = 10000
MAX_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = MAX_BYTES + MAX_FILES * 8192


def unpack(archive_path, expected_sha256, destination):
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("SHA-256 không hợp lệ")
    parent = destination.parent.resolve(strict=True)
    # Windows kiểm thử local có thể có đường dẫn tạm rất dài.
    if os.name == "nt":
        slash = chr(92)
        prefix = slash * 2 + "?" + slash
        raw = str(parent)
        if not raw.startswith(prefix):
            parent = Path(prefix + ("UNC" + slash + raw[2:] if raw.startswith(slash * 2) else raw))
    target = parent / destination.name
    if not destination.name or target.exists() or target.is_symlink():
        raise ValueError("Thư mục đích đã tồn tại hoặc sai")
    total_archive = 0
    digest = hashlib.sha256()
    # Bản sao riêng ngăn archive đầu vào thay đổi giữa lúc hash và lúc đọc.
    with archive_path.open("rb") as source, tempfile.TemporaryFile() as snapshot:
        while True:
            data = source.read(1024 * 1024)
            if not data:
                break
            total_archive += len(data)
            if total_archive > MAX_ARCHIVE_BYTES:
                raise ValueError("Archive quá lớn")
            digest.update(data)
            snapshot.write(data)
        if digest.hexdigest() != expected_sha256:
            raise ValueError("SHA-256 archive không khớp")
        snapshot.seek(0)
        with tarfile.open(fileobj=snapshot, mode="r:") as tar:
            members = tar.getmembers()
            if not members or len(members) > MAX_FILES:
                raise ValueError("Số file không hợp lệ")
            seen = set()
            total = 0
            for member in members:
                name = member.name
                path = PurePosixPath(name)
                if (not member.isfile() or not name or name.startswith("/") or
                    ("\\" in name or ":" in name) or str(path) != name or
                    any(part in (".", "..") for part in name.split("/")) or
                    name in seen or member.size < 0):
                    raise ValueError("Archive có đường dẫn hoặc loại file không an toàn")
                seen.add(name)
                total += member.size
                if total > MAX_BYTES:
                    raise ValueError("Nội dung giải nén quá lớn")
            for name in seen:
                parts = name.split("/")
                if any("/".join(parts[:i]) in seen for i in range(1, len(parts))):
                    raise ValueError("Đường dẫn file xung đột với thư mục")
            # Không dùng extractall; chỉ tạo file thường bên trong thư mục mới.
            os.mkdir(target, 0o700)
            for member in members:
                out = target.joinpath(*PurePosixPath(member.name).parts)
                out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if out.parent.is_symlink():
                    raise ValueError("Phát hiện symlink trong thư mục đích")
                data = tar.extractfile(member)
                if data is None:
                    raise ValueError("Không thể đọc file")
                with out.open("xb") as file:
                    shutil.copyfileobj(data, file, length=1024 * 1024)
                out.chmod(0o700 if member.mode & 0o111 else 0o600)
    return {"status": "SOURCE_SNAPSHOT_UNPACKED", "archive_sha256": expected_sha256,
            "files": len(members), "bytes": total, "source_executed": False,
            "secret_scan_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(unpack(args.archive, args.sha256, args.destination)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, tarfile.TarError) as exc:
        print(f"[ERROR] Không giải nén snapshot: {exc}", file=sys.stderr)
        sys.exit(1)