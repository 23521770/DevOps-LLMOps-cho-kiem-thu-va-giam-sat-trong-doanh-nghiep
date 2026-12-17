#!/usr/bin/env python3
"""Plan/Apply/Verify dọn artifact build cũ trên Jenkins CI agent.

Chỉ xóa các thư mục review do runner tạo ở ngoài checkout; không đụng workspace,
Jenkins home, BuildKit cache hay Kubernetes. Mặc định giữ lại mọi mục mới hơn
10 phút để tránh chạm vào một lượt build đang hoạt động.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time


ROOTS = (
    ("rag", Path("/var/lib/jenkins-agent/rag-image-reviews"), "run-"),
    ("frontend", Path("/var/lib/jenkins-agent/frontend-image-reviews"), "run-"),
    ("rag-oci", Path.home() / ".cache/nt548/rag-image-reviews", "oci-"),
)


def fail(message: str) -> None:
    raise ValueError(message)


def checksum(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def candidates(min_age_minutes: float) -> list[dict[str, object]]:
    if min_age_minutes < 1:
        fail("min-age-minutes phải >= 1")
    now = time.time()
    result: list[dict[str, object]] = []
    for kind, root, prefix in ROOTS:
        if root.exists() and (root.is_symlink() or not root.is_dir()):
            fail(f"Artifact root không hợp lệ: {root}")
        if not root.exists():
            continue
        for item in sorted(root.iterdir()):
            if not item.name.startswith(prefix) or item.is_symlink() or not item.is_dir():
                continue
            age = now - item.stat().st_mtime
            if age < min_age_minutes * 60:
                continue
            result.append({
                "kind": kind,
                "path": str(item),
                "name": item.name,
                "bytes": sum(
                    entry.stat().st_size
                    for entry in item.rglob("*")
                    if entry.is_file() and not entry.is_symlink()
                ),
                "mtime": item.stat().st_mtime,
            })
    return result


def plan(min_age_minutes: float) -> dict[str, object]:
    require_user()
    items = candidates(min_age_minutes)
    payload: dict[str, object] = {
        "status": "CI_ARTIFACT_CLEANUP_PLAN",
        "min_age_minutes": min_age_minutes,
        "items": items,
        "deleted": False,
        "workspace_touched": False,
        "jenkins_home_touched": False,
    }
    payload["plan_sha256"] = checksum(payload)
    return payload


def require_user() -> None:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        fail("Không chạy cleanup bằng root")


def apply(plan_data: dict[str, object]) -> dict[str, object]:
    require_user()
    if plan_data.get("status") != "CI_ARTIFACT_CLEANUP_PLAN" or plan_data.get("deleted") is not False:
        fail("Plan cleanup không hợp lệ")
    plan_sha = plan_data.get("plan_sha256")
    unsigned = dict(plan_data)
    unsigned.pop("plan_sha256", None)
    if not isinstance(plan_sha, str) or plan_sha != checksum(unsigned):
        fail("Checksum Plan cleanup không khớp")
    paths = plan_data.get("items")
    if not isinstance(paths, list):
        fail("Plan thiếu danh sách artifact")
    removed: list[str] = []
    for record in paths:
        if not isinstance(record, dict) or not isinstance(record.get("path"), str):
            fail("Mục cleanup không hợp lệ")
        path = Path(record["path"])
        if path.is_symlink() or not path.is_dir():
            fail(f"Mục cleanup không an toàn: {path}")
        allowed = any(path.parent == root and path.name == record.get("name") and path.name.startswith(prefix)
                      for _, root, prefix in ROOTS)
        if not allowed:
            fail(f"Mục cleanup ngoài phạm vi: {path}")
        shutil.rmtree(path)
        removed.append(str(path))
    return {**plan_data, "status": "CI_ARTIFACT_CLEANUP_APPLIED", "deleted": True, "removed": removed}


def verify(plan_data: dict[str, object]) -> dict[str, object]:
    if plan_data.get("status") != "CI_ARTIFACT_CLEANUP_APPLIED" or plan_data.get("deleted") is not True:
        fail("Kết quả Apply cleanup không hợp lệ")
    for record in plan_data.get("items", []):
        if Path(record["path"]).exists():
            fail(f"Artifact vẫn còn sau cleanup: {record['path']}")
    return {**plan_data, "status": "CI_ARTIFACT_CLEANUP_VERIFIED", "verified": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "apply", "verify"), required=True)
    parser.add_argument("--min-age-minutes", type=float, default=10)
    parser.add_argument("--plan-file", required=True)
    args = parser.parse_args()
    try:
        plan_file = Path(args.plan_file)
        if not plan_file.is_absolute() or plan_file.is_symlink():
            fail("plan-file phải là file tuyệt đối, không phải symlink")
        if args.action == "plan":
            result = plan(args.min_age_minutes)
            plan_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            plan_file.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        else:
            result = json.loads(plan_file.read_text(encoding="utf-8"))
            result = apply(result) if args.action == "apply" else verify(result)
            if args.action == "apply":
                plan_file.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        print(json.dumps({"status": "CI_ARTIFACT_CLEANUP_ERROR", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
