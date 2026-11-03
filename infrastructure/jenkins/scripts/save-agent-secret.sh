#!/usr/bin/env bash
set -euo pipefail

# Chỉ nhận secret từ bàn phím và ghi vào home WSL; không in ra terminal/Git.
dest="${HOME}/.local/share/nt548/jenkins/agent-secret"
mkdir -p -- "$(dirname -- "$dest")"
chmod 700 -- "$(dirname -- "$dest")"
if [[ -e "$dest" ]]; then
  printf '[INFO] Secret đã có ở %s; không ghi đè.\n' "$dest"
  exit 0
fi
read -r -s -p 'Dán secret của node ci-linux-1 từ Jenkins, rồi Enter: ' value
printf '\n'
if [[ ! "$value" =~ ^[0-9a-fA-F]{64}$ ]]; then
  printf '[FAIL] Secret phải là 64 ký tự hex; chưa ghi file.\n' >&2
  exit 1
fi
umask 077
printf '%s' "$value" > "$dest"
unset value
chmod 600 -- "$dest"
printf '[OK] Đã lưu secret ngoài Git, mode 0600.\n'
