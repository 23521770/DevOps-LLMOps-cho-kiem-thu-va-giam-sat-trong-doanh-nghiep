#!/usr/bin/env python3
"""Build frontend từ Git HEAD rồi quét archive, không publish hoặc deploy."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ADDRESS = 'unix:///run/nt548-buildkit/buildkitd.sock'
REQUIRED = {'Dockerfile', '.dockerignore', 'package.json', 'package-lock.json',
            'index.html', 'nginx.conf', 'src/main.tsx'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_env():
    # Không truyền AWS/model tokens, TRIVY_*, proxy credentials hoặc SSH agent.
    allowed = {'PATH', 'HOME', 'USER', 'LOGNAME', 'TMPDIR', 'LANG', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}
    return {key: value for key, value in os.environ.items() if key in allowed}


def git(repo, *args):
    result = subprocess.run(['git', '-C', str(repo), *args], env=safe_env(),
                            capture_output=True, timeout=60, check=False)
    require(result.returncode == 0, 'Không đọc được Git objects.')
    return result.stdout


def source_files(repo, expected):
    require(re.fullmatch(r'[0-9a-f]{40}', expected or ''), 'Cần commit SHA đầy đủ.')
    require(git(repo, 'rev-parse', '--verify', 'HEAD^{commit}').decode().strip() == expected,
            'HEAD khác commit cần build.')
    require(Path(git(repo, 'rev-parse', '--show-toplevel').decode().strip()).resolve() == repo.resolve(),
            'Repo phải là root checkout.')
    files = {}
    entries = git(repo, 'ls-tree', '-rz', '--full-tree', expected, '--', 'frontend/').split(b'\0')
    for entry in filter(None, entries):
        meta, raw = entry.split(b'\t', 1)
        mode, kind, oid = meta.split()
        name = PurePosixPath(os.fsdecode(raw))
        require(not name.is_absolute() and '..' not in name.parts and '\\' not in str(name) and ':' not in str(name),
                'Đường dẫn Git không an toàn.')
        require(kind == b'blob' and mode in (b'100644', b'100755'), 'Không nhận symlink/submodule.')
        relative = name.relative_to('frontend')
        require(not any(part.startswith('.env') or part in ('node_modules', 'dist', '.git') for part in relative.parts),
                'Context có file nhạy cảm hoặc dependency/build output được track.')
        files[str(relative)] = (git(repo, 'cat-file', 'blob', oid.decode()), int(mode, 8) & 0o777)
    require(REQUIRED <= files.keys(), 'Thiếu đầu vào frontend.')
    dockerfile = files['Dockerfile'][0].decode('utf-8')
    images = re.findall(r'^\s*FROM\s+([^\s]+)', dockerfile, flags=re.I | re.M)
    require(len(images) == 2 and all(re.fullmatch(r'[^\s@]+@sha256:[0-9a-f]{64}', image) for image in images),
            'Hai base image phải pin SHA-256.')
    return files


def checksum(path):
    with path.open('rb') as stream:
        return 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()


def image_identity(path):
    with tarfile.open(path, 'r:') as image:
        manifest = json.load(image.extractfile('manifest.json'))
        require(isinstance(manifest, list) and len(manifest) == 1, 'Archive không có đúng một image.')
        content = image.extractfile(manifest[0]['Config']).read()
        config = json.loads(content)
    require(config.get('os') == 'linux' and config.get('architecture') == 'amd64', 'Sai kiến trúc image.')
    require(config.get('config', {}).get('Cmd') == ['nginx', '-g', 'daemon off;'], 'Sai command frontend.')
    return 'sha256:' + hashlib.sha256(content).hexdigest()


def scan_summary(report_path, image_id, database_path, *, os_family='alpine', package_type='alpine', require_python=False):
    report = json.loads(report_path.read_text(encoding='utf-8'))
    database = json.loads(database_path.read_text(encoding='utf-8'))
    require(report.get('SchemaVersion') == 2 and report.get('ArtifactType') == 'container_image'
            and report.get('Metadata', {}).get('ImageID') == image_id, 'Report không thuộc image vừa build.')
    require(database.get('Version') == '0.76.2', 'Sai version Trivy.')
    scanned = datetime.fromisoformat(report['CreatedAt'].replace('Z', '+00:00'))
    updated = datetime.fromisoformat(database['VulnerabilityDB']['UpdatedAt'].replace('Z', '+00:00'))
    require(scanned.tzinfo is not None and updated.tzinfo is not None, 'Timestamp scan/DB thiếu timezone.')
    now = datetime.now(timezone.utc)
    require(0 <= (now - scanned).total_seconds() < 72 * 3600 and
            0 <= (now - updated).total_seconds() < 72 * 3600 and updated <= scanned,
            'Timestamp scan/DB không hợp lệ hoặc quá 72 giờ.')
    family = report.get('Metadata', {}).get('OS', {}).get('Family')
    rows = report.get('Results')
    require(family == os_family and isinstance(rows, list), 'Report thiếu hệ điều hành đã chọn hoặc Results.')
    packages = sum(len(row.get('Packages') or []) for row in rows
                   if row.get('Class') == 'os-pkgs' and row.get('Type') == package_type)
    require(packages > 0, 'Report không có inventory OS; không coi scan rỗng là PASS.')
    python_packages = sum(len(row.get('Packages') or []) for row in rows
                          if row.get('Class') == 'lang-pkgs' and row.get('Type') == 'python-pkg')
    require(not require_python or python_packages > 0, 'Report thiếu inventory Python của RAG.')
    findings = [v for row in rows for v in row.get('Vulnerabilities') or []
                if v.get('Severity') in {'HIGH', 'CRITICAL'}]
    summary = {'os_family': family, 'os_packages': packages, 'high_critical': len(findings),
            'scanned_at': report['CreatedAt'], 'db_updated_at': database['VulnerabilityDB']['UpdatedAt'],
            'severity_counts': dict(Counter(v['Severity'] for v in findings)),
            'findings': [{k: v.get(k, '') for k in
                          ('VulnerabilityID', 'PkgName', 'InstalledVersion', 'FixedVersion', 'Severity')}
                         for v in findings]}
    if require_python:
        summary['python_packages'] = python_packages
    return summary


def command(argv, log, cwd, env, timeout):
    with log.open('w', encoding='utf-8') as stream:
        return subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
                              timeout=timeout, check=False).returncode


def execute(args):
    require(os.geteuid() != 0, 'Chạy bằng user Jenkins, không dùng root.')
    repo, workspace = Path(args.repo), Path(args.workspace)
    require(repo.is_absolute() and repo.is_dir() and not repo.is_symlink(), 'Repo không hợp lệ.')
    require(workspace.is_absolute() and workspace.is_dir() and not workspace.is_symlink()
            and workspace.stat().st_uid == os.geteuid(), 'Workspace không thuộc user chạy.')
    for path in (args.buildctl, args.trivy):
        require(Path(path).is_absolute() and os.access(path, os.X_OK), 'Thiếu tool executable.')
    files = source_files(repo, args.expected_commit)
    output_root = workspace / 'frontend-image-reviews'
    require(not output_root.is_symlink(), 'Artifact root không được là symlink.')
    free_bytes = shutil.disk_usage(workspace).free
    require(free_bytes >= 10 * 1024**3, 'Cần tối thiểu 10 GiB disk trống.')
    summary = {'scope': 'frontend_build_scan_only', 'source_commit': args.expected_commit,
               'context_files': len(files), 'context_bytes': sum(len(data) for data, _ in files.values()),
               'disk_available_mib': free_bytes // (1024 * 1024)}
    if args.action == 'plan':
        return 0, dict(summary, status='PLAN', output_root=str(output_root))
    output_root.mkdir(mode=0o700, exist_ok=True)
    require(output_root.is_dir() and output_root.stat().st_uid == os.geteuid(), 'Artifact root sai owner.')
    lock_path = output_root / '.build.lock'
    require(not lock_path.is_symlink(), 'Lock không được là symlink.')
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Đang có frontend build khác.')
        run_dir = Path(tempfile.mkdtemp(prefix='run-', dir=output_root))
        summary['artifacts'] = str(run_dir)
        env = safe_env()
        auth = run_dir / 'empty-docker-config'
        auth.mkdir(mode=0o700)
        env['DOCKER_CONFIG'] = str(auth)
        (run_dir / 'source-manifest.json').write_text(json.dumps({
            'source_commit': args.expected_commit,
            'files': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'mode': oct(mode)}
                      for name, (data, mode) in files.items()}}, indent=2) + '\n')
        try:
            archive = run_dir / 'image.tar'
            with tempfile.TemporaryDirectory(prefix='context-', dir=run_dir) as context:
                base = Path(context)
                for relative, (data, mode) in files.items():
                    target = base / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    for parent in target.parents:
                        if parent == base:
                            break
                        parent.chmod(0o755)
                    target.write_bytes(data)
                    target.chmod(mode)
                args_build = [args.buildctl, '--addr', ADDRESS, 'build', '--frontend', 'dockerfile.v0',
                              '--local', 'context=' + context, '--local', 'dockerfile=' + context,
                              '--opt', 'platform=linux/amd64', '--progress', 'plain',
                              '--output', 'type=docker,name=nt548-frontend:review-' + args.expected_commit[:12] + ',dest=' + str(archive),
                              '--metadata-file', str(run_dir / 'build-metadata.json')]
                require(command(args_build, run_dir / 'build.log', run_dir, env, 1200) == 0,
                        'Build lỗi; xem build.log, không scan/publish.')
            image_id = image_identity(archive)
            before = checksum(archive)
            report = run_dir / 'trivy.json'
            args_scan = [args.trivy, 'image', '--config', '', '--input', str(archive), '--scanners', 'vuln',
                         '--severity', 'HIGH,CRITICAL', '--exit-code', '1', '--format', 'json', '--list-all-pkgs',
                         '--output', str(report), '--ignorefile', '/dev/null', '--cache-dir', str(workspace / '.cache/trivy'),
                         '--timeout', '10m', '--no-progress']
            rc = command(args_scan, run_dir / 'scan.log', run_dir, env, 660)
            require(rc in (0, 1), 'Scanner lỗi vận hành; xem scan.log.')
            database = run_dir / 'trivy-db-version.json'
            args_db = [args.trivy, '--config', '', '--cache-dir', str(workspace / '.cache/trivy'),
                       '--version', '--format', 'json']
            require(command(args_db, database, run_dir, env, 30) == 0, 'Không đọc được metadata Trivy DB.')
            findings = scan_summary(report, image_id, database)
            require(checksum(archive) == before, 'Archive đổi trong lúc scan.')
            require((rc == 0) == (findings['high_critical'] == 0), 'Exit code không khớp report.')
            summary.update(status='PASS' if not findings['high_critical'] else 'FAIL',
                           archive_sha256=before, config_digest=image_id, **findings)
            code = 0 if not findings['high_critical'] else 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError, tarfile.TarError,
                subprocess.TimeoutExpired) as error:
            code = 2
            summary.update(status='ERROR', error=str(error))
        (run_dir / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
        return code, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('plan', 'run'), default='plan')
    parser.add_argument('--repo', required=True)
    parser.add_argument('--expected-commit', required=True)
    parser.add_argument('--workspace', default='/var/lib/jenkins-agent')
    parser.add_argument('--buildctl', required=True)
    parser.add_argument('--trivy', required=True)
    args = parser.parse_args()
    previous = os.umask(0o077)
    try:
        code, result = execute(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        code, result = 2, {'status': 'ERROR', 'error': str(error)}
    finally:
        os.umask(previous)
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == '__main__':
    sys.exit(main())
