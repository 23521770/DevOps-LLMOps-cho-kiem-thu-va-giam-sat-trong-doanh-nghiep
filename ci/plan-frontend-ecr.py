#!/usr/bin/env python3
"""Plan chỉ đọc: đối chiếu frontend artifact, Git local và tag ECR; không publish."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ACCOUNT = "685623625363"
REGION = "ap-southeast-2"
REPOSITORY = "nt548-g5-rag-api"
URI = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{REPOSITORY}"
ROLE = f"arn:aws:sts::{ACCOUNT}:assumed-role/nt548-g5-ci-ecr-push/"
SHA = re.compile(r"[a-f0-9]{40}")
HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("frontend_candidate", HERE / "verify-frontend-candidate.py")
PROOF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROOF)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args, allowed=(0,)):
    env = {key: value for key, value in os.environ.items()
           if key in ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    proc = subprocess.run(["git", "-C", str(repo), *args], env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, timeout=30, check=False)
    require(proc.returncode in allowed, "Không kiểm được Git source; dừng Plan.")
    return proc.returncode, proc.stdout.strip()


def source_proof(repo, candidate, main):
    require(SHA.fullmatch(candidate or "") and SHA.fullmatch(main or ""), "SHA commit không hợp lệ.")
    require(repo.is_absolute() and repo.is_dir() and not repo.is_symlink(), "Repo không hợp lệ.")
    _, root = git(repo, "rev-parse", "--show-toplevel")
    require(Path(root).resolve() == repo.resolve(), "Repo phải trỏ đến root checkout.")
    _, head = git(repo, "rev-parse", "--verify", "HEAD^{commit}")
    _, ref = git(repo, "rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    require(head == main and ref == main, "HEAD hoặc origin/main local khác main đã chọn.")
    _, status = git(repo, "status", "--porcelain", "--untracked-files=all")
    require(not status, "Checkout chưa sạch; không Plan từ source chưa review.")
    code, _ = git(repo, "merge-base", "--is-ancestor", candidate, main, allowed=(0, 1))
    require(code == 0, "Commit image không thuộc lịch sử main local.")
    _, old_tree = git(repo, "rev-parse", candidate + ":frontend")
    _, new_tree = git(repo, "rev-parse", main + ":frontend")
    require(old_tree == new_tree, "Source frontend đã đổi sau commit image; cần build và scan lại.")
    return {"candidate_commit": candidate, "local_main_commit": main, "frontend_tree": new_tree,
            "remote_main_freshness_verified": False}


def plan(session, repo, run_dir, candidate, main):
    source = source_proof(repo, candidate, main)
    proof = PROOF.verify(run_dir, candidate)
    tag = "frontend-" + candidate[:12]
    registry = observe_registry(session, tag)
    return {"status": "FRONTEND_ECR_READ_ONLY_PLAN", **registry,
            "source": source, "artifact": proof, "jenkins_job_success_verified": False,
            "pushed": False,
            "next": "Review tag, main remote, Jenkins job và scan; Plan không cấp phép publish."}


def observe_registry(session, tag):
    # Dùng chung account/role/repository đã chốt, chỉ cho hai loại candidate của nhóm.
    require(re.fullmatch(r"(?:frontend|rag)-[a-f0-9]{12}", tag or ""), "Tag candidate không hợp lệ.")
    credential = session.get_credentials()
    require(credential is not None and credential.method == "iam-role",
            "Cần credential EC2 tạm của đúng agent.")
    identity = session.client("sts", region_name=REGION).get_caller_identity()
    require(identity.get("Account") == ACCOUNT and identity.get("Arn", "").startswith(ROLE),
            "Sai account hoặc CI role.")
    ecr = session.client("ecr", region_name=REGION)
    response = ecr.describe_repositories(registryId=ACCOUNT, repositoryNames=[REPOSITORY])
    repositories = response.get("repositories") or []
    require(len(repositories) == 1 and repositories[0].get("registryId") == ACCOUNT
            and repositories[0].get("repositoryName") == REPOSITORY
            and repositories[0].get("repositoryUri") == URI
            and repositories[0].get("imageTagMutability") == "IMMUTABLE",
            "Repository sai hoặc chưa immutable; dừng trước publish.")
    try:
        result = ecr.describe_images(repositoryName=REPOSITORY, imageIds=[{"imageTag": tag}])
    except ecr.exceptions.ImageNotFoundException:
        existing = None
    else:
        records = result.get("imageDetails") or []
        require(len(records) == 1 and re.fullmatch(r"sha256:[a-f0-9]{64}", records[0].get("imageDigest", "")),
                "ECR trả tag không hợp lệ; cần đối soát.")
        existing = records[0]["imageDigest"]
    return {"repository": URI, "tag": tag,
            "tag_exists": existing is not None, "existing_registry_digest": existing,
            "aws_role_verified": True, "repository_immutability_verified": True}


def session_from_instance_role():
    forbidden = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE",
                 "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_CONTAINER_CREDENTIALS_FULL_URI",
                 "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "AWS_EC2_METADATA_DISABLED")
    require(not any(os.environ.get(k) for k in forbidden) and not any(
        value for key, value in os.environ.items() if key.startswith("AWS_ENDPOINT_URL")),
        "Bỏ credential/profile/endpoint override để kiểm instance role.")
    os.environ["AWS_CONFIG_FILE"] = os.devnull
    os.environ["AWS_SHARED_CREDENTIALS_FILE"] = os.devnull
    import boto3
    return boto3.Session()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True, help="Root checkout sạch tại main đã chọn")
    p.add_argument("--run-dir", required=True, help="Thư mục artifact run đã review")
    p.add_argument("--candidate-commit", required=True)
    p.add_argument("--main-commit", required=True, help="SHA main do người vận hành đã đối chiếu")
    args = p.parse_args()
    try:
        data = plan(session_from_instance_role(), Path(args.repo), Path(args.run_dir),
                    args.candidate_commit, args.main_commit)
        print(json.dumps(data, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        # SDK có thể chứa nội dung nhạy cảm; không in chuỗi lỗi từ SDK.
        text = str(error) if isinstance(error, (ValueError, OSError, subprocess.SubprocessError)) else type(error).__name__
        print(json.dumps({"status": "FRONTEND_ECR_PLAN_ERROR", "error": text}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
