#!/usr/bin/env python3
"""Build/verify image Alpine chứa bundle plugin thử; không push hoặc deploy."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

BASE = "alpine@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2"
PREPARE_SHA = "86e1344d1eaaa5995131bbe7942101362db866d9ec8a2594f9bc591ec9a4179c"
ROOT = Path(__file__).resolve().parents[3]
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
SHA = re.compile(r"[0-9a-f]{64}")
TAG = re.compile(r"nt548-jenkins-plugin-candidate:alpine-[a-z0-9][a-z0-9_.-]{0,50}")
PACKAGES = ("busybox=1.37.0-r31", "busybox-binsh=1.37.0-r31", "ssl_client=1.37.0-r31", "libcrypto3=3.5.10-r0", "libssl3=3.5.10-r0")


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def validate(archive, lock, prepare):
    if archive.is_symlink() or not archive.is_file() or ROOT in archive.resolve().parents:
        raise ValueError("Archive phải là file thường ngoài Git")
    if prepare.is_symlink() or not prepare.is_file() or digest(prepare) != PREPARE_SHA:
        raise ValueError("Script prepare không khớp SHA đã review")
    if not SHA.fullmatch(lock.get("archive_sha256", "")) or digest(archive) != lock["archive_sha256"]:
        raise ValueError("SHA archive không khớp lock")
    entries = lock.get("plugins")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 300:
        raise ValueError("Danh sách plugin không hợp lệ")
    expected = {}
    for entry in entries:
        name, sha = entry.get("name"), entry.get("sha256")
        if not isinstance(name, str) or not NAME.fullmatch(name) or not isinstance(sha, str) or not SHA.fullmatch(sha) or name + ".jpi" in expected:
            raise ValueError("Tên/hash plugin sai hoặc trùng")
        expected[name + ".jpi"] = sha
    with tarfile.open(archive, "r:") as tar:
        members = tar.getmembers()
        if len(members) != len(expected) or {x.name for x in members} != set(expected):
            raise ValueError("Tập plugin trong archive khác lock")
        for member in members:
            if not member.isfile() or not 0 < member.size <= 100_000_000:
                raise ValueError("Loại/kích thước plugin không hợp lệ")
            stream = tar.extractfile(member)
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
            if h.hexdigest() != expected[member.name]:
                raise ValueError("Hash plugin sai: " + member.name)
    return expected


def run(args):
    if not TAG.fullmatch(args.image_tag):
        raise ValueError("Tag không thuộc namespace image thử")
    if args.patched and (not args.apk_ca or not args.apk_ca.is_file() or args.apk_ca.is_symlink()):
        raise ValueError("Bản vá cần file CA công khai")
    lock = json.loads(args.lock.read_text(encoding="utf-8-sig"))
    expected = validate(args.archive, lock, args.prepare)
    subprocess.run(["docker", "image", "inspect", BASE], stdout=subprocess.DEVNULL, check=True)
    result = {"status": "ALPINE_PLUGIN_IMAGE_PLAN", "plugins": len(expected),
              "base_image": BASE, "prepare_sha256": PREPARE_SHA,
              "archive_sha256": lock["archive_sha256"], "tag": args.image_tag,
              "pushed": False, "deployed": False, "experimental": True,
              "patched": args.patched, "packages": list(PACKAGES) if args.patched else []}
    if args.action == "plan":
        return result
    base = Path.home() / ".local/share/nt548/jenkins-plugin-review"
    if args.action == "build":
        exists = subprocess.run(["docker", "image", "inspect", args.image_tag],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if exists:
            raise ValueError("Tag đã có; không ghi đè")
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="alpine-plugin-build-", dir=base) as temp:
            context = Path(temp)
            plugins = context / "plugins"
            plugins.mkdir()
            with tarfile.open(args.archive, "r:") as tar:
                for member in tar.getmembers():
                    if not member.isfile() or member.name not in expected:
                        raise ValueError("Archive thay đổi sau validate")
                    target = plugins / member.name
                    with tar.extractfile(member) as src, target.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    if digest(target) != expected[member.name]:
                        raise ValueError("Plugin thay đổi sau validate")
            if digest(args.archive) != lock["archive_sha256"]:
                raise ValueError("Archive thay đổi")
            shutil.copyfile(args.prepare, context / "prepare-plugins.sh")
            if digest(context / "prepare-plugins.sh") != PREPARE_SHA:
                raise ValueError("Script thay đổi")
            (context / "plugins.sha256").write_text(
                "".join(f"{expected[n]}  {n}\n" for n in sorted(expected)), encoding="utf-8")
            upgrade = ""
            if args.patched:
                upgrade = ("RUN --mount=type=secret,id=nt548ca,target=/tmp/ca.pem,required=true "
                           "SSL_CERT_FILE=/tmp/ca.pem apk add --no-cache --upgrade " + " ".join(PACKAGES) + "\n")
            (context / "Dockerfile").write_text(
                f"FROM {BASE}\n" + upgrade + "COPY --chown=1000:1000 plugins/ /opt/nt548-plugins/\n"
                "COPY --chmod=0444 plugins.sha256 /opt/nt548-plugins.sha256\n"
                "COPY --chmod=0555 prepare-plugins.sh /usr/local/bin/nt548-prepare-plugins\n",
                encoding="utf-8")
            command = ["docker", "build", "--network", "default" if args.patched else "none",
                       "--tag", args.image_tag]
            if args.patched:
                command += ["--secret", f"id=nt548ca,src={args.apk_ca}"]
            subprocess.run(command + [str(context)], check=True)
        result["status"] = "ALPINE_PLUGIN_IMAGE_BUILT_LOCAL"
        return result
    image_id = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", args.image_tag], text=True).strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise ValueError("Image ID sai")
    if args.patched:
        installed = subprocess.check_output(
            ["docker", "run", "--rm", "--network", "none", "--read-only", "--memory", "128m",
             "--entrypoint", "apk", image_id, "--no-network", "info", "-v"], text=True).splitlines()
        expected_packages = {p.replace("=", "-", 1) for p in PACKAGES}
        if not expected_packages.issubset(set(installed)):
            raise ValueError("Package đã cài khác version được pin")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="alpine-plugin-verify-", dir=base) as temp:
        home, staging = Path(temp) / "home", Path(temp) / "staging"
        home.mkdir()
        staging.mkdir()
        marker = home / "initialization-completed"
        marker.touch()
        command = ["docker", "run", "--rm", "--network", "none", "--read-only", "--memory", "128m",
                   "--user", f"{os.getuid()}:{os.getgid()}",
                   "--mount", f"type=bind,src={home},dst=/var/jenkins_home,readonly",
                   "--mount", f"type=bind,src={staging},dst=/var/jenkins_plugins",
                   "--entrypoint", "/usr/local/bin/nt548-prepare-plugins", image_id]
        for _ in range(2):
            subprocess.run(command, stdout=subprocess.DEVNULL, check=True)
        actual = {p.name: digest(p) for p in staging.iterdir() if p.is_file() and not p.is_symlink()}
        if actual != expected or len(list(staging.iterdir())) != len(expected):
            raise ValueError("Image staging không khớp lock")
        marker.unlink()
        if subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            raise ValueError("Không chặn marker còn thiếu")
    result.update({"status": "ALPINE_PLUGIN_IMAGE_VERIFIED_LOCAL", "image_id": image_id,
                   "rerun_ok": True, "missing_marker_blocked": True})
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", choices=("plan", "build", "verify"), required=True)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--lock", type=Path, required=True)
    p.add_argument("--prepare", type=Path, required=True)
    p.add_argument("--image-tag", required=True)
    p.add_argument("--patched", action="store_true")
    p.add_argument("--apk-ca", type=Path, help="CA public để xác minh HTTPS của apk")
    print(json.dumps(run(p.parse_args()), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        print(f"[ERROR] Image Alpine chưa đạt: {exc}", file=sys.stderr)
        sys.exit(1)