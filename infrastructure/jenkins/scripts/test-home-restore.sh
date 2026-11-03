#!/usr/bin/env bash
set -Eeuo pipefail

# Thử khôi phục Jenkins home trên laptop, không kết nối cluster hoặc AWS.
# Cả archive và master.key đầu vào phải là file GPG ngoài Git.
usage() {
  cat <<'EOF'
Usage: bash infrastructure/jenkins/scripts/test-home-restore.sh --action plan|verify \
  --archive /absolute/path/jenkins-home.tar.gz.gpg \
  --master-key /absolute/path/master-key.gpg

plan: kiểm đầu vào, Docker và image; không giải mã hay chạy container.
verify: giải mã vào thư mục tạm ngoài Git, khởi động Jenkins cô lập mạng,
        kiểm trang login/job rồi dừng container và xóa bản rõ tạm.
EOF
}

fail() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }

action=''
archive=''
master_key=''
while (($#)); do
  case "$1" in
    --action|--archive|--master-key)
      (($# >= 2)) || fail "Thiếu giá trị cho $1"
      case "$1" in
        --action) action="$2" ;;
        --archive) archive="$2" ;;
        --master-key) master_key="$2" ;;
      esac
      shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) fail "Tham số không hỗ trợ: $1" ;;
  esac
done
[[ "$action" == plan || "$action" == verify ]] || { usage >&2; fail 'Chọn --action plan hoặc verify'; }
[[ -n "$archive" && -n "$master_key" ]] || fail 'Cần --archive và --master-key'

for tool in realpath gpg tar docker mktemp; do
  command -v "$tool" >/dev/null 2>&1 || fail "Thiếu công cụ $tool trong Ubuntu WSL"
done
archive="$(realpath -e -- "$archive")" || fail 'Không tìm thấy archive GPG'
master_key="$(realpath -e -- "$master_key")" || fail 'Không tìm thấy master key GPG'
[[ -s "$archive" && -s "$master_key" ]] || fail 'File GPG rỗng'

# Tránh để backup hoặc khóa mã hóa trong repository, kể cả khi đường dẫn có symlink.
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
for input in "$archive" "$master_key"; do
  [[ "$input" != "$repo_root"/* ]] || fail "File đầu vào phải nằm ngoài Git: $input"
done

image='jenkins/jenkins:2.568.1-jdk21'
docker info >/dev/null 2>&1 || fail 'Docker Desktop chưa dùng được từ Ubuntu WSL'
docker image inspect "$image" >/dev/null 2>&1 || fail "Chưa có image; chạy docker pull $image"
printf '[PLAN] %s; image %s; dữ liệu tạm ở ~/.local/share/nt548/jenkins-restore-check.\n' "$action" "$image"
if [[ "$action" == plan ]]; then
  printf '[OK] Chỉ kiểm đầu vào; chưa giải mã hoặc chạy container.\n'
  exit 0
fi

umask 077
base="$HOME/.local/share/nt548/jenkins-restore-check"
mkdir -p -- "$base"
chmod 700 -- "$base"
run_dir="$(mktemp -d "$base/check-XXXXXXXX")"
home_dir="$run_dir/home"
mkdir -- "$home_dir"
container="nt548-jenkins-restore-$$"

cleanup() {
  rc=$?
  trap - EXIT
  docker stop --time 5 "$container" >/dev/null 2>&1 || true
  # Chỉ xóa thư mục vừa được mktemp tạo dưới base cố định.
  if [[ -n "${run_dir:-}" && "$run_dir" == "$base"/check-* && -d "$run_dir" ]]; then
    rm -rf -- "$run_dir"
  fi
  exit "$rc"
}
trap cleanup EXIT

# Đọc một lần từ terminal, không truyền passphrase qua argv/log/file.
# Loopback tránh lỗi pinentry không gắn được với terminal Ubuntu WSL.
restore_passphrase=''
if [[ -t 0 && -r /dev/tty ]]; then
  printf 'Nhập passphrase GPG (ký tự không hiện): ' > /dev/tty
  IFS= read -r -s restore_passphrase < /dev/tty || fail 'Không đọc được passphrase từ terminal'
  printf '\n' > /dev/tty
  [[ -n "$restore_passphrase" ]] || fail 'Passphrase GPG không được rỗng'
fi
gpg_decrypt() {
  if [[ -n "$restore_passphrase" ]]; then
    gpg --batch --pinentry-mode loopback --passphrase-fd 3 --quiet --decrypt "$1" 3<<<"$restore_passphrase"
  else
    gpg --quiet --decrypt "$1"
  fi
}
if ! gpg_decrypt "$archive" 2>"$run_dir/gpg-archive.log" \
  | tar --no-same-owner --no-same-permissions -xz -C "$home_dir" 2>"$run_dir/tar.log"; then
  fail 'Không giải mã hoặc giải nén archive. Mở khóa GPG trong terminal WSL rồi chạy lại.'
fi
[[ -s "$home_dir/config.xml" && -s "$home_dir/jobs/ci-agent-smoke/config.xml" && -s "$home_dir/secrets/hudson.util.Secret" ]] \
  || fail 'Archive thiếu config, job smoke hoặc dữ liệu mã hóa Jenkins'
[[ ! -e "$home_dir/secrets/master.key" ]] || fail 'Archive không được chứa master.key dạng rõ'

if ! gpg_decrypt "$master_key" >"$run_dir/master-key.pending" 2>"$run_dir/gpg-key.log"; then
  fail 'Không giải mã được master.key. Mở khóa GPG trong terminal WSL rồi chạy lại.'
fi
[[ "$(wc -c < "$run_dir/master-key.pending")" -eq 256 ]] || fail 'master.key không đúng kích thước mong đợi'
chmod 600 -- "$run_dir/master-key.pending"
mv -- "$run_dir/master-key.pending" "$home_dir/secrets/master.key"

docker run --rm --detach --name "$container" --network none --memory 2g --cpus 1 \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$home_dir,dst=/var/jenkins_home" "$image" >/dev/null \
  || fail 'Không khởi động được container thử nghiệm'

ready=0
deadline=$((SECONDS + 180))
while ((SECONDS < deadline)); do
  docker logs "$container" >"$run_dir/jenkins.log" 2>&1 || true
  if grep -q 'Jenkins is fully up and running' "$run_dir/jenkins.log"; then ready=1; break; fi
  [[ "$(docker inspect "$container" --format '{{.State.Running}}' 2>/dev/null || true)" == true ]] \
    || fail 'Container Jenkins đã dừng trước khi sẵn sàng'
  sleep 5
done
[[ "$ready" -eq 1 ]] || fail 'Jenkins không sẵn sàng trong 180 giây'

docker exec "$container" curl --fail --silent --show-error --output /dev/null http://127.0.0.1:8080/login \
  || fail 'Jenkins không trả trang /login'
docker exec "$container" test -s /var/jenkins_home/jobs/ci-agent-smoke/config.xml \
  || fail 'Không thấy job smoke trong Jenkins home'
[[ "$(docker inspect "$container" --format '{{.HostConfig.NetworkMode}}')" == none ]] \
  || fail 'Container thử nghiệm không bị cô lập mạng'
[[ "$(docker inspect "$container" --format '{{json .NetworkSettings.Ports}}')" == '{}' ]] \
  || fail 'Container thử nghiệm đang mở cổng'

printf '[OK] Jenkins khởi động, /login trả lời, job smoke có mặt; container không có mạng/cổng.\n'
printf '[INFO] Đang dừng container và xóa bản rõ tạm; archive/khóa GPG đầu vào được giữ.\n'
