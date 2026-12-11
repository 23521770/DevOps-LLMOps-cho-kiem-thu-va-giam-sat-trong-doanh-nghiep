#!/usr/bin/env bash
set -Eeuo pipefail

# Fixture local: SSH/GPG giả kiểm flow, guards và exit code; không gọi EC2.
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
entry="$script_dir/../scripts/backup-jenkins.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/home/jobs/ci-agent-smoke" "$tmp/home/secrets"
printf 'config' >"$tmp/home/config.xml"
printf 'job' >"$tmp/home/jobs/ci-agent-smoke/config.xml"
printf 'secret data' >"$tmp/home/secrets/hudson.util.Secret"
tar -C "$tmp/home" -czf "$tmp/home.tar.gz" .
printf 'fake key' >"$tmp/id_ed25519"
chmod 600 "$tmp/id_ed25519"

cat >"$tmp/bin/ssh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ " $* " == *' -o BatchMode=yes '* && " $* " == *' -o StrictHostKeyChecking=yes '* ]] || exit 70
if [[ "${EXPECT_PINNED_HOSTS:-}" == 1 ]]; then
  [[ " $* " == *' -F /dev/null '* && " $* " == *" -o UserKnownHostsFile=$FIXTURE_DIR/known_hosts "* ]] || exit 74
  case " $* " in
    *' ubuntu@203.0.113.10 '*) [[ " $* " == *' -o HostKeyAlias=control-alias '* ]] || exit 75 ;;
    *' ubuntu@203.0.113.20 '*) [[ " $* " == *' -o HostKeyAlias=worker-alias '* ]] || exit 76 ;;
    *) exit 77 ;;
  esac
fi
case " $* " in
  *'ubuntu@203.0.113.10 hostname'*) echo ip-10-50-0-98 ;;
  *'ubuntu@203.0.113.20 hostname'*)
    if [[ "${WRONG_HOST:-}" == 1 ]]; then echo wrong-host; else echo ip-10-50-0-15; fi ;;
  *'sudo -n test -s /var/lib/nt548/jenkins-home/config.xml'*) exit 0 ;;
  *'sudo -n kubectl'*'-o name'*)
    printf 'secret/nt548-jenkins-admin\nsecret/nt548-jenkins-tls\n' ;;
  *'sudo -n tar '* ) cat "$FIXTURE_DIR/home.tar.gz" ;;
  *'sudo -n cat /var/lib/nt548/jenkins-home/secrets/master.key'*) head -c 256 /dev/zero ;;
  *'sudo -n kubectl'*'-o json'*)
    printf '%s\n' '{"items":[{"metadata":{"name":"nt548-jenkins-admin","namespace":"jenkins"},"data":{"password":"eA=="}},{"metadata":{"name":"nt548-jenkins-tls","namespace":"jenkins"},"data":{"cert":"eA=="}}]}' ;;
  *) echo "SSH fixture không nhận: $*" >&2; exit 71 ;;
