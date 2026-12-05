#!/usr/bin/env python3
"""Kiểm artifact frontend của Jenkins trước release; chỉ đọc, không gọi AWS."""
import argparse
from datetime import datetime, timezone
import hashlib
import gzip
import importlib.util
import json
from pathlib import Path
import re
import sys
import tarfile

DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
COMMIT = re.compile(r"[a-f0-9]{40}")
HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("frontend_build_scan", HERE / "build-scan-frontend.py")
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    require(path.is_file() and not path.is_symlink(), "Thiếu file hoặc file là symlink: " + path.name)
    require(path.stat().st_size <= 32 * 1024 * 1024, "JSON quá lớn: " + path.name)
    return json.loads(path.read_text(encoding="utf-8"))


def image_proof(archive, *, expected_command=None, max_unpacked_layer=1024**3):
    expected_command = ["nginx", "-g", "daemon off;"] if expected_command is None else expected_command
    require(archive.is_file() and not archive.is_symlink(), "Archive không hợp lệ.")
    with tarfile.open(archive, "r:") as tar:
        entries = tar.getmembers()
        require(len(entries) <= 1000 and len({x.name for x in entries}) == len(entries),
                "Archive có quá nhiều mục hoặc tên trùng.")

        def blob(name, limit):
            require(isinstance(name, str) and re.fullmatch(r"blobs/sha256/[a-f0-9]{64}", name),
                    "Đường dẫn blob không hợp lệ.")
            member = tar.getmember(name)
            require(member.isfile() and 0 <= member.size <= limit, "Blob không hợp lệ.")
            stream = tar.extractfile(member)
            require(stream is not None, "Không đọc được blob.")
            return stream

        manifest_member = tar.getmember("manifest.json")
        require(manifest_member.isfile() and manifest_member.size <= 1024 * 1024,
                "Manifest không hợp lệ.")
        manifest = json.load(tar.extractfile(manifest_member))
        require(isinstance(manifest, list) and len(manifest) == 1 and isinstance(manifest[0], dict),
                "Cần đúng một image trong archive.")
        image = manifest[0]
        config_name = image.get("Config")
        config_data = blob(config_name, 4 * 1024 * 1024).read()
        config_digest = "sha256:" + hashlib.sha256(config_data).hexdigest()
        require(config_name == "blobs/sha256/" + config_digest[7:], "Hash config không khớp.")
        config = json.loads(config_data)
        require(config.get("os") == "linux" and config.get("architecture") == "amd64"
                and (config.get("config") or {}).get("Cmd") == expected_command,
                "Platform hoặc command image không đúng.")
        layers = image.get("Layers")
        diff_ids = (config.get("rootfs") or {}).get("diff_ids")
        require(isinstance(layers, list) and 1 <= len(layers) <= 100
                and isinstance(diff_ids, list) and len(layers) == len(diff_ids), "Layer hoặc diff_ids không hợp lệ.")
        for name, expected in zip(layers, diff_ids):
            require(isinstance(expected, str) and DIGEST.fullmatch(expected), "Diff ID không hợp lệ.")
            stream = blob(name, 512 * 1024 * 1024)
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
            require(h.hexdigest() == name.rsplit("/", 1)[-1], "Hash blob layer không khớp.")
            stream = blob(name, 512 * 1024 * 1024)
            magic = stream.read(2)
            stream = blob(name, 512 * 1024 * 1024)
            data = gzip.GzipFile(fileobj=stream) if magic == b"\x1f\x8b" else stream
            h = hashlib.sha256()
            size = 0
            for block in iter(lambda: data.read(1024 * 1024), b""):
                size += len(block)
                require(size <= max_unpacked_layer, "Layer sau giải nén quá lớn.")
                h.update(block)
            require("sha256:" + h.hexdigest() == expected, "Layer không khớp config.")
    return {"config_digest": config_digest, "archive_sha256": BUILD.checksum(archive), "layers": len(layers)}


def verify(run_dir, expected_commit):
    require(COMMIT.fullmatch(expected_commit or "") is not None, "Commit phải có đủ 40 ký tự.")
    require(run_dir.is_absolute() and run_dir.is_dir() and not run_dir.is_symlink(), "Thư mục artifact không hợp lệ.")
    summary_path = run_dir / "summary.json"
    report_path = run_dir / "trivy.json"
    db_path = run_dir / "trivy-db-version.json"
    for path in (summary_path, report_path, db_path):
        require(path.is_file() and not path.is_symlink(), "Thiếu file bằng chứng hoặc file là symlink.")
    proof_hashes = {path.name: BUILD.checksum(path) for path in (summary_path, report_path, db_path)}
    summary = read_json(summary_path)
    require(summary.get("status") == "PASS" and summary.get("scope") == "frontend_build_scan_only"
            and summary.get("source_commit") == expected_commit, "Summary không PASS hoặc sai commit.")
    archive = run_dir / "image.tar"
    before = image_proof(archive)
    require(summary.get("config_digest") == before["config_digest"]
            and summary.get("archive_sha256") == before["archive_sha256"], "Archive khác summary.")
    for name in ("trivy.json", "trivy-db-version.json"):
        read_json(run_dir / name)
    scan = BUILD.scan_summary(report_path, before["config_digest"], db_path)
    require(scan["high_critical"] == 0 and summary.get("high_critical") == 0,
            "Báo cáo có HIGH/CRITICAL.")
    require(summary.get("scanned_at") == scan["scanned_at"]
            and summary.get("db_updated_at") == scan["db_updated_at"], "Thời điểm scan không khớp summary.")
    require(BUILD.checksum(archive) == before["archive_sha256"], "Archive đã thay đổi khi kiểm.")
    require(all(BUILD.checksum(path) == proof_hashes[path.name] for path in (summary_path, report_path, db_path)),
            "File bằng chứng đã thay đổi khi kiểm.")
    return {"status": "FRONTEND_CANDIDATE_PROOF_OK", "source_commit": expected_commit,
            **before, "summary_sha256": proof_hashes["summary.json"],
            "report_sha256": proof_hashes["trivy.json"], "db_metadata_sha256": proof_hashes["trivy-db-version.json"],
            "scanned_at": scan["scanned_at"], "db_updated_at": scan["db_updated_at"],
            "high_critical": 0, "verified_at": datetime.now(timezone.utc).isoformat(),
            "registry_pushed": False, "jenkins_success_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--expected-commit", required=True)
    args = parser.parse_args()
    try:
        result = verify(Path(args.run_dir), args.expected_commit)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, tarfile.TarError) as error:
        print(json.dumps({"status": "ERROR", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
