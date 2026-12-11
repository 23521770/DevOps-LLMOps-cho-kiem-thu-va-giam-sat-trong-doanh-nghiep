#!/usr/bin/env bash
set -Eeuo pipefail

# Thử khôi phục Jenkins home trên laptop, không kết nối cluster hoặc AWS.
# Cả archive và master.key đầu vào phải là file GPG ngoài Git.
usage() {
  cat <<'EOF'
Usage: bash infrastructure/jenkins/scripts/test-home-restore.sh --action plan|verify \
  --archive /absolute/path/jenkins-home.tar.gz.gpg \
  --master-key /absolute/path/master-key.gpg [--memory-mib 1024..2048] \
  [--plugins-archive /absolute/path/candidate.tar --plugins-sha256 SHA256 \
   [--additional-plugins name1,name2]] \
  [--plugins-lock /absolute/path/plugins.lock.json --admin-password-file /absolute/path/admin-password \
   [--clone-pipeline-smoke]]

plan: kiểm đầu vào, Docker và image; không giải mã hay chạy container.
verify: giải mã vào thư mục tạm ngoài Git, khởi động Jenkins cô lập mạng,
        kiểm trang login/job rồi dừng container và xóa bản rõ tạm.
EOF
}

fail() {
  printf '[FAIL] %s\n' "$*" >&2
  exit 1
}

action=''
archive=''
master_key=''
memory_mib=2048
plugins_archive=''
plugins_sha256=''
additional_plugins=''
plugins_lock=''
admin_password_file=''
clone_pipeline_smoke=0
while (($#)); do
  case "$1" in
  --action | --archive | --master-key | --memory-mib | --plugins-archive | --plugins-sha256 | --additional-plugins | --plugins-lock | --admin-password-file)
    (($# >= 2)) || fail "Thiếu giá trị cho $1"
    case "$1" in
    --action) action="$2" ;;
    --archive) archive="$2" ;;
    --master-key) master_key="$2" ;;
    --memory-mib) memory_mib="$2" ;;
    --plugins-archive) plugins_archive="$2" ;;
    --plugins-sha256) plugins_sha256="$2" ;;
    --additional-plugins) additional_plugins="$2" ;;
    --plugins-lock) plugins_lock="$2" ;;
    --admin-password-file) admin_password_file="$2" ;;
    esac
    shift 2
    ;;
  --clone-pipeline-smoke) clone_pipeline_smoke=1; shift ;;
  -h | --help)
    usage
    exit 0
    ;;
  *) fail "Tham số không hỗ trợ: $1" ;;
  esac
