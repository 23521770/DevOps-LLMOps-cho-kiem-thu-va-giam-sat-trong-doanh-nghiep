"""Plan/đưa bundle đã kiểm vào Job restore/verify qua SSH control-plane."""
import argparse
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import zipfile

import inspect_kb_handoff as preflight
import rag_image_proof as oci

NAMESPACE_UID = "c1c0d4ed-b339-4705-acbc-cbc2993a07c6"
JOB = "rag-kb-restore-ec48164d5b2508de0aad"
APP = "rag-kb-restore-dev"
SNAPSHOT = "ec48164d5b2508de0aad"
ARCHIVE_SHA = "03545348fdd3c6ea68f03559e526dd3035dbc834aeaba9610b3928d26fabff5c"
IMAGE = "685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api@sha256:e938ea6d1d11168741c679ba067d24048bcd03ec95c933b55994704f7640f5d5"
IMAGE_DIGEST = IMAGE.split("@", 1)[1]
ROOT = Path(__file__).resolve().parents[4]

# Chỉ tạo tên cố định trên emptyDir của Job; link nguyên tử không ghi đè file đã nhận.
RECEIVER = """import hashlib,os,sys
p='/work/.input.zip.part'; final='/work/input.zip'; expected=sys.argv[1]
h=hashlib.sha256(); owned=False
try:
 with open(p,'xb') as f:
  owned=True
  while block:=sys.stdin.buffer.read(1048576): f.write(block); h.update(block)
  f.flush(); os.fsync(f.fileno())
 if h.hexdigest()!=expected: raise ValueError('checksum mismatch')
 os.link(p,final); os.unlink(p)
 print('BUNDLE_STAGED')
except BaseException:
 if owned:
  try: os.unlink(p)
  except FileNotFoundError: pass
 raise
"""


class Transport:
    def __init__(self, host, known_hosts):
        ipaddress.IPv4Address(host)
        if not known_hosts.is_absolute() or not known_hosts.is_file() or known_hosts.is_symlink():
            raise ValueError("Cần known_hosts tuyệt đối đã đối chiếu")
        self.ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                    "-o", "UserKnownHostsFile=" + str(known_hosts), "ubuntu@" + host]

    def run(self, args, archive=None):
        command = shlex.join(["sudo", "kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf", *args])
        if archive is None:
            result = subprocess.run(self.ssh + [command], capture_output=True, text=True, timeout=90, check=True)
        else:
            with archive.open("rb") as source:
                result = subprocess.run(self.ssh + [command], stdin=source, capture_output=True, text=True, timeout=900, check=True)
        return result.stdout


def get(run, *args):
    return json.loads(run([*args, "-o", "json"]))


def cluster_state(run, finished=False):
    ns = get(run, "get", "namespace", "kube-system")
    if ns["metadata"]["uid"] != NAMESPACE_UID:
        raise ValueError("Sai cluster Sydney")
    app = get(run, "-n", "argocd", "get", "application", APP)
    revision = app.get("status", {}).get("sync", {}).get("revision", "")
    app_spec = app.get("spec", {})
    source = app_spec.get("source", {})
    if (app.get("status", {}).get("sync", {}).get("status") != "Synced" or not re.fullmatch(r"[a-f0-9]{40}", revision)
            or app_spec.get("project") != "nt548-rag-kb-restore-dev" or source.get("path") != "gitops/apps/rag/kb-restore/dev"
            or source.get("targetRevision") != "main" or source.get("repoURL") != "git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git"):
        raise ValueError("Application chưa Synced hoặc thiếu revision")
    job = get(run, "-n", "rag-dev", "get", "job", JOB)
    meta, spec, status = job["metadata"], job["spec"], job.get("status", {})
    tracking = f"{APP}:batch/Job:rag-dev/{JOB}"
    if meta.get("annotations", {}).get("argocd.argoproj.io/tracking-id") != tracking:
        raise ValueError("Job sai Argo owner")
    podspec = spec["template"]["spec"]
    containers = podspec["containers"]
    if (len(containers) != 1 or containers[0].get("image") != IMAGE or spec.get("backoffLimit") != 0
            or podspec.get("restartPolicy") != "Never" or podspec.get("automountServiceAccountToken") is not False
            or podspec.get("initContainers") or containers[0].get("command") != ["python", "-u", "/opt/kb-runner/runner.py"]):
        raise ValueError("Job khác hợp đồng image hoặc retry")
    volumes = podspec.get("volumes", [])
    configs = [v.get("configMap", {}).get("name") for v in volumes if v.get("name") == "runner"]
    if len(configs) != 1 or not configs[0]: raise ValueError("Thiếu ConfigMap runner")
    config = get(run, "-n", "rag-dev", "get", "configmap", configs[0])
    source_runner = ROOT / "gitops/apps/rag/kb-restore/dev/runner.py"
    if config.get("data", {}).get("runner.py", "").replace("\r\n", "\n") != source_runner.read_text(encoding="utf-8").replace("\r\n", "\n"):
        raise ValueError("Runner trên cluster không khớp source")
    required_env = {"CORPUS_PATH": "/app/datasets_raw/bidding_knowledge_corpus.jsonl", "QDRANT_MODE": "docker", "QDRANT_URL": "http://qdrant:6333", "QDRANT_COLLECTION": "bidding_prototype_v2", "USE_MOCK_EMBEDDING": "false", "USE_PYVI": "true", "EMBEDDING_REVISION": "84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0", "LLM_PROVIDER": "mock", "OTEL_TRACES_SAMPLER_ARG": "0", "HOME": "/work", "TMPDIR": "/work"}
    env = containers[0].get("env", [])
    if (len(env) != len(required_env) or any(x.get("valueFrom") for x in env) or containers[0].get("envFrom")
            or {v.get("name"): v.get("value") for v in env} != required_env):
        raise ValueError("Job có secret hoặc cấu hình môi trường không khớp")
    pods = get(run, "-n", "rag-dev", "get", "pods", "-l", "job-name=" + JOB)["items"]
    owned = [p for p in pods if any(o.get("uid") == meta["uid"] and o.get("kind") == "Job" for o in p["metadata"].get("ownerReferences", []))]
    if len(pods) != 1 or len(owned) != 1:
        raise ValueError("Cần đúng một Pod thuộc Job")
    pod = owned[0]
    pod_containers = pod.get("spec", {}).get("containers", [])
    if (len(pod_containers) != 1 or pod_containers[0].get("image") != IMAGE
            or pod_containers[0].get("command") != containers[0]["command"]
            or pod_containers[0].get("env") != env
            or pod.get("metadata", {}).get("labels", {}).get("app.kubernetes.io/part-of") != "nt548-rag"):
        raise ValueError("Pod chạy khác Job")
    if finished:
        if status.get("succeeded") != 1 or pod["status"].get("phase") != "Succeeded":
            raise ValueError("Job chưa hoàn tất thành công")
    elif status.get("active") != 1 or pod["status"].get("phase") != "Running" or not all(c.get("ready") for c in pod["status"].get("containerStatuses", [])) or not pod["status"].get("containerStatuses"):
        raise ValueError("Job chưa sẵn sàng nhận bundle")
    return {"namespace_uid": NAMESPACE_UID, "revision": revision, "job_uid": meta["uid"],
            "pod_uid": pod["metadata"]["uid"], "pod_name": pod["metadata"]["name"], "image": IMAGE}


