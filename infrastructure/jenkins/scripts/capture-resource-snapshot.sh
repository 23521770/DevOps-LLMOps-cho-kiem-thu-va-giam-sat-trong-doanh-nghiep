#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage:
  capture-resource-snapshot.sh --phase LABEL --worker2-host PUBLIC_IP --worker2-node NODE_NAME \
    --agent-host PUBLIC_IP [--output CSV_PATH] [--interval SECONDS] [--samples COUNT]

Collects Jenkins pod/worker metrics from kubectl and disk/host metrics over verified SSH.
The output must be outside the repository. No AWS calls or cluster changes are made.
EOF
}

fail() {
  printf '[ERROR] %s\n' "$*" >&2
  exit 1
}

phase=
worker2_host=
worker2_node=
agent_host=
output=
interval=10
samples=30

while (($#)); do
  case "$1" in
    --phase|--worker2-host|--worker2-node|--agent-host|--output|--interval|--samples)
      (($# >= 2)) || fail "Thiếu giá trị cho $1"
      key="$1"; value="$2"; shift 2
      case "$key" in
        --phase) phase="$value" ;;
        --worker2-host) worker2_host="$value" ;;
        --worker2-node) worker2_node="$value" ;;
        --agent-host) agent_host="$value" ;;
        --output) output="$value" ;;
        --interval) interval="$value" ;;
        --samples) samples="$value" ;;
      esac
      ;;
    -h|--help) usage; exit 0 ;;
    *) fail "Tham số không hỗ trợ: $1" ;;
  esac
done

