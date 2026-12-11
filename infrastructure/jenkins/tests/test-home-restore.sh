#!/usr/bin/env bash
set -Eeuo pipefail

# Fixture cục bộ: không dùng Docker daemon, backup thật hoặc credential.
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
entry="$script_dir/../scripts/test-home-restore.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/home" "$tmp/fixture/jobs/ci-agent-smoke" "$tmp/fixture/secrets" "$tmp/fixture/plugins" "$tmp/candidate"
printf config >"$tmp/fixture/config.xml"
printf job >"$tmp/fixture/jobs/ci-agent-smoke/config.xml"
printf secret >"$tmp/fixture/secrets/hudson.util.Secret"
printf old >"$tmp/fixture/plugins/git.jpi"
printf new >"$tmp/candidate/git.jpi"
tar -C "$tmp/candidate" -cf "$tmp/plugins.tar" git.jpi
plugins_sha="$(sha256sum "$tmp/plugins.tar")"
plugins_sha="${plugins_sha%% *}"
tar -C "$tmp/fixture" -czf "$tmp/archive.gpg" .
head -c 256 /dev/zero >"$tmp/master.gpg"
printf 'fake-password\n' >"$tmp/password"
chmod 600 "$tmp/password"
printf '{"archive_sha256":"%s","plugins":[{"name":"git","version":"1"}]}\n' "$plugins_sha" >"$tmp/lock.json"

cat >"$tmp/bin/gpg" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ "${FAIL_GPG:-}" != 1 ]] || exit 7
while (($#)); do
  if [[ "$1" == --decrypt ]]; then
    shift
    cat -- "$1"
    exit 0
  fi
  shift
done
exit 2
SH
cat >"$tmp/bin/docker" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
info) exit 0 ;;
image) [[ "${2:-}" == inspect ]] ;;
run)
  printf '%s\n' "$@" >"$DOCKER_FIXTURE_LOG"
  [[ " $* " == *' --network none '* ]] || exit 3
  if [[ -n "${EXPECT_PLUGIN_CONTENT:-}" ]]; then
    mount_spec=''
    while (($#)); do
      if [[ "$1" == --mount ]]; then shift; mount_spec="$1"; break; fi
      shift
    done
    source_path="${mount_spec#type=bind,src=}"
    source_path="${source_path%,dst=/var/jenkins_home}"
    [[ "$(cat "$source_path/plugins/git.jpi")" == "$EXPECT_PLUGIN_CONTENT" ]] || exit 6
  fi
  echo fixture-container
  ;;
logs) echo 'Jenkins is fully up and running'; [[ "${FAIL_PLUGIN:-}" != 1 ]] || echo 'Failed Loading plugin git' ;;
exec)
  case "$*" in
  *pluginManager*) cat >/dev/null; echo '{"plugins":[{"shortName":"git","version":"1","active":true,"enabled":true}]}' ;;
  *lastBuild*) cat >/dev/null; echo '{"number":1,"result":"SUCCESS","building":false}' ;;
  esac
  ;;
stop) exit 0 ;;
inspect)
  case "$*" in
  *State.Running*) echo true ;;
  *HostConfig.NetworkMode*NetworkSettings.Ports*) echo '"none" {}' ;;
  *HostConfig.NetworkMode*) echo none ;;
  *NetworkSettings.Ports*) echo '{}' ;;
  *) exit 4 ;;
  esac
  ;;
*) exit 5 ;;
esac
SH
chmod +x "$tmp/bin/gpg" "$tmp/bin/docker"
export PATH="$tmp/bin:$PATH" HOME="$tmp/home" DOCKER_FIXTURE_LOG="$tmp/docker-run.log"
args=(--archive "$tmp/archive.gpg" --master-key "$tmp/master.gpg")

bash "$entry" --action plan "${args[@]}" >"$tmp/default-plan.log"
grep -Fq 'giới hạn bộ nhớ 2048 MiB' "$tmp/default-plan.log"
[[ ! -e "$DOCKER_FIXTURE_LOG" ]] || {
  echo '[FAIL] Plan chạy container.' >&2
  exit 1
}
bash "$entry" --action plan "${args[@]}" --memory-mib 1024 >"$tmp/low-plan.log"
grep -Fq 'giới hạn bộ nhớ 1024 MiB' "$tmp/low-plan.log"
for bad in 0 999 2049 12345 abc 10e3; do
  if bash "$entry" --action plan "${args[@]}" --memory-mib "$bad" >/dev/null 2>&1; then
    echo "[FAIL] Chấp nhận giới hạn bộ nhớ sai: $bad" >&2
    exit 1
  fi
