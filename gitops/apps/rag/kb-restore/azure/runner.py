"""Nhận đúng bundle đã pin, kiểm môi trường và restore một lần, không retry."""
import hashlib
import os
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import zipfile

ARCHIVE_SHA = "03545348fdd3c6ea68f03559e526dd3035dbc834aeaba9610b3928d26fabff5c"
SNAPSHOT_ID = "ec48164d5b2508de0aad"
FILES = {"bundle.json", "kb-manifest.json", "collection.snapshot"}


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def unpack(archive, target):
    if archive.is_symlink() or not archive.is_file() or sha256(archive) != ARCHIVE_SHA:
        raise ValueError("Archive không khớp SHA-256 đã pin")
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        if len(entries) != 3 or {i.filename for i in entries} != FILES:
            raise ValueError("Archive không có đúng ba file")
        for i in entries:
            limit = 1024 * 1024 * 1024 if i.filename == "collection.snapshot" else 1024 * 1024
            if i.is_dir() or ((i.external_attr >> 16) & 0o170000) == 0o120000 or not 0 < i.file_size <= limit:
                raise ValueError("File trong archive không hợp lệ")
        target.mkdir(exist_ok=False)
        for name in sorted(FILES):
            with z.open(name) as source, (target / name).open("xb") as dest:
                while block := source.read(1024 * 1024):
                    dest.write(block)
    descriptor = json.loads((target / "bundle.json").read_text(encoding="utf-8"))
    if descriptor.get("snapshot_id") != SNAPSHOT_ID:
        raise ValueError("Sai snapshot ID")


def main():
    work = Path("/work")
    archive = work / "input.zip"
    print("KB_RESTORE_WAITING_FOR_BUNDLE", flush=True)
    deadline = time.monotonic() + 3600
    while not archive.exists():
        if time.monotonic() >= deadline:
            raise ValueError("Chưa nhận được bundle sau một giờ")
        time.sleep(2)
    print("KB_RESTORE_BUNDLE_RECEIVED", flush=True)
    unpack(archive, work / "bundle")
    subprocess.run([
        sys.executable,
        "/opt/kb-runner/corpus_compat.py",
        os.environ["CORPUS_PATH"],
        str(work / "bundle" / "kb-manifest.json"),
        str(work / "corpus.jsonl")
    ], check=True)
    os.environ["CORPUS_PATH"] = str(work / "corpus.jsonl")

    # Gọi chính CLI của image để kiểm corpus, versions, checksum và recipe trước khi ghi.
    cmd = [sys.executable, "-m", "rag_prototype.kb_transfer"]
    subprocess.run(cmd + ["inspect", "--bundle", str(work / "bundle")], check=True)
    with urllib.request.urlopen("http://qdrant:6333/collections", timeout=10) as response:
        collections = json.load(response)["result"]["collections"]
    if collections != []:
        raise ValueError("Qdrant không rỗng; dừng để kiểm tra, không tự ghi đè")
    # Không tự thử lại khi upload lỗi: kiểm trạng thái Qdrant trước lần chạy sau.
    manifest = work / "runtime" / "kb-full.json"
    subprocess.run(cmd + ["restore", "--bundle", str(work / "bundle"), "--manifest-out", str(manifest)], check=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    print(json.dumps({"status": "KB_RESTORE_VERIFIED", "snapshot_id": data["snapshot_id"],
                      "documents": data["documents"], "chunks": data["chunks"],
                      "manifest_canonical_sha256": hashlib.sha256(canonical).hexdigest()}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        print(f"KB restore dừng: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        sys.exit(2)
