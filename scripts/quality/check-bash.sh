#!/usr/bin/env bash
# Kiểm syntax, ShellCheck và định dạng Bash; không chạy script được kiểm.
set -Eeuo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo_root=$(cd -- "$script_dir/../.." && pwd)

for tool in bash find mktemp rm shellcheck shfmt; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf '[FAIL] Thiếu %s; xem scripts/quality/README.md.\n' "$tool" >&2
    exit 1
  fi
done
if [[ "$(shellcheck --version)" != *'version: 0.11.0'* || "$(shfmt --version)" != 'v3.12.0' ]]; then
  printf '[FAIL] Cần ShellCheck 0.11.0 và shfmt v3.12.0 theo pin của CI.\n' >&2
  exit 1
fi

file_list=$(mktemp)
trap 'rm -f -- "$file_list"' EXIT
# Tách discovery để lỗi find không bị che bởi process substitution.
find "$repo_root/scripts" "$repo_root/infrastructure" "$repo_root/ci" -type d -name .terraform -prune -o -type f -name '*.sh' -print0 >"$file_list"
count=0
while IFS= read -r -d '' file; do
  bash -n "$file"
  shellcheck "$file"
  shfmt -i 2 -d "$file"
  count=$((count + 1))
done <"$file_list"

if ((count == 0)); then
  printf '[FAIL] Không tìm thấy source Bash để kiểm.\n' >&2
  exit 1
fi
printf '[OK] Syntax, ShellCheck và shfmt đạt trên %s file; không chạy probe.\n' "$count"
