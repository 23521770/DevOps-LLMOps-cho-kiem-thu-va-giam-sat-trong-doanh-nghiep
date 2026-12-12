#!/usr/bin/env python3
"""Tái tạo plugin bundle từ lock đã review; không push hoặc deploy."""
import argparse
import hashlib
import io
import json
import os
import pathlib
import re
import subprocess
import tarfile
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[3]
NAME = re.compile(r'[a-z0-9][a-z0-9-]*')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')
SHA = re.compile(r'[a-f0-9]{64}')
EXPERIMENT = ('antisamy-markup-formatter', '197.v568337ccfe03',
              '9accba1ff0c5a5ede6b827b030bd1405b8ee997b4b84dc45f7121d5860e82f24')


def validate_lock(lock, allow_experimental=False):
    if not SHA.fullmatch(lock.get('archive_sha256', '')):
        raise ValueError('Archive SHA-256 không hợp lệ')
    entries = lock.get('plugins')
    if not isinstance(entries, list) or not entries or len(entries) > 300:
        raise ValueError('Danh sách plugin không hợp lệ')
    names = set()
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError('Mục plugin không hợp lệ')
        name, version, digest = (item.get(k, '') for k in ('name', 'version', 'sha256'))
        if not all(isinstance(x, str) for x in (name, version, digest)) or not NAME.fullmatch(name) or not VERSION.fullmatch(version) or not SHA.fullmatch(digest):
            raise ValueError('Tên, version hoặc SHA-256 plugin không hợp lệ')
        if name in names:
            raise ValueError('Tên plugin bị trùng')
        names.add(name)
        if name == EXPERIMENT[0] and version == EXPERIMENT[1]:
            if (name, version, digest) != EXPERIMENT or not allow_experimental:
                raise ValueError('Build Incrementals chưa merge cần opt-in rõ ràng và SHA đã pin')
        elif re.search(r'(^|[.])v[0-9a-f]{12,}', version) and version.startswith('197.') and name == EXPERIMENT[0]:
            raise ValueError('Không hỗ trợ Incrementals khác')
    return sorted(entries, key=lambda item: item['name'] + '.jpi')


def source_urls(item):
    name, version = item['name'], item['version']
    if (name, version, item['sha256']) == EXPERIMENT:
        return [f'https://repo.jenkins-ci.org/incrementals/org/jenkins-ci/plugins/{name}/{version}/{name}-{version}.hpi']
    # URL cố định, không nhận hostname/đường dẫn từ lock. Hash vẫn là gate bắt buộc.
    return [f'https://repo.jenkins-ci.org/releases/{group}/{name}/{version}/{name}-{version}.hpi'
            for group in ('org/jenkins-ci/plugins', 'io/jenkins/plugins')] + [
        f'https://updates.jenkins.io/download/plugins/{name}/{version}/{name}.hpi',
        f'https://mirror.freedif.org/jenkins/plugins/{name}/{version}/{name}.hpi']


def fetch(item, ca_file):
    command = ['curl', '-fsSL', '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '8', '--max-time', '45',
               '--max-filesize', '100000000']
    if ca_file:
        command += ['--cacert', str(ca_file)]
    errors = []
    for url in source_urls(item):
        try:
            result = subprocess.run(command + [url], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=50, check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            errors.append(type(exc).__name__)
            continue
        data = result.stdout
        # Hash sai là lỗi bảo mật: dừng ngay, không thử mirror để che lỗi.
        if not data or len(data) > 100_000_000 or hashlib.sha256(data).hexdigest() != item['sha256']:
            raise ValueError('SHA-256 plugin không khớp: ' + item['name'])
        return data
    raise RuntimeError('Không tải được plugin ' + item['name'] + ' từ nguồn đã cấu hình: ' + ', '.join(errors))

def make_bundle(entries, destination, getter):
    with tarfile.open(destination, 'w', format=tarfile.PAX_FORMAT) as tar:
        for item in entries:
            data = getter(item)
            if not data or len(data) > 100_000_000 or hashlib.sha256(data).hexdigest() != item['sha256']:
                raise ValueError('SHA-256 plugin không khớp: ' + item['name'])
            info = tarfile.TarInfo(item['name'] + '.jpi')
            info.mode, info.uid, info.gid, info.mtime = 0o600, 0, 0, 0
            info.uname = info.gname = ''
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def safe_output(path):
    path = path.expanduser()
    parent = path.parent.resolve(strict=True)
    root = ROOT.resolve()
    if parent == root or root in parent.parents or any((d / '.git').exists() for d in (parent, *parent.parents)) or path.name in ('', '.', '..'):
        raise ValueError('Archive phải nằm ngoài repository')
    if path.exists() or path.is_symlink():
        raise ValueError('File đích đã tồn tại; không ghi đè')
    return parent / path.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', required=True, choices=('plan', 'build'))
    parser.add_argument('--lock', required=True, type=pathlib.Path)
    parser.add_argument('--output', required=True, type=pathlib.Path)
    parser.add_argument('--ca-file', type=pathlib.Path)
    parser.add_argument('--allow-experimental-incremental', action='store_true')
    args = parser.parse_args()
    lock = json.loads(args.lock.expanduser().read_text(encoding='utf-8'))
    entries = validate_lock(lock, args.allow_experimental_incremental)
    target = safe_output(args.output)
    if args.ca_file and not args.ca_file.is_file():
        raise ValueError('Không tìm thấy CA file')
    print(json.dumps({'status': 'BUNDLE_PLAN', 'plugins': len(entries), 'output': str(target),
                      'experimental': any((e['name'], e['version'], e['sha256']) == EXPERIMENT for e in entries),
                      'expected_archive_sha256': lock['archive_sha256'], 'downloaded': False}), flush=True)
    if args.action == 'plan':
        return
    # Temp và đích cùng filesystem; link chỉ thành công khi đích chưa tồn tại.
    with tempfile.TemporaryDirectory(prefix='.plugin-bundle-', dir=target.parent) as temp:
        candidate = pathlib.Path(temp) / 'candidate.tar'
        make_bundle(entries, candidate, lambda item: fetch(item, args.ca_file))
        with candidate.open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if actual != lock['archive_sha256']:
            raise ValueError('SHA-256 archive không khớp lock; không xuất file')
        os.chmod(candidate, 0o600)
        os.link(candidate, target, follow_symlinks=False)
    print(json.dumps({'status': 'BUNDLE_REBUILT', 'plugins': len(entries), 'output': str(target),
                      'archive_sha256': actual, 'pushed': False, 'deployed': False}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit('[FAIL] ' + str(exc)) from exc