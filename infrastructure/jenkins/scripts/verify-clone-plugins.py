#!/usr/bin/env python3
"""Đối chiếu plugin và job của Jenkins clone; không in credential."""

import argparse
import base64
import json
import os
import pathlib
import re
import stat
import subprocess
import time


def password_from_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('File password phải thuộc user hiện tại và chỉ owner được truy cập')
        value = stream.read(4097).rstrip(b'\r\n')
    if not value or len(value) > 4096:
        raise ValueError('File password rỗng hoặc quá lớn')
    return value


def check_plugins(payload, lock):
    plugins = payload.get('plugins')
    wanted = {item['name']: item['version'] for item in lock['plugins']}
    if not isinstance(plugins, list) or len(wanted) != len(lock['plugins']):
        raise ValueError('Plugin API hoặc lock không hợp lệ')
    actual = {p['shortName']: p for p in plugins}
    if len(actual) != len(plugins) or set(actual) != set(wanted):
        raise ValueError('Tập plugin runtime không khớp lock')
    wrong = [name for name, version in wanted.items()
             if actual[name].get('version') != version or actual[name].get('active') is not True
             or actual[name].get('enabled') is not True]
    if wrong:
        raise ValueError('Plugin sai phiên bản hoặc chưa active: ' + ', '.join(sorted(wrong)))
    return len(wanted)


def check_isolation(container):
    result = subprocess.run(['docker', 'inspect', '--format', '{{json .HostConfig.NetworkMode}} {{json .NetworkSettings.Ports}}',
                             container], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=20)
    if result.returncode or result.stdout.strip() != '"none" {}':
        raise ValueError('Container clone phải dùng network none và không có cổng')


def api_get(container, auth, endpoint):
    config = b'header = "Authorization: Basic ' + auth + b'"\n'
    result = subprocess.run(['docker', 'exec', '-i', container, 'curl', '--silent', '--show-error', '--fail',
                             '--globoff', '--max-time', '10', '--config', '-',
                             'http://127.0.0.1:8080' + endpoint], input=config,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    if result.returncode:
        raise ValueError('Không đọc được Jenkins clone API; kiểm quyền hoặc trạng thái job')
    try:
        return json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Jenkins clone API không trả JSON hợp lệ') from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', required=True)
    parser.add_argument('--password-file', type=pathlib.Path, required=True)
    parser.add_argument('--lock', type=pathlib.Path, required=True)
    parser.add_argument('--archive-sha256', required=True)
    parser.add_argument('--pipeline-smoke', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'nt548-jenkins-restore-[0-9]+', args.container):
        raise ValueError('Chỉ kiểm container restore cục bộ của script')
    lock = json.loads(args.lock.read_text(encoding='utf-8'))
    if lock.get('archive_sha256') != args.archive_sha256:
        raise ValueError('Plugin lock không khớp bundle đã chọn')
    check_isolation(args.container)
    auth = base64.b64encode(b'admin:' + password_from_file(args.password_file))
    plugins = api_get(args.container, auth, '/pluginManager/api/json?depth=1&tree=plugins[shortName,version,active,enabled]')
    count = check_plugins(plugins, lock)
    if args.pipeline_smoke:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                build = api_get(args.container, auth, '/job/nt548-clone-verify/lastBuild/api/json?tree=number,result,building')
                if build.get('building') is False and build.get('result'):
                    if build['result'] != 'SUCCESS':
                        raise ValueError('Pipeline clone kết thúc với trạng thái ' + str(build['result']))
                    break
            except ValueError as exc:
                if str(exc).startswith('Pipeline clone kết thúc'):
                    raise
            time.sleep(3)
        else:
            raise ValueError('Pipeline clone chưa SUCCESS trong thời gian cho phép')
    print(json.dumps({'status': 'CLONE_PLUGINS_VERIFIED', 'plugins_active': count,
                      'clone_pipeline': 'SUCCESS' if args.pipeline_smoke else 'NOT_RUN',
                      'real_agent_tested': False, 'real_jenkins_changed': False}))


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
        raise SystemExit('[FAIL] ' + str(exc)) from exc
