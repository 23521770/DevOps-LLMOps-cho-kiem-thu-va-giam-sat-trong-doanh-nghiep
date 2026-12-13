#!/usr/bin/env python3
"""Plan/Apply/Verify publish image cloudflared đã quét vào ECR Sydney; không deploy."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ACCOUNT = "685623625363"
REGION = "ap-southeast-2"
REPOSITORY = "nt548-g5-rag-api"
REGISTRY = ACCOUNT + ".dkr.ecr." + REGION + ".amazonaws.com"
URI = REGISTRY + "/" + REPOSITORY
TAG = "cloudflared-2026-12-0-distroless-b3ad66008b92"
LOCAL_IMAGE = "nt548-cloudflared:local-candidate"
ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = ROOT / "infrastructure/jenkins/images/cloudflared/Dockerfile"
REPORT = Path(os.environ.get("LOCALAPPDATA", "")) / "nt548/jenkins-cloudflare-tunnel/patched-trivy.json"
CA = Path(os.environ.get("LOCALAPPDATA", "")) / "nt548-aws-ca-bundle.pem"
RECEIPT = Path(os.environ.get("LOCALAPPDATA", "")) / "nt548/jenkins-cloudflare-tunnel/ecr-plan.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest_json(data):
    return sha(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


def invoke(args, env=None, allow_error=False):
    result = subprocess.run(args, capture_output=True, text=True, env=env, timeout=600)
    if result.returncode and not allow_error:
        raise ValueError("Lệnh " + Path(args[0]).name + " thất bại; đối chiếu trạng thái trước khi chạy lại.")
    return result


def aws(*args, allow_error=False):
    require(CA.is_file(), "Thiếu CA bundle AWS.")
    return invoke(["aws", "--profile", "nt548-new", "--region", REGION,
                   "--ca-bundle", str(CA), *args, "--output", "json"], allow_error=allow_error)


def identity_and_repo():
    forbidden = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                 "AWS_SHARED_CREDENTIALS_FILE", "AWS_CONFIG_FILE", "AWS_WEB_IDENTITY_TOKEN_FILE",
                 "AWS_CONTAINER_CREDENTIALS_FULL_URI", "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI")
    require(not any(os.environ.get(key) for key in forbidden) and
            not any(value for key, value in os.environ.items() if key.startswith("AWS_ENDPOINT_URL")),
            "Có AWS credential hoặc endpoint override trong môi trường; bỏ override trước khi chạy.")
    ident = json.loads(aws("sts", "get-caller-identity").stdout)
    require(ident.get("Account") == ACCOUNT, "Sai tài khoản AWS.")
    repos = json.loads(aws("ecr", "describe-repositories", "--repository-names", REPOSITORY).stdout).get("repositories", [])
    require(len(repos) == 1 and repos[0].get("repositoryUri") == URI and
            repos[0].get("imageTagMutability") == "IMMUTABLE", "Sai ECR hoặc tag không immutable.")


def registry_digest():
    result = aws("ecr", "describe-images", "--repository-name", REPOSITORY,
                 "--image-ids", "imageTag=" + TAG, allow_error=True)
    if result.returncode:
        if "ImageNotFoundException" in result.stderr:
            return None
        raise ValueError("Không đọc được image ECR; kiểm quyền hoặc kết nối.")
    images = json.loads(result.stdout).get("imageDetails", [])
    require(len(images) == 1 and re.fullmatch(r"sha256:[0-9a-f]{64}", images[0].get("imageDigest", "")), "ECR trả digest không hợp lệ.")
    return images[0]["imageDigest"]


def inspect_candidate():
    image = json.loads(invoke(["docker", "image", "inspect", LOCAL_IMAGE]).stdout)[0]
    descriptor = image.get("Descriptor", {}).get("digest", "")
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", descriptor) is not None and
            image.get("Os") == "linux" and image.get("Architecture") == "amd64", "Image local sai digest/kiến trúc.")
    report_bytes = REPORT.read_bytes()
    report = json.loads(report_bytes)
    created = datetime.fromisoformat(report["CreatedAt"].replace("Z", "+00:00"))
    age = datetime.now(timezone.utc) - created.astimezone(timezone.utc)
    require(timedelta(0) <= age < timedelta(hours=72), "Report scan quá hạn hoặc thời gian không hợp lệ.")
    require(report.get("SchemaVersion") == 2 and report.get("ArtifactType") == "container_image", "Sai report scan.")
    results = report.get("Results") or []
    require({"debian", "gobinary"}.issubset({x.get("Type") for x in results}), "Report thiếu mục quét Debian/Go.")
    require(not [v for row in results for v in (row.get("Vulnerabilities") or [])
                 if v.get("Severity") in ("HIGH", "CRITICAL")], "Image có HIGH/CRITICAL.")
    require(report.get("Metadata", {}).get("DiffIDs") == image.get("RootFS", {}).get("Layers"), "Các lớp image không khớp report.")
    with tempfile.TemporaryDirectory(prefix="nt548-cloudflared-") as directory:
        archive = Path(directory) / "image.tar"
        invoke(["docker", "save", "--output", str(archive), LOCAL_IMAGE])
        with tarfile.open(archive) as tar:
            manifests = json.load(tar.extractfile("manifest.json"))
        require(len(manifests) == 1, "Archive có nhiều image.")
        config = manifests[0]["Config"].rsplit("/", 1)[-1].removesuffix(".json")
        require(report["Metadata"].get("ImageID") == "sha256:" + config, "Image config không khớp report.")
    return {"local_image": LOCAL_IMAGE, "index_digest": descriptor,
            "image_config": report["Metadata"]["ImageID"], "report_sha256": sha(report_bytes),
            "dockerfile_sha256": sha(DOCKERFILE.read_bytes()), "script_sha256": sha(Path(__file__).read_bytes()),
            "report_created": report["CreatedAt"], "tag": TAG, "repository": URI}


def current():
    identity_and_repo()
    image = inspect_candidate()
    return image, registry_digest()


def plan():
    binding, present = current()
    require(present is None, "Tag ECR đã tồn tại; không ghi đè.")
    body = {"binding": binding, "created": datetime.now(timezone.utc).isoformat()}
    receipt = dict(body, plan_sha256=digest_json(body))
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    with RECEIPT.open("x", encoding="utf-8") as output:
        json.dump(receipt, output, sort_keys=True)
    return {"status": "CLOUDFLARED_ECR_PLAN", "plan_sha256": receipt["plan_sha256"],
            "repository": URI, "tag": TAG, "index_digest": binding["index_digest"],
            "high_critical": 0, "pushed": False, "receipt": str(RECEIPT)}


def load_receipt(expected):
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    body = {"binding": receipt["binding"], "created": receipt["created"]}
    require(re.fullmatch(r"[0-9a-f]{64}", expected or "") and expected == receipt["plan_sha256"] == digest_json(body),
            "Plan SHA không khớp.")
    created = datetime.fromisoformat(receipt["created"])
    require(timedelta(0) <= datetime.now(timezone.utc) - created < timedelta(hours=2), "Plan quá hạn; lập Plan mới sau đối soát.")
    return receipt


def operate(action, expected):
    receipt = load_receipt(expected)
    binding, present = current()
    require(binding == receipt["binding"], "Image, report hoặc source khác Plan; dừng.")
    if action == "verify":
        require(present == binding["index_digest"], "ECR chưa có đúng digest; đối soát, không tự push lại.")
        return {"status": "CLOUDFLARED_ECR_VERIFIED", "digest": present, "deployed": False}
    require(present is None, "Tag đã tồn tại; không tự ghi đè hoặc retry.")
    target = URI + ":" + TAG
    with tempfile.TemporaryDirectory(prefix="nt548-ecr-config-") as config:
        (Path(config) / "config.json").write_text(json.dumps({"credHelpers": {REGISTRY: "ecr-login"}}), encoding="utf-8")
        env = dict(os.environ, DOCKER_CONFIG=config, AWS_PROFILE="nt548-new", AWS_REGION=REGION,
                   AWS_CA_BUNDLE=str(CA), AWS_ECR_DISABLE_CACHE="true")
        invoke(["docker", "tag", binding["index_digest"], target], env=env)
        result = invoke(["docker", "push", target], env=env, allow_error=True)
        require(result.returncode == 0, "Push không xác nhận thành công; đối soát ECR, không tự chạy lại.")
    actual = registry_digest()
    require(actual == binding["index_digest"], "ECR digest khác Plan; dừng và đối soát, không deploy.")
    return {"status": "CLOUDFLARED_ECR_APPLIED", "digest": actual, "deployed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "apply", "verify"), required=True)
    parser.add_argument("--plan-sha", default="")
    args = parser.parse_args()
    require(os.name == "nt", "Chạy trên Windows PowerShell, không chạy WSL.")
    print(json.dumps(plan() if args.action == "plan" else operate(args.action, args.plan_sha), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, IndexError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "ERROR", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)