[[ "$phase" =~ ^[A-Za-z0-9._-]{1,40}$ ]] || fail '--phase cần nhãn 1-40 ký tự [A-Za-z0-9._-].'
[[ "$worker2_node" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || fail '--worker2-node không hợp lệ.'
if [[ ! "$interval" =~ ^[1-9][0-9]{0,3}$ ]]; then
  fail '--interval phải là số nguyên từ 5 đến 3600 giây.'
fi
if ((interval < 5 || interval > 3600)); then
  fail '--interval phải là số nguyên từ 5 đến 3600 giây.'
fi
if [[ ! "$samples" =~ ^[1-9][0-9]{0,2}$ ]]; then
  fail '--samples phải là số nguyên từ 1 đến 720.'
fi
if ((samples > 720)); then
  fail '--samples phải là số nguyên từ 1 đến 720.'
fi

validate_ipv4() {
  local octets=() octet
  IFS=. read -r -a octets <<<"$1"
  ((${#octets[@]} == 4)) || fail "Địa chỉ IPv4 không hợp lệ: $1"
  for octet in "${octets[@]}"; do
    if [[ ! "$octet" =~ ^(0|[1-9][0-9]{0,2})$ ]]; then
      fail "Địa chỉ IPv4 không hợp lệ: $1"
    fi
    if ((10#$octet > 255)); then
      fail "Địa chỉ IPv4 không hợp lệ: $1"
    fi
  done
}
validate_ipv4 "$worker2_host"
validate_ipv4 "$agent_host"

for tool in kubectl ssh date awk realpath git; do
  command -v "$tool" >/dev/null 2>&1 || fail "Thiếu công cụ bắt buộc: $tool"
done

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(git -C "$script_dir" rev-parse --show-toplevel)"
if [[ -z "$output" ]]; then
  output="$HOME/.local/share/nt548/jenkins/measurements/$(date -u +%Y%m%dT%H%M%SZ)-${phase}.csv"
fi
output_dir="$(realpath -m -- "$(dirname -- "$output")")"
case "$output_dir/" in
  "$repo_root/"*) fail 'Artifact phải được lưu ngoài repository.' ;;
esac
mkdir -p -- "$output_dir"
output="$output_dir/$(basename -- "$output")"
[[ ! -e "$output" ]] || fail "Không ghi đè artifact đã tồn tại: $output"
umask 077
printf 'timestamp_utc,phase,component,metric,value,unit\n' >"$output"

csv_row() {
  local timestamp="$1" component="$2" metric="$3" value="$4" unit="$5"
  value="${value//\"/\"\"}"
  printf '"%s","%s","%s","%s","%s","%s"\n' \
    "$timestamp" "$phase" "$component" "$metric" "$value" "$unit" >>"$output"
}

remote_host_metrics() {
  local host="$1" role="$2"
  ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "ubuntu@$host" \
    bash -s -- "$role" <<'REMOTE'
set -Eeuo pipefail
role="$1"
read_cpu() {
  awk '/^cpu / { total=0; for (i=2; i<=NF; i++) total += $i; idle=$5+$6; print total, idle; exit }' /proc/stat
}
read -r cpu_before idle_before < <(read_cpu)
sleep 1
read -r cpu_after idle_after < <(read_cpu)
cpu_pct="$(awk -v total_before="$cpu_before" -v idle_before="$idle_before" \
  -v total_after="$cpu_after" -v idle_after="$idle_after" \
  'BEGIN { delta=total_after-total_before; if (delta <= 0) exit 1; printf "%.2f", 100*(delta-(idle_after-idle_before))/delta }')"
read -r memory_total memory_available < <(
  awk '/^MemTotal:/ { total=$2 } /^MemAvailable:/ { available=$2 } END { print total*1024, available*1024 }' /proc/meminfo
)
memory_used=$((memory_total - memory_available))
printf 'host_cpu_usage_pct\t%s\n' "$cpu_pct"
printf 'host_memory_used_bytes\t%s\n' "$memory_used"

emit_df() {
  local prefix="$1" path="$2" disk inode
  disk="$(df -P -B1 --output=size,used,avail,pcent "$path" | tail -n 1)"
  inode="$(df -Pi --output=itotal,iused,iavail,ipcent "$path" | tail -n 1)"
  read -r size used available percent <<<"$disk"
  printf '%s_disk_total_bytes\t%s\n' "$prefix" "$size"
  printf '%s_disk_used_bytes\t%s\n' "$prefix" "$used"
  printf '%s_disk_available_bytes\t%s\n' "$prefix" "$available"
  printf '%s_disk_used_pct\t%s\n' "$prefix" "${percent%%%}"
  read -r total used available percent <<<"$inode"
  printf '%s_inode_total\t%s\n' "$prefix" "$total"
  printf '%s_inode_used\t%s\n' "$prefix" "$used"
  printf '%s_inode_available\t%s\n' "$prefix" "$available"
  printf '%s_inode_used_pct\t%s\n' "$prefix" "${percent%%%}"
}

emit_df root /
if [[ "$role" == worker2 ]]; then
  emit_df jenkins_home /var/lib/nt548/jenkins-home
else
  active="$(systemctl show nt548-jenkins-agent --property=ActiveState --value)"
  restarts="$(systemctl show nt548-jenkins-agent --property=NRestarts --value)"
  printf 'agent_service_active\t%s\n' "$active"
  printf 'agent_service_restarts\t%s\n' "$restarts"
fi
REMOTE
}

for ((sample = 1; sample <= samples; sample++)); do
  timestamp="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  pod_metrics="$(kubectl -n jenkins top pod nt548-jenkins-0 --containers --no-headers)"
  [[ -n "$pod_metrics" ]] || fail 'kubectl top không trả controller pod metrics.'
  while read -r pod container cpu memory _; do
    [[ "$pod" == nt548-jenkins-0 && -n "$container" ]] ||
      fail "Dữ liệu controller pod metrics không hợp lệ: $pod_metrics"
    csv_row "$timestamp" "controller/$container" cpu "$cpu" kubectl-unit
    csv_row "$timestamp" "controller/$container" memory "$memory" kubectl-unit
  done <<<"$pod_metrics"

  node_metrics="$(kubectl top node "$worker2_node" --no-headers)"
  read -r node cpu cpu_pct memory memory_pct _ <<<"$node_metrics"
  [[ "$node" == "$worker2_node" && -n "$memory" ]] ||
    fail "Dữ liệu worker-2 node metrics không hợp lệ: $node_metrics"
  csv_row "$timestamp" worker-2 node_cpu "$cpu" kubectl-unit
  csv_row "$timestamp" worker-2 node_cpu_usage_pct "$cpu_pct" percent
  csv_row "$timestamp" worker-2 node_memory "$memory" kubectl-unit
  csv_row "$timestamp" worker-2 node_memory_usage_pct "$memory_pct" percent

  container_metrics="$(kubectl -n jenkins get pod nt548-jenkins-0 \
    -o 'jsonpath={range .status.containerStatuses[*]}{.name}{"\t"}{.restartCount}{"\t"}{.lastState.terminated.reason}{"\n"}{end}')"
  [[ -n "$container_metrics" ]] || fail 'Pod không có containerStatuses.'
  while IFS=$'\t' read -r container restarts reason; do
    [[ "$restarts" =~ ^[0-9]+$ ]] || fail "Restart count không hợp lệ cho $container."
    reason="${reason:-none}"
    csv_row "$timestamp" "controller/$container" container_restart_count "$restarts" count
    csv_row "$timestamp" "controller/$container" last_terminated_reason "$reason" text
  done <<<"$container_metrics"

  for spec in "worker-2:$worker2_host:worker2" "ci-linux-1:$agent_host:agent"; do
    IFS=: read -r component host role <<<"$spec"
    remote_metrics="$(remote_host_metrics "$host" "$role")"
    while IFS=$'\t' read -r metric value; do
      [[ -n "$metric" && -n "$value" ]] || fail "SSH trả metric rỗng từ $component."
      unit=bytes
      [[ "$metric" == *_pct ]] && unit=percent
      [[ "$metric" == agent_service_active ]] && unit=state
      [[ "$metric" == agent_service_restarts ]] && unit=count
      csv_row "$timestamp" "$component" "$metric" "$value" "$unit"
    done <<<"$remote_metrics"
  done
  printf '[OK] sample %s/%s phase=%s at %s\n' "$sample" "$samples" "$phase" "$timestamp"
  if ((sample < samples)); then sleep "$interval"; fi
done

printf '[OK] Artifact lưu ngoài repo: %s\n' "$output"
