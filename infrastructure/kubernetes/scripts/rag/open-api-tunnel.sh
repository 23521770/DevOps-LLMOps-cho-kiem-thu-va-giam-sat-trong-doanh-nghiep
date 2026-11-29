#!/usr/bin/env bash
# Owner: Phúc. Tunnel local tới RAG API hoặc frontend dev; không thay Kubernetes.
set -Eeuo pipefail

fail() {
  printf '[FAIL] %s\n' "$*" >&2
  exit 1
}

[[ $# == 2 || $# == 3 ]] || fail 'Cách chạy: bash open-api-tunnel.sh <PUBLIC_IP_CONTROL_PLANE> <KNOWN_HOSTS_FILE> [api|frontend]'
host=$1
known_hosts=$2
mode=${3:-api}
case "$mode" in
api)
  service_name=rag-api
  service_port=8000
  local_port=18000
  ;;
frontend)
  service_name=rag-frontend
  service_port=80
  local_port=18080
  ;;
*) fail 'Mode chỉ nhận api hoặc frontend.' ;;
esac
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
service=$(ssh "${options[@]}" -T "ubuntu@$host" "$kubectl -n rag-dev get service $service_name -o json")
service_ip=$(printf '%s' "$service" | python3 -c '
import ipaddress, json, sys
obj = json.load(sys.stdin)
meta, spec = obj["metadata"], obj["spec"]
name, port = sys.argv[1], int(sys.argv[2])
if (meta.get("name") != name or meta.get("namespace") != "rag-dev"
        or spec.get("type") != "ClusterIP"
        or spec.get("selector") != {"app.kubernetes.io/name": name}
        or len(spec.get("ports", [])) != 1
        or spec["ports"][0].get("port") != port
        or spec["ports"][0].get("targetPort") != "http"):
    sys.exit("[FAIL] Service không đúng hợp đồng dev.")
if name == "rag-frontend" and meta.get("annotations", {}).get("argocd.argoproj.io/tracking-id") != "rag-frontend-dev:/Service:rag-dev/rag-frontend":
    sys.exit("[FAIL] Frontend Service sai Argo owner.")
address = ipaddress.ip_address(spec["clusterIP"])
if address.version != 4 or not address.is_private:
    sys.exit("[FAIL] ClusterIP không hợp lệ.")
print(address)
' "$service_name" "$service_port") || fail 'Không xác nhận được Service.'

printf '[INFO] Laptop 127.0.0.1:%s -> SSH -> %s %s:%s. Ctrl+C để dừng.\n' "$local_port" "$service_name" "$service_ip" "$service_port"
exec ssh "${options[@]}" -o ExitOnForwardFailure=yes -N \
  -L "127.0.0.1:$local_port:$service_ip:$service_port" "ubuntu@$host"
