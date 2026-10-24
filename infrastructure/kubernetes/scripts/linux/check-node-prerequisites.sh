#!/usr/bin/env bash
# Kiểm nền tảng trên từng EC2 trước khi cài Kubernetes; không sửa cấu hình máy.
set -uo pipefail

if (($# != 0)); then
  printf 'Cách chạy: bash check-node-prerequisites.sh (không có tham số)\n' >&2
  exit 1
fi

failures=0
pass() { printf '[PASS] %s\n' "$*"; }
fail() {
  printf '[FAIL] %s\n' "$*"
  failures=$((failures + 1))
}

# Dừng sớm khi thiếu công cụ để tránh báo sai do output rỗng.
for tool in cat awk uname hostname nproc df swapon cloud-init ip timedatectl curl stat; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    fail "Thiếu công cụ: $tool"
  fi
done
((failures == 0)) || exit 1

printf '=== Kiểm nền tảng node: %s ===\n' "$(hostname)"
printf 'Đây là kiểm tra trước cài đặt, chưa xác nhận Kubernetes hoạt động.\n'

if os=$(cat /etc/os-release); then
  os_id=$(printf '%s\n' "$os" | awk -F= '$1 == "ID" {gsub(/"/, "", $2); print $2}')
  os_version=$(printf '%s\n' "$os" | awk -F= '$1 == "VERSION_ID" {gsub(/"/, "", $2); print $2}')
  if [[ "$os_id" == ubuntu && "$os_version" == 24.04 ]]; then
    pass "OS Ubuntu $os_version"
  else
    fail "Cần Ubuntu 24.04 theo AMI đã chọn; thấy $os_id $os_version"
  fi
else
  fail 'Không đọc được /etc/os-release'
fi

if arch=$(uname -m) && [[ "$arch" == x86_64 ]]; then
  pass "Kiến trúc $arch"
else
  fail 'Cần kiến trúc x86_64 theo baseline m7i-flex.large'
fi

# Ngưỡng kiểm tra của đồ án: 2 CPU, khoảng 8 GiB RAM, còn 10 GiB root.
# RAM khả dụng cho OS thấp hơn 8 GiB danh nghĩa, nên lấy sàn 7 GiB.
if cpus=$(nproc) && [[ "$cpus" =~ ^[0-9]+$ ]] && ((cpus >= 2)); then
  pass "CPU: $cpus"
else
  fail 'Không đọc được CPU hoặc có ít hơn 2 CPU'
fi
if memory=$(cat /proc/meminfo); then
  memory_kib=$(printf '%s\n' "$memory" | awk '$1 == "MemTotal:" {print $2}')
else
  memory_kib=''
fi
if [[ "$memory_kib" =~ ^[0-9]+$ ]] && ((memory_kib >= 7340032)); then
  pass "RAM hệ điều hành nhìn thấy: $memory_kib KiB"
else
  fail 'RAM thấp hơn sàn 7 GiB của baseline hoặc không đọc được MemTotal'
fi
if disk=$(df -Pk /); then
  available_kib=$(printf '%s\n' "$disk" | awk 'NR == 2 {print $4}')
else
  available_kib=''
fi
if [[ "$available_kib" =~ ^[0-9]+$ ]] && ((available_kib >= 10485760)); then
  pass "Root còn trống: $available_kib KiB"
else
  fail 'Root còn dưới 10 GiB hoặc không đọc được dung lượng'
fi

if cloud_status=$(cloud-init status 2>&1) && [[ "$cloud_status" == 'status: done' ]]; then
  pass 'cloud-init đã hoàn tất'
else
  fail "cloud-init cần kiểm tra: $cloud_status"
fi
if swap=$(swapon --show --noheadings 2>&1); then
  if [[ -z "$swap" ]]; then
    pass 'Không có swap đang hoạt động'
  else
    fail 'Swap đang bật; ghi nhận để xử lý trong bước chuẩn bị OS'
  fi
else
  fail "Không kiểm tra được swap: $swap"
fi
if synchronized=$(timedatectl show --property=NTPSynchronized --value) && [[ "$synchronized" == yes ]]; then
  pass 'Đồng hồ đã đồng bộ NTP'
else
  fail 'NTP chưa đồng bộ hoặc không đọc được trạng thái'
fi
if cgroup=$(stat -fc %T /sys/fs/cgroup) && [[ "$cgroup" == cgroup2fs ]]; then
  pass 'Hệ điều hành dùng cgroup v2'
else
  fail 'Cgroup khác baseline Ubuntu 24.04; cần review trước khi chọn cấu hình runtime'
fi

if addresses=$(ip -brief -4 address) && [[ -n "$addresses" ]]; then
  printf '[INFO] IPv4 trên node (đối chiếu private IP trong Terraform):\n%s\n' "$addresses"
else
  fail 'Không đọc được IPv4 trên node'
fi
if route=$(ip -4 route show default) && [[ -n "$route" ]]; then
  printf '[PASS] Default route: %s\n' "$route"
else
  fail 'Chưa có default route hoặc không đọc được route'
fi

# Kiểm DNS/TLS/HTTPS tới hai endpoint; không tải/chạy script hay pull image.
for url in https://github.com https://registry.k8s.io/v2/; do
  # Đọc HTTP status riêng: /v2/ có thể trả 401 để yêu cầu xác thực registry.
  if response=$(curl --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 5 --max-time 15 --output /dev/null --dump-header - --write-out '\n%{http_code}' "$url"); then
    http_code=${response##*$'\n'}
    if [[ "$http_code" =~ ^2[0-9]{2}$ ]]; then
      pass "HTTPS $url (HTTP $http_code)"
    elif [[ "$url" == https://registry.k8s.io/v2/ && "$http_code" == 401 ]]; then
      # Chỉ đọc challenge của response cuối, tránh nhầm header từ redirect trước.
      registry_challenge=$(printf '%s\n' "$response" | awk '
        /^HTTP\// {api = 0; auth = 0}
        {line = tolower($0); sub(/\r$/, "", line)}
        line ~ /^docker-distribution-api-version:[ \t]*registry\/2\.0[ \t]*$/ {api = 1}
        line ~ /^www-authenticate:[ \t]*[^ \t]/ {auth = 1}
        END {print (api && auth ? "yes" : "no")}
      ')
      if [[ "$registry_challenge" == yes ]]; then
        pass "HTTPS $url (HTTP 401, có challenge xác thực Registry V2)"
        printf '[INFO] Đã tiếp cận Registry API; chưa xác nhận quyền truy cập hoặc pull image.\n'
      else
        fail "HTTP 401 từ $url thiếu header Registry V2/challenge; cần kiểm tra response"
      fi
    else
      fail "HTTP $http_code từ $url; kiểm endpoint, quyền truy cập hoặc dịch vụ đích"
    fi
  else
    curl_exit=$?
    fail "curl exit $curl_exit khi truy cập $url; kiểm DNS, route, TLS, proxy và egress"
  fi
done

if ((failures != 0)); then
  printf 'KẾT QUẢ: FAIL (%s mục). Kiểm tra các dòng FAIL trước bước cài đặt.\n' "$failures"
  exit 1
fi
printf 'KẾT QUẢ: PASS cho các kiểm tra nền tảng của node này.\n'
printf 'Còn cần đối chiếu ba node, network nội bộ và chốt runtime/Kubernetes/CNI.\n'
