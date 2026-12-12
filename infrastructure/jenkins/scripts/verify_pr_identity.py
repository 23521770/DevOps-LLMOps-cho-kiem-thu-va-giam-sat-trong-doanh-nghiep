#!/usr/bin/env python3
"""Đối chiếu PR head/base với GitHub API; không checkout hoặc chạy code."""
import argparse
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep"
SHA = re.compile(r"[0-9a-f]{40}")
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,249}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Từ chối redirect GitHub API")


def evaluate(payload, number, expected_head, expected_base, expected_ref):
    if (not isinstance(number, int) or not 1 <= number <= 1_000_000_000
            or not SHA.fullmatch(expected_head) or not SHA.fullmatch(expected_base)
            or not REF.fullmatch(expected_ref) or ".." in expected_ref or "//" in expected_ref
            or expected_ref.endswith(("/", ".", ".lock"))):
        raise ValueError("PR, commit hoặc nhánh đích không hợp lệ")
    if not isinstance(payload, dict) or payload.get("number") != number or payload.get("state") != "open":
        raise ValueError("PR không mở hoặc sai số")
    base = payload.get("base")
    head = payload.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        raise ValueError("PR thiếu head/base")
    base_repo = base.get("repo")
    head_repo = head.get("repo")
    if (not isinstance(base_repo, dict) or base_repo.get("full_name") != REPO
            or not isinstance(head_repo, dict) or not isinstance(head_repo.get("full_name"), str)):
        raise ValueError("Repository đích sai hoặc repository nguồn đã bị xóa")
    if base.get("ref") != expected_ref or base.get("sha") != expected_base or head.get("sha") != expected_head:
        raise ValueError("Head/base đã thay đổi; phải fetch và xác minh lại")
    return {"status": "PR_HEAD_BASE_MATCH", "pr": number, "head_sha": expected_head,
            "base_sha": expected_base, "base_ref": expected_ref, "mode": "head",
            "snapshot_hash_verified": False, "merge_commit_tested": False,
            "post_check_race_possible": True, "source_executed": False}


def fetch(number, token, ca_file=None):
    if not isinstance(number, int) or not 1 <= number <= 1_000_000_000:
        raise ValueError("Số PR không hợp lệ")
    if not token or "\n" in token or "\r" in token or len(token) > 4096:
        raise ValueError("Thiếu GITHUB_TOKEN hợp lệ trong môi trường tin cậy")
    context = ssl.create_default_context(cafile=str(ca_file) if ca_file else None)
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/pulls/{number}",
        headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "nt548-pr-ci/1"})
    with opener.open(request, timeout=20) as response:
        data = response.read(1_048_577)
    if len(data) > 1_048_576:
        raise ValueError("GitHub response quá lớn")
    return json.loads(data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pr", required=True, type=int)
    p.add_argument("--expected-head", required=True)
    p.add_argument("--expected-base", required=True)
    p.add_argument("--base-ref", required=True)
    p.add_argument("--ca-file", type=Path)
    args = p.parse_args()
    payload = fetch(args.pr, os.environ.get("GITHUB_TOKEN", ""), args.ca_file)
    print(json.dumps(evaluate(payload, args.pr, args.expected_head, args.expected_base, args.base_ref)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, json.JSONDecodeError, urllib.error.URLError) as exc:
        # Không in URL/token hay response; không chuyển lỗi thành PASS.
        print("[ERROR] Không xác minh được head/base PR với GitHub; kiểm quyền hoặc thay đổi commit.", file=sys.stderr)
        sys.exit(1)