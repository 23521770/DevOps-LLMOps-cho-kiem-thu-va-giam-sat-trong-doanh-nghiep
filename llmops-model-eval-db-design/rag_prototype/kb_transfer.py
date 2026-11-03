"""Bàn giao KB: export/inspect/restore/verify; không embedding hoặc gọi model."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote, urlsplit

import requests

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_prototype.config import RAGConfig
from rag_prototype.snapshots import load_manifest, save_manifest
from rag_prototype.vector_store import QdrantVectorStore

MANIFEST = "kb-manifest.json"
SNAPSHOT = "collection.snapshot"
DESCRIPTOR = "bundle.json"


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_bundle(folder, cfg):
    folder = Path(folder)
    # Chỉ ba tên cố định, không giải nén archive hoặc tin đường dẫn trong descriptor.
    paths = [folder / name for name in (DESCRIPTOR, MANIFEST, SNAPSHOT)]
    if any(p.is_symlink() or not p.is_file() for p in paths):
        raise ValueError("Gói thiếu bundle.json/manifest/snapshot hoặc chứa symlink.")
    descriptor = json.loads(paths[0].read_text(encoding="utf-8"))
    if descriptor.get("schema_version") != 1 or descriptor.get("status") != "ready":
        raise ValueError("Gói KB chưa ready hoặc sai schema.")
    files = descriptor.get("files", {})
    if set(files) != {MANIFEST, SNAPSHOT}:
        raise ValueError("Danh sách file trong gói không hợp lệ.")
    for name in (MANIFEST, SNAPSHOT):
        path = folder / name
        info = files[name]
        if info.get("bytes") != path.stat().st_size or info.get("sha256") != sha256(path):
            raise ValueError(f"Checksum/kích thước không khớp: {name}.")
    manifest = load_manifest(folder / MANIFEST, cfg)
    if (descriptor.get("snapshot_id") != manifest["snapshot_id"] or
            descriptor.get("collection") != manifest["collection"] or
            not re.fullmatch(r"[a-f0-9]{64}", descriptor.get("content_sha256", ""))):
        raise ValueError("Identity của bundle không khớp manifest.")
    return descriptor, manifest


def fingerprint(client, collection):
    """Scroll theo ID, hash cả vectors lẫn payload; bộ nhớ giới hạn một page."""
    digest = hashlib.sha256()
    offset, count = None, 0
    while True:
        points, offset = client.scroll(collection, limit=128, offset=offset,
            with_payload=True, with_vectors=True)
        for point in points:
            encoded = json.dumps({"id": str(point.id), "payload": point.payload, "vector": point.vector},
                sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
        count += len(points)
        if offset is None:
            return digest.hexdigest(), count


class Transfer:
    def __init__(self, cfg):
        parsed = urlsplit(cfg.qdrant_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("QDRANT_URL phải là HTTP(S), không chứa credentials/query.")
        self.cfg, self.base = cfg, cfg.qdrant_url.rstrip("/")
        self.http = requests.Session()
        if cfg.qdrant_api_key:
            self.http.headers["api-key"] = cfg.qdrant_api_key

    def close(self):
        self.http.close()

    def request(self, method, path, **kwargs):
        # Không tự retry mutation hoặc tắt TLS, không in body/headers lỗi ra terminal.
        response = self.http.request(method, self.base + path, timeout=(10, 300), **kwargs)
        response.raise_for_status()
        return response

    def version(self):
        # Chỉ retry GET khi service đang khởi động; không retry upload/mutation.
        deadline = time.monotonic() + 60
        while True:
            try:
                response = self.http.get(self.base + "/", timeout=(2, 2))
                if response.status_code not in {502, 503, 504}:
                    response.raise_for_status()
                    return response.json()["version"]
            except (requests.ConnectionError, requests.Timeout):
                pass
            if time.monotonic() >= deadline:
                raise ValueError("Qdrant chưa sẵn sàng sau 60 giây; kiểm URL/container/quyền mạng.")
            time.sleep(1)

    def store(self, manifest):
        return QdrantVectorStore(mode="docker", url=self.base, api_key=self.cfg.qdrant_api_key,
            collection_name=manifest["collection"], vector_dim=self.cfg.vector_dim, create_if_missing=False)

    def verify(self, manifest, expected_fingerprint=None):
        store = self.store(manifest)
        try:
            store.activate_snapshot(manifest["snapshot_id"], manifest["chunks"], manifest["doc_ids"])
            content_hash, count = fingerprint(store.client, manifest["collection"])
            if count != manifest["chunks"] or expected_fingerprint and content_hash != expected_fingerprint:
                raise ValueError("Collection khác gói KB về vectors/payload/count; không ghi đè.")
            return content_hash
        finally:
            store.close()

    def export(self, manifest_path, output):
        manifest = load_manifest(manifest_path, self.cfg)
        output = Path(output)
        if output.exists():
            descriptor, existing = inspect_bundle(output, self.cfg)
            if existing != manifest:
                raise ValueError("Thư mục đã có gói KB khác; chọn output mới.")
            return descriptor
        output.mkdir(parents=True)
        try:
            version = self.version()
            cluster = self.request("GET", "/cluster").json()["result"]
            if cluster.get("status") != "disabled":
                raise ValueError("Gói GĐ3 chỉ hỗ trợ Qdrant single-node; không xuất snapshot distributed.")
            content_hash = self.verify(manifest)
            collection = quote(manifest["collection"], safe="")
            snapshot = self.request("POST", f"/collections/{collection}/snapshots", params={"wait": "true"}).json()["result"]
            name = snapshot["name"]
            if not isinstance(name, str) or "/" in name or "\\" in name:
                raise ValueError("Qdrant trả tên snapshot không hợp lệ.")
            response = self.request("GET", f"/collections/{collection}/snapshots/{quote(name, safe='')}", stream=True)
            with response, (output / SNAPSHOT).open("xb") as stream:
                for chunk in response.iter_content(1024 * 1024):
                    stream.write(chunk)
            (output / MANIFEST).write_bytes(Path(manifest_path).read_bytes())
            # Nguồn phải giữ bất biến trong lúc export. Hash lần hai bắt được ghi đồng thời.
            if self.verify(manifest) != content_hash:
                raise ValueError("Collection thay đổi trong khi export; gói chưa được chấp nhận.")
            descriptor = {"schema_version": 1, "status": "ready", "single_node_collection": True,
                "qdrant_version": version, "collection": manifest["collection"],
                "snapshot_id": manifest["snapshot_id"], "content_sha256": content_hash,
                "files": {n: {"bytes": (output / n).stat().st_size, "sha256": sha256(output / n)}
                          for n in (MANIFEST, SNAPSHOT)}}
            save_manifest(output / DESCRIPTOR, descriptor)
            return descriptor
        except BaseException:
            # Chỉ xóa ba file do lần export này sở hữu, không đụng collection/server snapshot.
            for name in (MANIFEST, SNAPSHOT, DESCRIPTOR):
                (output / name).unlink(missing_ok=True)
            try:
                output.rmdir()
            except OSError:
                pass
            raise

    def restore(self, folder, manifest_out):
        folder, manifest_out = Path(folder), Path(manifest_out)
        descriptor, manifest = inspect_bundle(folder, self.cfg)
        if manifest_out.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Manifest runtime phải nằm ngoài bundle bất biến.")
        if manifest_out.exists() and json.loads(manifest_out.read_text(encoding="utf-8")) != manifest:
            raise ValueError("Manifest đích thuộc KB khác; chọn manifest-out mới.")
        if self.version() != descriptor["qdrant_version"]:
            raise ValueError("Dùng cùng Qdrant version với bundle trước khi restore.")
        if self.request("GET", "/cluster").json()["result"].get("status") != "disabled":
            raise ValueError("Restore GĐ3 chỉ hỗ trợ Qdrant single-node; không thay topology chung.")
        collection = quote(manifest["collection"], safe="")
        response = self.http.get(self.base + f"/collections/{collection}", timeout=(10, 30))
        if response.status_code == 404:
            with (folder / SNAPSHOT).open("rb") as stream:
                self.request("POST", f"/collections/{collection}/snapshots/upload",
                    params={"wait": "true", "priority": "snapshot", "checksum": descriptor["files"][SNAPSHOT]["sha256"]},
                    files={"snapshot": (SNAPSHOT, stream, "application/octet-stream")})
        else:
            response.raise_for_status()
            # Tồn tại: chỉ xác minh, tuyệt đối không gọi endpoint upload ghi đè.
        self.verify(manifest, descriptor["content_sha256"])
        manifest_out.parent.mkdir(parents=True, exist_ok=True)
        # Publish sau verify; file mới ghi atomic, không đưa secrets vào runtime manifest.
        save_manifest(manifest_out, manifest)
        return {"status": "verified", "snapshot_id": manifest["snapshot_id"],
                "collection": manifest["collection"], "documents": manifest["documents"], "chunks": manifest["chunks"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["export", "inspect", "restore", "verify"])
    parser.add_argument("--manifest", type=Path, help="Manifest ready phía Phú cho export.")
    parser.add_argument("--bundle", type=Path, required=True, help="Thư mục ba file bàn giao.")
    parser.add_argument("--manifest-out", type=Path, help="Manifest serving chỉ publish sau restore/verify.")
    parser.add_argument("--qdrant-url", help="Ưu tiên hơn QDRANT_URL; API key chỉ lấy từ môi trường.")
    args = parser.parse_args(argv)
    if args.action == "export" and not args.manifest or args.action == "restore" and not args.manifest_out:
        parser.error("export cần --manifest; restore cần --manifest-out.")
    cfg, transfer = RAGConfig(), None
    if args.qdrant_url:
        cfg.qdrant_url = args.qdrant_url
    try:
        if args.action == "inspect":
            descriptor, _ = inspect_bundle(args.bundle, cfg)
            result = descriptor
        else:
            transfer = Transfer(cfg)
            if args.action == "export":
                result = transfer.export(args.manifest, args.bundle)
            elif args.action == "restore":
                result = transfer.restore(args.bundle, args.manifest_out)
            else:
                descriptor, manifest = inspect_bundle(args.bundle, cfg)
                if transfer.version() != descriptor["qdrant_version"]:
                    raise ValueError("Qdrant version khác bundle.")
                transfer.verify(manifest, descriptor["content_sha256"])
                result = {"status": "verified", "snapshot_id": manifest["snapshot_id"]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"KB transfer: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"KB transfer lỗi ({type(exc).__name__}); không tự retry/force. Xem GUIDE_GD3.md.", file=sys.stderr)
        return 2
    finally:
        if transfer:
            transfer.close()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
