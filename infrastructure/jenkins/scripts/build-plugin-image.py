#!/usr/bin/env python3
"""Kiểm bundle đã pin và build image plugin cục bộ; không push hay deploy."""

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tarfile
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'infrastructure/jenkins/plugin-image'
TAG = re.compile(r'nt548-jenkins-plugin-candidate:[a-z0-9][a-z0-9_.-]{0,63}')
NAME = re.compile(r'[a-z0-9][a-z0-9-]*')
SHA = re.compile(r'[0-9a-f]{64}')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate(archive, lock):
    if not archive.is_file() or archive.is_symlink() or ROOT in archive.resolve().parents:
        raise ValueError('Archive phải là file thường ngoài Git')
    if not SHA.fullmatch(lock['archive_sha256']) or digest(archive) != lock['archive_sha256']:
        raise ValueError('SHA-256 archive không khớp lock')
    entries = lock['plugins']
    expected = {item['name'] + '.jpi': item['sha256'] for item in entries}
    if len(expected) != len(entries) or not entries:
        raise ValueError('Lock có tên plugin trùng hoặc rỗng')
    if any(not NAME.fullmatch(x['name']) or not SHA.fullmatch(x['sha256']) for x in entries):
        raise ValueError('Lock chứa tên hoặc SHA-256 không hợp lệ')
    with tarfile.open(archive, 'r:') as tar:
        members = tar.getmembers()
        if len(members) != len(expected) or {m.name for m in members} != set(expected):
            raise ValueError('Tập plugin trong archive không khớp lock')
        if any(not m.isfile() or m.size > 100_000_000 for m in members):
            raise ValueError('Archive chứa phần tử không phải file thường hoặc quá lớn')
        for member in members:
            stream = tar.extractfile(member)
            if stream is None or hashlib.file_digest(stream, 'sha256').hexdigest() != expected[member.name]:
                raise ValueError('SHA-256 plugin không khớp: ' + member.name)
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', required=True, choices=('plan', 'build', 'verify'))
    parser.add_argument('--archive', required=True, type=pathlib.Path)
    parser.add_argument('--lock', type=pathlib.Path, default=SOURCE / 'plugins.lock.json')
    parser.add_argument('--image-tag', default='nt548-jenkins-plugin-candidate:local-review')
    args = parser.parse_args()
    if not TAG.fullmatch(args.image_tag):
        parser.error('Chỉ cho phép tag image cục bộ nt548-jenkins-plugin-candidate:*')
    lock = json.loads(args.lock.expanduser().read_text(encoding='utf-8'))
    archive = args.archive.expanduser()
    expected = validate(archive, lock)
    dockerfile = (SOURCE / 'Dockerfile').read_text(encoding='utf-8')
    if dockerfile.splitlines()[0] != 'FROM ' + lock['base_image']:
        raise ValueError('Base image Dockerfile không khớp lock')
    if not shutil.which('docker'):
        raise RuntimeError('Không tìm thấy Docker')
    subprocess.run(['docker', 'info'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    subprocess.run(['docker', 'image', 'inspect', lock['base_image']], stdout=subprocess.DEVNULL, check=True)
    print(json.dumps({'status': 'PLUGIN_IMAGE_PLAN', 'plugins': len(expected), 'tag': args.image_tag,
                      'archive_sha256': lock['archive_sha256'], 'base_image': lock['base_image'],
                      'lock_file': str(args.lock),
                      'cloud_changed': False}), flush=True)
    if args.action == 'plan':
        return
    base = pathlib.Path.home() / '.local/share/nt548/jenkins-plugin-review'
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.action == 'verify':
        image_id = subprocess.check_output(
            ['docker', 'image', 'inspect', '--format', '{{.Id}}', args.image_tag], text=True).strip()
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
            raise ValueError('Docker trả image ID không hợp lệ')
        with tempfile.TemporaryDirectory(prefix='image-verify-', dir=base) as temp:
            home = pathlib.Path(temp) / 'home'
            staging = pathlib.Path(temp) / 'staging'
            home.mkdir()
            staging.mkdir()
            marker = home / 'initialization-completed'
            marker.touch()
            command = ['docker', 'run', '--rm', '--network', 'none', '--read-only', '--memory', '128m',
                       '--user', f'{os.getuid()}:{os.getgid()}',
                       '--mount', f'type=bind,src={home},dst=/var/jenkins_home,readonly',
                       '--mount', f'type=bind,src={staging},dst=/var/jenkins_plugins',
                       '--entrypoint', '/usr/local/bin/nt548-prepare-plugins', image_id]
            for _ in range(2):
                subprocess.run(command, stdout=subprocess.DEVNULL, check=True)
            actual = {p.name: digest(p) for p in staging.iterdir() if p.is_file() and not p.is_symlink()}
            if actual != expected or len(list(staging.iterdir())) != len(expected):
                raise ValueError('Image chuẩn bị plugin không khớp lock')
            marker.unlink()
            blocked = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if blocked.returncode == 0:
                raise ValueError('Init không chặn marker còn thiếu')
        print(json.dumps({'status': 'PLUGIN_IMAGE_LOCAL_VERIFIED', 'plugins': len(expected),
                          'tag': args.image_tag, 'image_id': image_id, 'rerun_ok': True, 'missing_marker_blocked': True,
                          'network': 'none', 'deployed': False}), flush=True)
        return
    with tempfile.TemporaryDirectory(prefix='image-build-', dir=base) as temp:
        context = pathlib.Path(temp)
        plugins = context / 'plugins'
        plugins.mkdir(mode=0o700)
        extracted = set()
        with tarfile.open(archive, 'r:') as tar:
            for member in tar.getmembers():
                # Kiểm lại trước ghi; không dùng extract để tránh đi ra ngoài context.
                if not member.isfile() or member.name not in expected or member.name in extracted:
                    raise ValueError('Archive đã thay đổi sau Plan')
                extracted.add(member.name)
                stream = tar.extractfile(member)
                with (plugins / member.name).open('xb') as output:
                    shutil.copyfileobj(stream, output)
                if digest(plugins / member.name) != expected[member.name]:
                    raise ValueError('Plugin đã thay đổi sau Plan')
        if extracted != set(expected) or digest(archive) != lock['archive_sha256']:
            raise ValueError('Archive đã thay đổi sau Plan')
        shutil.copyfile(SOURCE / 'Dockerfile', context / 'Dockerfile')
        shutil.copyfile(SOURCE / 'prepare-plugins.sh', context / 'prepare-plugins.sh')
        (context / 'plugins.sha256').write_text(
            ''.join(f'{expected[name]}  {name}\n' for name in sorted(expected)), encoding='utf-8')
        subprocess.run(['docker', 'build', '--network', 'none', '--tag', args.image_tag, str(context)], check=True)
    print(json.dumps({'status': 'PLUGIN_IMAGE_BUILT_LOCAL', 'tag': args.image_tag,
                      'pushed': False, 'deployed': False}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, ValueError, RuntimeError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        raise SystemExit('[FAIL] ' + str(exc)) from exc
