#!/usr/bin/env python3
"""Tạo bundle plugin thử trong thư mục mới ngoài Git; không cài Jenkins."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("plugin_plan", Path(__file__).with_name("plan_pr_plugins.py"))
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)
# Tên và version tách riêng; đây là phiên bản plugin công khai, không phải key.
PROPOSALS = tuple(f"{name}:{version}" for name, version in (
    ("workflow-durable-task-step",
     "1464.v2d3f5c68f84c"),
    ("bouncycastle-api",
     "2.30.1.83-289.v8426fcd19371"),
    ("durable-task",
     "664.v2b_e7a_dfff66c"),
    ("pipeline-model-extensions",
     "2.2277.v00573e73ddf1"),
    ("github",
     "1.46.0.1"),
    ("pipeline-stage-step",
     "322.vecffa_99f371c"),
    ("pipeline-model-api",
     "2.2277.v00573e73ddf1"),
    ("joda-time-api",
     "2.14.0-149.v1c3ce991d1b_9"),
))


def manifest(path):
    with zipfile.ZipFile(path) as z:
        data = z.read("META-INF/MANIFEST.MF").decode("utf-8")
    # Thuộc tính manifest có thể tiếp tục ở dòng bắt đầu bằng dấu cách.
    joined = re.sub(r"\r?\n ", "", data)
    fields = {}
    for line in joined.splitlines():
        if ": " in line:
            key, value = line.split(": ", 1)
            fields[key] = value
    return fields.get("Short-Name"), fields.get("Plugin-Version")


def validate_plugins(directory, required):
    files = sorted(directory.glob("*.jpi"))
    if not files or len(files) > 300:
        raise ValueError("Số lượng plugin không hợp lệ")
    entries = []
    seen = set()
    total = 0
    for file in files:
        if not file.is_file() or file.is_symlink() or not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.jpi", file.name):
            raise ValueError("File plugin không hợp lệ")
        size = file.stat().st_size
        total += size
        if size <= 0 or size > 100_000_000 or total > 1_000_000_000:
            raise ValueError("Plugin vượt giới hạn")
        name, version = manifest(file)
        if name != file.stem or not isinstance(version, str) or not planner.VERSION.fullmatch(version) or name in seen:
            raise ValueError("Manifest plugin không khớp file")
        seen.add(name)
        entries.append({"name": name, "version": version, "sha256": planner.digest(file)})
    actual = {x["name"]: x["version"] for x in entries}
    for item in required:
        name, version = item.split(":", 1)
        if actual.get(name) != version:
            raise ValueError("Version plugin trực tiếp không khớp: " + name)
    return entries


def build(args):
    for path, sha in ((args.manager, args.manager_sha256), (args.war, args.war_sha256)):
        if not planner.SHA.fullmatch(sha) or planner.digest(path) != sha:
            raise ValueError("WAR hoặc Plugin Manager sai SHA-256")
    lock = json.loads(args.lock.read_text(encoding="utf-8-sig"))
    required = planner.lock_plugins(lock, PROPOSALS)
    parent = args.output.parent.resolve(strict=True)
    root = ROOT.resolve()
    if parent == root or root in parent.parents or any((p / ".git").exists() for p in (parent, *parent.parents)):
        raise ValueError("Đầu ra phải ngoài Git")
    output = parent / args.output.name
    if output.exists() or output.is_symlink():
        raise ValueError("Thư mục đầu ra đã tồn tại")
    if not args.truststore.is_file():
        raise ValueError("Thiếu truststore CA")
    if args.action == "plan":
        return {"status": "CANDIDATE_BUNDLE_PLAN", "plugin_requests": len(required),
                "output": str(output), "downloaded": False, "installed": False}
    # Ghi vào thư mục tạm cùng filesystem, chỉ publish sau khi toàn bộ check qua.
    with tempfile.TemporaryDirectory(prefix=".plugin-candidate-", dir=parent) as tmp:
        tmp = Path(tmp)
        plugins = tmp / "plugins"
        plugins.mkdir()
        env = os.environ.copy()
        for key in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "JENKINS_UC",
                    "JENKINS_UC_EXPERIMENTAL", "JENKINS_UC_DOWNLOAD", "JENKINS_PLUGIN_INFO",
                    "JENKINS_INCREMENTALS_REPO_MIRROR"):
            env.pop(key, None)
        command = [str(args.java), f"-Duser.home={tmp}", f"-Djavax.net.ssl.trustStore={args.truststore}",
                   "-jar", str(args.manager), "--war", str(args.war), "--plugin-download-directory", str(plugins),
                   "--latest", "false", "--plugins", *required]
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=600, env=env)
        if proc.returncode != 0:
            raise ValueError("Plugin Manager tải thất bại: " + (proc.stderr + "\n" + proc.stdout)[-3000:])
        entries = validate_plugins(plugins, required)
        bundle = tmp / "candidate.tar"
        with tarfile.open(bundle, "w", format=tarfile.PAX_FORMAT) as tar:
            for entry in entries:
                file = plugins / (entry["name"] + ".jpi")
                info = tarfile.TarInfo(file.name)
                info.mode, info.uid, info.gid, info.mtime = 0o600, 0, 0, 0
                info.uname = info.gname = ""
                info.size = file.stat().st_size
                with file.open("rb") as source:
                    tar.addfile(info, source)
        candidate_lock = {"base_image": lock["base_image"], "archive_sha256": planner.digest(bundle),
                          "plugins": entries}
        (tmp / "plugins.lock.json").write_text(json.dumps(candidate_lock, indent=2) + "\n", encoding="utf-8")
        # File log có thể chứa URL nguồn; không chứa key hay giá trị môi trường.
        (tmp / "plugin-manager.log").write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
        (tmp / "source.json").write_text(json.dumps({"original_lock_sha256": planner.digest(args.lock),
            "war_sha256": args.war_sha256, "manager_sha256": args.manager_sha256,
            "requests": required, "security_scan_verified": False, "source_verified": False,
            "runtime_verified": False}, indent=2) + "\n", encoding="utf-8")
        # Không giữ bản giải nén thừa: bundle là artifact cần review.
        import shutil
        shutil.rmtree(plugins)
        os.rename(tmp, output)
    return {"status": "CANDIDATE_BUNDLE_CREATED", "output": str(output), "plugins": len(entries),
            "archive_sha256": candidate_lock["archive_sha256"], "installed": False,
            "security_scan_verified": False, "source_verified": False, "runtime_verified": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", choices=("plan", "build"), required=True)
    for flag in ("java", "manager", "war", "lock", "output", "truststore"):
        p.add_argument("--" + flag, type=Path, required=True)
    p.add_argument("--manager-sha256", required=True)
    p.add_argument("--war-sha256", required=True)
    args = p.parse_args()
    print(json.dumps(build(args), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, zipfile.BadZipFile, subprocess.TimeoutExpired) as exc:
        print(f"[ERROR] Không tạo bundle: {exc}", file=sys.stderr)
        sys.exit(1)