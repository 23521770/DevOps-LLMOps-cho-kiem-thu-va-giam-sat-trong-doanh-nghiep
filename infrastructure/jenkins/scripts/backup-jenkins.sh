#!/usr/bin/env bash
set -Eeuo pipefail

# Sao lưu Jenkins trên Ubuntu WSL. Dữ liệu đi thẳng từ SSH vào GPG;
# không ghi Jenkins home, master.key hoặc Kubernetes Secret dạng rõ ra đĩa.
usage() {
  cat <<'EOF'
Usage:
  bash infrastructure/jenkins/scripts/backup-jenkins.sh --action plan|create \
    --control-ip IPv4 --worker-ip IPv4 [--ssh-key /absolute/path] \
    [--known-hosts /absolute/path --control-host-alias NAME --worker-host-alias NAME]
  bash infrastructure/jenkins/scripts/backup-jenkins.sh --action verify \
    --backup-dir /absolute/path

plan: kiểm đầu vào, SSH, đúng hai máy và hai Secret; không tạo backup.
create: tạo ba file GPG mới ngoài Git; không ghi đè bản cũ.
verify: kiểm hash, giải mã bằng luồng và kiểm nội dung, không ghi bản rõ.
EOF
}

fail() {
  printf '[FAIL] %s\n' "$*" >&2
  exit 1
}

# GPG pinentry có thể không mở được trong WSL. Khi chạy tay trên terminal,
# đọc passphrase vào biến của tiến trình Bash và chuyển qua file descriptor 3.
# Giá trị không nằm trong argv, log, biến môi trường hoặc file trên đĩa.
backup_passphrase=''
read_backup_passphrase() {
  [[ -t 0 && -r /dev/tty ]] || return 0
  printf 'Nhập passphrase GPG (ký tự không hiện): ' >/dev/tty
  IFS= read -r -s backup_passphrase </dev/tty || fail 'Không đọc được passphrase từ terminal'
  printf '\n' >/dev/tty
  [[ -n "$backup_passphrase" ]] || fail 'Passphrase GPG không được rỗng'
}
gpg_decrypt() {
  if [[ -n "$backup_passphrase" ]]; then
    gpg --batch --pinentry-mode loopback --passphrase-fd 3 --quiet --decrypt "$1" 3<<<"$backup_passphrase"
  else
    gpg --quiet --decrypt "$1"
  fi
}
gpg_encrypt() {
  if [[ -n "$backup_passphrase" ]]; then
    gpg --batch --pinentry-mode loopback --passphrase-fd 3 --symmetric --cipher-algo AES256 --output "$1" 3<<<"$backup_passphrase"
  else
    gpg --symmetric --cipher-algo AES256 --output "$1"
  fi
}

action='' control_ip='' worker_ip='' backup_dir='' known_hosts='' control_alias='' worker_alias=''
key_path="$HOME/.ssh/nt548-g5-k8s-2026"
backup_base="$HOME/.local/share/nt548/jenkins-backups"
while (($#)); do
  case "$1" in
  --action | --control-ip | --worker-ip | --ssh-key | --backup-dir | --backup-base | --known-hosts | --control-host-alias | --worker-host-alias)
    (($# >= 2)) || fail "Thiếu giá trị cho $1"
    case "$1" in
    --action) action="$2" ;;
    --control-ip) control_ip="$2" ;;
    --worker-ip) worker_ip="$2" ;;
    --ssh-key) key_path="$2" ;;
    --backup-dir) backup_dir="$2" ;;
    --backup-base) backup_base="$2" ;;
    --known-hosts) known_hosts="$2" ;;
    --control-host-alias) control_alias="$2" ;;
    --worker-host-alias) worker_alias="$2" ;;
    esac
    shift 2
    ;;
  -h | --help)
    usage
    exit 0
    ;;
  *) fail "Tham số không hỗ trợ: $1" ;;
  esac
done
[[ "$action" == plan || "$action" == create || "$action" == verify ]] ||
  {
    usage >&2
    fail 'Chọn --action plan, create hoặc verify'
  }

for tool in realpath gpg tar sha256sum python3; do
  command -v "$tool" >/dev/null 2>&1 || fail "Thiếu công cụ $tool trong Ubuntu WSL"
