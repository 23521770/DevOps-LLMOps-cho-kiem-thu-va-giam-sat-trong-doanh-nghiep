"""Kiểm bundle KB ngoài Git; chỉ đọc, không restore hoặc gọi model."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile


FILES = {"bundle.json", "kb-manifest.json", "collection.snapshot"}
HEX = re.compile(r"[0-9a-f]{64}\Z")


def digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def inspect(archive, expected_sha, corpus):
    if not HEX.fullmatch(expected_sha):
        raise ValueError("SHA-256 bundle không hợp lệ")
    with archive.open("rb") as f:
        if digest(f) != expected_sha:
            raise ValueError("SHA-256 archive không khớp release")
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        if len(entries) != 3 or {x.filename for x in entries} != FILES:
            raise ValueError("Bundle phải có đúng ba file ở thư mục gốc")
        if any(x.is_dir() or ((x.external_attr >> 16) & 0o170000) == 0o120000 for x in entries):
            raise ValueError("Bundle chứa thư mục hoặc symbolic link")
        if any(z.getinfo(n).file_size > 1024 * 1024 for n in ("bundle.json", "kb-manifest.json")):
            raise ValueError("Metadata bundle quá lớn")
        if not 0 < z.getinfo("collection.snapshot").file_size <= 1024 * 1024 * 1024:
            raise ValueError("Snapshot rỗng hoặc vượt 1 GiB")
        descriptor = json.loads(z.read("bundle.json"))
        manifest = json.loads(z.read("kb-manifest.json"))
        if descriptor.get("schema_version") != 1 or descriptor.get("status") != "ready" or descriptor.get("single_node_collection") is not True:
            raise ValueError("Descriptor chưa ready hoặc sai loại")
        files = descriptor.get("files", {})
        if set(files) != {"kb-manifest.json", "collection.snapshot"}:
            raise ValueError("Descriptor khai báo sai file")
        for name, info in files.items():
            if not HEX.fullmatch(str(info.get("sha256", ""))) or info.get("bytes") != z.getinfo(name).file_size:
                raise ValueError("Sai kích thước/checksum khai báo: " + name)
            with z.open(name) as f:
                if digest(f) != info["sha256"]:
                    raise ValueError("Checksum file không khớp: " + name)
        recipe = manifest.get("recipe", {})
        identity = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()[:20]
        if (manifest.get("schema_version") != 1 or manifest.get("status") != "ready" or
                manifest.get("snapshot_id") != identity or descriptor.get("snapshot_id") != identity or
                descriptor.get("collection") != manifest.get("collection") or
                not HEX.fullmatch(str(descriptor.get("content_sha256", "")))):
            raise ValueError("Identity bundle/manifest không khớp")
        ids = manifest.get("doc_ids")
        if not isinstance(ids, list) or not ids or any(not isinstance(x, str) for x in ids) or len(ids) != len(set(ids)) or manifest.get("documents") != len(ids) or type(manifest.get("chunks")) is not int or manifest["chunks"] < 1:
            raise ValueError("Số documents/chunks hoặc doc IDs không hợp lệ")
        with corpus.open("rb") as f:
            if digest(f) != recipe.get("corpus_hash"):
                raise ValueError("Corpus source không khớp recipe")
        return {"status": "BUNDLE_INTEGRITY_OK", "snapshot_id": identity,
                "collection": manifest["collection"], "documents": manifest["documents"],
                "chunks": manifest["chunks"], "qdrant_version": descriptor.get("qdrant_version"),
                "runtime_image_checked": False, "qdrant_restored": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True, help="Checksum từ release đã xác minh")
    parser.add_argument("--corpus", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.archive, args.sha256, args.corpus), ensure_ascii=False))
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, TypeError) as exc:
        parser.exit(2, f"[ERROR] Bundle chưa đạt: {exc}\n")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
