#!/usr/bin/env python3
"""Đối chiếu manifest Helm của Jenkins trước và sau khi thêm webhook."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[3]
VALUES = "gitops/platform/jenkins/values.yaml"
CHART_SHA256 = "031e8d44afaca2fed8360d6fbaf9d90d5ceca8a84c24cfbf51c68e16cb4d0db4"
CASC_FILE = "nt548-github-webhook.yaml"
CREDENTIAL_ID = "nt548-jenkins-github-webhook"
CONTROLLER = "nt548-jenkins"
OBJECTS = {("ConfigMap", CONTROLLER), ("StatefulSet", CONTROLLER)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def render(helm, chart, values):
    output = subprocess.check_output([
        str(helm), "template", CONTROLLER, str(chart), "--namespace", "jenkins", "-f", str(values)
    ], text=True, timeout=30)
    return {(d["kind"], d["metadata"]["name"]): d for d in yaml.safe_load_all(output) if d}


def validate(before, after, image):
    require(before.keys() == after.keys(), "Render thêm hoặc xóa đối tượng.")
    changes = {key for key in before if before[key] != after[key]}
    require(changes == OBJECTS, "Thay đổi không giới hạn ở ConfigMap và StatefulSet Jenkins.")

    config_key = ("ConfigMap", CONTROLLER)
    before_data, after_data = before[config_key]["data"], after[config_key]["data"]
    require({k: v for k, v in after_data.items() if k != CASC_FILE} == before_data,
            "Dữ liệu ConfigMap ngoài webhook đã đổi.")
    require(yaml.safe_load(after_data[CASC_FILE]) == {
        "unclassified": {"githubpluginconfig": {"hookSecretConfigs": [
            {"credentialsId": CREDENTIAL_ID}
        ]}}
    }, "JCasC phải chỉ tham chiếu credential ký webhook.")

    sts_key = ("StatefulSet", CONTROLLER)
    pod = after[sts_key]["spec"]["template"]["spec"]
    original = before[sts_key]["spec"]["template"]["spec"]
    init = pod["initContainers"][0]
    require(pod["initContainers"][1:] == original["initContainers"] and
            init["name"] == "prepare-pinned-plugins" and init["image"] == image and
            init["command"] == ["/usr/local/bin/nt548-prepare-plugins"],
            "Init image hoặc thứ tự init không khớp.")
    require(init["securityContext"] == {
        "runAsUser": 1000, "runAsNonRoot": True, "allowPrivilegeEscalation": False,
        "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}
    }, "Security context của init không khớp.")
    require(init["volumeMounts"] == [
        {"name": "jenkins-home", "mountPath": "/var/jenkins_home", "readOnly": True},
        {"name": "plugin-dir", "mountPath": "/var/jenkins_plugins"}
    ], "Init phải chỉ đọc Jenkins home và ghi plugin vào emptyDir.")
    require(any(item["name"] == "plugin-dir" and "emptyDir" in item for item in pod["volumes"]),
            "Thiếu emptyDir cho plugin.")
    require({k: v for k, v in pod.items() if k not in ("initContainers", "containers")} ==
            {k: v for k, v in original.items() if k not in ("initContainers", "containers")},
            "Cấu hình Pod ngoài init/container Jenkins đã đổi.")
    require(len(pod["containers"]) == len(original["containers"]) == 1,
            "Render thêm hoặc bớt container.")
    main = pod["containers"][0]
    old = original["containers"][0]
    require({k: v for k, v in main.items() if k != "env"} ==
            {k: v for k, v in old.items() if k != "env"}, "Cấu hình controller đã đổi.")
    def get_env(container):
        return {item["name"]: item for item in container["env"]}

    before_env, after_env = get_env(old), get_env(main)
    base_config = before_env.pop("CASC_JENKINS_CONFIG")["value"]
    desired_config = after_env.pop("CASC_JENKINS_CONFIG")["value"]
    require(before_env == after_env and
            desired_config == f"{base_config},/var/jenkins_config/{CASC_FILE}",
            "JCasC mất đường dẫn cũ hoặc nạp thêm cấu hình ngoài webhook.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", default="git", help="Ví dụ git.exe nếu worktree do Windows tạo")
    parser.add_argument("--helm", required=True, type=Path)
    parser.add_argument("--chart", required=True, type=Path)
    parser.add_argument("--base", required=True, help="SHA 40 ký tự của source Argo đang chạy")
    parser.add_argument("--image", required=True, help="ECR image đã Verify, dạng repo@sha256:digest")
    args = parser.parse_args()
    require(re.fullmatch(r"[0-9a-f]{40}", args.base), "Cần SHA đầy đủ cho Git baseline.")
    require(re.fullmatch(r"685623625363\.dkr\.ecr\.ap-southeast-2\.amazonaws\.com/"
                         r"nt548-g5-rag-api@sha256:[0-9a-f]{64}", args.image),
            "Image phải pin ECR Sydney đúng digest.")
    with args.chart.open("rb") as chart_file:
        require(hashlib.file_digest(chart_file, "sha256").hexdigest() == CHART_SHA256,
                "Chart Jenkins 5.9.45 sai SHA-256.")
    with tarfile.open(args.chart) as archive:
        chart = yaml.safe_load(archive.extractfile("jenkins/Chart.yaml"))
    require(chart["version"] == "5.9.45" and chart["appVersion"] == "2.568.1",
            "Phiên bản chart/core Jenkins không khớp.")
    old_values = subprocess.check_output([args.git, "show", f"{args.base}:{VALUES}"], cwd=ROOT, timeout=15)
    local_values = ROOT / VALUES
    with tempfile.TemporaryDirectory() as directory:
        baseline = Path(directory) / "base.yaml"
        baseline.write_bytes(old_values)
        validate(render(args.helm, args.chart, baseline), render(args.helm, args.chart, local_values),
                 args.image)
    print(json.dumps({"status": "JENKINS_WEBHOOK_CHART_PLAN_VERIFIED",
                      "base": args.base, "image": args.image,
                      "values_sha256": hashlib.sha256(local_values.read_bytes()).hexdigest(),
                      "replace_pod": True, "cloud_changed": False,
                      "changes": ["/".join(key) for key in sorted(OBJECTS)]}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