esac
SH
cat >"$tmp/bin/gpg" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ "${FAIL_GPG:-}" != 1 ]] || exit 72
while (($#)); do
  if [[ "$1" == --output ]]; then
    shift
    cat > "$1"
    exit 0
  fi
  if [[ "$1" == --decrypt ]]; then
    shift
    cat -- "$1"
    exit 0
  fi
  shift
done
exit 73
SH
chmod +x "$tmp/bin/ssh" "$tmp/bin/gpg"
export PATH="$tmp/bin:$PATH" FIXTURE_DIR="$tmp"
base_args=(--control-ip 203.0.113.10 --worker-ip 203.0.113.20 --ssh-key "$tmp/id_ed25519" --backup-base "$tmp/backups")

bash "$entry" --action plan "${base_args[@]}" >"$tmp/plan.log"
[[ ! -e "$tmp/backups" ]] || {
  echo '[FAIL] Plan tạo thư mục backup.' >&2
  exit 1
}
printf '%s\n' 'control-alias ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeFixture' \
  'worker-alias ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeFixture' >"$tmp/known_hosts"
pin_args=(--known-hosts "$tmp/known_hosts" --control-host-alias control-alias --worker-host-alias worker-alias)
EXPECT_PINNED_HOSTS=1 bash "$entry" --action plan "${base_args[@]}" "${pin_args[@]}" >"$tmp/pinned-plan.log"
if bash "$entry" --action plan "${base_args[@]}" --known-hosts "$tmp/known_hosts" >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận cấu hình pin thiếu alias.' >&2
  exit 1
fi
if bash "$entry" --action plan "${base_args[@]}" --known-hosts "$tmp/known_hosts" \
  --control-host-alias missing --worker-host-alias worker-alias >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận alias không có trong known-hosts.' >&2
  exit 1
fi
if bash "$entry" --action plan "${base_args[@]}" --known-hosts "$tmp/known_hosts" \
  --control-host-alias control-alias --worker-host-alias control-alias >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận hai alias trùng nhau.' >&2
  exit 1
fi
ln -s "$tmp/known_hosts" "$tmp/known_hosts_link"
if bash "$entry" --action plan "${base_args[@]}" --known-hosts "$tmp/known_hosts_link" \
  --control-host-alias control-alias --worker-host-alias worker-alias >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận known-hosts là symlink.' >&2
  exit 1
fi
cp "$tmp/known_hosts" "$tmp/known hosts"
if bash "$entry" --action plan "${base_args[@]}" --known-hosts "$tmp/known hosts" \
  --control-host-alias control-alias --worker-host-alias worker-alias >/dev/null 2>&1; then
  echo '[FAIL] Chấp nhận known-hosts có khoảng trắng gây tách tham số SSH.' >&2
  exit 1
fi
if WRONG_HOST=1 bash "$entry" --action plan "${base_args[@]}" >/dev/null 2>&1; then
  echo '[FAIL] Plan nhận sai worker-2.' >&2
  exit 1
fi
if bash "$entry" --action plan --control-ip invalid --worker-ip 203.0.113.20 \
  --ssh-key "$tmp/id_ed25519" --backup-base "$tmp/backups" >/dev/null 2>&1; then
  echo '[FAIL] Plan nhận IP sai.' >&2
  exit 1
fi
if FAIL_GPG=1 bash "$entry" --action create "${base_args[@]}" >/dev/null 2>&1; then
  echo '[FAIL] Create che lỗi GPG.' >&2
  exit 1
fi
bash "$entry" --action create "${base_args[@]}" >"$tmp/create.log"
backup_dir="$(find "$tmp/backups" -mindepth 2 -maxdepth 2 -name SHA256SUMS -printf '%h\n')"
[[ -n "$backup_dir" ]] || {
  echo '[FAIL] Create chưa tạo thư mục.' >&2
  exit 1
}
bash "$entry" --action verify --backup-dir "$backup_dir" >"$tmp/verify.log"
if command -v script >/dev/null 2>&1; then
  # PTY giả lập terminal WSL để kiểm prompt ẩn và đường GPG loopback.
  printf 'fixture-passphrase\n' | script -qec \
    "bash '$entry' --action create --control-ip 203.0.113.10 --worker-ip 203.0.113.20 --ssh-key '$tmp/id_ed25519' --backup-base '$tmp/interactive-backups'" \
    /dev/null >"$tmp/interactive.log"
  grep -q 'Đã tạo ba file mã hóa' "$tmp/interactive.log" || {
    echo '[FAIL] Create trong terminal giả không hoàn tất.' >&2
    exit 1
  }
fi
printf 'tamper' >>"$backup_dir/master-key.gpg"
if bash "$entry" --action verify --backup-dir "$backup_dir" >/dev/null 2>&1; then
  echo '[FAIL] Verify nhận file bị sửa.' >&2
  exit 1
fi
printf '[PASS] Pin host key, Plan không ghi, sai host/IP bị chặn, GPG lỗi không thành công, Create/Verify, prompt PTY và checksum đạt trên fixture.\n'
