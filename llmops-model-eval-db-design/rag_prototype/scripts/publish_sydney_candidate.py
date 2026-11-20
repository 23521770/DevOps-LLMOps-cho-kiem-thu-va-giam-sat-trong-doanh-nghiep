#!/usr/bin/env python3
"""Pilot RAG: build/scan source đã commit, rồi publish đúng image qua ECR Sydney."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[3]
ACCOUNT = "685623625363"
REGION = "ap-southeast-2"
REPO = "nt548-g5-rag-api"
URI = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{REPO}"
IMAGE = "nt548-rag-sydney-candidate:review"
TRIVY = "aquasec/trivy:0.76.2"
REVISION = "org.opencontainers.image.revision"


def run(args, *, cwd=ROOT, env=None, stdin=None):
    result = subprocess.run(args, cwd=cwd, env=env, input=stdin, text=True,
                            encoding="utf-8", errors="replace",
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        # Lệnh login không in stdin; token không nằm trong args.
        raise RuntimeError(f"{args[0]} thất bại (exit {result.returncode}): {result.stderr.strip()}")
    return result.stdout.strip()


def clean_commit():
    commit = run(["git", "rev-parse", "HEAD"])
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Không đọc được Git commit hợp lệ.")
    if run(["git", "status", "--porcelain", "--untracked-files=all"]):
        raise ValueError("Worktree chưa sạch; review và commit source trước khi Plan.")
    if run(["git", "rev-parse", "refs/remotes/origin/main"]) != commit:
        raise ValueError("HEAD chưa trùng origin/main local; fetch và review trước khi Plan.")
    return commit


def aws_args(profile, ca):
    args = ["aws", "--profile", profile, "--region", REGION, "--no-cli-pager"]
    if ca:
        args += ["--ca-bundle", str(ca)]
    return args


def check_ecr(aws):
    account = run(aws + ["sts", "get-caller-identity", "--query", "Account", "--output", "text"])
    if account != ACCOUNT:
        raise ValueError("Sai AWS account; dừng trước khi publish.")
    raw = run(aws + ["ecr", "describe-repositories", "--repository-names", REPO,
                     "--query", "repositories[0].{uri:repositoryUri,mutability:imageTagMutability,scan:imageScanningConfiguration.scanOnPush}", "--output", "json"])
    repo = json.loads(raw)
    if repo != {"uri": URI, "mutability": "IMMUTABLE", "scan": True}:
        raise ValueError("Repository, immutable tag hoặc scan-on-push không khớp.")


def remote_digest(aws, tag):
    query = f"imageIds[?imageTag=='{tag}'].imageDigest | [0]"
    value = run(aws + ["ecr", "list-images", "--repository-name", REPO,
                       "--filter", "tagStatus=TAGGED", "--query", query, "--output", "text"])
    if value in ("", "None"):
        return None
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError("ECR trả digest không hợp lệ.")
    return value


def inspect_image(ref, commit):
    raw = run(["docker", "image", "inspect", ref, "--format", "{{json .}}"])
    image = json.loads(raw)
    image_id = image.get("Id", "")
    labels = image.get("Config", {}).get("Labels") or {}
    if (not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id)
            or image.get("Os") != "linux" or image.get("Architecture") != "amd64"
            or labels.get(REVISION) != commit):
        raise ValueError("Image ID, platform hoặc revision không khớp source.")
    return image_id


def require_clean_scan(report, image_id):
    if (report.get("ArtifactType") != "container_image"
            or (report.get("Metadata") or {}).get("ImageID") != image_id
            or not isinstance(report.get("Results"), list)):
        raise ValueError("Trivy report thiếu hoặc không khớp image.")
    types = {(r.get("Class"), r.get("Type")) for r in report["Results"]}
    if not {("os-pkgs", "wolfi"), ("lang-pkgs", "python-pkg")}.issubset(types):
        raise ValueError("Trivy chưa báo đủ kết quả Wolfi và Python.")
    findings = [v for result in report["Results"] for v in (result.get("Vulnerabilities") or [])
                if v.get("Severity") in ("HIGH", "CRITICAL")]
    if findings:
        raise ValueError(f"Trivy phát hiện {len(findings)} HIGH/CRITICAL; dừng trước publish.")


def scan(image_id, output_dir, ca):
    output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=output_dir))
    cache_dir = output_dir.parent / "trivy-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    report_path = run_dir / "trivy-report.json"
    cmd = ["docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock",
           "-v", f"{run_dir}:/work", "-v", f"{cache_dir}:/cache"]
    if ca:
        cmd += ["-v", f"{ca}:/ca.pem:ro", "-e", "SSL_CERT_FILE=/ca.pem"]
    cmd += [TRIVY, "--cache-dir", "/cache", "--quiet", "image", "--scanners", "vuln",
            "--severity", "HIGH,CRITICAL", "--format", "json", "--output", "/work/trivy-report.json", image_id]
    run(cmd)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    require_clean_scan(report, image_id)
    return report_path


def receipt_path(path):
    path = path.expanduser().resolve()
    if path.is_relative_to(ROOT.resolve()):
        raise ValueError("Receipt phải nằm ngoài repo.")
    return path


def read_receipt(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    commit = data.get("commit", "")
    if (data.get("schema") != 1 or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or data.get("tag") != f"candidate-{commit[:12]}"
            or data.get("repository") != URI
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", data.get("image_id", ""))):
        raise ValueError("Receipt không hợp lệ.")
    return data


def plan(args, aws, path):
    if path.exists():
        raise ValueError("Receipt đã tồn tại; chọn đường dẫn mới hoặc Verify receipt cũ.")
    commit = clean_commit()
    check_ecr(aws)
    tag = f"candidate-{commit[:12]}"
    if remote_digest(aws, tag):
        raise ValueError("Tag đã có ở ECR; dừng, không ghi đè.")
    with tempfile.TemporaryDirectory(prefix="nt548-rag-source-") as tmp:
        archive = Path(tmp) / "source.tar"
        run(["git", "archive", "--format=tar", f"--output={archive}", commit,
             "llmops-model-eval-db-design"])
        with tarfile.open(archive) as tar:
            tar.extractall(path=tmp, filter="data")
        context = Path(tmp) / "llmops-model-eval-db-design"
        cmd = ["docker", "buildx", "build", "--platform", "linux/amd64", "--load",
               "--label", f"{REVISION}={commit}", "-t", IMAGE]
        if args.ca_bundle:
            cmd += ["--secret", f"id=build_ca,src={args.ca_bundle}"]
        cmd += ["-f", str(context / "rag_prototype" / "Dockerfile"), str(context)]
        run(cmd)
    image_id = inspect_image(IMAGE, commit)
    report = scan(image_id, path.parent / (path.stem + "-scan"), args.ca_bundle)
    if clean_commit() != commit:
        raise ValueError("Source đổi trong lúc build; dừng Plan.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": 1, "commit": commit, "tag": tag,
                                "repository": URI, "image_id": image_id}, indent=2), encoding="utf-8")
    print(f"[PLAN] {URI}:{tag}\n[PLAN] commit={commit} image={image_id} scan={report}")
    print("[PLAN] Chưa push. Review source, report và receipt trước Apply.")


def apply(args, aws, path):
    receipt = read_receipt(path)
    if clean_commit() != receipt["commit"]:
        raise ValueError("Commit hoặc worktree đã đổi sau Plan.")
    check_ecr(aws)
    if remote_digest(aws, receipt["tag"]):
        raise ValueError("Tag đã tồn tại; chạy Verify và đối soát, không push lại.")
    if inspect_image(receipt["image_id"], receipt["commit"]) != receipt["image_id"]:
        raise ValueError("Image không còn khớp Plan.")
    scan(receipt["image_id"], path.parent / (path.stem + "-apply-scan"), args.ca_bundle)
    with tempfile.TemporaryDirectory(prefix="nt548-ecr-auth-") as auth:
        env = os.environ.copy()
        env["DOCKER_CONFIG"] = auth
        password = run(aws + ["ecr", "get-login-password"])
        registry = URI.split("/", 1)[0]
        run(["docker", "login", "--username", "AWS", "--password-stdin", registry], env=env, stdin=password + "\n")
        password = None
        target = f"{URI}:{receipt['tag']}"
        run(["docker", "tag", receipt["image_id"], target], env=env)
        run(["docker", "push", target], env=env)
    digest = remote_digest(aws, receipt["tag"])
    if not digest:
        raise ValueError("Push đã chạy nhưng chưa đọc được digest; Verify, không push lại.")
    receipt["digest"] = digest
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"[OK] ECR {URI}@{digest}; chưa deploy hoặc nghiệm thu RAG.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", required=True, choices=["plan", "apply", "verify"])
    parser.add_argument("--aws-profile", required=True)
    parser.add_argument("--ca-bundle", type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.ca_bundle:
            args.ca_bundle = args.ca_bundle.expanduser().resolve(strict=True)
        path = receipt_path(args.receipt)
        aws = aws_args(args.aws_profile, args.ca_bundle)
        if args.action == "plan":
            plan(args, aws, path)
        elif args.action == "apply":
            apply(args, aws, path)
        else:
            receipt = read_receipt(path)
            check_ecr(aws)
            actual = remote_digest(aws, receipt["tag"])
            if not actual or actual != receipt.get("digest"):
                raise ValueError("Digest ECR không khớp receipt; đối soát trước khi tiếp tục.")
            print(f"[OK] ECR {URI}@{actual}; chưa kiểm Pod pull hoặc ECR scan.")
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
