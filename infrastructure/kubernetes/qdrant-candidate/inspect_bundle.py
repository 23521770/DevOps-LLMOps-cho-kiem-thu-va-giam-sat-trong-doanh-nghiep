#!/usr/bin/env python3
"""Đối chiếu archive KB, không giải nén hoặc kết nối cluster."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile


def digest(stream):
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        value.update(block)
    return value.hexdigest()


def inspect(path, expected_sha):
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha):
        raise ValueError('SHA-256 nguồn phải gồm 64 ký tự hex chữ thường')
    with path.open('rb') as stream:
        if digest(stream) != expected_sha:
            raise ValueError('SHA-256 archive khác nguồn đã review')
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        required = {'bundle.json', 'kb-manifest.json', 'collection.snapshot'}
        if len(names) != 3 or set(names) != required or any(entry.is_dir() for entry in entries):
            raise ValueError('Archive phải có đúng ba file ở gốc')
        if any(entry.file_size > 1024 ** 3 for entry in entries):
            raise ValueError('File trong archive vượt giới hạn kiểm tra 1 GiB')
        with archive.open('bundle.json') as stream:
            descriptor = json.load(stream)
        with archive.open('kb-manifest.json') as stream:
            manifest = json.load(stream)
        if descriptor.get('schema_version') != 1 or descriptor.get('status') != 'ready' or descriptor.get('single_node_collection') is not True:
            raise ValueError('Bundle không ready hoặc không phải single-node')
        if set(descriptor.get('files', {})) != {'kb-manifest.json', 'collection.snapshot'}:
            raise ValueError('Danh sách file trong descriptor sai')
        for name, info in descriptor['files'].items():
            if info.get('bytes') != archive.getinfo(name).file_size:
                raise ValueError(f'Kích thước không khớp: {name}')
            with archive.open(name) as stream:
                if digest(stream) != info.get('sha256'):
                    raise ValueError(f'Checksum không khớp: {name}')
        if manifest.get('status') != 'ready' or manifest.get('snapshot_id') != descriptor.get('snapshot_id') or manifest.get('collection') != descriptor.get('collection'):
            raise ValueError('Identity manifest khác descriptor hoặc chưa ready')
        return {'status': 'ARCHIVE_OK', 'snapshot_id': manifest['snapshot_id'],
                'qdrant_version': descriptor.get('qdrant_version'), 'documents': manifest.get('documents'),
                'chunks': manifest.get('chunks'), 'runtime_recipe_verified': False, 'restore_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--sha256', required=True, help='SHA từ release đã xác minh')
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.archive, args.sha256), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile) as error:
        parser.exit(1, f'[ERROR] {error}\n')


if __name__ == '__main__':
    main()
