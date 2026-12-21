#!/usr/bin/env bash
# Source trong Ubuntu WSL để giữ venv/config/ssh-agent cho terminal hiện tại.
# Chỉ kiểm SSH và chạy 00-preflight; không gọi Azure API hoặc cấu hình lại VM Azure/Kubernetes.
# Không dùng set -e/-u ở đây vì chúng sẽ đổi tùy chọn của shell đang source file.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  printf 'Dùng trong Ubuntu WSL: source infrastructure/kubernetes/ansible/scripts/prepare-session.sh\n' >&2
  if [[ "${1:-}" == '--help' && $# == 1 ]]; then exit 0; fi
  exit 2
fi

_nt548_prepare_session() {
  if [[ $# == 1 && "$1" == '--help' ]]; then
    printf 'Dùng: source infrastructure/kubernetes/ansible/scripts/prepare-session.sh\n'
    printf 'Đọc inventory đã cập nhật; chuẩn bị venv/agent, hỏi xác nhận host mới và kiểm ba máy.\n'
    return 0
  fi
  if (($#)); then
    printf '[FAIL] Không nhận tham số; dùng --help để xem cách chạy.\n' >&2
    return 1
  fi

  local script_dir ansible_dir venv inventory playbook tool inventory_json rows
  local admin_key key_info key_fingerprint agent_keys agent_status agent_script
  local node public_ip instance_id key_path
  script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
  ansible_dir=$(cd -- "$script_dir/.." && pwd) || return 1
  venv="$HOME/.local/share/nt548/ansible-venv"
  inventory="$ansible_dir/inventories/azure/hosts.yml"
  playbook="$ansible_dir/playbooks/00-preflight.yml"

  for tool in ssh ssh-add ssh-agent ssh-keygen awk; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      printf '[FAIL] Thiếu công cụ %s trong Ubuntu WSL.\n' "$tool" >&2
      return 1
    fi
  done
  if [[ ! -f "$venv/bin/activate" || ! -x "$venv/bin/python" || ! -x "$venv/bin/ansible-playbook" || ! -x "$venv/bin/ansible-inventory" ]]; then
    printf '[FAIL] Chưa có controller venv mặc định; chạy setup-controller.sh trước.\n' >&2
    return 1
  fi
  if [[ ! -f "$inventory" || -L "$inventory" ]]; then
    printf '[FAIL] Cần hosts.yml là file thường; cập nhật inventory trước.\n' >&2
    return 1
  fi
  if [[ -n "${ANSIBLE_INVENTORY:-}" ]]; then
    printf '[FAIL] ANSIBLE_INVENTORY đang ghi đè inventory; kiểm rồi unset biến này trước.\n' >&2
    return 1
  fi

  # Đường dẫn source được tính từ chính file này, không từ thư mục người dùng đứng.
  # shellcheck source=/dev/null
  source "$venv/bin/activate" || return 1
  export ANSIBLE_CONFIG="$ansible_dir/ansible.cfg"

  # Tái sử dụng guard hiện có: topology/IP/ID và metadata quyền key; chưa SSH.
  "$venv/bin/ansible-playbook" -i "$inventory" "$playbook" --tags inventory || return 1
  inventory_json=$("$venv/bin/ansible-inventory" -i "$inventory" --list) || return 1
  # Chỉ xuất bốn trường đã kiểm; không in toàn bộ inventory hoặc nội dung private key.
  rows=$(printf '%s' "$inventory_json" | "$venv/bin/python" -c '
import ipaddress
import json
from pathlib import Path
import sys

try:
    data = json.load(sys.stdin)
    names = ("control-plane", "worker-1", "worker-2")
    hosts = data["_meta"]["hostvars"]
    if set(hosts) != set(names):
        raise ValueError("Cần đúng ba node chuẩn.")
    rows = []
    for name in names:
        host = hosts[name]
        address = str(ipaddress.IPv4Address(host["ansible_host"]))
        instance = host["azure_vm_name"]
        key = str(Path(host["ansible_ssh_private_key_file"]).expanduser())
        if (host["ansible_user"] != "ubuntu" or host["ansible_connection"] != "ssh"
                or instance != "nt548-" + name
                or not key.startswith("/") or "\n" in key or "\t" in key
                or str(host.get("ansible_port", 22)) != "22"
                or host.get("ansible_ssh_common_args") or host.get("ansible_ssh_extra_args")):
            raise ValueError("Session chỉ hỗ trợ SSH trực tiếp theo baseline inventory azure.")
        rows.append((name, address, instance, key))
    if (len({row[1] for row in rows}) != 3 or len({row[2] for row in rows}) != 3
            or len({row[3] for row in rows}) != 1):
        raise ValueError("IP/ID phải riêng biệt và dùng cùng một key VM Azure.")
    for row in rows:
        print("\t".join(row))
except (KeyError, TypeError, ValueError):
    print("[FAIL] Inventory không khớp baseline; chưa mở agent hoặc SSH.", file=sys.stderr)
    sys.exit(1)
') || return 1
  IFS=$'\t' read -r node public_ip instance_id admin_key <<<"${rows%%$'\n'*}"

  # ssh-keygen chỉ lấy fingerprint công khai của key, không in private key.
  # OpenSSH đọc được fingerprint của key OpenSSH có passphrase mà chưa cần mở khóa.
  key_info=$(ssh-keygen -l -E sha256 -f "$admin_key") || return 1
  key_fingerprint=${key_info#* }
  key_fingerprint=${key_fingerprint%% *}
  if [[ ! "$key_fingerprint" =~ ^SHA256:[A-Za-z0-9+/]{43}$ ]]; then
    printf '[FAIL] Không đọc được fingerprint khóa đăng nhập VM Azure.\n' >&2
    return 1
  fi

  # ssh-add: 0 có key, 1 agent rỗng, 2 không kết nối được agent.
  agent_status=0
  agent_keys=$(ssh-add -l -E sha256 2>/dev/null) || agent_status=$?
  case "$agent_status" in
  0 | 1) ;;
  2)
    agent_script=$(ssh-agent -s) || return 1
    # eval chỉ nhận output của chương trình ssh-agent local, không nhận dữ liệu inventory.
    eval "$agent_script" >/dev/null || return 1
    agent_keys=''
    printf '[OK] Đã mở ssh-agent cho terminal WSL hiện tại.\n'
    ;;
  *)
    printf '[FAIL] Không kiểm được ssh-agent (exit %s); chưa SSH.\n' "$agent_status" >&2
    return 1
    ;;
  esac
  if ! awk -v expected="$key_fingerprint" '$2 == expected {found=1} END {exit !found}' <<<"$agent_keys"; then
    printf '[INFO] Nạp đúng key VM Azure; nhập passphrase khi OpenSSH hỏi trên terminal.\n'
    ssh-add "$admin_key" || return 1
    agent_keys=$(ssh-add -l -E sha256) || return 1
    if ! awk -v expected="$key_fingerprint" '$2 == expected {found=1} END {exit !found}' <<<"$agent_keys"; then
      printf '[FAIL] Agent chưa giữ đúng key VM Azure; chưa SSH.\n' >&2
      return 1
    fi
  else
    printf '[KEEP] Agent đã giữ đúng key VM Azure; không hỏi lại passphrase.\n'
  fi

  # IP mới vẫn phải được người dùng đối chiếu fingerprint trước khi nhập yes.
  # Không ssh-keyscan để tự tin cậy, không xóa known_hosts hoặc tắt host-key checking.
  printf '[INFO] Với host chưa biết: đối chiếu ED25519 của đúng VM Azure trước khi nhập yes.\n'
  while IFS=$'\t' read -r node public_ip instance_id key_path; do
    printf '[SSH] %s | %s | %s\n' "$node" "$instance_id" "$public_ip"
    if ! ssh -n -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask \
      -o IdentitiesOnly=yes -o ForwardAgent=no -o ConnectTimeout=10 -o ConnectionAttempts=1 \
      -i "$key_path" "ubuntu@$public_ip" hostname; then
      printf '[FAIL] SSH %s chưa đạt; dừng trước Ansible preflight kết nối.\n' "$node" >&2
      return 1
    fi
  done <<<"$rows"

  # Dùng cùng inventory và agent vừa chuẩn bị; playbook chỉ kiểm SSH/OS/private IP/sudo.
  "$venv/bin/ansible-playbook" -i "$inventory" "$playbook" || return 1
  printf '[OK] Phiên WSL và preflight ba VM Azure đạt; chưa kiểm Kubernetes/API/Argo CD.\n'
  printf '[INFO] Giữ terminal này để chạy playbook tiếp theo; không cần giữ phiên SSH riêng.\n'
}

# Giữ thay đổi môi trường cần thiết nhưng bỏ hàm trợ giúp sau khi chạy.
if _nt548_prepare_session "$@"; then
  unset -f _nt548_prepare_session
  return 0
else
  unset -f _nt548_prepare_session
  return 1
fi
