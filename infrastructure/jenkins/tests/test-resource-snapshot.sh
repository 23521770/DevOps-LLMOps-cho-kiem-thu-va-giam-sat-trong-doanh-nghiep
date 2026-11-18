#!/usr/bin/env bash
set -Eeuo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(git -C "$script_dir" rev-parse --show-toplevel)"
entry="$script_dir/../scripts/capture-resource-snapshot.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/output"

cat >"$tmp/bin/kubectl" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
case " $* " in
  *' top pod nt548-jenkins-0 --containers --no-headers '*)
    printf 'nt548-jenkins-0 jenkins 12m 300Mi\n' ;;
  *' top node ip-10-50-0-15 --no-headers '*)
    printf '%s\n' 'ip-10-50-0-15 100m 5% 1305Mi 16%' ;;
  *' get pod nt548-jenkins-0 -o jsonpath='*)
    printf 'jenkins\t2\tOOMKilled\n' ;;
  *) echo "kubectl fixture không nhận: $*" >&2; exit 70 ;;
esac
SH

cat >"$tmp/bin/ssh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ " $* " == *' -o BatchMode=yes '* && " $* " == *' -o StrictHostKeyChecking=yes '* ]] || exit 71
case " $* " in
  *'ubuntu@203.0.113.10 '*) role=worker2 ;;
  *'ubuntu@203.0.113.20 '*) role=agent ;;
  *) echo "SSH fixture không nhận host: $*" >&2; exit 72 ;;
esac
cat >/dev/null
printf 'host_cpu_usage_pct\t12.50\n'
printf 'host_memory_used_bytes\t2147483648\n'
printf 'root_disk_total_bytes\t40000000000\n'
printf 'root_disk_used_bytes\t10000000000\n'
printf 'root_disk_available_bytes\t30000000000\n'
printf 'root_disk_used_pct\t25\n'
printf 'root_inode_total\t2500000\n'
printf 'root_inode_used\t500000\n'
printf 'root_inode_available\t2000000\n'
printf 'root_inode_used_pct\t20\n'
if [[ "$role" == worker2 ]]; then
  printf 'jenkins_home_disk_total_bytes\t40000000000\n'
  printf 'jenkins_home_disk_used_bytes\t12000000000\n'
  printf 'jenkins_home_disk_available_bytes\t28000000000\n'
  printf 'jenkins_home_disk_used_pct\t30\n'
  printf 'jenkins_home_inode_total\t2500000\n'
  printf 'jenkins_home_inode_used\t600000\n'
  printf 'jenkins_home_inode_available\t1900000\n'
  printf 'jenkins_home_inode_used_pct\t24\n'
else
  printf 'agent_service_active\tactive\n'
  printf 'agent_service_restarts\t1\n'
fi
SH
chmod +x "$tmp/bin/kubectl" "$tmp/bin/ssh"
export PATH="$tmp/bin:$PATH"

args=(
  --phase job-running
  --worker2-host 203.0.113.10
  --worker2-node ip-10-50-0-15
  --agent-host 203.0.113.20
  --output "$tmp/output/job.csv"
  --interval 5
  --samples 1
)

if bash "$entry" --phase invalid/phase --worker2-host 203.0.113.10 \
  --worker2-node worker-2 --agent-host 203.0.113.20 --output "$tmp/output/invalid.csv" \
  >/dev/null 2>&1; then
  echo '[FAIL] Nhận phase không hợp lệ.' >&2
  exit 1
fi
if bash "$entry" --phase idle --worker2-host not-an-ip \
  --worker2-node worker-2 --agent-host 203.0.113.20 --output "$tmp/output/invalid-ip.csv" \
  >/dev/null 2>&1; then
  echo '[FAIL] Nhận địa chỉ SSH không hợp lệ.' >&2
  exit 1
fi
for bad_args in 'interval:08' 'interval:3601' 'samples:0' 'samples:721'; do
  option="${bad_args%%:*}"
  value="${bad_args#*:}"
  if bash "$entry" --phase idle --worker2-host 203.0.113.10 \
    --worker2-node worker-2 --agent-host 203.0.113.20 \
    --output "$tmp/output/invalid-count.csv" "--$option" "$value" >/dev/null 2>&1; then
    echo "[FAIL] Nhận giới hạn không hợp lệ: $bad_args" >&2
    exit 1
  fi
done
if bash "$entry" "${args[@]}" --output "$repo_root/.resource-snapshot-forbidden.csv" \
  >/dev/null 2>&1; then
  echo '[FAIL] Cho phép ghi artifact vào repository.' >&2
  exit 1
fi

bash "$entry" "${args[@]}" >"$tmp/run.log"
csv="$tmp/output/job.csv"
grep -q '"job-running","controller/jenkins","cpu","12m","kubectl-unit"' "$csv"
grep -q '"job-running","worker-2","node_memory","1305Mi","kubectl-unit"' "$csv"
grep -q '"job-running","controller/jenkins","container_restart_count","2","count"' "$csv"
grep -q '"job-running","controller/jenkins","last_terminated_reason","OOMKilled","text"' "$csv"
grep -q '"job-running","worker-2","jenkins_home_disk_available_bytes","28000000000","bytes"' "$csv"
grep -q '"job-running","ci-linux-1","agent_service_restarts","1","count"' "$csv"
grep -q 'Artifact lưu ngoài repo' "$tmp/run.log"
if bash "$entry" "${args[@]}" >/dev/null 2>&1; then
  echo '[FAIL] Ghi đè artifact hiện có.' >&2
  exit 1
fi

printf '[PASS] Kubectl/SSH fixture, OOM/restart/disk/inodes, strict SSH, phase/IP guards và output ngoài repo.\n'
