#!/usr/bin/env bash
# Chuẩn bị tool đã pin rồi chạy fixture hạ tầng; chỉ cho source main được tin cậy.
set -Eeuo pipefail

mode=${1:-run}
[[ $# -le 1 && ("$mode" == run || "$mode" == --verify-tools) ]] || {
  printf '[FAIL] Chỉ nhận --verify-tools hoặc không có tham số.\n' >&2
  exit 2
}
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd -- "$root"
for tool in curl sha256sum tar python3 mktemp; do
  command -v "$tool" >/dev/null || {
    printf '[FAIL] Thiếu %s\n' "$tool" >&2
    exit 2
  }
done
[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || {
  printf '[FAIL] Cần Linux x86_64.\n' >&2
  exit 2
}
[[ -x .venv/bin/python ]] || {
  printf '[FAIL] Cần .venv của job Jenkins.\n' >&2
  exit 2
}

scratch=$(mktemp -d "${TMPDIR:-/tmp}/nt548-ci-quality.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
cache="${HOME:?HOME chưa có}/.cache/nt548-ci-quality"
mkdir -p -- "$cache"

download() {
  local name=$1 url=$2 sha=$3 temp
  if [[ -e "$cache/$name" ]]; then
    [[ -f "$cache/$name" && ! -L "$cache/$name" ]] || {
      printf '[FAIL] Cache sai loại: %s\n' "$name" >&2
      return 1
    }
    printf '%s  %s\n' "$sha" "$cache/$name" | sha256sum -c - >/dev/null
    return
  fi
  temp=$(mktemp "$cache/.download.XXXXXXXX")
  if ! curl --fail --silent --show-error --location --retry 2 --max-time 300 "$url" -o "$temp"; then
    rm -f -- "$temp"
    return 1
  fi
  if ! printf '%s  %s\n' "$sha" "$temp" | sha256sum -c - >/dev/null; then
    rm -f -- "$temp"
    return 1
  fi
  # Một executor Jenkins; link không ghi đè cache nếu có phiên khác tạo trước.
  if ! ln -- "$temp" "$cache/$name" 2>/dev/null; then
    rm -f -- "$temp"
    [[ -f "$cache/$name" && ! -L "$cache/$name" ]] || return 1
    printf '%s  %s\n' "$sha" "$cache/$name" | sha256sum -c - >/dev/null
    return
  fi
  rm -f -- "$temp"
}

download pwsh.tar.gz 'https://github.com/PowerShell/PowerShell/releases/download/v7.5.4/powershell-7.5.4-linux-x64.tar.gz' '1fd7983fe56ca9e6233f126925edb24bf6b6b33e356b69996d925c4db94e2fef'
download shellcheck.tar.xz 'https://github.com/koalaman/shellcheck/releases/download/v0.11.0/shellcheck-v0.11.0.linux.x86_64.tar.xz' '8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198'
download shfmt 'https://github.com/mvdan/sh/releases/download/v3.12.0/shfmt_v3.12.0_linux_amd64' 'd9fbb2a9c33d13f47e7618cf362a914d029d02a6df124064fff04fd688a745ea'
download analyzer.zip 'https://github.com/PowerShell/PSScriptAnalyzer/releases/download/1.25.0/PSScriptAnalyzer.1.25.0.nupkg' '14e634c828eb98efb9f40b2918ba90f139ed5eccdf663a2a747736d996995d60'

mkdir -p -- "$scratch/pwsh" "$scratch/bin" "$scratch/analyzer"
# Archive đã khớp SHA pin; reject link/path traversal trước khi giải nén.
.venv/bin/python - "$cache/pwsh.tar.gz" "$cache/shellcheck.tar.xz" "$cache/analyzer.zip" "$scratch" <<'PY'
import pathlib, stat, sys, tarfile, zipfile
pwsh, shellcheck, analyzer, scratch = map(pathlib.Path, sys.argv[1:])
def safe(name):
    p = pathlib.PurePosixPath(name)
    return not p.is_absolute() and '..' not in p.parts
for source, target in ((pwsh, scratch/'pwsh'), (shellcheck, scratch/'shellcheck')):
    with tarfile.open(source) as archive:
        members = archive.getmembers()
        if sum(x.size for x in members) > 600_000_000 or any(not safe(x.name) or not (x.isfile() or x.isdir()) for x in members):
            raise ValueError('Archive tar có link/path không hợp lệ.')
        archive.extractall(target, filter='data')
with zipfile.ZipFile(analyzer) as archive:
    if sum(x.file_size for x in archive.infolist()) > 600_000_000 or any(not safe(x.filename) or stat.S_ISLNK(x.external_attr >> 16) for x in archive.infolist()):
        raise ValueError('Analyzer zip có link/path không hợp lệ.')
    archive.extractall(scratch/'analyzer')
PY
chmod u+x "$scratch/pwsh/pwsh" "$scratch/shellcheck/shellcheck-v0.11.0/shellcheck"
cp -- "$cache/shfmt" "$scratch/bin/shfmt"
chmod u+x "$scratch/bin/shfmt"
ln -s -- "$scratch/pwsh/pwsh" "$scratch/bin/pwsh"
ln -s -- "$scratch/shellcheck/shellcheck-v0.11.0/shellcheck" "$scratch/bin/shellcheck"
export PATH="$scratch/bin:$root/.venv/bin:$PATH"
[[ -x "$root/.venv/bin/ansible-playbook" && "$(command -v ansible-playbook)" == "$root/.venv/bin/ansible-playbook" ]] || {
  printf '[FAIL] Chưa cài ansible-playbook trong .venv của job.\n' >&2
  exit 2
}
if [[ "$mode" == --verify-tools ]]; then
  [[ "$(shellcheck --version)" == *'version: 0.11.0'* && "$(shfmt --version)" == 'v3.12.0' ]]
  export NT548_PSSA_MANIFEST="$scratch/analyzer/PSScriptAnalyzer.psd1"
  # shellcheck disable=SC2016 # Các biến này do PowerShell, không phải Bash, mở rộng.
  pwsh -NoProfile -Command 'Import-Module -Name $env:NT548_PSSA_MANIFEST -RequiredVersion 1.25.0 -ErrorAction Stop; if ($PSVersionTable.PSVersion.ToString() -ne "7.5.4") { exit 1 }'
  printf '[OK] Tool pin/checksum/import đạt; chưa chạy test.\n'
  exit 0
fi
.venv/bin/python ci/run_infrastructure_checks.py --analyzer-path "$scratch/analyzer/PSScriptAnalyzer.psd1"