def receipt_path(path):
    if not path.is_absolute() or path.is_symlink():
        raise ValueError("Receipt phải là đường dẫn tuyệt đối, không symlink")
    path = path.resolve()
    if not path.is_absolute() or path.is_relative_to(ROOT) or not path.parent.is_dir():
        raise ValueError("Receipt phải nằm ngoài repo, trong thư mục đã có")
    return path


def canonical_manifest(archive):
    with zipfile.ZipFile(archive) as z:
        obj = json.loads(z.read("kb-manifest.json"))
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def source_hash():
    names = ("gitops/apps/rag/kb-restore/dev/job.yaml", "gitops/apps/rag/kb-restore/dev/kustomization.yaml",
             "gitops/apps/rag/kb-restore/dev/runner.py", "gitops/bootstrap/rag-kb-restore-dev-application.yaml",
             "gitops/bootstrap/rag-kb-restore-dev-project.yaml", "infrastructure/kubernetes/ansible/scripts/inspect_kb_handoff.py",
             "infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py", "infrastructure/kubernetes/ansible/scripts/rag_image_proof.py")
    payload = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def load_proof(path):
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.resolve().is_relative_to(ROOT) or path.stat().st_size > 1024 * 1024:
        raise ValueError("OCI proof phải là file tuyệt đối ngoài repo, tối đa 1 MiB")
    raw = path.read_bytes()
    proof = json.loads(raw)
    oci.verify(proof)
    return proof, hashlib.sha256(raw).hexdigest()


def load_db_metadata(path, fresh=True):
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.resolve().is_relative_to(ROOT) or path.stat().st_size > 1024 * 1024:
        raise ValueError("Metadata DB phải là file tuyệt đối ngoài repo, tối đa 1 MiB")
    raw = path.read_bytes()
    metadata = json.loads(raw)
    updated = datetime.fromisoformat(metadata['UpdatedAt'].replace('Z', '+00:00'))
    age = (datetime.now(timezone.utc) - updated).total_seconds()
    if fresh and not 0 <= age < 72 * 3600:
        raise ValueError("DB lỗ hổng quá 72 giờ hoặc thời gian sai")
    return metadata, hashlib.sha256(raw).hexdigest()


