#!/usr/bin/env bash
# Quét image plugin local bằng Trivy trong container cô lập; không push/deploy.
set -Eeuo pipefail
[[ $# -eq 2 ]] || { echo 'Dùng: scan_pr_plugin_image.sh <sha256-image-id> <trivy-cache>' >&2; exit 2; }
id=$1
[[ $id =~ ^sha256:[0-9a-f]{64}$ ]] || { echo '[FAIL] Image ID không hợp lệ' >&2; exit 2; }
cache=$(realpath -e -- "$2")
[[ -f "$cache/db/metadata.json" && -f "$cache/java-db/trivy-java.db" ]] || { echo '[FAIL] Thiếu Trivy DB' >&2; exit 2; }
python3 - "$cache/db/metadata.json" <<'PY'
import datetime, json, sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
if datetime.datetime.fromisoformat(d["NextUpdate"].replace("Z","+00:00")) <= datetime.datetime.now(datetime.timezone.utc):
    raise SystemExit("[FAIL] Trivy DB đã hết hạn")
PY
trivy='aquasec/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb'
docker image inspect "$id" >/dev/null
docker image inspect "$trivy" >/dev/null
base="$HOME/.local/share/nt548"
mkdir -p -- "$base"
dir=$(mktemp -d "$base/jenkins-pr-image-scan-XXXXXXXX")
cleanup() { rm -f -- "$dir/image.tar"; }
trap cleanup EXIT
echo "[INFO] Report: $dir/report.json"
docker image save -o "$dir/image.tar" "$id"
docker run --rm --network none --memory 1200m --cpus 1   --mount "type=bind,src=$dir,dst=/scan"   --mount "type=bind,src=$cache,dst=/root/.cache/trivy"   "$trivy" image --input /scan/image.tar --scanners vuln --severity HIGH,CRITICAL   --skip-db-update --skip-java-db-update --offline-scan --list-all-pkgs --format json   --output /scan/report.json
python3 - "$dir/report.json" "$id" <<'PY'
import collections,json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
results=d.get("Results") or []
packages=sum(len(x.get("Packages") or []) for x in results)
v=collections.Counter(x.get("Severity") for r in results for x in (r.get("Vulnerabilities") or []))
status="IMAGE_SCAN_COMPLETE" if results and packages else "IMAGE_SCAN_NO_PACKAGES"
print(json.dumps({"status":status,"image_id":sys.argv[2],"targets":len(results),
                  "reported_packages":packages,"high":v["HIGH"],"critical":v["CRITICAL"],
                  "report":sys.argv[1],"jar_scan_separate":True,"deployed":False}))
if not results or not packages or v["HIGH"] or v["CRITICAL"]:
    raise SystemExit(1)
PY