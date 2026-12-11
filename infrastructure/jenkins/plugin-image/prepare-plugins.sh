#!/bin/sh
set -eu

# Không sửa Jenkins home: chỉ chuẩn bị emptyDir mà chart mount vào REF/plugins.
source_dir="${NT548_PLUGIN_SOURCE:-/opt/nt548-plugins}"
target_dir="${NT548_PLUGIN_TARGET:-/var/jenkins_plugins}"
home_dir="${NT548_JENKINS_HOME:-/var/jenkins_home}"
checksums="${NT548_PLUGIN_CHECKSUMS:-/opt/nt548-plugins.sha256}"

test -f "$home_dir/initialization-completed" || { echo '[FAIL] Jenkins chưa có marker initializeOnce' >&2; exit 1; }
test -d "$source_dir" && test -d "$target_dir" && test -r "$checksums"
(cd "$source_dir" && sha256sum -c "$checksums" >/dev/null)
test "$(find "$source_dir" -maxdepth 1 -type f -name '*.jpi' | wc -l)" -eq "$(wc -l < "$checksums")"
test -z "$(find "$target_dir" -mindepth 1 -maxdepth 1 ! -type f -print -quit)" || { echo '[FAIL] Plugin staging chứa mục không phải file thường' >&2; exit 1; }
for existing in "$target_dir"/*; do
  test -e "$existing" || continue
  name="$(basename "$existing")"
  awk -v name="$name" '$2 == name {found=1} END {exit !found}' "$checksums" || { echo '[FAIL] Plugin staging có file ngoài lock' >&2; exit 1; }
done
while read -r expected name; do
  case "$name" in ''|*/*|*[!a-z0-9.-]*) echo '[FAIL] Tên plugin không hợp lệ' >&2; exit 1 ;; esac
  test "${#expected}" -eq 64
  cp -f -- "$source_dir/$name" "$target_dir/$name"
done < "$checksums"
(cd "$target_dir" && sha256sum -c "$checksums" >/dev/null)
echo '[OK] Plugin staging khớp lock; Jenkins home không bị sửa.'