done
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
backup_base="$(realpath -m -- "$backup_base")"
[[ "$backup_base" != "$repo_root" && "$backup_base" != "$repo_root"/* ]] ||
  fail 'Thư mục backup phải nằm ngoài Git'

if [[ "$action" == verify ]]; then
  [[ -n "$backup_dir" && -z "$control_ip" && -z "$worker_ip" && -z "$known_hosts" && -z "$control_alias" && -z "$worker_alias" ]] ||
    fail 'Verify chỉ nhận --backup-dir, không nhận IP'
  backup_dir="$(realpath -e -- "$backup_dir")" || fail 'Không tìm thấy backup-dir'
  [[ -d "$backup_dir" && "$backup_dir" != "$repo_root"/* && "$backup_dir" != "$repo_root" ]] ||
    fail 'Backup-dir phải là thư mục ngoài Git'
  for name in jenkins-home.tar.gz.gpg master-key.gpg k8s-secrets.json.gpg SHA256SUMS; do
    [[ -s "$backup_dir/$name" && ! -L "$backup_dir/$name" ]] || fail "Thiếu file $name"
  done
  (cd -- "$backup_dir" && sha256sum --check --status SHA256SUMS) ||
    fail 'Checksum của backup không khớp'
  read_backup_passphrase
  listing="$(gpg_decrypt "$backup_dir/jenkins-home.tar.gz.gpg" | tar -tzf -)" ||
    fail 'Archive GPG không giải mã/giải nén được'
  for name in ./config.xml ./jobs/ci-agent-smoke/config.xml ./secrets/hudson.util.Secret; do
    grep -Fxq -- "$name" <<<"$listing" || fail "Archive thiếu $name"
  done
  if grep -Fxq -- './secrets/master.key' <<<"$listing"; then
    fail 'Archive chứa master.key; bản sao lưu không đạt'
  fi
  bytes="$(gpg_decrypt "$backup_dir/master-key.gpg" | wc -c)" ||
    fail 'Không giải mã được master.key'
  [[ "$bytes" -eq 256 ]] || fail 'master.key không đúng 256 byte'
  gpg_decrypt "$backup_dir/k8s-secrets.json.gpg" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)["items"]
    names = {item["metadata"]["name"] for item in items}
    assert names == {"nt548-jenkins-admin", "nt548-jenkins-tls"}
    assert all(item["metadata"]["namespace"] == "jenkins" for item in items)
    assert all(item.get("data") for item in items)
except (AssertionError, KeyError, TypeError, ValueError):
    sys.exit("Secret backup không đủ hai object/namespace/data")
' || fail 'Không xác minh được Secret GPG'
  printf '[OK] Ba file GPG đọc được, hash đúng, master.key tách riêng và có đúng hai Secret Jenkins.\n'
  printf '[INFO] Đây là kiểm nội dung backup; chạy test-home-restore.sh để thử Jenkins khởi động từ bản này.\n'
  exit 0
fi

[[ -n "$control_ip" && -n "$worker_ip" && -z "$backup_dir" ]] ||
  fail 'Plan/Create cần --control-ip và --worker-ip; không nhận --backup-dir'
python3 - "$control_ip" "$worker_ip" <<'PY' || fail 'Hai IP phải là IPv4 khác nhau'
import ipaddress, sys
try:
    addresses = [ipaddress.IPv4Address(value) for value in sys.argv[1:]]
    assert len(set(addresses)) == 2
except (AssertionError, ipaddress.AddressValueError):
    sys.exit(1)
PY
for tool in ssh ssh-keygen stat; do
  command -v "$tool" >/dev/null 2>&1 || fail "Thiếu công cụ $tool trong Ubuntu WSL"
done
key_path="$(realpath -e -- "$key_path")" || fail 'Không tìm thấy SSH key'
[[ -f "$key_path" && "$key_path" != "$repo_root"/* ]] || fail 'SSH key phải là file ngoài Git'
mode="$(stat -c %a -- "$key_path")"
(((8#$mode & 077) == 0)) || fail 'SSH key còn quyền group/other; cần chmod 600'
ssh_args=(-T -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes
  -o HostKeyAlgorithms=ssh-ed25519 -o ConnectTimeout=10 -i "$key_path")
if [[ -n "$known_hosts" || -n "$control_alias" || -n "$worker_alias" ]]; then
  [[ -n "$known_hosts" && -n "$control_alias" && -n "$worker_alias" ]] ||
    fail 'Cần đủ known-hosts và hai host alias, hoặc không dùng cả ba'
  [[ "$known_hosts" == /* && -f "$known_hosts" && ! -L "$known_hosts" ]] ||
    fail 'Known-hosts phải là file thường, đường dẫn tuyệt đối, không là symlink'
  case "$known_hosts" in
  *[[:space:]%\"\\]*) fail 'Đường dẫn known-hosts không được có khoảng trắng, %, dấu nháy hoặc dấu gạch chéo ngược' ;;
  esac
  [[ "$control_alias" =~ ^[a-zA-Z0-9_.:-]+$ && "$worker_alias" =~ ^[a-zA-Z0-9_.:-]+$ && "$control_alias" != "$worker_alias" ]] ||
    fail 'Hai host alias phải hợp lệ và khác nhau'
  ssh-keygen -F "$control_alias" -f "$known_hosts" >/dev/null || fail 'Known-hosts thiếu alias control plane'
  ssh-keygen -F "$worker_alias" -f "$known_hosts" >/dev/null || fail 'Known-hosts thiếu alias worker-2'
  ssh_args+=(-F /dev/null -o GlobalKnownHostsFile=/dev/null -o "UserKnownHostsFile=$known_hosts")
fi
# Lệnh ở đối số thứ hai được tạo có chủ ý trên WSL trước khi gửi qua SSH.
# shellcheck disable=SC2029
remote() {
  local ip="$1" command="$2" alias=''
  if [[ -n "$known_hosts" ]]; then
    if [[ "$ip" == "$control_ip" ]]; then
      alias="$control_alias"
    elif [[ "$ip" == "$worker_ip" ]]; then
      alias="$worker_alias"
    else
      fail 'Địa chỉ SSH không thuộc hai node đã kiểm'
    fi
    ssh "${ssh_args[@]}" -o "HostKeyAlias=$alias" "ubuntu@$ip" "$command"
  else
    ssh "${ssh_args[@]}" "ubuntu@$ip" "$command"
  fi
}

# Không tin vào IP cũ: SSH host key phải đã được đối chiếu, hostname/private IP
# của máy thật phải đúng hai node được thiết kế giữ Jenkins.
[[ "$(remote "$control_ip" hostname)" == ip-10-50-0-98 ]] ||
  fail 'Control plane không đúng hostname/private IP mong đợi'
[[ "$(remote "$worker_ip" hostname)" == ip-10-50-0-15 ]] ||
  fail 'Worker-2 không đúng hostname/private IP mong đợi'
remote "$worker_ip" 'sudo -n test -s /var/lib/nt548/jenkins-home/config.xml && sudo -n test -s /var/lib/nt548/jenkins-home/secrets/master.key' ||
  fail 'Không đọc được Jenkins home/master.key trên worker-2'
secret_names="$(remote "$control_ip" 'sudo -n kubectl --kubeconfig /etc/kubernetes/admin.conf -n jenkins get secret nt548-jenkins-admin nt548-jenkins-tls -o name')" ||
  fail 'Không đọc được hai Secret Jenkins trên control plane'
[[ "$secret_names" == *'secret/nt548-jenkins-admin'* && "$secret_names" == *'secret/nt548-jenkins-tls'* ]] ||
  fail 'Thiếu một trong hai Secret Jenkins'
printf '[PLAN] control-plane=%s; worker-2=%s; Jenkins home + master.key + hai Secret.\n' "$control_ip" "$worker_ip"
printf '[PLAN] Backup GPG mới ở %s; sao lưu online, không bảo đảm snapshot nguyên tử khi job đang ghi.\n' "$backup_base"
if [[ "$action" == plan ]]; then
  printf '[OK] Đã kiểm đầu vào và SSH; chưa tạo backup.\n'
  exit 0
fi

umask 077
mkdir -p -- "$backup_base"
chmod 700 -- "$backup_base"
backup_dir="$(mktemp -d "$backup_base/backup-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")"
chmod 700 -- "$backup_dir"
read_backup_passphrase

# Mỗi pipeline có pipefail: lỗi SSH/tar/kubectl không thể tạo file "thành công" giả.
remote "$worker_ip" "sudo -n tar --exclude='./secrets/master.key' -C /var/lib/nt548/jenkins-home -czf - ." |
  gpg_encrypt "$backup_dir/jenkins-home.tar.gz.gpg" ||
  fail "Lỗi sao lưu home; thư mục chưa hoàn chỉnh: $backup_dir"
remote "$worker_ip" 'sudo -n cat /var/lib/nt548/jenkins-home/secrets/master.key' |
  gpg_encrypt "$backup_dir/master-key.gpg" ||
  fail "Lỗi sao lưu master.key; thư mục chưa hoàn chỉnh: $backup_dir"
remote "$control_ip" 'sudo -n kubectl --kubeconfig /etc/kubernetes/admin.conf -n jenkins get secret nt548-jenkins-admin nt548-jenkins-tls -o json' |
  gpg_encrypt "$backup_dir/k8s-secrets.json.gpg" ||
  fail "Lỗi sao lưu hai Secret; thư mục chưa hoàn chỉnh: $backup_dir"
chmod 600 -- "$backup_dir"/*.gpg
(cd -- "$backup_dir" && sha256sum jenkins-home.tar.gz.gpg master-key.gpg k8s-secrets.json.gpg >SHA256SUMS)
chmod 600 -- "$backup_dir/SHA256SUMS"
printf '[OK] Đã tạo ba file mã hóa: %s\n' "$backup_dir"
printf '[INFO] Chạy --action verify --backup-dir "%s" rồi thử restore; không đưa thư mục này vào Git.\n' "$backup_dir"
