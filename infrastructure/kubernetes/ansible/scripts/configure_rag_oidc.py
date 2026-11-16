"""Plan/Apply/Verify issuer trên control plane; không đọc signing key hoặc token."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

import yaml


MANIFEST = Path("/etc/kubernetes/manifests/kube-apiserver.yaml")
BACKUPS = Path("/var/lib/nt548/oidc-apiserver-backups")
INTERNAL = "https://kubernetes.default.svc.cluster.local"
ISSUER = "https://nt548-g5-oidc-public-682849160611-a7c9.s3.ap-southeast-1.amazonaws.com"
JWKS_URI = ISSUER + "/openid/v1/jwks"
KEY_FLAGS = ("--service-account-issuer=", "--service-account-jwks-uri=", "--api-audiences=")


class MigrationError(ValueError):
    def __init__(self, message, backup, restored=False, api_ready=False):
        super().__init__(message)
        self.backup, self.restored, self.api_ready = backup, restored, api_ready


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def values(command, prefix):
    return [arg[len(prefix):] for arg in command if arg.startswith(prefix)]


def propose(document):
    require(document.get("apiVersion") == "v1" and document.get("kind") == "Pod", "Chỉ sửa static Pod kube-apiserver.")
    require(document["metadata"]["name"] == "kube-apiserver" and document["metadata"]["namespace"] == "kube-system", "Sai tên/namespace API server.")
    containers = document["spec"]["containers"]
    require(len(containers) == 1 and containers[0]["name"] == "kube-apiserver", "Chỉ hỗ trợ một container API server.")
    require(containers[0]["image"] == "registry.k8s.io/kube-apiserver:v1.36.5", "Version API server khác pin đã review.")
    command = containers[0]["command"]
    require(isinstance(command, list) and all(isinstance(x, str) for x in command), "Command API server không đúng kiểu.")
    require(values(command, "--service-account-key-file=") == ["/etc/kubernetes/pki/sa.pub"] and values(command, "--service-account-signing-key-file=") == ["/etc/kubernetes/pki/sa.key"], "Không đổi hoặc tự sinh signing key.")
    issuers = values(command, KEY_FLAGS[0])
    audiences = values(command, KEY_FLAGS[2])
    jwks = values(command, KEY_FLAGS[1])
    require(len(audiences) <= 1, "API audiences có nhiều flag ngoài baseline.")
    api_audiences = audiences[0].split(",") if audiences else [INTERNAL]
    require(INTERNAL in api_audiences and "sts.amazonaws.com" not in api_audiences and all(api_audiences), "Giữ audience API nội bộ, không đưa audience STS vào API.")
    migrated = issuers == [ISSUER, INTERNAL] and jwks == [JWKS_URI] and len(audiences) == 1
    require(migrated or (issuers == [INTERNAL] and not jwks), "Issuer/JWKS ngoài baseline hoặc migration dở dang; cần đối soát riêng.")
    result = copy.deepcopy(document)
    if not migrated:
        changed = []
        for arg in command:
            if arg.startswith(KEY_FLAGS[0]):
                changed += [KEY_FLAGS[0] + ISSUER, KEY_FLAGS[0] + INTERNAL]
            elif not arg.startswith(KEY_FLAGS[2]):
                changed.append(arg)
        changed += [KEY_FLAGS[1] + JWKS_URI, KEY_FLAGS[2] + ",".join(api_audiences)]
        result["spec"]["containers"][0]["command"] = changed
    stripped = lambda args: [x for x in args if not x.startswith(KEY_FLAGS)]
    require(stripped(result["spec"]["containers"][0]["command"]) == stripped(command), "Không được đổi flag ngoài identity.")
    return result, migrated, api_audiences


def kube_raw(route):
    result = subprocess.run(["/usr/bin/kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf", "get", "--raw=" + route, "--request-timeout=5s"], capture_output=True, text=True, timeout=10)
    require(result.returncode == 0, "Kubernetes API chưa trả lời thành công.")
    return result.stdout


def public_json(url):
    with urlopen(url, context=ssl.create_default_context(), timeout=15) as response:
        require(response.geturl() == url and response.status == 200, "OIDC public endpoint redirect/lỗi.")
        data = response.read(65537)
        require(len(data) <= 65536, "Public document lớn bất thường.")
        return json.loads(data)


def check_public_and_cluster():
    discovery = public_json(ISSUER + "/.well-known/openid-configuration")
    require(discovery.get("issuer") == ISSUER and discovery.get("jwks_uri") == JWKS_URI, "OIDC public discovery không khớp.")
    public = public_json(JWKS_URI)
    live = json.loads(kube_raw("/openid/v1/jwks"))
    require(public == live and bool(live.get("keys")), "Public JWKS không khớp signing keys của cluster.")
    return sha(json.dumps(live, sort_keys=True).encode())


def ready_nodes():
    require(kube_raw("/readyz").strip() == "ok", "API server chưa ready.")
    nodes = json.loads(kube_raw("/api/v1/nodes"))["items"]
    require({x["metadata"]["name"] for x in nodes} == {"control-plane", "worker-1", "worker-2"}, "Sai topology ba node.")
    require(all(any(c["type"] == "Ready" and c["status"] == "True" for c in x["status"]["conditions"]) for x in nodes), "Cần ba Node Ready.")


def verify_runtime():
    ready_nodes()
    discovery = json.loads(kube_raw("/.well-known/openid-configuration"))
    require(discovery.get("issuer") == ISSUER and discovery.get("jwks_uri") == JWKS_URI, "API đang chạy chưa dùng issuer/JWKS mới.")
    check_public_and_cluster()


def wait_ready(expected_issuer):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if kube_raw("/readyz").strip() == "ok":
                discovery = json.loads(kube_raw("/.well-known/openid-configuration"))
                if discovery.get("issuer") == expected_issuer:
                    return True
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
        time.sleep(3)
    return False


def atomic_write(path, content):
    require(not path.is_symlink(), "Không ghi qua symlink.")
    BACKUPS.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(not BACKUPS.is_symlink() and BACKUPS.resolve() == BACKUPS, "Backup path không được là symlink.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=BACKUPS, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        # File tạm nằm ngoài thư mục kubelet theo dõi; rename trên cùng filesystem.
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def operate(action, expected_manifest_sha="", expected_helper_sha="", helper_sha=""):
    require(action in ("plan", "apply", "verify"), "Sai action.")
    require(MANIFEST.is_file() and not MANIFEST.is_symlink(), "Thiếu manifest hoặc manifest là symlink.")
    metadata = MANIFEST.stat()
    require(metadata.st_uid == os.geteuid() and metadata.st_mode & 0o022 == 0, "Manifest sai owner hoặc cho người khác ghi.")
    original = MANIFEST.read_bytes()
    document = yaml.safe_load(original)
    desired, migrated, audiences = propose(document)
    ready_nodes()
    public_sha = check_public_and_cluster()
    runtime = json.loads(kube_raw("/.well-known/openid-configuration"))
    require(runtime.get("issuer") == (ISSUER if migrated else INTERNAL), "Manifest và issuer API live không khớp.")
    report = {"action": action, "status": "NO_CHANGE" if migrated else "WOULD_UPDATE_APISERVER_IDENTITY",
              "manifest_sha256": sha(original), "helper_sha256": helper_sha, "public_jwks_sha256": public_sha,
              "service_account_issuers": [ISSUER, INTERNAL], "jwks_uri": JWKS_URI, "preserve_api_audiences": audiences,
              "changed": False, "private_key_read": False, "token_created": False,
              "sts_federation_verified": False, "recovery": "restore original manifest if API fails to return ready within 120s"}
    if action == "plan":
        return report
    if action == "verify" or migrated:
        verify_runtime()
        report["status"] = "APISERVER_OIDC_VERIFIED"
        return report
    require(re.fullmatch(r"[a-f0-9]{64}", expected_manifest_sha or "") and expected_manifest_sha == sha(original), "Manifest đã đổi hoặc thiếu SHA từ Plan; Plan lại.")
    require(expected_helper_sha == helper_sha and re.fullmatch(r"[a-f0-9]{64}", helper_sha or ""), "Helper đã đổi hoặc thiếu SHA từ Plan; Plan lại.")
    backup = BACKUPS / (sha(original) + ".yaml")
    BACKUPS.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(not BACKUPS.is_symlink() and not backup.is_symlink(), "Backup không được là symlink.")
    if backup.exists():
        require(backup.read_bytes() == original, "Backup trước đó khác nội dung.")
    else:
        with backup.open("xb") as handle:
            handle.write(original)
        backup.chmod(0o600)
    require(MANIFEST.read_bytes() == original, "Manifest đổi sau preflight; dừng trước ghi.")
    replacement = yaml.safe_dump(desired, sort_keys=False).encode()
    atomic_write(MANIFEST, replacement)
    try:
        require(wait_ready(ISSUER), "API chưa ready với issuer mới sau cập nhật.")
        verify_runtime()
    except (ValueError, OSError, subprocess.SubprocessError):
        # Chỉ phục hồi đúng manifest vừa backup, không force hoặc đổi key.
        if MANIFEST.read_bytes() != replacement:
            raise MigrationError("Manifest đã bị bên khác thay; không tự ghi đè để rollback.", backup)
        try:
            atomic_write(MANIFEST, original)
        except (ValueError, OSError) as restore_error:
            raise MigrationError("Không phục hồi được manifest; cần recovery trực tiếp từ backup ngoài manifests.", backup) from restore_error
        recovered = wait_ready(INTERNAL)
        raise MigrationError("Đã phục hồi manifest cũ; " + ("API ready, cần đối soát lỗi migration." if recovered else "API chưa ready; cần recovery theo backup ngoài manifests."), backup, restored=True, api_ready=recovered)
    report.update(status="APISERVER_OIDC_APPLIED", changed=True, backup=str(backup))
    return report


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "apply", "verify"), default="plan")
    parser.add_argument("--expected-manifest-sha", default="")
    parser.add_argument("--expected-helper-sha", default="")
    args = parser.parse_args()
    require(os.geteuid() == 0, "Helper phải chạy qua Ansible become trên control plane.")
    source = sys.orig_argv[2] if "-c" in sys.orig_argv[:2] else Path(__file__).read_text()
    print(json.dumps(operate(args.action, args.expected_manifest_sha, args.expected_helper_sha, sha(source.encode())), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except MigrationError as error:
        print(json.dumps({"status": "ROLLED_BACK" if error.restored and error.api_ready else "RECOVERY_REQUIRED", "message": str(error), "changed": True, "restored": error.restored, "api_ready": error.api_ready, "backup": str(error.backup)}, ensure_ascii=False))
        sys.exit(1)
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error), "changed": False}, ensure_ascii=False))
        sys.exit(1)
