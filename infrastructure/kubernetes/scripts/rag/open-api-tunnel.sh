#!/usr/bin/env bash
# Owner: Phúc. Tunnel local tới RAG dev; không thay Kubernetes hoặc in Secret.
set -Eeuo pipefail

fail() {
  printf '[FAIL] %s\n' "$*" >&2
  exit 1
}

[[ $# == 2 ]] || fail 'Cách chạy: bash open-api-tunnel.sh <PUBLIC_IP_CONTROL_PLANE> <KNOWN_HOSTS_FILE>'
host=$1
known_hosts=$2
key="$HOME/.ssh/nt548-g5-k8s-2026"
[[ $host =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || fail 'Cần IPv4 control plane.'
IFS=. read -r -a octets <<<"$host"
for octet in "${octets[@]}"; do
  ((10#$octet <= 255)) || fail 'IPv4 không hợp lệ.'
done
[[ -f $known_hosts && -r $known_hosts ]] || fail 'Cần file known_hosts đã xác minh.'
[[ -f $key && -r $key ]] || fail 'Không đọc được SSH key trong WSL.'
for tool in ssh python3; do
  command -v "$tool" >/dev/null || fail "Thiếu công cụ: $tool"
done

options=(
  -i "$key" -o IdentitiesOnly=yes -o BatchMode=yes
  -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$known_hosts"
  -o ConnectTimeout=10 -o ServerAliveInterval=30 -o ServerAliveCountMax=3
)
kubectl='sudo -n /usr/bin/kubectl --kubeconfig=/etc/kubernetes/admin.conf'
uid=$(ssh "${options[@]}" -T "ubuntu@$host" "$kubectl get namespace kube-system -o jsonpath='{.metadata.uid}'")
[[ $uid == c1c0d4ed-b339-4705-acbc-cbc2993a07c6 ]] || fail 'Không đúng cụm Sydney đã xác minh.'
service=$(ssh "${options[@]}" -T "ubuntu@$host" "$kubectl -n rag-dev get service rag-api -o json")
service_ip=$(printf '%s' "$service" | python3 -c '
import ipaddress, json, sys
obj = json.load(sys.stdin)
meta, spec = obj["metadata"], obj["spec"]
if (meta.get("name") != "rag-api" or meta.get("namespace") != "rag-dev"
        or spec.get("type") != "ClusterIP"
        or spec.get("selector") != {"app.kubernetes.io/name": "rag-api"}
        or len(spec.get("ports", [])) != 1
        or spec["ports"][0].get("port") != 8000
        or spec["ports"][0].get("targetPort") != "http"):
    sys.exit("[FAIL] Service không đúng hợp đồng RAG dev.")
address = ipaddress.ip_address(spec["clusterIP"])
if address.version != 4 or not address.is_private:
    sys.exit("[FAIL] ClusterIP không hợp lệ.")
print(address)
') || fail 'Không xác nhận được RAG Service.'

printf '[INFO] Laptop 127.0.0.1:18000 -> SSH -> RAG Service %s:8000. Ctrl+C để dừng.\n' "$service_ip"
exec ssh "${options[@]}" -o ExitOnForwardFailure=yes -N \
  -L "127.0.0.1:18000:$service_ip:8000" "ubuntu@$host"
