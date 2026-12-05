#!/usr/bin/env python3
"""Chuẩn bị OCI từ artifact frontend/RAG đã quét; không gọi AWS hay push."""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("frontend_candidate", HERE / "verify-frontend-candidate.py")
PROOF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROOF)
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "JSON có key trùng.")
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError("JSON chứa số không hợp lệ: " + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_constant)


def docker_config(path):
    with tarfile.open(path, "r:") as tar:
        entry = tar.getmember("manifest.json")
        require(entry.isfile() and entry.size <= 1024 * 1024, "Manifest Docker không hợp lệ.")
        images = unique_json(tar.extractfile(entry).read())
        require(isinstance(images, list) and len(images) == 1, "Archive Docker không có đúng một image.")
        name = images[0].get("Config")
        require(isinstance(name, str) and re.fullmatch(r"blobs/sha256/[a-f0-9]{64}", name),
                "Đường dẫn config Docker không hợp lệ.")
        member = tar.getmember(name)
        require(member.isfile() and member.size <= 4 * 1024 * 1024, "Config Docker không hợp lệ.")
        raw = tar.extractfile(member).read()
        require(hashlib.sha256(raw).hexdigest() == name.rsplit("/", 1)[-1], "Hash config Docker sai.")
        return unique_json(raw)


def check_oci(path, expected_config, *, max_unpacked_layer=1024**3):
    require(path.is_file() and not path.is_symlink(), "OCI archive không hợp lệ.")
    with tarfile.open(path, "r:") as tar:
        entries = tar.getmembers()
        require(len(entries) <= 1000 and len({x.name for x in entries}) == len(entries),
                "OCI archive có tên trùng hoặc quá nhiều mục.")

        def plain(name, limit):
            member = tar.getmember(name)
            require(member.isfile() and 0 <= member.size <= limit, "Mục OCI không hợp lệ.")
            stream = tar.extractfile(member)
            require(stream is not None, "Không đọc được mục OCI.")
            return stream

        def descriptor(desc, limit):
            require(isinstance(desc, dict), "Descriptor OCI không hợp lệ.")
            digest = desc.get("digest")
            require(isinstance(digest, str) and DIGEST.fullmatch(digest), "Digest OCI không hợp lệ.")
            name = "blobs/sha256/" + digest[7:]
            member = tar.getmember(name)
            require(type(desc.get("size")) is int and member.isfile() and member.size == desc.get("size") and 0 <= member.size <= limit,
                    "Kích thước blob OCI không hợp lệ.")
            stream = plain(name, limit)
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
            require(h.hexdigest() == digest[7:], "Hash blob OCI không khớp.")
            return name

        layout = unique_json(plain("oci-layout", 1024).read())
        require(layout == {"imageLayoutVersion": "1.0.0"}, "OCI layout không hợp lệ.")
        index = unique_json(plain("index.json", 1024 * 1024).read())
        manifests = index.get("manifests")
        require(index.get("schemaVersion") == 2 and isinstance(manifests, list) and len(manifests) == 1
                and manifests[0].get("mediaType") == OCI_MANIFEST, "Cần đúng một OCI manifest.")
        desc = manifests[0]
        manifest_name = descriptor(desc, 1024 * 1024)
        manifest = unique_json(plain(manifest_name, 1024 * 1024).read())
        require(manifest.get("schemaVersion") == 2 and manifest.get("mediaType") == OCI_MANIFEST,
                "OCI manifest sai định dạng.")
        config_desc = manifest.get("config")
        config_name = descriptor(config_desc, 4 * 1024 * 1024)
        config = unique_json(plain(config_name, 4 * 1024 * 1024).read())
        require(json.dumps(config, sort_keys=True, separators=(",", ":")) == json.dumps(expected_config, sort_keys=True, separators=(",", ":")), "Nội dung config OCI khác image đã quét.")
        diff_ids = (config.get("rootfs") or {}).get("diff_ids")
        layers = manifest.get("layers")
        require(isinstance(layers, list) and 1 <= len(layers) <= 100
                and isinstance(diff_ids, list) and len(layers) == len(diff_ids),
                "OCI thiếu layers hoặc diff IDs.")
        for layer, expected in zip(layers, diff_ids):
            require(isinstance(expected, str) and DIGEST.fullmatch(expected), "Diff ID không hợp lệ.")
            name = descriptor(layer, 512 * 1024 * 1024)
            media = layer.get("mediaType")
            require(media in ("application/vnd.oci.image.layer.v1.tar+gzip",
                              "application/vnd.oci.image.layer.v1.tar"), "Định dạng layer không hỗ trợ.")
            stream = plain(name, 512 * 1024 * 1024)
            data = gzip.GzipFile(fileobj=stream) if media.endswith("+gzip") else stream
            h = hashlib.sha256()
            size = 0
            for block in iter(lambda: data.read(1024 * 1024), b""):
                size += len(block)
                require(size <= max_unpacked_layer, "Layer giải nén quá lớn.")
                h.update(block)
            require("sha256:" + h.hexdigest() == expected, "Diff ID OCI không khớp.")
    return {"oci_manifest_digest": desc["digest"], "oci_config_digest": config_desc["digest"],
            "oci_archive_sha256": PROOF.BUILD.checksum(path), "layers": len(layers)}


