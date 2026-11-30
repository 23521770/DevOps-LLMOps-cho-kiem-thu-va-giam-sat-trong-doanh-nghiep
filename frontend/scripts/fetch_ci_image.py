#!/usr/bin/env python3
"""Lấy archive frontend đã review từ CI qua SSH và kiểm hash, không push."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REMOTE = re.compile(r'^/var/lib/jenkins-agent/frontend-image-reviews/run-[a-z0-9_]+/image\.tar$')
LINUX_PATH = re.compile(r'^/[A-Za-z0-9_./-]+$')


def fetch(args):
    ipaddress.IPv4Address(args.host)
    ipaddress.IPv4Address(args.host_alias)
    if (not REMOTE.fullmatch(args.remote_file) or not LINUX_PATH.fullmatch(args.known_hosts)
            or not LINUX_PATH.fullmatch(args.key) or not LINUX_PATH.fullmatch(args.agent_sock)
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', args.sha256)
            or not 0 < args.expected_bytes <= 1024**3):
        raise ValueError('Input SSH, đường dẫn hoặc bằng chứng image không hợp lệ.')
    target = Path(args.output)
    if (not target.is_absolute() or target.exists() or target.is_symlink() or not target.parent.is_dir()
            or target.parent.resolve().is_relative_to(ROOT.resolve())):
        raise ValueError('Output phải là file mới trong thư mục ngoài repo.')
    ssh = ['ssh', '-F', '/dev/null', '-T', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
           '-o', 'StrictHostKeyChecking=yes', '-o', 'GlobalKnownHostsFile=/dev/null',
           '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=10',
           '-o', 'HostKeyAlias=' + args.host_alias, '-o', 'UserKnownHostsFile=' + args.known_hosts,
           '-i', args.key, 'ubuntu@' + args.host, 'sudo -n cat -- ' + args.remote_file]
    if os.name == 'nt':
        command = ['wsl.exe', '-d', 'Ubuntu', '--', 'env', 'SSH_AUTH_SOCK=' + args.agent_sock, *ssh]
        env = None
    else:
        command = ssh
        env = dict(os.environ, SSH_AUTH_SOCK=args.agent_sock)
    created = False
    try:
        with target.open('xb') as stream:
            created = True
            result = subprocess.run(command, stdout=stream, stderr=subprocess.DEVNULL,
                                    env=env, timeout=180, check=False)
        if result.returncode != 0 or target.stat().st_size != args.expected_bytes:
            raise ValueError('SSH hoặc kích thước archive không khớp.')
        with target.open('rb') as stream:
            digest = 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != args.sha256:
            raise ValueError('SHA-256 archive không khớp; không dùng image.')
        return {'status': 'CI_FRONTEND_ARCHIVE_FETCHED', 'bytes': args.expected_bytes,
                'sha256': digest, 'archive': str(target)}
    except (OSError, ValueError, subprocess.SubprocessError):
        # Chỉ xóa output vừa tạo bởi lần chạy này, không ghi đè file sẵn có.
        if created:
            target.unlink(missing_ok=True)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ('host', 'host-alias', 'known-hosts', 'key', 'agent-sock', 'remote-file', 'output', 'sha256'):
        p.add_argument('--' + flag, required=True)
    p.add_argument('--expected-bytes', type=int, required=True)
    try:
        print(json.dumps(fetch(p.parse_args()), ensure_ascii=False))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
