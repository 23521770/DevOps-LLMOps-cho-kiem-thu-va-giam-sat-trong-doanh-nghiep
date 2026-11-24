#!/usr/bin/env bash
# Chỉ kiểm thử container tạm với dữ liệu giả, không gọi AWS hoặc Bedrock.
set -euo pipefail

if [[ $# -ne 1 || "$1" != nt548-qdrant-candidate:* ]]; then
  echo 'Usage: smoke.sh nt548-qdrant-candidate:<tag>' >&2
  exit 2
fi
image="$1"
cid=''
cleanup() {
  if [[ -n "$cid" ]]; then docker rm -f "$cid" >/dev/null 2>&1 || true; fi
}
trap cleanup EXIT

[[ "$(docker image inspect --format '{{.Config.User}}' "$image")" == '1000:2000' ]]
docker run --rm --entrypoint /bin/sh "$image" -c '
  test -r /qdrant/qdrant.spdx.json && test ! -e /qdrant/static &&
  echo "4aa5a03c6917c51fbb5baa2908603cda2e0c8965f1f53ba79b18a8a70c8c1cf7  /qdrant/qdrant.spdx.json" | sha256sum -c - &&
  echo "881ca5b4470f59b4613adb3bf095212dbca2970368d367f7439b1123b3256836  /qdrant/qdrant" | sha256sum -c -
'
cid=$(docker run -d --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 1g --cpus 2 --pids-limit 256 --publish 127.0.0.1::6333 \
  --tmpfs /qdrant/storage:rw,uid=1000,gid=2000,mode=0770 \
  --tmpfs /qdrant/snapshots:rw,uid=1000,gid=2000,mode=0770 \
  --tmpfs /qdrant/init:rw,uid=1000,gid=2000,mode=0770 \
  --tmpfs /tmp:rw,mode=1777 "$image")
address=$(docker port "$cid" 6333/tcp)
[[ "$address" =~ ^127\.0\.0\.1:[0-9]+$ ]]
url="http://$address"
ready=false
for _ in $(seq 1 60); do
  if curl --fail --silent --max-time 2 "$url/readyz" >/dev/null; then
    ready=true
    break
  fi
  sleep 2
done
if [[ "$ready" != true ]]; then
  docker logs "$cid" >&2 || true
  echo 'Qdrant chưa ready' >&2
  exit 1
fi
curl --fail --silent --show-error "$url/" | python3 -c 'import json,sys; assert json.load(sys.stdin)["version"] == "1.19.2"'
curl --fail --silent --show-error -X PUT -H 'Content-Type: application/json' \
  --data '{"vectors":{"size":4,"distance":"Cosine"}}' "$url/collections/nt548-smoke" >/dev/null
curl --fail --silent --show-error -X PUT -H 'Content-Type: application/json' \
  --data '{"points":[{"id":1,"vector":[1,0,0,0]}]}' "$url/collections/nt548-smoke/points?wait=true" >/dev/null
curl --fail --silent --show-error -X POST -H 'Content-Type: application/json' \
  --data '{"exact":true}' "$url/collections/nt548-smoke/points/count" |
  python3 -c 'import json,sys; assert json.load(sys.stdin)["result"]["count"] == 1'
dashboard_status=$(curl --silent --output /dev/null --write-out '%{http_code}' "$url/dashboard/")
[[ "$dashboard_status" == 404 ]]
echo 'QDRANT_CANDIDATE_SMOKE_OK synthetic=true bundle_restore_verified=false'
