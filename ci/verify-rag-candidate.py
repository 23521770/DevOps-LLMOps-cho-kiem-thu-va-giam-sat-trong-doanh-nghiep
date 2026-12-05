#!/usr/bin/env python3
"""Kiểm archive/source/scan RAG từ Jenkins; không AWS, publish hoặc gọi model."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARCHIVE = load('rag_archive_proof', 'verify-frontend-candidate.py')
RAG = load('rag_build_proof', 'build-scan-rag.py')
require = ARCHIVE.require


def verify(run_dir, expected_commit):
    require(ARCHIVE.COMMIT.fullmatch(expected_commit or ''), 'Commit cần đủ 40 ký tự.')
    require(run_dir.is_absolute() and run_dir.is_dir() and not run_dir.is_symlink(), 'Artifact RAG không hợp lệ.')
    names = ('summary.json', 'source-manifest.json', 'trivy.json', 'trivy-db-version.json')
    values, hashes = {}, {}
    for name in names:
        path = run_dir / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 32 * 1024**2, 'Thiếu/sai file bằng chứng.')
        raw = path.read_bytes()
        require(len(raw) <= 32 * 1024**2, 'File bằng chứng quá lớn.')
        values[name], hashes[name] = json.loads(raw), 'sha256:' + hashlib.sha256(raw).hexdigest()
    summary, manifest = values['summary.json'], values['source-manifest.json']
    require(summary.get('status') == 'PASS' and summary.get('scope') == 'rag_build_scan_only'
            and summary.get('source_commit') == expected_commit, 'Summary RAG không PASS hoặc sai commit.')
    require(all(summary.get(key) is False for key in ('published', 'model_called', 'quality_verified', 'runtime_smoke_verified')),
            'Summary có claim ngoài phạm vi build/quét RAG.')
    files = manifest.get('files')
    require(manifest.get('source_commit') == expected_commit and isinstance(files, dict)
            and 1 <= len(files) <= 512 and len(files) == summary.get('context_files'), 'Source manifest sai commit/count.')
    for name, info in files.items():
        path = Path(name)
        require(isinstance(name, str) and not path.is_absolute() and '..' not in path.parts
                and '\\' not in name and ':' not in name and isinstance(info, dict)
                and isinstance(info.get('sha256'), str)
                and ARCHIVE.DIGEST.fullmatch('sha256:' + info['sha256'])
                and type(info.get('bytes')) is int and 0 <= info['bytes'] <= 32 * 1024**2,
                'Source manifest có đường dẫn/hash/kích thước sai.')
    require(RAG.REQUIRED <= files.keys() and sum(item['bytes'] for item in files.values()) == summary.get('context_bytes'),
            'Context RAG thiếu file hoặc sai tổng kích thước.')
    archive = run_dir / 'image.tar'
    before = ARCHIVE.image_proof(archive, expected_command=RAG.CMD, max_unpacked_layer=2 * 1024**3)
    require(RAG.image_identity(archive, expected_commit) == before['config_digest'], 'Sai identity/revision RAG.')
    require(before['config_digest'] == summary.get('config_digest') and before['archive_sha256'] == summary.get('archive_sha256'),
            'Archive khác summary đã quét.')
    scan = ARCHIVE.BUILD.scan_summary(run_dir / 'trivy.json', before['config_digest'], run_dir / 'trivy-db-version.json',
                                      os_family='wolfi', package_type='wolfi', require_python=True)
    require(scan['high_critical'] == 0 and summary.get('high_critical') == 0, 'Có HIGH/CRITICAL trong RAG.')
    require(all(summary.get(key) == scan[key] for key in ('scanned_at', 'db_updated_at', 'os_packages', 'python_packages')),
            'Summary khác scan timestamp/inventory.')
    require(ARCHIVE.BUILD.checksum(archive) == before['archive_sha256']
            and all(ARCHIVE.BUILD.checksum(run_dir / name) == hashes[name] for name in names), 'Bằng chứng đã đổi khi kiểm.')
    return {'status': 'RAG_CANDIDATE_PROOF_OK', 'source_commit': expected_commit, **before,
            'summary_sha256': hashes['summary.json'], 'source_manifest_sha256': hashes['source-manifest.json'],
            'report_sha256': hashes['trivy.json'], 'db_metadata_sha256': hashes['trivy-db-version.json'],
            'scanned_at': scan['scanned_at'], 'db_updated_at': scan['db_updated_at'],
            'os_packages': scan['os_packages'], 'python_packages': scan['python_packages'], 'high_critical': 0,
            'verified_at': datetime.now(timezone.utc).isoformat(), 'registry_pushed': False,
            'jenkins_success_verified': False, 'quality_verified': False, 'runtime_smoke_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', required=True)
    parser.add_argument('--expected-commit', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(Path(args.run_dir), args.expected_commit), sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, tarfile.TarError) as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'RAG_PROOF_ERROR', 'error': message}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
