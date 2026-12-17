import os
import sys
import re
import json
import hashlib
import subprocess
import tempfile
import shutil
from pathlib import Path

action, kind = sys.argv[1:3]

assert action in {"plan", "build", "publish"}
assert kind in {"frontend", "rag"}

commit = os.environ["CI_SOURCE_COMMIT"]
number = os.environ["BUILD_NUMBER"]

assert re.fullmatch(r"[a-f0-9]{40}", commit)
assert number.isdigit()

repo = Path.cwd()
agent = Path("/var/lib/jenkins-agent")
root = agent / f"{'rag' if kind == 'rag' else 'frontend'}-image-reviews"

evidence = repo / ".ci-azure-ghcr" / f"build-{number}" / kind
evidence.mkdir(parents=True, exist_ok=True)

package = {
    "frontend": "ghcr.io/23521770/nt548-g5-rag-frontend",
    "rag": "ghcr.io/23521770/nt548-g5-rag-api"
}[kind]

tag = f"azure-{commit}-b{number}"

buildctl = "/opt/jenkins/tools/buildkit-0.35.0/bin/buildctl"
trivy = "/opt/jenkins/tools/trivy-0.76.2/trivy"
skopeo = "/usr/bin/skopeo"

safe_env = {
    k: v for k, v in os.environ.items()
    if k in {
        "PATH", "HOME", "USER", "LOGNAME", "LANG",
        "SSL_CERT_FILE", "SSL_CERT_DIR", "TMPDIR"
    }
}

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def digest(path):
    with open(path, "rb") as f:
        return "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()

def save(name, data):
    with (evidence / name).open("x") as f:
        json.dump(data, f, indent=2)
    print(json.dumps(data, indent=2), flush=True)

def run_json(args, filename):
    result = subprocess.run(
        args, stdout=subprocess.PIPE,
        env=safe_env, check=False
    )

    with (evidence / filename).open("xb") as f:
        f.write(result.stdout)

    print(result.stdout.decode(), flush=True)

    if result.returncode != 0:
        raise SystemExit(result.returncode)

    return json.loads(result.stdout)

def read(name):
    return json.loads((evidence / name).read_text())

def validate_path(path, prefix):
    path = Path(path)
    require(
        path.parent == root
        and path.name.startswith(prefix)
        and path.is_dir()
        and not path.is_symlink(),
        "Artifact path không hợp lệ"
    )
    return path

base_cmd = [
    sys.executable,
    f"ci/build-scan-{kind}.py",
    "--repo", str(repo),
    "--expected-commit", commit,
    "--workspace", str(agent),
    "--buildctl", buildctl,
    "--trivy", trivy
]

if action == "plan":
    subprocess.run(
        [buildctl, "--addr",
         "unix:///run/nt548-buildkit/buildkitd.sock",
         "debug", "workers"],
        env=safe_env, check=True
    )

    require(
        subprocess.check_output(
            [skopeo, "--version"], env=safe_env
        ).decode().strip() == "skopeo version 1.13.3",
        "Skopeo version khác bản repo yêu cầu"
    )

    run_json(base_cmd + ["--action", "plan"], "plan.json")

elif action == "build":
    summary = run_json(
        base_cmd + ["--action", "run"],
        "build-scan.json"
    )

    require(summary["status"] == "PASS", "Build hoặc scan FAIL")
    require(summary["source_commit"] == commit, "Sai commit")
    require(summary["high_critical"] == 0, "Có HIGH/CRITICAL")

    run_dir = validate_path(summary["artifacts"], "run-")

    for name in ("trivy.json", "trivy-db-version.json"):
        shutil.copyfile(run_dir / name, evidence / name)

    run_json([
        sys.executable, "ci/prepare-frontend-oci.py",
        "--image-kind", kind,
        "--run-dir", str(run_dir),
        "--output-root", str(root),
        "--expected-commit", commit
    ], "oci-proof.json")

else:
    summary = read("build-scan.json")
    proof = read("oci-proof.json")

    require(summary["status"] == "PASS", "Scan chưa PASS")
    require(summary["high_critical"] == 0, "Có HIGH/CRITICAL")
    require(summary["source_commit"] == commit, "Sai commit")

    require(
        proof["status"] == kind.upper() + "_OCI_PREPARED"
        and proof["source_commit"] == commit
        and proof["high_critical"] == 0,
        "OCI proof không hợp lệ"
    )

    run_dir = validate_path(summary["artifacts"], "run-")
    candidate = validate_path(proof["candidate_dir"], "oci-")
    archive = candidate / "image.oci.tar"

    require(proof["source_run_dir"] == str(run_dir), "Sai build source")

    verified = run_json([
        sys.executable, f"ci/verify-{kind}-candidate.py",
        "--run-dir", str(run_dir),
        "--expected-commit", commit
    ], "pre-publish-verification.json")

    require(verified["high_critical"] == 0, "Security gate FAIL")
    require(
        verified["archive_sha256"] == proof["source_archive_sha256"]
        and verified["report_sha256"] == proof["report_sha256"]
        and verified["config_digest"] == proof["source_config_digest"],
        "Scan proof không khớp artifact"
    )

    require(
        digest(archive) == proof["oci_archive_sha256"],
        "OCI archive đã thay đổi"
    )

    expected = proof["oci_manifest_digest"]
    destination = f"docker://{package}:{tag}"
    source = f"oci-archive:{archive}:{kind}"

    def manifest_digest(raw):
        return "sha256:" + hashlib.sha256(raw).hexdigest()

    local_manifest = subprocess.check_output(
        [skopeo, "inspect", "--raw", source],
        env=safe_env
    )

    require(
        manifest_digest(local_manifest) == expected,
        "OCI manifest digest không khớp proof"
    )

    with tempfile.TemporaryDirectory(prefix="nt548-ghcr-") as tmp:
        auth = str(Path(tmp) / "auth.json")

        subprocess.run([
            skopeo, "login",
            "--authfile", auth,
            "--username", os.environ["GHCR_USER"],
            "--password-stdin", "ghcr.io"
        ], input=os.environ["GHCR_TOKEN"] + "\n",
           text=True, env=safe_env, check=True)

        existing = subprocess.run([
            skopeo, "inspect", "--raw",
            "--authfile", auth, destination
        ], capture_output=True, env=safe_env)

        if existing.returncode == 0:
            require(
                manifest_digest(existing.stdout) == expected,
                "Tag đã tồn tại với digest khác; không ghi đè"
            )
        else:
            require(
                b"manifest unknown" in existing.stderr.lower(),
                "Không xác minh được trạng thái tag GHCR"
            )

            subprocess.run([
                skopeo, "copy",
                "--authfile", auth,
                "--preserve-digests",
                source, destination
            ], env=safe_env, check=True)

        for ref in (f"{package}:{tag}", f"{package}@{expected}"):
            remote = subprocess.check_output([
                skopeo, "inspect", "--raw",
                "--authfile", auth, f"docker://{ref}"
            ], env=safe_env)

            require(
                manifest_digest(remote) == expected,
                "GHCR digest verification FAIL"
            )

    save("publication.json", {
        "status": "GHCR_PUBLISH_VERIFIED",
        "source_commit": commit,
        "image_kind": kind,
        "tag": tag,
        "image": f"{package}@{expected}",
        "high_critical": 0,
        "published": True,
        "deployed": False,
        "quality_verified": False,
        "release_eligible": False
    })
