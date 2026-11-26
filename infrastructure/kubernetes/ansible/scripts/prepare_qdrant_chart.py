"""Tải chart Qdrant đã pin vào Linux home; không kết nối Kubernetes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[4]
URL = 'https://github.com/qdrant/qdrant-helm/releases/download/qdrant-1.20.1/qdrant-1.20.1.tgz'
SHA = '48a49a9bd254010334d814707e26f72bdb2f2bcb2dd80d40f07dd18fefba7943'
MAX_BYTES = 5 * 1024 * 1024


def prepare(folder, fetch=urllib.request.urlopen):
    if not folder.is_absolute() or folder.is_symlink() or not folder.resolve().is_relative_to(Path.home().resolve()) or folder.resolve().is_relative_to(ROOT):
        raise ValueError('Chart phải nằm trong Linux home ngoài Git, không dùng symlink.')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise ValueError('Thư mục chart phải thuộc user và không cho group/other truy cập.')
    target = folder / 'qdrant-1.20.1.tgz'
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file() or target.stat().st_size > MAX_BYTES or hashlib.sha256(target.read_bytes()).hexdigest() != SHA:
            raise ValueError('Chart hiện có sai hash hoặc là symlink; không ghi đè.')
        return {'status': 'CHART_VERIFIED', 'path': str(target), 'downloaded': False}
    fd, temp_name = tempfile.mkstemp(prefix='.qdrant-chart-', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as out, fetch(URL, timeout=60) as response:
            total = 0
            digest = hashlib.sha256()
            while True:
                chunk = response.read(65536)
                if not chunk: break
                total += len(chunk)
                if total > MAX_BYTES: raise ValueError('Chart vượt giới hạn kích thước.')
                digest.update(chunk)
                out.write(chunk)
            if digest.hexdigest() != SHA: raise ValueError('Checksum chart không khớp; không cài.')
            out.flush()
            os.fsync(out.fileno())
        os.link(temp_name, target)  # atomic, dừng nếu file đích xuất hiện trong lúc tải
    finally:
        os.unlink(temp_name)
    return {'status': 'CHART_VERIFIED', 'path': str(target), 'downloaded': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chart-dir', type=Path, default=Path.home() / '.local/share/nt548/qdrant-chart-1201')
    args = parser.parse_args()
    try: print(json.dumps(prepare(args.chart_dir), ensure_ascii=False))
    except (ValueError, OSError) as error:
        parser.exit(1, json.dumps({'status': 'ERROR', 'message': str(error)}, ensure_ascii=False) + '\n')