def check_scan(path, fresh=True, proof_path=None, db_metadata_path=None):
    if IMAGE_DIGEST != oci.INDEX:
        raise ValueError("OCI proof khác digest của Job")
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.resolve().is_relative_to(ROOT) or path.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("Trivy report phải là file tuyệt đối ngoài repo, tối đa 50 MiB")
    raw = path.read_bytes()
    report = json.loads(raw)
    results = report.get("Results")
    metadata = report.get("Metadata", {})
    image_id = metadata.get("ImageID")
    if report.get("SchemaVersion") != 2 or report.get("ArtifactType") != "container_image" or not isinstance(results, list):
        raise ValueError("Trivy report sai image hoặc schema")
    if image_id == oci.CONFIG:
        if proof_path is None: raise ValueError("Report config digest cần OCI proof của index/child")
        if db_metadata_path is None: raise ValueError("Report worker cần metadata DB lỗ hổng")
        load_proof(proof_path)
        load_db_metadata(db_metadata_path, fresh=fresh)
        config = metadata.get("ImageConfig", {})
        if report.get("ArtifactName") != oci.REPOSITORY + '@' + oci.CHILD or config.get("os") != "linux" or config.get("architecture") != "amd64":
            raise ValueError("Report không khớp child image linux/amd64")
    elif image_id != IMAGE_DIGEST:
        raise ValueError("Trivy report sai digest image")
    if not {("os-pkgs", "wolfi"), ("lang-pkgs", "python-pkg")}.issubset({(v.get("Class"), v.get("Type")) for v in results}):
        raise ValueError("Trivy chưa có kết quả Wolfi và Python")
    if any(v.get("Severity") in ("HIGH", "CRITICAL") for item in results for v in (item.get("Vulnerabilities") or [])):
        raise ValueError("Trivy còn lỗ hổng HIGH/CRITICAL")
    created = datetime.fromisoformat(report["CreatedAt"].replace("Z", "+00:00"))
    age = (datetime.now(timezone.utc) - created).total_seconds()
    if fresh and not 0 <= age < 72 * 3600:
        raise ValueError("Trivy report quá 72 giờ hoặc thời gian sai")
    return hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", required=True, choices=["plan", "apply", "verify"])
    p.add_argument("--host", required=True, help="IP control-plane đã kiểm")
    p.add_argument("--known-hosts", required=True, type=Path)
    p.add_argument("--archive", required=True, type=Path)
    p.add_argument("--corpus", required=True, type=Path)
    p.add_argument("--trivy-report", required=True, type=Path)
    p.add_argument("--oci-proof", type=Path, help="Proof index/child cần cho report config digest")
    p.add_argument("--trivy-db-metadata", type=Path, help="Metadata DB cần cho report config digest")
    p.add_argument("--receipt", required=True, type=Path)
    a = p.parse_args()
    try:
        receipt = receipt_path(a.receipt)
        bundle = preflight.inspect(a.archive, ARCHIVE_SHA, a.corpus)
        if bundle["snapshot_id"] != SNAPSHOT: raise ValueError("Sai snapshot")
        scan_hash = check_scan(a.trivy_report, fresh=a.action != "verify", proof_path=a.oci_proof, db_metadata_path=a.trivy_db_metadata)
        proof_hash = load_proof(a.oci_proof)[1] if a.oci_proof else None
        db_hash = load_db_metadata(a.trivy_db_metadata, fresh=a.action != "verify")[1] if a.trivy_db_metadata else None
        transport = Transport(a.host, a.known_hosts)
        state = cluster_state(transport.run, finished=a.action == "verify")
        expected = {"state": state, "archive_sha256": ARCHIVE_SHA, "manifest_sha256": canonical_manifest(a.archive),
                    "trivy_sha256": scan_hash, "oci_proof_sha256": proof_hash, "db_metadata_sha256": db_hash, "source_sha256": source_hash(), "control_ip": a.host,
                    "known_hosts_sha256": hashlib.sha256(a.known_hosts.read_bytes()).hexdigest()}
        if a.action == "plan":
            with receipt.open("x", encoding="utf-8") as f:
                json.dump(expected, f, sort_keys=True)
            print(json.dumps({"status": "KB_STAGE_PLAN", "pod": state["pod_name"], "qdrant_write": "on apply", "receipt": str(receipt)}))
            return
        if json.loads(receipt.read_text(encoding="utf-8")) != expected:
            raise ValueError("Cluster/Job/Pod/revision đã đổi sau Plan")
        if a.action == "apply":
            output = transport.run(["-n", "rag-dev", "exec", "-i", state["pod_name"], "-c", "restore", "--", "python", "-c", RECEIVER, ARCHIVE_SHA], archive=a.archive)
            if output.strip() != "BUNDLE_STAGED": raise ValueError("Không xác nhận được kết quả upload; đối soát trước khi thử lại")
            print(json.dumps({"status": "BUNDLE_STAGED_RESTORE_STARTED", "pod": state["pod_name"]}))
        else:
            logs = transport.run(["-n", "rag-dev", "logs", "job/" + JOB, "-c", "restore"])
            result = json.loads(logs.strip().splitlines()[-1])
            if result.get("status") != "KB_RESTORE_VERIFIED" or result.get("snapshot_id") != SNAPSHOT or result.get("documents") != bundle["documents"] or result.get("chunks") != bundle["chunks"] or result.get("manifest_canonical_sha256") != expected["manifest_sha256"]:
                raise ValueError("Kết quả Job không khớp bundle")
            print(json.dumps(result))
    except (ValueError, OSError, KeyError, TypeError, IndexError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        p.exit(2, f"[ERROR] Dừng: {type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
