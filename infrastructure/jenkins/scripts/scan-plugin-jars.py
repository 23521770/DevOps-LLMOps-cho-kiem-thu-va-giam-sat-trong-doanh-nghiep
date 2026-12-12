#!/usr/bin/env python3
"""Quét JAR bên trong bundle plugin với Trivy rootfs; không chạm Jenkins thật."""

import argparse
import collections
import datetime
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

SOURCE = pathlib.Path(__file__).resolve().parent / 'build-plugin-image.py'
spec = importlib.util.spec_from_file_location('build_plugin_image', SOURCE)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
TRIVY = 'aquasec/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb'
JAR_NAME = re.compile(r'[A-Za-z0-9_.+-]+\.jar')


def extract_jars(archive, dest):
    count = total = 0
    with tarfile.open(archive, 'r:') as tar:
        for member in tar.getmembers():
            if not member.isfile() or not re.fullmatch(r'[a-z0-9][a-z0-9-]*\.jpi', member.name):
                raise ValueError('Tên plugin không hợp lệ')
            # Đọc từng plugin, không giải nén đường dẫn từ tar.
            with tar.extractfile(member) as source, zipfile.ZipFile(source) as plugin:
                for item in plugin.infolist():
                    if not item.filename.startswith('WEB-INF/lib/') or not item.filename.endswith('.jar') or item.is_dir():
                        continue
                    name = pathlib.PurePosixPath(item.filename).name
                    total += item.file_size
                    if not JAR_NAME.fullmatch(name) or item.file_size > 100_000_000 or total > 2_000_000_000:
                        raise ValueError('JAR không hợp lệ hoặc vượt giới hạn')
                    folder = dest / member.name[:-4]
                    folder.mkdir(exist_ok=True)
                    with plugin.open(item) as source_jar, (folder / name).open('xb') as output:
                        shutil.copyfileobj(source_jar, output)
                    count += 1
    if count == 0:
        raise ValueError('Không phát hiện JAR; không thể kết luận scan sạch')
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=pathlib.Path)
    parser.add_argument('--lock', type=pathlib.Path, default=builder.SOURCE / 'plugins.lock.json')
    args = parser.parse_args()
    lock = json.loads(args.lock.expanduser().read_text(encoding='utf-8'))
    builder.validate(args.archive.expanduser(), lock)
    base = pathlib.Path.home() / '.local/share/nt548/jenkins-plugin-review'
    cache = base / 'trivy-cache'
    meta = json.loads((cache / 'db/metadata.json').read_text(encoding='utf-8'))
    expires = datetime.datetime.fromisoformat(meta['NextUpdate'].replace('Z', '+00:00'))
    if expires <= datetime.datetime.now(datetime.timezone.utc):
        raise ValueError('Trivy DB đã hết hạn; cập nhật DB trước khi quét')
    if not (cache / 'java-db/trivy-java.db').is_file():
        raise ValueError('Thiếu Trivy Java DB; chuẩn bị cache trước khi quét')
    subprocess.run(['docker', 'image', 'inspect', TRIVY], stdout=subprocess.DEVNULL, check=True)
    report_dir = base / 'reports'
    report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix='plugin-java-scan-', dir=base) as tmp:
        jars = pathlib.Path(tmp) / 'jars'
        jars.mkdir(mode=0o700)
        count = extract_jars(args.archive.expanduser(), jars)
        report = report_dir / ('plugin-jars-' + pathlib.Path(tmp).name + '.json')
        command = ['docker', 'run', '--rm', '--memory', '1200m', '--cpus', '1', '--network', 'none',
                   '--mount', f'type=bind,src={jars},dst=/scan,readonly',
                   '--mount', f'type=bind,src={cache},dst=/root/.cache/trivy',
                   '--mount', f'type=bind,src={report_dir},dst=/reports', TRIVY,
                   'rootfs', '--timeout', '10m', '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL',
                   '--skip-db-update', '--skip-java-db-update', '--offline-scan', '--format', 'json',
                   '--output', '/reports/' + report.name, '/scan']
        subprocess.run(command, check=True, timeout=650)
        result = json.loads(report.read_text(encoding='utf-8'))
        java = [x for x in result.get('Results', []) if x.get('Class') == 'lang-pkgs' and x.get('Type') == 'jar']
        if not java or not any(x.get('Packages') for x in java):
            raise ValueError('Trivy không nhận diện Java packages; chưa kết luận scan sạch')
        counts = collections.Counter(v['Severity'] for group in java for v in group.get('Vulnerabilities', []))
        print(json.dumps({'status': 'PLUGIN_JARS_SCAN_COMPLETE', 'jars': count,
                          'packages': sum(len(x.get('Packages', [])) for x in java),
                          'high': counts['HIGH'], 'critical': counts['CRITICAL'],
                          'archive_sha256': lock['archive_sha256'], 'report': str(report)}))
        if counts['HIGH'] or counts['CRITICAL']:
            raise SystemExit(1)


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, ValueError, tarfile.TarError, zipfile.BadZipFile,
            subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise SystemExit('[FAIL] ' + str(exc)) from exc
