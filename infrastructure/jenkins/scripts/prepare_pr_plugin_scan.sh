#!/usr/bin/env bash
# Chuẩn bị cache Trivy riêng và quét JAR plugin; không thay Jenkins.
set -Eeuo pipefail
if [[ $# -ne 4 ]]; then
  echo 'Cách dùng: prepare_pr_plugin_scan.sh <archive> <lock> <CA-pem> <scan-plugin-jars.py>' >&2
  exit 2
fi
archive=$(realpath -- "$1")
lock=$(realpath -- "$2")
ca=$(realpath -- "$3")
scanner=$(realpath -- "$4")
[[ -f $archive && -f $lock && -f $ca && -f $scanner ]] || { echo '[FAIL] Thiếu input' >&2; exit 2; }
image='aquasec/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb'
docker image inspect "$image" >/dev/null
base="$HOME/.local/share/nt548"
mkdir -p -- "$base"
home=$(mktemp -d "$base/jenkins-pr-scan-XXXXXXXX")
cache="$home/.local/share/nt548/jenkins-plugin-review/trivy-cache"
mkdir -p -- "$cache"
printf '[INFO] Cache và report riêng: %s\n' "$home"
docker run --rm --memory 768m --cpus 1   --mount "type=bind,src=$cache,dst=/cache"   --mount "type=bind,src=$ca,dst=/ca.pem,readonly"   --env SSL_CERT_FILE=/ca.pem "$image" image --cache-dir /cache --download-db-only
docker run --rm --memory 768m --cpus 1   --mount "type=bind,src=$cache,dst=/cache"   --mount "type=bind,src=$ca,dst=/ca.pem,readonly"   --env SSL_CERT_FILE=/ca.pem "$image" image --cache-dir /cache --download-java-db-only
HOME="$home" python3 "$scanner" --archive "$archive" --lock "$lock"