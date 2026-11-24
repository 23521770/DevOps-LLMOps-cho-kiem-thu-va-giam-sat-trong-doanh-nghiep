#!/usr/bin/env python3
"""Quét candidate local theo image ID; không push registry hoặc chạm AWS."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('scan_qdrant_image', ROOT / 'infrastructure/kubernetes/ansible/scripts/scan_qdrant_image.py')
scanner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scanner)


def validate_candidate(report, image_id):
    count = scanner.validate_report(report, image_id)
    meta = report.get('Metadata', {})
    if meta.get('ImageID') != image_id or meta.get('OS', {}).get('Family') != 'wolfi':
        raise ValueError('Report không khớp image ID hoặc thiếu bằng chứng Wolfi')
    if not any(x.get('Type') == 'cargo' and x.get('Packages') for x in report.get('Results', [])):
        raise ValueError('Thiếu SBOM Rust Qdrant trong báo cáo')
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trivy', required=True, type=Path)
    parser.add_argument('--image', required=True, help='Tag local nt548-qdrant-candidate:*')
    parser.add_argument('--cache-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r'nt548-qdrant-candidate:[a-zA-Z0-9_.-]+', args.image):
        raise ValueError('Chỉ quét tag candidate local')
    if args.output.exists() or args.output.is_symlink() or args.output.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError('Report phải là file mới ngoài repo')
    image_id = subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Id}}', args.image],
                              check=True, capture_output=True, text=True, timeout=30).stdout.strip()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
        raise ValueError('Docker không trả image ID hợp lệ')
    trivy = str(args.trivy.resolve())
    version = subprocess.run([trivy, '--version'], check=True, capture_output=True, text=True, timeout=30).stdout
    if not version.startswith('Version: 0.76.2\n'):
        raise ValueError('Cần Trivy 0.76.2')
    env = {k: v for k, v in os.environ.items() if not k.startswith('TRIVY_')}
    command = [trivy, '--cache-dir', str(args.cache_dir.resolve()), 'image', '--image-src', 'docker',
               '--platform', 'linux/amd64', '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL',
               '--list-all-pkgs', '--exit-code', '0', '--format', 'json', '--output', str(args.output.resolve()), image_id]
    with tempfile.TemporaryDirectory(prefix='nt548-qdrant-candidate-trivy-') as workdir:
        subprocess.run(command, env=env, cwd=workdir, check=True, timeout=900)
    count = validate_candidate(json.loads(args.output.read_text(encoding='utf-8')), image_id)
    print(json.dumps({'status': 'FAIL' if count else 'PASS', 'high_critical': count, 'image_id': image_id,
                      'bundle_restore_verified': False, 'image_published': False}, ensure_ascii=False))
    return 1 if count else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
