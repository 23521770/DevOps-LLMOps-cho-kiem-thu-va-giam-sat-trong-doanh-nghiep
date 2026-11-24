#!/usr/bin/env python3
"""Quét image Qdrant theo digest từ registry; không cần Docker hay AWS."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CONTRACT = ROOT / 'gitops/platform/qdrant/chart-source.json'
REPOSITORY = 'docker.io/qdrant/qdrant'


def image_reference(contract):
    tag = contract.get('image_tag', '')
    digest = contract.get('observed_index_digest', '')
    if not re.fullmatch(r'docker\.io/qdrant/qdrant:v\d+\.\d+\.\d+-unprivileged', tag):
        raise ValueError('Sai repository/tag Qdrant')
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
        raise ValueError('Thiếu digest index hợp lệ')
    return REPOSITORY + '@' + digest


def validate_report(report, reference):
    if report.get('SchemaVersion') != 2 or report.get('ArtifactType') != 'container_image':
        raise ValueError('Không phải báo cáo image Trivy schema 2')
    accepted_names = {reference}
    if '@' in reference:
        accepted_names.add(reference.split('@', 1)[1])
    if report.get('ArtifactName') not in accepted_names:
        raise ValueError('Báo cáo không khớp digest yêu cầu')
    meta = report.get('Metadata', {})
    image = meta.get('ImageConfig', {})
    if image.get('os') != 'linux' or image.get('architecture') != 'amd64':
        raise ValueError('Không phải image linux/amd64')
    results = report.get('Results')
    if not isinstance(results, list) or not any(r.get('Class') == 'os-pkgs' and r.get('Packages') for r in results):
        raise ValueError('Thiếu kết quả package hệ điều hành')
    return sum(1 for result in results for v in (result.get('Vulnerabilities') or [])
               if v.get('Severity') in ('HIGH', 'CRITICAL'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trivy', required=True, type=Path, help='Trivy 0.76.2 đã kiểm checksum')
    parser.add_argument('--output', required=True, type=Path, help='File JSON mới ngoài repo')
    parser.add_argument('--cache-dir', required=True, type=Path)
    parser.add_argument('--contract', type=Path, default=CONTRACT, help='Mặc định quét image đang dự kiến; đường dẫn khác chỉ dùng đánh giá')
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise ValueError('File output đã tồn tại; chọn đường dẫn mới')
    output = args.output.resolve()
    if output.is_relative_to(ROOT.resolve()):
        raise ValueError('Report phải nằm ngoài repo')
    reference = image_reference(json.loads(args.contract.read_text(encoding='utf-8')))
    trivy = str(args.trivy.resolve())
    version = subprocess.run([trivy, '--version'], text=True, capture_output=True, check=True, timeout=30)
    if not version.stdout.startswith('Version: 0.76.2\n'):
        raise ValueError('Cần Trivy 0.76.2')
    env = {k: v for k, v in os.environ.items() if not k.startswith('TRIVY_')}
    command = [trivy, '--cache-dir', str(args.cache_dir.resolve()), 'image', '--image-src', 'remote',
               '--platform', 'linux/amd64', '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL',
               '--list-all-pkgs', '--exit-code', '0', '--format', 'json', '--output', str(output), reference]
    # Không nạp trivy.yaml/.trivyignore từ source checkout khi chạy gate.
    with tempfile.TemporaryDirectory(prefix='nt548-qdrant-trivy-') as workdir:
        subprocess.run(command, env=env, cwd=workdir, check=True, timeout=900)
    findings = validate_report(json.loads(output.read_text(encoding='utf-8')), reference)
    print(json.dumps({'status': 'FAIL' if findings else 'PASS', 'high_critical': findings,
                      'image': reference, 'runtime_tag_pinned_to_digest': False}, ensure_ascii=False))
    return 1 if findings else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
