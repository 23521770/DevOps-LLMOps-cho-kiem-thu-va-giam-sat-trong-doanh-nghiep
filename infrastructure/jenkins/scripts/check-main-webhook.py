#!/usr/bin/env python3
"""Kiểm job CI main và GitHub trigger qua Jenkins tunnel chỉ đọc."""
import argparse
import base64
import json
import os
from pathlib import Path
import ssl
import stat
import sys
import urllib.request
import xml.etree.ElementTree as ET

JOB_URL = "https://localhost:8444/job/ci-root-tests/config.xml"
REPO_URL = "https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git"
TRIGGER = "com.cloudbees.jenkins.GitHubPushTrigger"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Từ chối redirect khi đọc Jenkins")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "verify"), required=True)
    parser.add_argument("--ca-file", type=Path, required=True)
    parser.add_argument("--password-file", type=Path, required=True)
    args = parser.parse_args()
    password_file = args.password_file
    if password_file.is_symlink() or not password_file.is_file() or any(
        (parent / ".git").exists() for parent in password_file.resolve().parents
    ):
        raise ValueError("Password file phải là file thường ngoài Git")
    metadata = password_file.stat()
    if metadata.st_uid != os.getuid() or not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
        raise ValueError("Password file phải thuộc user và có quyền riêng")
    if args.ca_file.is_symlink() or not args.ca_file.is_file():
        raise ValueError("CA file không hợp lệ")
    auth = "Basic " + base64.b64encode(
        ("admin:" + password_file.read_text().rstrip("\r\n")).encode()
    ).decode()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(args.ca_file))),
    )
    with opener.open(urllib.request.Request(JOB_URL, headers={"Authorization": auth}), timeout=20) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("Cấu hình job quá lớn")
    job = ET.fromstring(data)
    definition = job.find("definition")
    if job.tag != "flow-definition" or definition is None or definition.get("class") != "org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition":
        raise ValueError("Job không phải Pipeline từ SCM")
    if job.findtext("disabled") != "false" or definition.findtext("scriptPath") != "Jenkinsfile":
        raise ValueError("Job disabled hoặc sai script path")
    branches = [element.text for element in definition.findall("./scm/branches/hudson.plugins.git.BranchSpec/name")]
    remotes = definition.findall("./scm/userRemoteConfigs/hudson.plugins.git.UserRemoteConfig")
    if branches != ["*/main"] or len(remotes) != 1 or remotes[0].findtext("url") != REPO_URL or remotes[0].findtext("credentialsId") != "nt548-github-readonly":
        raise ValueError("Job không khớp SCM main hoặc credential ID")
    properties = job.find("properties")
    entries = [] if properties is None else [item for item in properties if item.tag.endswith("PipelineTriggersJobProperty")]
    if len(entries) > 1:
        raise ValueError("Có trigger property trùng")
    block = entries[0].find("triggers") if entries else None
    triggers = [] if block is None else [item.tag for item in block]
    if any(item != TRIGGER for item in triggers) or len(triggers) > 1:
        raise ValueError("Có trigger khác, cần đối chiếu trước")
    configured = triggers == [TRIGGER]
    if args.action == "verify" and not configured:
        raise ValueError("Job chưa nạp GitHub trigger")
    print(json.dumps({"status": "MAIN_WEBHOOK_TRIGGER_VERIFIED" if configured else "MAIN_WEBHOOK_TRIGGER_PLAN",
                      "job": "ci-root-tests", "branch": "main", "trigger_configured": configured,
                      "webhook_delivery_verified": False, "changed": False}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
