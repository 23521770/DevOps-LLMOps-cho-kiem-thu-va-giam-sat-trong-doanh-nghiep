#!/usr/bin/env python3
"""Quét sáu image EBS CSI theo digest, chung một DB; không chạm cluster/AWS."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[4]
LOCK = ROOT / 'gitops/platform/ebs-csi/images.lock.json'


def references(lock):
    images = lock.get('images')
    if not isinstance(images, list) or len(images) != 6 or len(set(images)) != 6:
        raise ValueError('Lock phải có đúng sáu image riêng.')
    result = []
    for image in images:
        match = re.fullmatch(r'(public\.ecr\.aws/[a-z0-9./_-]+):[a-zA-Z0-9._-]+@(sha256:[a-f0-9]{64})', image)
        if not match:
            raise ValueError('Image lock sai registry/tag/digest.')
        result.append(match.group(1) + '@' + match.group(2))
    return result


def validate_report(report, ref):
    if report.get('SchemaVersion') != 2 or report.get('ArtifactType') != 'container_image' or report.get('ArtifactName') not in (ref, ref.split('@', 1)[1]):
        raise ValueError('Report không khớp digest image yêu cầu.')
    image = report.get('Metadata', {}).get('ImageConfig', {})
    if image.get('os') != 'linux' or image.get('architecture') != 'amd64':
        raise ValueError('Report không phải linux/amd64.')
    if not any(x.get('Class') == 'os-pkgs' and x.get('Packages') for x in report.get('Results', [])):
        raise ValueError('Thiếu package hệ điều hành trong report.')
    if not any(x.get('Type') == 'gobinary' and x.get('Packages') for x in report.get('Results', [])):
        raise ValueError('Thiếu danh sách package Go trong report.')
    return sum(1 for result in report['Results'] for v in (result.get('Vulnerabilities') or []) if v.get('Severity') in ('HIGH', 'CRITICAL'))


def db_hash(cache):
    digest = hashlib.sha256()
    with (cache / 'db/trivy.db').open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trivy', type=Path, required=True)
    parser.add_argument('--cache-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    try:
        out = args.output_dir.resolve()
        if args.output_dir.exists() or args.output_dir.is_symlink() or out.is_relative_to(ROOT.resolve()):
            raise ValueError('Output phải là thư mục mới ngoài repo.')
        refs = references(json.loads(LOCK.read_text(encoding='utf-8')))
        cache = args.cache_dir.resolve()
        metadata = json.loads((cache / 'db/metadata.json').read_text())
        updated = datetime.fromisoformat(metadata['UpdatedAt'].replace('Z', '+00:00'))
        age = (datetime.now(timezone.utc) - updated).total_seconds()
        if not 0 <= age < 72 * 3600:
            raise ValueError('DB cũ hơn 72 giờ hoặc thời gian không hợp lệ; cập nhật DB trước.')
        trivy = str(args.trivy.resolve(strict=True))
        version = subprocess.run([trivy, '--version'], capture_output=True, text=True, check=True, timeout=30).stdout
        if not version.startswith('Version: 0.76.2\n'):
            raise ValueError('Cần Trivy 0.76.2.')
        out.mkdir(mode=0o700, parents=True)
        before = db_hash(cache)
        env = {k: v for k, v in os.environ.items() if not k.startswith('TRIVY_')}
        results = []
        with tempfile.TemporaryDirectory(prefix='nt548-ebs-trivy-') as workdir:
            for index, ref in enumerate(refs):
                report = out / f'image-{index + 1}.json'
                command = [trivy, '--cache-dir', str(cache), 'image', '--image-src', 'remote', '--platform', 'linux/amd64',
                           '--skip-db-update', '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL', '--list-all-pkgs',
                           '--exit-code', '0', '--format', 'json', '--output', str(report), ref]
                subprocess.run(command, check=True, env=env, cwd=workdir, timeout=900)
                if db_hash(cache) != before:
                    raise ValueError('DB thay đổi trong quá trình quét; không so sánh.')
                count = validate_report(json.loads(report.read_text(encoding='utf-8')), ref)
                results.append({'image': ref, 'high_critical': count})
        findings = sum(x['high_critical'] for x in results)
        summary = {'status': 'FAIL' if findings else 'PASS', 'database_sha256': before, 'images': results,
                   'cluster_changed': False, 'scan_time_utc': datetime.now(timezone.utc).isoformat()}
        (out / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(summary, ensure_ascii=False))
        return 1 if findings else 0
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
