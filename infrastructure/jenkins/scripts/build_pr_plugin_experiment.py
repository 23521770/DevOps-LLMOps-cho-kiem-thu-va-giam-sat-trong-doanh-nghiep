#!/usr/bin/env python3
"""Thay một plugin bằng bản upstream chưa merge để quét thử; không triển khai."""
import argparse
import hashlib
import json
import os
import sys
import tarfile
import tempfile
from pathlib import Path

PLUGIN = "antisamy-markup-formatter"
EXPERIMENTAL_VERSION = "197.v568337ccfe03"
EXPERIMENTAL_SHA = "9accba1ff0c5a5ede6b827b030bd1405b8ee997b4b84dc45f7121d5860e82f24"
UPSTREAM_ARCHIVE_SHA = "3788b70fe97495a26f2f9c9c5aef75e8b03e78506b8588e3faced83698850262"
ROOT = Path(__file__).resolve().parents[3]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def create(candidate, lock_file, upstream, output):
    lock = json.loads(lock_file.read_text(encoding="utf-8-sig"))
    if digest(candidate) != lock.get("archive_sha256") or digest(upstream) != UPSTREAM_ARCHIVE_SHA:
        raise ValueError("SHA candidate hoặc archive upstream sai")
    entries = lock.get("plugins", [])
    if len({x["name"] for x in entries}) != len(entries) or not 1 <= len(entries) <= 300:
        raise ValueError("Lock trùng hoặc rỗng")
    parent = output.parent.resolve(strict=True)
    if parent == ROOT or ROOT in parent.parents or any((x / ".git").exists() for x in (parent, *parent.parents)):
        raise ValueError("Đầu ra phải ngoài Git")
    target = parent / output.name
    if target.exists() or target.is_symlink():
        raise ValueError("Đích đã tồn tại")
    with tarfile.open(upstream, "r:") as old:
        item = old.getmember(PLUGIN + ".jpi")
        if not item.isfile() or item.size > 100_000_000:
            raise ValueError("File upstream không hợp lệ")
        replacement = old.extractfile(item).read()
    if hashlib.sha256(replacement).hexdigest() != EXPERIMENTAL_SHA:
        raise ValueError("Plugin upstream sai SHA")
    if sum(x["name"] == PLUGIN for x in entries) != 1:
        raise ValueError("Candidate thiếu plugin cần thay")
    with tempfile.TemporaryDirectory(prefix=".plugin-experiment-", dir=parent) as tmp:
        tmp = Path(tmp)
        with tarfile.open(candidate, "r:") as source, tarfile.open(tmp / "candidate.tar", "w", format=tarfile.PAX_FORMAT) as out:
            if set(source.getnames()) != {x["name"] + ".jpi" for x in entries}:
                raise ValueError("Tập plugin không khớp lock")
            for entry in sorted(entries, key=lambda x: x["name"]):
                item = source.getmember(entry["name"] + ".jpi")
                if not item.isfile() or item.size > 100_000_000:
                    raise ValueError("Plugin không hợp lệ")
                data = source.extractfile(item).read()
                if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                    raise ValueError("Plugin khác lock")
                if entry["name"] == PLUGIN:
                    data = replacement
                    entry["version"] = EXPERIMENTAL_VERSION
                    entry["sha256"] = EXPERIMENTAL_SHA
                import io
                info = tarfile.TarInfo(item.name)
                info.mode, info.uid, info.gid, info.mtime = 0o600, 0, 0, 0
                info.uname = info.gname = ""
                info.size = len(data)
                out.addfile(info, io.BytesIO(data))
        lock["archive_sha256"] = digest(tmp / "candidate.tar")
        (tmp / "plugins.lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        (tmp / "source.json").write_text(json.dumps({"experimental": True,
            "source": "https://github.com/jenkinsci/antisamy-markup-formatter-plugin/pull/186",
            "upstream_merge_verified": False, "security_scan_verified": False,
            "runtime_verified": False}, indent=2) + "\n", encoding="utf-8")
        os.rename(tmp, target)
    return {"status": "EXPERIMENTAL_CANDIDATE_CREATED", "output": str(target),
            "plugins": len(entries), "archive_sha256": lock["archive_sha256"],
            "experimental_unmerged": True, "deployed": False, "security_scan_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("candidate", "lock", "upstream", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(create(args.candidate, args.lock, args.upstream, args.output)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, tarfile.TarError) as exc:
        print(f"[ERROR] Không tạo candidate thử: {exc}", file=sys.stderr)
        sys.exit(1)