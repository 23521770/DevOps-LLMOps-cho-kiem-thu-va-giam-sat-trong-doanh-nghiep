#!/usr/bin/env python3
"""Đóng gói snapshot Git đã có sẵn, không checkout hay chạy code của nhánh."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

MAX_FILES = 10000
MAX_BYTES = 512 * 1024 * 1024


def git(repo, *args, input_bytes=None):
    env = os.environ.copy()
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, input=input_bytes).stdout


def package(repo, commit, destination):
    repo = repo.resolve(strict=True)
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError("Commit phải là object ID đầy đủ, chữ thường")
    resolved = git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip()
    if resolved != commit:
        raise ValueError("Đầu vào không phải commit ID chính xác")
    top = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel").strip())).resolve()
    parent = destination.parent.resolve(strict=True)
    if parent == top or top in parent.parents:
        raise ValueError("Archive phải nằm ngoài checkout")
    output = parent / destination.name
    if output.exists() or output.is_symlink():
        raise ValueError("File đầu ra đã tồn tại")
    algorithm = git(repo, "rev-parse", "--show-object-format").decode().strip()
    if algorithm not in ("sha1", "sha256"):
        raise ValueError("Git object format không được hỗ trợ")
    entries = {}
    raw = git(repo, "ls-tree", "-rz", "--full-tree", commit)
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        path = name.decode("utf-8", errors="strict")
        parts = PurePosixPath(path).parts
        if mode not in ("100644", "100755") or kind != "blob" or not parts or path.startswith("/") or any(p in (".", "..") for p in parts) or "\\" in path:
            raise ValueError("Source có symlink, submodule hoặc đường dẫn không hỗ trợ")
        if path in entries:
            raise ValueError("Đường dẫn Git trùng")
        entries[path] = (oid, mode)
    if not entries or len(entries) > MAX_FILES:
        raise ValueError("Số file snapshot không hợp lệ")

    # Kiểm kích thước blob trước khi tạo archive để không ghi vô hạn lên đĩa.
    ids = [oid for oid, _mode in entries.values()]
    details = git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)",
                  input_bytes=("\n".join(ids) + "\n").encode("ascii")).decode("ascii").splitlines()
    if len(details) != len(ids):
        raise ValueError("Không đọc được kích thước blob")
    estimated = 0
    for oid, line in zip(ids, details):
        parts = line.split()
        if len(parts) != 3 or parts[0] != oid or parts[1] != "blob" or not parts[2].isdigit():
            raise ValueError("Blob không hợp lệ")
        estimated += int(parts[2])
        if estimated > MAX_BYTES:
            raise ValueError("Nội dung snapshot quá lớn")

    # Đọc blob trực tiếp; git archive có thể đổi EOL hoặc áp dụng export attributes.
    with tempfile.TemporaryFile() as tmp, tempfile.TemporaryFile() as errors:
        env = os.environ.copy()
        env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            env.pop(key, None)
        proc = subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=errors, env=env)
        try:
            with tarfile.open(fileobj=tmp, mode="w") as archive:
                for path, (oid, mode) in entries.items():
                    proc.stdin.write((oid + "\n").encode("ascii"))
                    proc.stdin.flush()
                    header = proc.stdout.readline().decode("ascii").split()
                    if len(header) != 3 or header[0] != oid or header[1] != "blob" or not header[2].isdigit():
                        raise ValueError("Không đọc được blob")
                    size = int(header[2])
                    info = tarfile.TarInfo(path)
                    info.size = size
                    info.mode = 0o755 if mode == "100755" else 0o644
                    info.mtime = 0
                    digest = hashlib.new(algorithm)
                    digest.update(f"blob {size}\0".encode())

                    class DigestReader:
                        def read(self, length):
                            data = proc.stdout.read(length)
                            digest.update(data)
                            return data

                    archive.addfile(info, DigestReader())
                    if digest.hexdigest() != oid or proc.stdout.read(1) != b"\n":
                        raise ValueError("Nội dung blob không khớp Git")
            proc.stdin.close()
            if proc.wait() != 0:
                raise ValueError("git cat-file thất bại")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc.stdout:
                proc.stdout.close()
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        tmp.seek(0)
        archive_sha = hashlib.sha256()
        fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "wb") as target:
                while True:
                    chunk = tmp.read(1024 * 1024)
                    if not chunk:
                        break
                    archive_sha.update(chunk)
                    target.write(chunk)
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    total = estimated
    return {"status": "SOURCE_SNAPSHOT_CREATED", "commit": commit, "files": len(entries),
            "bytes": total, "archive_sha256": archive_sha.hexdigest(),
            "pr_identity_verified": False, "secrets_scanned": False,
            "pod_transfer_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(package(args.repo, args.commit, args.output)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, UnicodeError, OSError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        print(f"[ERROR] Snapshot bị từ chối: {exc}", file=sys.stderr)
        sys.exit(1)