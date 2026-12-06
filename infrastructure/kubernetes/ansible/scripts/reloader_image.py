"""Quét đúng digest Reloader bằng Trivy trên agent; không chạy image hoặc dùng AWS key."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request

IMAGE = 'ghcr.io/stakater/reloader@sha256:790c567fb89e65022f26da2591497c6ead74ba439ec1022a1d64e3bba45bca55'
TRIVY = Path('/opt/jenkins/tools/trivy-0.76.2/trivy')
WORKSPACE = Path('/var/lib/jenkins-agent')
MAX_AGE = dt.timedelta(hours=72)


def require(ok, message):
    if not ok: raise ValueError(message)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''): h.update(chunk)
    return h.hexdigest()


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 16 * 1024 * 1024, 'Thiếu artifact, symlink hoặc file quá lớn.')
    return path.read_text(encoding='utf-8')


def timestamp(value):
    t = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(t.tzinfo is not None, 'Timestamp phải có timezone.')
    return t.astimezone(dt.timezone.utc)


def validate(packet, now=None):
    require(set(packet) == {'report', 'manifest', 'db_metadata', 'db_sha256'}, 'Sai schema bằng chứng scan.')
    require(re.fullmatch('[a-f0-9]{64}', packet['db_sha256'] or ''), 'Thiếu hash DB scan.')
    report, manifest = json.loads(packet['report']), json.loads(packet['manifest'])
    require('sha256:' + sha(packet['manifest'].encode()) == IMAGE.split('@')[1], 'Manifest không khớp digest đã pin.')
    require(manifest.get('schemaVersion') == 2 and manifest.get('mediaType') in ('application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json') and manifest.get('layers'), 'Cần manifest một platform, không nhận index rỗng.')
    config = manifest['config']['digest']
    require(re.fullmatch('sha256:[a-f0-9]{64}', config), 'Sai config digest.')
    require(report.get('SchemaVersion') == 2 and report.get('ArtifactType') == 'container_image' and report.get('ArtifactName') == IMAGE and report.get('Trivy', {}).get('Version') == '0.76.2', 'Report không đúng image/schema/Trivy pin.')
    md = report['Metadata']
    require(md.get('ImageID') == config and IMAGE in md.get('RepoDigests', []) and md.get('ImageConfig', {}).get('os') == 'linux' and md['ImageConfig'].get('architecture') == 'amd64', 'Report không chứng minh linux/amd64 và config đã pin.')
    require(md.get('OS', {}).get('Family') == 'debian' and not md.get('OS', {}).get('EOSL'), 'OS không đúng Debian hoặc đã hết hỗ trợ.')
    now = now or dt.datetime.now(dt.timezone.utc)
    scanned, updated = timestamp(report['CreatedAt']), timestamp(packet['db_metadata']['UpdatedAt'])
    require(packet['db_metadata']['Version'] == 2 and updated <= scanned and all(-dt.timedelta(minutes=5) <= now - t <= MAX_AGE for t in (scanned, updated)), 'Report/DB quá 72 giờ, ở tương lai hoặc DB mới hơn scan.')
    rows = report['Results']
    require(isinstance(rows, list) and rows and not report.get('Error'), 'Scanner không trả inventory hợp lệ.')
    counts = {}
    for row in rows:
        require(not row.get('Error'), 'Một target scan bị lỗi.')
        counts[row.get('Type')] = counts.get(row.get('Type'), 0) + len(row.get('Packages') or [])
        for finding in row.get('Vulnerabilities') or []:
            require(finding.get('Severity') in ('LOW', 'MEDIUM'), 'Image có HIGH/CRITICAL hoặc severity không rõ; chặn Sync.')
    require(any(x.get('Class') == 'os-pkgs' and x.get('Type') == 'debian' and x.get('Packages') for x in rows) and counts.get('gobinary', 0) > 0, 'Thiếu inventory OS hoặc Go; không coi report rỗng là đạt.')
    return {'status': 'RELOADER_IMAGE_SCAN_VERIFIED', 'image': IMAGE, 'config_digest': config,
            'report_sha256': sha(packet['report'].encode()), 'manifest_sha256': sha(packet['manifest'].encode()),
            'db_metadata_sha256': sha(json.dumps(packet['db_metadata'], sort_keys=True).encode()), 'db_sha256': packet['db_sha256'],
            'scan_created_at': report['CreatedAt'], 'db_updated_at': packet['db_metadata']['UpdatedAt'],
            'packages': counts, 'high_critical': 0}


def scan(ca_bundle=None):
    # Lock chung với builder; không kế thừa AWS/token/Trivy ignore từ phiên shell.
    import fcntl
    require(os.geteuid() != 0 and TRIVY.is_file() and not TRIVY.is_symlink() and TRIVY.stat().st_uid == 0 and TRIVY.stat().st_mode & 0o022 == 0, 'Chạy user jenkins với Trivy do root quản lý.')
    os.umask(0o077)
    lock = WORKSPACE / 'frontend-image-reviews/.build.lock'
    require(lock.parent.is_dir() and not lock.is_symlink(), 'Thiếu workspace/lock CI đã chuẩn bị.')
    with lock.open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = Path(tempfile.mkdtemp(prefix='reloader-scan-', dir=WORKSPACE))
        available = int(next(row.split()[1] for row in Path('/proc/meminfo').read_text().splitlines() if row.startswith('MemAvailable:')))
        require(available >= 1024 * 1024 and shutil.disk_usage(WORKSPACE).free >= 1024**3, 'CI cần ít nhất 1 GiB RAM khả dụng và 1 GiB disk trước scan.')
        home = output / 'home'; home.mkdir(mode=0o700)
        cache = WORKSPACE / '.cache/trivy'
        database = cache / 'db/trivy.db'
        require(database.is_file() and not database.is_symlink(), 'Thiếu DB thật hoặc DB là symlink.')
        metadata = json.loads(read(cache / 'db/metadata.json'))
        require(dt.timedelta(0) <= dt.datetime.now(dt.timezone.utc) - timestamp(metadata['UpdatedAt']) <= MAX_AGE, 'DB quá cũ; cập nhật DB có kiểm soát trước scan.')
        env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': str(home), 'USER': 'jenkins', 'LANG': 'C.UTF-8',
               'GOMAXPROCS': '1', 'GOMEMLIMIT': '512MiB', 'TMPDIR': str(output)}
        if ca_bundle: env['SSL_CERT_FILE'] = str(ca_bundle)
        version = subprocess.check_output([str(TRIVY), '--config', '', '--version'], cwd=output, env=env, text=True, timeout=30)
        require(version.startswith('Version: 0.76.2\n'), 'Sai Trivy version.')
        context = ssl.create_default_context(cafile=str(ca_bundle) if ca_bundle else None)
        def download(url, headers=None):
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), context=context, timeout=45) as response:
                raw = response.read(16 * 1024 * 1024 + 1)
            require(len(raw) <= 16 * 1024 * 1024, 'Registry response quá lớn.')
            return raw.decode()
        token = json.loads(download('https://ghcr.io/token?scope=repository:stakater/reloader:pull&service=ghcr.io'))['token']
        manifest = download('https://ghcr.io/v2/stakater/reloader/manifests/' + IMAGE.split('@')[1],
            {'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'})
        before = file_sha(database)
        args = ['/usr/bin/nice', '-n', '10', str(TRIVY), 'image', '--config', '', '--image-src', 'remote', '--platform', 'linux/amd64',
                '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL', '--list-all-pkgs', '--ignorefile', '/dev/null', '--skip-db-update',
                '--skip-java-db-update', '--cache-dir', str(cache), '--timeout', '5m', '--no-progress', '--format', 'json',
                '--output', str(output / 'trivy-report.json'), '--exit-code', '0', IMAGE]
        with (output / 'scan.log').open('w') as log:
            result = subprocess.run(args, cwd=output, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=330)
        require(result.returncode == 0, 'Trivy lỗi; xem scan.log ngoài Git trước khi chạy lại.')
        require(before == file_sha(database) and metadata == json.loads(read(cache / 'db/metadata.json')), 'DB đổi trong lúc scan; report chưa được chấp nhận.')
        packet = {'report': read(output / 'trivy-report.json'), 'manifest': manifest, 'db_metadata': metadata, 'db_sha256': before}
        summary = validate(packet)
        (output / 'scan-bundle.json').write_text(json.dumps(packet) + '\n', encoding='utf-8')
        (output / 'summary.json').write_text(json.dumps(summary, sort_keys=True) + '\n', encoding='utf-8')
        return dict(summary, artifact_dir=str(output), cluster_changed=False, bedrock_called=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action', choices=('scan', 'verify'), default='verify')
    p.add_argument('--scan-bundle', type=Path)
    p.add_argument('--ca-bundle', type=Path)
    a = p.parse_args()
    if a.action == 'scan': result = scan(a.ca_bundle)
    else:
        require(a.scan_bundle is not None, 'Cần --scan-bundle ngoài Git.')
        result = validate(json.loads(read(a.scan_bundle)))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    try: main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'cluster_changed': False})); sys.exit(2)
