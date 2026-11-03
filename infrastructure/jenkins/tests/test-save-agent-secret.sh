#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
entry="$script_dir/../scripts/save-agent-secret.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp"
destination="$HOME/.local/share/nt548/jenkins/agent-secret"

if printf 'invalid\n' | bash "$entry" >/dev/null 2>&1; then
  echo '[FAIL] Secret không hợp lệ được nhận.' >&2
  exit 1
fi
test ! -e "$destination"
secret="$(printf 'a%.0s' {1..64})"
printf '%s\n' "$secret" | bash "$entry" >/dev/null
test "$(cat "$destination")" = "$secret"
test "$(stat -c %a "$destination")" = 600
printf 'b%.0s' {1..64} | bash "$entry" >/dev/null
test "$(cat "$destination")" = "$secret"
echo '[PASS] Secret prompt, mode 0600, không ghi đè với fixture ngoài repo.'
