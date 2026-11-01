"""Các lệnh Docker cố định của job; không shell command string hoặc nhận secrets model."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import re


def safe_environment():
    names = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "HOME", "USERPROFILE", "TEMP", "TMP",
             "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
             "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
             "PROGRAMFILES(X86)", "SYSTEMDRIVE", "ALLUSERSPROFILE", "DOCKER_CLI_PLUGIN_EXTRA_DIRS"}
    return {key: value for key, value in os.environ.items() if key.upper() in names}


def capture(args, env, timeout=30):
    result = subprocess.run(["docker", *args], env=env, text=True, encoding="utf-8", errors="replace",
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if result.returncode:
        raise RuntimeError("Docker read-only preflight thất bại")
    return result.stdout.strip()


def verify_local_engine(env):
    capture(["compose", "version"], env)
    endpoint = env.get("DOCKER_HOST")
    if not endpoint:
        context = json.loads(capture(["context", "inspect"], env))[0]
        endpoint = context["Endpoints"]["docker"]["Host"]
    if not endpoint.startswith(("unix://", "npipe://")):
        raise ValueError("Runner chỉ nhận Docker local unix/npipe; không chạy trên engine remote")
    info = json.loads(capture(["info", "--format", "{{json .}}"], env))
    if info["OSType"] != "linux":
        raise ValueError("Cần Docker Linux containers")
    return {key: info[key] for key in ("OSType", "NCPU", "MemTotal", "DockerRootDir", "ServerVersion")}


def inspect_bundle(folder):
    folder = Path(folder)
    paths = {name: folder/name for name in ("bundle.json", "kb-manifest.json", "collection.snapshot")}
    if any(p.is_symlink() or not p.is_file() for p in paths.values()):
        raise ValueError("Bundle phải đủ ba file thường, không symlink")
    descriptor = json.loads(paths["bundle.json"].read_text(encoding="utf-8"))
    if descriptor.get("status") != "ready" or set(descriptor.get("files", {})) != {"kb-manifest.json", "collection.snapshot"}:
        raise ValueError("Descriptor bundle chưa ready/sai schema")
    for name, spec in descriptor["files"].items():
        digest = hashlib.sha256()
        with paths[name].open("rb") as stream:
            for block in iter(lambda: stream.read(1024*1024), b""):
                digest.update(block)
        if digest.hexdigest() != spec["sha256"] or paths[name].stat().st_size != spec["bytes"]:
            raise ValueError("Checksum bundle không khớp")
    return descriptor


def reuse_candidate(report_path, source_hashes, env):
    previous = json.loads(Path(report_path).read_text(encoding="utf-8"))
    identity = previous.get("candidate_image_id", "")
    if (previous.get("status") != "PASS" or previous.get("paid") is not False
            or previous.get("source_sha256") != source_hashes or not re.fullmatch(r"sha256:[a-f0-9]{64}", identity)):
        raise ValueError("Candidate report chưa PASS hoặc source/image identity khác")
    actual = capture(["image", "inspect", identity, "--format", "{{.Id}}"], env)
    if actual != identity:
        raise ValueError("Image trong candidate report không còn trên engine local")
    return identity


class DockerJob:
    def __init__(self, root, output, project, image, env):
        self.root, self.output, self.project, self.image, self.env = Path(root), Path(output), project, image, env
        self.prefix = ["compose", "-p", project, "-f", str(self.root/"rag_prototype/compose.ci.yaml")]
        self.steps = []

    def run(self, name, args, timeout=900, compose=True):
        print("[CI] " + name, flush=True)
        started = time.monotonic()
        log = self.output/(name + ".log")
        with log.open("w", encoding="utf-8") as stream:
            result = subprocess.run(["docker", *(self.prefix if compose else []), *args], env=self.env,
                                    stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
        code = result.returncode
        self.steps.append({"name": name, "exit_code": code, "seconds": round(time.monotonic()-started, 3), "log": log.name})
        return code

    def containers(self):
        return capture([*self.prefix, "ps", "-aq"], self.env).split()

    def cleanup(self):
        # Runner đã chặn project tồn tại trước run; Compose chỉ xóa volumes của project job mới.
        return self.run("cleanup", ["down", "--volumes", "--remove-orphans"], timeout=120)
