#!/usr/bin/env python3
"""Kiểm metadata và thay đổi APT Skopeo; chỉ đọc, không cài gói."""
import json
import os
import re
import subprocess
import sys

VERSION = '1.13.3+ds1-2ubuntu0.24.04.3'
SHA256 = 'd908a86538f6d4bc49ea9c7423e5fb279a5c8cfc1f9bc7bd505f8bfe25d29be3'
EXPECTED = {
    'skopeo': VERSION,
    'containernetworking-plugins': '1.1.1+ds1-3ubuntu0.24.04.3',
    'golang-github-containers-common': '0.57.4+ds1-2ubuntu0.2',
    'golang-github-containers-image': '5.29.2-2',
}


def inspect(metadata, simulation):
    if f'Version: {VERSION}' not in metadata.splitlines() or f'SHA256: {SHA256}' not in metadata.splitlines():
        raise ValueError('Metadata gói Skopeo khác bản đã đối chiếu.')
    summary = re.search(r'^0 upgraded, (\d+) newly installed, 0 to remove and \d+ not upgraded\.$',
                        simulation, re.MULTILINE)
    if not summary or re.search(r'^Remv ', simulation, re.MULTILINE):
        raise ValueError('APT dự kiến nâng cấp/xóa hoặc thiếu tóm tắt hợp lệ.')
    lines = [line for line in simulation.splitlines() if line.startswith('Inst ')]
    packages = {}
    for line in lines:
        match = re.match(r'^Inst ([a-z0-9+.-]+) \(([^\s)]+)', line)
        if not match:
            raise ValueError('APT dự kiến nâng cấp hoặc dòng cài không hợp lệ.')
        name, version = match.groups()
        if name in packages or EXPECTED.get(name) != version:
            raise ValueError('Package hoặc phiên bản ngoài phạm vi đã review.')
        packages[name] = version
    if len(packages) != int(summary.group(1)):
        raise ValueError('Số package cài không khớp tóm tắt APT.')
    return {'status': 'SKOPEO_APT_PLAN', 'skopeo_version': VERSION,
            'metadata_sha256': SHA256, 'new_packages': packages, 'upgrades': 0, 'removals': 0}


def command(argv):
    env = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C'}
    result = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60, check=False)
    if result.returncode:
        raise ValueError('APT metadata/simulation thất bại; đối soát nguồn gói.')
    return result.stdout


def main():
    metadata = command(['apt-cache', 'show', 'skopeo=' + VERSION])
    simulation = command(['apt-get', '-s', '--no-install-recommends', 'install', 'skopeo=' + VERSION])
    print(json.dumps(inspect(metadata, simulation), ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'SKOPEO_APT_ERROR', 'message': str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