done
bash "$entry" --action verify "${args[@]}" --memory-mib 1024 >"$tmp/verify.log"
[[ "$(grep -A1 -Fx -- '--memory' "$DOCKER_FIXTURE_LOG" | tail -n 1)" == '1024m' ]]
grep -Fq 'Jenkins khởi động' "$tmp/verify.log"
EXPECT_PLUGIN_CONTENT=new bash "$entry" --action verify "${args[@]}" --memory-mib 1024 --plugins-archive "$tmp/plugins.tar" --plugins-sha256 "$plugins_sha" >"$tmp/plugin-verify.log"
grep -Fq 'Jenkins khởi động' "$tmp/plugin-verify.log"
bash "$entry" --action verify "${args[@]}" --memory-mib 1024 --plugins-archive "$tmp/plugins.tar" --plugins-sha256 "$plugins_sha" --plugins-lock "$tmp/lock.json" --admin-password-file "$tmp/password" --clone-pipeline-smoke >"$tmp/clone-api.log"
grep -Fq '"clone_pipeline": "SUCCESS"' "$tmp/clone-api.log"
if bash "$entry" --action plan "${args[@]}" --clone-pipeline-smoke >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận Pipeline clone không có lock/password.' >&2
  exit 1
fi
chmod 644 "$tmp/password"
if bash "$entry" --action plan "${args[@]}" --plugins-archive "$tmp/plugins.tar" --plugins-sha256 "$plugins_sha" --plugins-lock "$tmp/lock.json" --admin-password-file "$tmp/password" >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận file password có quyền quá rộng.' >&2
  exit 1
fi
chmod 600 "$tmp/password"
if bash "$entry" --action plan "${args[@]}" --plugins-archive "$tmp/plugins.tar" --plugins-sha256 "$(printf '%064d' 0)" >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận SHA plugin sai.' >&2
  exit 1
fi
if FAIL_PLUGIN=1 bash "$entry" --action verify "${args[@]}" --plugins-archive "$tmp/plugins.tar" --plugins-sha256 "$plugins_sha" >/dev/null 2>&1; then
  echo '[FAIL] Bỏ qua lỗi nạp plugin.' >&2
  exit 1
fi
printf extra >"$tmp/candidate/extra.jpi"
tar -C "$tmp/candidate" -cf "$tmp/bad-plugins.tar" git.jpi extra.jpi
bad_sha="$(sha256sum "$tmp/bad-plugins.tar")"
if bash "$entry" --action verify "${args[@]}" --plugins-archive "$tmp/bad-plugins.tar" --plugins-sha256 "${bad_sha%% *}" >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận tập plugin khác backup.' >&2
  exit 1
fi
bash "$entry" --action verify "${args[@]}" --plugins-archive "$tmp/bad-plugins.tar" --plugins-sha256 "${bad_sha%% *}" --additional-plugins extra >"$tmp/additional.log"
grep -Fq 'Plugin thêm so với backup: extra' "$tmp/additional.log"
if bash "$entry" --action verify "${args[@]}" --plugins-archive "$tmp/bad-plugins.tar" --plugins-sha256 "${bad_sha%% *}" --additional-plugins extra,extra >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận tên plugin bổ sung bị lặp.' >&2
  exit 1
fi
python3 - "$tmp/unsafe.tar" <<'PY'
import io, sys, tarfile
with tarfile.open(sys.argv[1], 'w') as archive:
    entry = tarfile.TarInfo('../escape.jpi')
    entry.size = 1
    archive.addfile(entry, io.BytesIO(b'x'))
PY
unsafe_sha="$(sha256sum "$tmp/unsafe.tar")"
if bash "$entry" --action verify "${args[@]}" --plugins-archive "$tmp/unsafe.tar" --plugins-sha256 "${unsafe_sha%% *}" >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận đường dẫn plugin nguy hiểm.' >&2
  exit 1
fi
if find "$HOME/.local/share/nt548/jenkins-restore-check" -mindepth 1 -maxdepth 1 -name 'check-*' | grep -q .; then
  echo '[FAIL] Còn dữ liệu tạm sau Verify.' >&2
  exit 1
fi
rm -f -- "$DOCKER_FIXTURE_LOG"
if FAIL_GPG=1 bash "$entry" --action verify "${args[@]}" --memory-mib 1024 >/dev/null 2>&1; then
  echo '[FAIL] Verify bỏ qua lỗi giải mã.' >&2
  exit 1
fi
[[ ! -e "$DOCKER_FIXTURE_LOG" ]] || {
  echo '[FAIL] Chạy container sau khi giải mã lỗi.' >&2
  exit 1
}
if find "$HOME/.local/share/nt548/jenkins-restore-check" -mindepth 1 -maxdepth 1 -name 'check-*' | grep -q .; then
  echo '[FAIL] Còn dữ liệu tạm sau khi giải mã lỗi.' >&2
  exit 1
fi
printf '[PASS] Plan, giới hạn RAM, Verify mạng none và dọn tạm đạt trên fixture.\n'
