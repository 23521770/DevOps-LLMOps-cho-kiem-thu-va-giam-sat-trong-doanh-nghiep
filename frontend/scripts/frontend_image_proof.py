"""Kiểm archive OCI và báo cáo Trivy frontend; không gọi AWS hay đọc key."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import tarfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha_file(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(part)
    return h.hexdigest()


def fresh_timestamp(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(stamp.tzinfo is not None, 'Timestamp thiếu timezone.')
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    require(0 <= age < 72 * 3600, 'Bằng chứng scan hoặc DB quá 72 giờ.')
    return stamp


def image_proof(archive, expected_revision):
    require(re.fullmatch(r'[a-f0-9]{40}', expected_revision) is not None, 'Commit không hợp lệ.')
    require(archive.is_file() and not archive.is_symlink(), 'Archive không hợp lệ.')
    with tarfile.open(archive, 'r:*') as tar:
        entries = tar.getmembers()
        require(len({entry.name for entry in entries}) == len(entries), 'Archive có tên file trùng.')
        def raw(name, limit):
            member = tar.getmember(name)
            require(member.isfile() and member.size <= limit, 'Blob thiếu hoặc quá lớn: ' + name)
            stream = tar.extractfile(member)
            require(stream is not None, 'Không đọc được blob.')
            return stream.read()
        index = json.loads(raw('index.json', 1024 * 1024))
        images = index.get('manifests', [])
        require(len(images) == 1 and images[0].get('mediaType') == 'application/vnd.oci.image.manifest.v1+json', 'Cần đúng một manifest OCI.')
        def blob(descriptor, limit):
            digest = descriptor.get('digest', '')
            require(re.fullmatch(r'sha256:[a-f0-9]{64}', digest) is not None, 'Digest không hợp lệ.')
            content = raw('blobs/sha256/' + digest[7:], limit)
            require(len(content) == descriptor.get('size') and hashlib.sha256(content).hexdigest() == digest[7:], 'Hash blob không khớp.')
            return content
        manifest = json.loads(blob(images[0], 1024 * 1024))
        config_desc = manifest.get('config', {})
        config = json.loads(blob(config_desc, 4 * 1024 * 1024))
        layers = manifest.get('layers', [])
        require(isinstance(layers, list) and 1 <= len(layers) <= 100, 'Danh sách layer không hợp lệ.')
        for layer in layers:
            digest = layer.get('digest', '')
            require(re.fullmatch(r'sha256:[a-f0-9]{64}', digest) is not None, 'Digest layer không hợp lệ.')
            member = tar.getmember('blobs/sha256/' + digest[7:])
            require(member.isfile() and member.size == layer.get('size') and member.size <= 512 * 1024 * 1024, 'Layer không hợp lệ.')
            stream = tar.extractfile(member)
            require(stream is not None, 'Không đọc được layer.')
            h = hashlib.sha256()
            for part in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(part)
            require(h.hexdigest() == digest[7:], 'Hash layer không khớp.')
        labels = (config.get('config') or {}).get('Labels') or {}
        require(config.get('os') == 'linux' and config.get('architecture') == 'amd64' and
                labels.get('org.opencontainers.image.revision') == expected_revision, 'Image sai platform hoặc source.')
        return {'manifest_digest': images[0]['digest'], 'config_digest': config_desc['digest'],
                'revision': expected_revision, 'archive_sha256': sha_file(archive)}


def scan_proof(report_path, db_path, manifest_digest):
    for path in (report_path, db_path):
        require(path.is_file() and not path.is_symlink(), 'Thiếu report hoặc DB metadata.')
    report = json.loads(report_path.read_text(encoding='utf-8'))
    db = json.loads(db_path.read_text(encoding='utf-8'))
    created = fresh_timestamp(report['CreatedAt'])
    updated = fresh_timestamp(db['UpdatedAt'])
    require(updated <= created, 'DB metadata không thể mới hơn thời điểm scan.')
    require(report.get('ArtifactType') == 'container_image' and
            (report.get('Metadata') or {}).get('ImageID') == manifest_digest, 'Report không khớp image.')
    results = report.get('Results')
    require(isinstance(results, list) and any(x.get('Class') == 'os-pkgs' and x.get('Type') == 'alpine' for x in results), 'Thiếu kết quả quét Alpine.')
    findings = [v for row in results for v in (row.get('Vulnerabilities') or []) if v.get('Severity') in ('HIGH', 'CRITICAL')]
    require(not findings, f'Image có {len(findings)} HIGH/CRITICAL.')
    return {'report_sha256': sha_file(report_path), 'db_sha256': sha_file(db_path),
            'scanned_at': report['CreatedAt'], 'db_updated_at': db['UpdatedAt']}
