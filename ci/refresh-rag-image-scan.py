#!/usr/bin/env python3
"""Quét lại archive RAG của một publication đã Verify trên CI agent."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

WORKSPACE = Path('/var/lib/jenkins-agent')
TRIVY = Path('/opt/jenkins/tools/trivy-0.76.2/trivy')
SPEC = importlib.util.spec_from_file_location('rag_build_scan', Path(__file__).with_name('build-scan-rag.py'))
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)
COMMON = BUILD.COMMON
require = COMMON.require


def publication(receipt, expected):
    plan = receipt['plan']
    canonical = json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    require(receipt.get('state') == 'verified' and receipt.get('plan_sha256') == expected
            and hashlib.sha256(canonical).hexdigest() == expected and plan.get('schema_version') == 1,
            'Publication chưa Verify hoặc sai Plan SHA.')
    inputs, binding = plan['inputs'], plan['binding']
    artifact, oci = binding['artifact'], binding['oci']
    revision = inputs.get('candidate')
    require(inputs.get('image_kind') == binding.get('image_kind') == 'rag'
            and re.fullmatch('[a-f0-9]{40}', revision or '') and revision == artifact.get('source_commit')
            and revision == binding['source'].get('candidate_commit'), 'Publication không thuộc candidate RAG.')
    run_dir = Path(inputs['run_dir'])
    require(run_dir.parent == WORKSPACE / 'rag-image-reviews' and re.fullmatch(r'run-[a-z0-9_]+', run_dir.name),
            'Artifact không nằm trong thư mục build RAG.')
    return run_dir, revision, artifact, oci['oci_manifest_digest']


def scan(receipt_path, expected):
    require(os.geteuid() != 0 and TRIVY.is_file() and not TRIVY.is_symlink()
            and TRIVY.stat().st_uid == 0 and TRIVY.stat().st_mode & 0o022 == 0,
            'Chạy bằng user Jenkins với Trivy do root quản lý.')
    require(receipt_path.is_absolute() and receipt_path.resolve() == receipt_path and receipt_path.is_file()
            and receipt_path.stat().st_uid == os.geteuid() and receipt_path.stat().st_mode & 0o077 == 0
            and 0 < receipt_path.stat().st_size <= 1024**2, 'Receipt phải là file riêng trên CI agent.')
    run_dir, revision, artifact, registry_digest = publication(json.loads(receipt_path.read_bytes()), expected)
    archive = run_dir / 'image.tar'
    require(archive.resolve() == archive and archive.is_file() and archive.stat().st_uid == os.geteuid(),
            'Không tìm thấy archive gốc thuộc Jenkins.')
    lock = WORKSPACE / 'frontend-image-reviews/.build.lock'
    require(lock.is_file() and not lock.is_symlink() and lock.stat().st_uid == os.geteuid(), 'Thiếu lock CI đã chuẩn bị.')
    os.umask(0o077)
    with lock.open('r+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        available = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                             if line.startswith('MemAvailable:')))
        require(available >= 1024**2 and shutil.disk_usage(WORKSPACE).free >= 3 * 1024**3,
                'CI cần tối thiểu 1 GiB RAM khả dụng và 3 GiB disk trống để quét.')
        archive_sha = COMMON.checksum(archive)
        require(archive_sha == artifact['archive_sha256'] and BUILD.image_identity(archive, revision) == artifact['config_digest'],
                'Archive/config khác artifact đã publish.')
        output = Path(tempfile.mkdtemp(prefix='rescan-', dir=run_dir.parent))
        home = output / 'home'
        home.mkdir(mode=0o700)
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(home), 'USER': 'jenkins', 'LANG': 'C.UTF-8',
               'GOMAXPROCS': '1', 'GOMEMLIMIT': '512MiB', 'TMPDIR': str(output)}
        cache = output / 'cache'
        base = [str(TRIVY), '--config', '', '--cache-dir', str(cache)]
        image_args = ['/usr/bin/nice', '-n', '10', *base, 'image', '--timeout', '10m', '--no-progress']
        require(COMMON.command(image_args + ['--download-db-only'], output / 'db-download.log', output, env, 660) == 0,
                f'Tải Trivy DB lỗi: {output}')
        db = cache / 'db/trivy.db'
        db_sha = COMMON.checksum(db)
        report = output / 'rescan-report.json'
        code = COMMON.command(image_args + ['--skip-db-update', '--skip-java-db-update', '--input', str(archive),
            '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL', '--exit-code', '1', '--format', 'json',
            '--list-all-pkgs', '--ignorefile', '/dev/null', '--output', str(report)],
            output / 'scan.log', output, env, 660)
        require(code in (0, 1), f'Trivy lỗi vận hành: {output}')
        metadata = output / 'rescan-db-metadata.json'
        require(COMMON.command(base + ['--version', '--format', 'json'], metadata, output, env, 30) == 0,
                f'Thiếu metadata DB: {output}')
        findings = COMMON.scan_summary(report, artifact['config_digest'], metadata, os_family='wolfi',
                                       package_type='wolfi', require_python=True)
        require(COMMON.checksum(db) == db_sha and COMMON.checksum(archive) == archive_sha
                and (code == 0) == (findings['high_critical'] == 0), 'DB, archive hoặc kết quả scan không khớp.')
        require(all(findings[key] == artifact[key] for key in ('os_packages', 'python_packages')),
                'Inventory mới khác archive đã publish.')
        proof = {'schema_version': 1, 'publication_plan_sha256': expected, 'archive_sha256': archive_sha,
                 'registry_digest': registry_digest, 'config_digest': artifact['config_digest'],
                 'report_sha256': COMMON.checksum(report), 'db_metadata_sha256': COMMON.checksum(metadata),
                 'db_sha256': db_sha}
        (output / 'rescan.json').write_text(json.dumps(proof, sort_keys=True) + '\n', encoding='utf-8')
        return code, dict(findings, status='PASS' if code == 0 else 'FAIL', artifact_dir=str(output), **proof)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publication', type=Path, required=True)
    parser.add_argument('--expected-plan-sha', required=True)
    args = parser.parse_args()
    try:
        code, result = scan(args.publication, args.expected_plan_sha)
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, subprocess.SubprocessError) as error:
        parser.exit(2, f'[ERROR] Quét lại RAG chưa đạt: {error}\n')
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