done
[[ "$action" == plan || "$action" == verify ]] || {
  usage >&2
  fail 'Chọn --action plan hoặc verify'
}
[[ -n "$archive" && -n "$master_key" ]] || fail 'Cần --archive và --master-key'
[[ "$memory_mib" =~ ^[0-9]{4}$ ]] || fail 'memory-mib phải là số nguyên từ 1024 đến 2048'
((10#$memory_mib >= 1024 && 10#$memory_mib <= 2048)) || fail 'memory-mib phải từ 1024 đến 2048'
[[ -z "$additional_plugins" || ( -n "$plugins_archive" && "$additional_plugins" =~ ^[a-z0-9-]+(,[a-z0-9-]+)*$ ) ]] || fail 'Danh sách plugin bổ sung không hợp lệ'
if [[ -n "$plugins_lock" || -n "$admin_password_file" || "$clone_pipeline_smoke" -eq 1 ]]; then
  [[ -n "$plugins_archive" && -n "$plugins_lock" && -n "$admin_password_file" ]] || fail 'Kiểm API clone cần archive, lock và file password'
  [[ ! -L "$admin_password_file" ]] || fail 'File password không được là symlink'
  plugins_lock="$(realpath -e -- "$plugins_lock")" || fail 'Không tìm thấy plugin lock'
  admin_password_file="$(realpath -e -- "$admin_password_file")" || fail 'Không tìm thấy file password Jenkins'
  python3 - "$plugins_lock" "$plugins_sha256" "$admin_password_file" <<'PY' || fail 'Plugin lock hoặc metadata file password không hợp lệ'
import json, os, pathlib, stat, sys
lock = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert lock.get('archive_sha256') == sys.argv[2] and lock.get('plugins')
info = os.stat(sys.argv[3], follow_symlinks=False)
assert stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not (info.st_mode & 0o077)
PY
fi
if [[ -n "$plugins_archive" || -n "$plugins_sha256" ]]; then
  [[ -n "$plugins_archive" && "$plugins_sha256" =~ ^[0-9a-f]{64}$ ]] || fail 'Cần cả plugins-archive và plugins-sha256 hợp lệ'
  command -v python3 >/dev/null 2>&1 || fail 'Thiếu python3'
  plugins_archive="$(realpath -e -- "$plugins_archive")" || fail 'Không tìm thấy plugin archive'
  [[ -f "$plugins_archive" && -s "$plugins_archive" ]] || fail 'Plugin archive không hợp lệ'
  actual_sha="$(sha256sum -- "$plugins_archive")"
  [[ "${actual_sha%% *}" == "$plugins_sha256" ]] || fail 'SHA-256 plugin archive không khớp'
fi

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
[[ -z "$plugins_archive" || "$plugins_archive" != "$repo_root"/* ]] || fail 'Plugin archive phải nằm ngoài Git'
[[ -z "$admin_password_file" || "$admin_password_file" != "$repo_root"/* ]] || fail 'File password phải nằm ngoài Git'

image='jenkins/jenkins:2.568.1-jdk21'
docker info >/dev/null 2>&1 || fail 'Docker Desktop chưa dùng được từ Ubuntu WSL'
docker image inspect "$image" >/dev/null 2>&1 || fail "Chưa có image; chạy docker pull $image"
printf '[PLAN] %s; image %s; giới hạn bộ nhớ %s MiB; dữ liệu tạm ở ~/.local/share/nt548/jenkins-restore-check.\n' "$action" "$image" "$memory_mib"
[[ -z "$plugins_archive" ]] || printf '[PLAN] Thử bộ plugin SHA-256 %s trên bản clone; Jenkins thật không thay đổi.\n' "$plugins_sha256"
[[ -z "$additional_plugins" ]] || printf '[PLAN] Plugin thêm so với backup: %s\n' "$additional_plugins"
[[ -z "$plugins_lock" ]] || printf '[PLAN] Kiểm plugin active qua API clone; password đọc riêng, không in ra.\n'
[[ "$clone_pipeline_smoke" -eq 0 ]] || printf '[PLAN] Chạy Pipeline giả trên executor riêng trong clone, không dùng agent thật.\n'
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
  printf 'Nhập passphrase GPG (ký tự không hiện): ' >/dev/tty
  IFS= read -r -s restore_passphrase </dev/tty || fail 'Không đọc được passphrase từ terminal'
  printf '\n' >/dev/tty
  [[ -n "$restore_passphrase" ]] || fail 'Passphrase GPG không được rỗng'
fi
gpg_decrypt() {
  if [[ -n "$restore_passphrase" ]]; then
    gpg --batch --pinentry-mode loopback --passphrase-fd 3 --quiet --decrypt "$1" 3<<<"$restore_passphrase"
  else
    gpg --quiet --decrypt "$1"
  fi
}
if ! gpg_decrypt "$archive" 2>"$run_dir/gpg-archive.log" |
  tar --no-same-owner --no-same-permissions -xz -C "$home_dir" 2>"$run_dir/tar.log"; then
  fail 'Không giải mã hoặc giải nén archive. Mở khóa GPG trong terminal WSL rồi chạy lại.'
fi
[[ -s "$home_dir/config.xml" && -s "$home_dir/jobs/ci-agent-smoke/config.xml" && -s "$home_dir/secrets/hudson.util.Secret" ]] ||
  fail 'Archive thiếu config, job smoke hoặc dữ liệu mã hóa Jenkins'
[[ ! -e "$home_dir/secrets/master.key" ]] || fail 'Archive không được chứa master.key dạng rõ'

if ! gpg_decrypt "$master_key" >"$run_dir/master-key.pending" 2>"$run_dir/gpg-key.log"; then
  fail 'Không giải mã được master.key. Mở khóa GPG trong terminal WSL rồi chạy lại.'
fi
[[ "$(wc -c <"$run_dir/master-key.pending")" -eq 256 ]] || fail 'master.key không đúng kích thước mong đợi'
chmod 600 -- "$run_dir/master-key.pending"
mv -- "$run_dir/master-key.pending" "$home_dir/secrets/master.key"

if [[ -n "$plugins_archive" ]]; then
  # Chỉ thay plugin trong bản giải mã tạm; không cho archive ghi đường dẫn tùy ý.
  python3 - "$plugins_archive" "$plugins_sha256" "$home_dir/plugins" "$additional_plugins" <<'PY' || fail 'Plugin candidate không hợp lệ hoặc không khớp plugin trong backup'
import hashlib, os, pathlib, re, shutil, sys, tarfile
archive, expected, root = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
additional = sys.argv[4].split(',') if sys.argv[4] else []
assert len(additional) == len(set(additional))
assert hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest() == expected
assert root.is_dir() and not root.is_symlink()
with tarfile.open(archive, 'r:') as tar:
    members = tar.getmembers()
    names = [m.name for m in members]
    assert names and len(names) == len(set(names))
    assert all(m.isfile() and re.fullmatch(r'[a-z0-9][a-z0-9-]*\.jpi', m.name) for m in members)
    existing = list(root.glob('*.jpi'))
    assert all(p.is_file() and not p.is_symlink() for p in existing)
    original = {p.name for p in existing}
    extras = {name + '.jpi' for name in additional}
    assert not original.intersection(extras)
    assert original.union(extras) == set(names) and not list(root.glob('*.hpi'))
    assert not list(root.glob('*.disabled'))
    for member in members:
        target = root / member.name
        unpacked = root / member.name[:-4]
        if unpacked.exists() or unpacked.is_symlink():
            assert unpacked.is_dir() and not unpacked.is_symlink()
            shutil.rmtree(unpacked)
        temporary = root / (member.name + '.candidate-tmp')
        with tar.extractfile(member) as src, temporary.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        os.replace(temporary, target)
PY
fi

if [[ "$clone_pipeline_smoke" -eq 1 ]]; then
  # Chỉ tạo job giả trong bản clone không mạng; không dùng agent hoặc repo thật.
  [[ ! -e "$home_dir/jobs/nt548-clone-verify" ]] || fail 'Tên job clone đã tồn tại trong backup'
  [[ ! -L "$home_dir/init.groovy.d" ]] || fail 'Thư mục init clone không được là symlink'
  mkdir -p -- "$home_dir/init.groovy.d"
  [[ ! -e "$home_dir/init.groovy.d/zz-nt548-clone-verify.groovy" ]] || fail 'Script init clone đã tồn tại'
  cat >"$home_dir/init.groovy.d/zz-nt548-clone-verify.groovy" <<'GROOVY'
import jenkins.model.Jenkins
import hudson.model.Node
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition
def j = Jenkins.get()
j.setMode(Node.Mode.EXCLUSIVE)
j.setLabelString('nt548-clone-only')
j.setNumExecutors(1)
def job = j.createProject(WorkflowJob, 'nt548-clone-verify')
job.setDefinition(new CpsFlowDefinition('node("nt548-clone-only") { stage("Smoke") { echo "NT548_CLONE_PIPELINE_OK" } }', true))
job.save()
job.scheduleBuild2(0)
GROOVY
fi

docker run --rm --detach --name "$container" --network none --memory "${memory_mib}m" --cpus 1 \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$home_dir,dst=/var/jenkins_home" "$image" >/dev/null ||
  fail 'Không khởi động được container thử nghiệm'

ready=0
deadline=$((SECONDS + 180))
while ((SECONDS < deadline)); do
  docker logs "$container" >"$run_dir/jenkins.log" 2>&1 || true
  if grep -q 'Jenkins is fully up and running' "$run_dir/jenkins.log"; then
    ready=1
    break
  fi
  [[ "$(docker inspect "$container" --format '{{.State.Running}}' 2>/dev/null || true)" == true ]] ||
    fail 'Container Jenkins đã dừng trước khi sẵn sàng'
  sleep 5
done
[[ "$ready" -eq 1 ]] || fail 'Jenkins không sẵn sàng trong 180 giây'
if [[ -n "$plugins_archive" ]] && grep -Eiq 'Failed Loading plugin|Failed to load plugin|Failed to initialize plugin' "$run_dir/jenkins.log"; then
  fail 'Jenkins báo lỗi nạp plugin candidate trong log khởi động'
fi

docker exec "$container" curl --fail --silent --show-error --output /dev/null http://127.0.0.1:8080/login ||
  fail 'Jenkins không trả trang /login'
docker exec "$container" test -s /var/jenkins_home/jobs/ci-agent-smoke/config.xml ||
  fail 'Không thấy job smoke trong Jenkins home'
[[ "$(docker inspect "$container" --format '{{.HostConfig.NetworkMode}}')" == none ]] ||
  fail 'Container thử nghiệm không bị cô lập mạng'
[[ "$(docker inspect "$container" --format '{{json .NetworkSettings.Ports}}')" == '{}' ]] ||
  fail 'Container thử nghiệm đang mở cổng'
if [[ -n "$plugins_lock" ]]; then
  verify_args=(--container "$container" --password-file "$admin_password_file" --lock "$plugins_lock" --archive-sha256 "$plugins_sha256")
  [[ "$clone_pipeline_smoke" -eq 0 ]] || verify_args+=(--pipeline-smoke)
  python3 "$(dirname -- "${BASH_SOURCE[0]}")/verify-clone-plugins.py" "${verify_args[@]}" || fail 'Kiểm plugin hoặc Pipeline clone không đạt'
fi

printf '[OK] Jenkins khởi động, /login trả lời, job smoke có mặt; container không có mạng/cổng.\n'
printf '[INFO] Đang dừng container và xóa bản rõ tạm; archive/khóa GPG đầu vào được giữ.\n'