def safe_env():
    allowed = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR")
    return {k: v for k, v in os.environ.items() if k in allowed}


def check_tool():
    path = Path("/usr/bin/skopeo")
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == 0 and path.stat().st_mode & 0o022 == 0 and os.access(path, os.X_OK),
            "Skopeo không phải binary root-owned được review.")
    result = subprocess.run([str(path), "--version"], env=safe_env(), capture_output=True,
                            text=True, timeout=15, check=False)
    require(result.returncode == 0 and result.stdout.strip() == "skopeo version 1.13.3",
            "Skopeo khác version đã review.")
    return path


def prepare(run_dir, output_root, expected_commit, *, image_kind="frontend"):
    require(image_kind in ("frontend", "rag"), "Loại image không hỗ trợ.")
    verify = PROOF.verify
    if image_kind == "rag":
        spec = importlib.util.spec_from_file_location("rag_candidate", HERE / "verify-rag-candidate.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        verify = module.verify
    require(os.geteuid() != 0, "Chạy bằng user Jenkins, không chạy root.")
    require(output_root.is_absolute() and output_root.is_dir() and not output_root.is_symlink()
            and output_root.stat().st_uid == os.geteuid() and output_root.stat().st_mode & 0o077 == 0
            and not output_root.resolve().is_relative_to(HERE.parent.resolve()),
            "Output root cần là thư mục riêng thuộc user chạy.")
    source = verify(run_dir, expected_commit)
    image = run_dir / "image.tar"
    source_config = docker_config(image)
    tool = check_tool()
    require(shutil.disk_usage(output_root).free >= max(1024**3, image.stat().st_size * 4), "Không đủ disk.")
    created = Path(tempfile.mkdtemp(prefix="oci-", dir=output_root))
    try:
        candidate = created / "image.oci.tar"
        cmd = [str(tool), "copy", "--format", "oci", "--quiet",
               "docker-archive:" + str(image), "oci-archive:" + str(candidate) + ":" + image_kind]
        result = subprocess.run(cmd, env=safe_env(), capture_output=True, text=True, timeout=300, check=False)
        require(result.returncode == 0, "Skopeo convert thất bại; không dùng artifact.")
        require(candidate.is_file() and not candidate.is_symlink(), "Skopeo không tạo file OCI hợp lệ.")
        candidate.chmod(0o600)
        converted = check_oci(candidate, source_config, max_unpacked_layer=(2 if image_kind == "rag" else 1) * 1024**3)
        after = verify(run_dir, expected_commit)
        fields = ("archive_sha256", "config_digest", "summary_sha256", "report_sha256", "db_metadata_sha256")
        require(all(source[k] == after[k] for k in fields), "Nguồn hoặc report đã đổi khi chuyển đổi.")
        receipt = {"status": image_kind.upper() + "_OCI_PREPARED", "source_commit": expected_commit,
                   "source_run_dir": str(run_dir), "high_critical": 0,
                   "source_archive_sha256": source["archive_sha256"],
                   "source_config_digest": source["config_digest"], "summary_sha256": source["summary_sha256"],
                   "report_sha256": source["report_sha256"],
                   "db_metadata_sha256": source["db_metadata_sha256"], "scanned_at": source["scanned_at"],
                   "db_updated_at": source["db_updated_at"], **converted,
                   "prepared_at": datetime.now(timezone.utc).isoformat(), "skopeo_version": "1.13.3",
                   "config_content_equal": True, "aws_called": False, "pushed": False,
                   "jenkins_success_verified": False, "candidate_dir": str(created)}
        if image_kind == "rag":
            require(source["source_manifest_sha256"] == after["source_manifest_sha256"], "Source manifest đã đổi.")
            receipt.update(image_kind="rag", source_manifest_sha256=source["source_manifest_sha256"],
                           runtime_smoke_verified=False, quality_verified=False, model_called=False)
        receipt_path = created / "proof.json"
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                                encoding="utf-8")
        receipt_path.chmod(0o600)
        return receipt
    except Exception:
        shutil.rmtree(created)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--image-kind", choices=("frontend", "rag"), default="frontend")
    args = parser.parse_args()
    old = os.umask(0o077)
    try:
        result = prepare(Path(args.run_dir), Path(args.output_root), args.expected_commit, image_kind=args.image_kind)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError,
            subprocess.SubprocessError, tarfile.TarError) as error:
        print(json.dumps({"status": args.image_kind.upper() + "_OCI_PREPARE_ERROR", "error": str(error)}, ensure_ascii=False),
              file=sys.stderr)
        return 1
    finally:
        os.umask(old)


if __name__ == "__main__":
    sys.exit(main())
