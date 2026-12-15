#!/usr/bin/env python3
"""Lấy ba JSON evidence image từ CI qua SSH; mặc định frontend, chọn rõ rag khi cần."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
PATH = re.compile(r'^/[A-Za-z0-9_./-]+$')
RECEIPT = re.compile(r'^/var/lib/jenkins-agent/frontend-publish-source-[A-Za-z0-9_-]+/publish-plan\.json$')
RUN = re.compile(r'^/var/lib/jenkins-agent/frontend-image-reviews/run-[A-Za-z0-9_-]+$')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checksum(raw):
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def read_remote(args, path, limit):
    code = ('import os,pathlib,sys; p=pathlib.Path(sys.argv[1]); '
            'assert p.is_file() and not p.is_symlink() and p.stat().st_uid==os.geteuid(); '
            'assert 0<p.stat().st_size<=int(sys.argv[2]); sys.stdout.buffer.write(p.read_bytes())')
    remote = 'sudo -n -u jenkins env -i HOME=/var/lib/jenkins-agent PATH=/usr/bin:/bin python3 -c '
    remote += ' '.join(shlex.quote(x) for x in (code, path, str(limit)))
    command = ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
               '-o', 'StrictHostKeyChecking=yes', '-o', 'GlobalKnownHostsFile=/dev/null',
               '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=15',
               '-o', 'HostKeyAlias=' + args.host_alias, '-o', 'UserKnownHostsFile=' + args.known_hosts,
               '-i', args.key, 'ubuntu@' + args.host, remote]
    env = {key: value for key, value in os.environ.items() if key in ('PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL')}
    env['SSH_AUTH_SOCK'] = args.agent_sock
    result = subprocess.run(command, env=env,
                            capture_output=True, timeout=60, check=False)
    require(result.returncode == 0 and 0 < len(result.stdout) <= limit,
            'Không lấy được evidence từ CI; kiểm SSH/owner/kích thước, không tắt host-key checking.')
    return result.stdout


def fetch(args):
    require(os.name == 'posix', 'Chạy trong Ubuntu WSL.')
    ipaddress.IPv4Address(args.host)
    ipaddress.IPv4Address(args.host_alias)
    kind = getattr(args, 'image_kind', 'frontend')
    require(kind in ('frontend', 'rag'), 'Sai loại image.')
    receipt_pattern = RECEIPT if kind == 'frontend' else re.compile(r'^(?:/var/lib/jenkins-agent/rag-(?:publish-reviewed|budget-publish-plan)-[A-Za-z0-9_-]+/publish-plan\.json|/var/lib/jenkins-agent/rag-image-reviews/publish-plan-jenkins-[1-9][0-9]{0,8}\.json)$')
    run_pattern = RUN if kind == 'frontend' else re.compile(r'^/var/lib/jenkins-agent/rag-image-reviews/run-[A-Za-z0-9_-]+$')
    require(receipt_pattern.fullmatch(args.remote_receipt or '') and re.fullmatch(r'[a-f0-9]{64}', args.plan_sha or '')
            and all(PATH.fullmatch(x) for x in (args.known_hosts, args.key, args.agent_sock)), 'Sai input SSH/receipt/hash.')
    key = Path(args.key).resolve()
    require(not str(key).startswith('/mnt/') and not key.is_relative_to(ROOT), 'SSH private key phải ở filesystem Linux, ngoài Git.')
    target = Path(args.output)
    require(target.is_absolute() and not target.exists() and not target.is_symlink()
            and target.parent.is_dir() and not target.resolve().is_relative_to(ROOT), 'Output cần là thư mục mới ngoài Git.')
    raw = read_remote(args, args.remote_receipt, 1024 * 1024)
    receipt = json.loads(raw)
    require(receipt.get('state') == 'verified' and receipt.get('plan_sha256') == args.plan_sha
            and plan_hash(receipt['plan']) == args.plan_sha, 'Publication chưa verified hoặc Plan hash không khớp.')
    plan = receipt['plan']
    require(plan['inputs'].get('image_kind', 'frontend') == kind and
            plan['binding'].get('image_kind', 'frontend') == kind, 'Receipt khác loại image đã chọn.')
    run_dir = plan['inputs']['run_dir']
    require(run_pattern.fullmatch(run_dir or ''), 'Đường dẫn report ngoài namespace CI đã chọn.')
    artifact = plan['binding']['artifact']
    requests = [('trivy-report.json', run_dir + '/trivy.json', artifact['report_sha256'], 8 * 1024 * 1024),
                ('trivy-db-metadata.json', run_dir + '/trivy-db-version.json', artifact['db_metadata_sha256'], 1024 * 1024)]
    require(all(re.fullmatch(r'sha256:[a-f0-9]{64}', row[2]) for row in requests), 'Hash report/DB không hợp lệ.')
    created = []
    made_directory = False
    old = os.umask(0o077)
    try:
        target.mkdir(mode=0o700)
        made_directory = True
        path = target / 'publication.json'
        with path.open('xb') as output:
            created.append(path)
            output.write(raw)
        for name, source, expected, limit in requests:
            payload = read_remote(args, source, limit)
            require(checksum(payload) == expected, 'Hash report/DB khác publication; không dùng evidence.')
            json.loads(payload)
            path = target / name
            with path.open('xb') as output:
                created.append(path)
                output.write(payload)
        return {'status': kind.upper() + '_PUBLICATION_EVIDENCE_FETCHED', 'directory': str(target),
                'plan_sha256': args.plan_sha, 'files': 3, 'cluster_changed': False}
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        if made_directory:
            target.rmdir()
        raise
    finally:
        os.umask(old)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image-kind', choices=('frontend', 'rag'), default='frontend')
    for flag in ('host', 'host-alias', 'known-hosts', 'key', 'agent-sock', 'remote-receipt', 'plan-sha', 'output'):
        parser.add_argument('--' + flag, required=True)
    try:
        print(json.dumps(fetch(parser.parse_args()), ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print(json.dumps({'status': 'FRONTEND_EVIDENCE_FETCH_ERROR', 'message': 'Đối soát SSH, output và publication hash; không ghi đè file.'}))
        return 1


if __name__ == '__main__':
    sys.exit(main())
