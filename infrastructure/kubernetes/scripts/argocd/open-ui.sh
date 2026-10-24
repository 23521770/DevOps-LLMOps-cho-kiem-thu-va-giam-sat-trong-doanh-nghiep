#!/usr/bin/env bash
# Owner: Lân/Phúc. Chạy trên Ubuntu WSL, không chạy trên EC2.
# Đọc chứng chỉ công khai và mở tunnel; không sửa cluster hoặc lấy mật khẩu.
set -Eeuo pipefail

fail() {
  printf '[FAIL] %s\n' "$*" >&2
  exit 1
}
[[ $# == 1 ]] || fail 'Cách chạy: bash open-ui.sh <PUBLIC_IP_CONTROL_PLANE>'
host=$1
[[ $host =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || fail 'Cần địa chỉ IPv4.'
IFS=. read -r -a octets <<<"$host"
for octet in "${octets[@]}"; do
  ((10#$octet <= 255)) || fail 'IPv4 không hợp lệ.'
done

for tool in ssh base64 openssl; do
  command -v "$tool" >/dev/null || fail "Thiếu công cụ: $tool"
done
key="$HOME/.ssh/nt548-g5-k8s-2026"
[[ -f $key && -r $key ]] || fail "Không tìm thấy SSH key đọc được: $key"

# Dùng danh tính SSH đã xác minh ở bước preflight.
ssh_options=(
  -i "$key"
  -o IdentitiesOnly=yes
  -o StrictHostKeyChecking=yes
  -o ConnectTimeout=10
  -o ServerAliveInterval=30
  -o ServerAliveCountMax=3
)

# Bộ cài mặc định ở bước 58 lưu chứng chỉ công khai trong tls.crt.
# Chỉ lấy trường này, không lấy toàn bộ Secret hoặc private key TLS.
cert_command="sudo -n -H /usr/bin/kubectl --kubeconfig=/etc/kubernetes/admin.conf -n argocd get secret argocd-secret -o 'jsonpath={.data.tls\\.crt}' --request-timeout=30s"
printf '[INFO] Dấu vân tay chứng chỉ để đối chiếu trong trình duyệt:\n'
ssh "${ssh_options[@]}" -T "ubuntu@$host" "$cert_command" |
  base64 --decode |
  openssl x509 -noout -fingerprint -sha256

# 8443 trên laptop -> 8080 trên EC2 -> cổng HTTPS 443 của Service.
# Hai đầu chỉ lắng nghe trên loopback. Giữ terminal mở; Ctrl+C để dừng.
remote_command='exec sudo -n -H /usr/bin/kubectl --kubeconfig=/etc/kubernetes/admin.conf -n argocd port-forward --address=127.0.0.1 --pod-running-timeout=30s svc/argocd-server 8080:443'
printf '[INFO] Chờ dòng Forwarding, rồi mở https://localhost:8443\n'
exec ssh "${ssh_options[@]}" -t -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:8443:127.0.0.1:8080 "ubuntu@$host" "$remote_command"
