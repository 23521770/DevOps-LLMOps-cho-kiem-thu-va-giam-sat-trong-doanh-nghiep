"""Thử cấu hình frontend Kubernetes bằng hai container local, không gọi cloud."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
IMAGE = 'nt548-frontend:review-336e19d'
EXPECTED = 'sha256:06c546a4a2e1cb9f4cb1d0f3e92d33f7691d3bf68ad2cc3c21325aad8c15a1f8'


def run(*args):
    return subprocess.run(['docker', *args], check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60).stdout.strip()


def archive_config(archive, image, expected_archive, expected_config):
    """Kiểm archive OCI Docker bằng hash và metadata, không extract layer."""
    archive = Path(archive)
    if (not archive.is_absolute() or archive.is_symlink() or not archive.is_file()
            or archive.resolve().is_relative_to(ROOT.resolve())):
        raise ValueError('Archive phải là file thường ngoài repo.')
    if not all(re.fullmatch(r'sha256:[0-9a-f]{64}', x or '') for x in (expected_archive, expected_config)):
        raise ValueError('Cần SHA-256 archive và config đầy đủ.')
    with archive.open('rb') as stream:
        actual = 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected_archive:
        raise ValueError('SHA-256 archive không khớp bằng chứng scan.')
    with tarfile.open(archive, 'r:') as tar:
        manifest_entry = tar.getmember('manifest.json')
        if not manifest_entry.isfile() or manifest_entry.size > 1024 * 1024:
            raise ValueError('Manifest image không hợp lệ.')
        manifest = json.load(tar.extractfile(manifest_entry))
        if not isinstance(manifest, list) or len(manifest) != 1 or manifest[0].get('RepoTags') != [image]:
            raise ValueError('Archive không chứa đúng tag đã review.')
        config_name = manifest[0].get('Config', '')
        if not re.fullmatch(r'(?:[A-Za-z0-9_.-]+\.json|blobs/sha256/[0-9a-f]{64})', config_name):
            raise ValueError('Tên config image không hợp lệ.')
        entry = tar.getmember(config_name)
        if not entry.isfile() or entry.size > 1024 * 1024:
            raise ValueError('Config image không hợp lệ.')
        content = tar.extractfile(entry).read()
    config = json.loads(content)
    if ('sha256:' + hashlib.sha256(content).hexdigest() != expected_config
            or config.get('os') != 'linux' or config.get('architecture') != 'amd64'):
        raise ValueError('Config digest hoặc kiến trúc image không khớp.')


def ensure_archive_image(archive, image, expected_archive, expected_config):
    archive_config(archive, image, expected_archive, expected_config)
    if run('info', '--format', '{{.OSType}}') != 'linux':
        raise ValueError('Cần Docker Linux để chạy image frontend.')
    existing = set(run('image', 'ls', '--format', '{{.Repository}}:{{.Tag}}').splitlines())
    if image not in existing:
        run('image', 'load', '--input', str(archive))
    # Docker có thể thay digest manifest khi import; đối chiếu config blob sau save.
    with tempfile.TemporaryDirectory(prefix='nt548-fe-image-proof-') as temp:
        saved = Path(temp) / 'saved.tar'
        run('image', 'save', '--output', str(saved), image)
        with saved.open('rb') as stream:
            saved_hash = 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()
        archive_config(saved, image, saved_hash, expected_config)


def available_memory_mib():
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD),
                        ('total_phys', ctypes.c_ulonglong), ('avail_phys', ctypes.c_ulonglong),
                        ('total_page', ctypes.c_ulonglong), ('avail_page', ctypes.c_ulonglong),
                        ('total_virt', ctypes.c_ulonglong), ('avail_virt', ctypes.c_ulonglong),
                        ('avail_extended', ctypes.c_ulonglong)]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise ValueError('Không đọc được RAM khả dụng.')
        return status.avail_phys // (1024 * 1024)
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) // 1024
    raise ValueError('Không đọc được RAM khả dụng.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image', default=IMAGE, help='Image local đã build cùng digest')
    p.add_argument('--archive', type=Path, help='Archive đã scan; file tuyệt đối ngoài repo')
    p.add_argument('--archive-sha256', help='SHA-256 archive đã scan, gồm tiền tố sha256:')
    p.add_argument('--config-sha256', help='SHA-256 config image đã scan, gồm tiền tố sha256:')
    p.add_argument('--expected-commit', help='HEAD đầy đủ chứa cấu hình frontend cần thử')
    a = p.parse_args()
    if a.archive:
        if not re.fullmatch(r'[0-9a-f]{40}', a.expected_commit or ''):
            raise ValueError('Cần commit đầy đủ đã review.')
        result = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--verify', 'HEAD^{commit}'],
                                capture_output=True, text=True, timeout=15, check=True)
        if result.stdout.strip() != a.expected_commit:
            raise ValueError('HEAD khác commit đã review.')
        tracked = subprocess.run(['git', '-C', str(ROOT), 'show', a.expected_commit + ':gitops/apps/frontend/dev/nginx.conf'],
                                 capture_output=True, timeout=15, check=True).stdout
        if (ROOT / 'gitops/apps/frontend/dev/nginx.conf').read_bytes() != tracked:
            raise ValueError('Nginx config local không khớp commit đã review.')
        if available_memory_mib() < 768:
            raise ValueError('RAM khả dụng dưới 768 MiB; chưa chạy container thử.')
        ensure_archive_image(a.archive, a.image, a.archive_sha256, a.config_sha256)
        if available_memory_mib() < 768:
            raise ValueError('RAM khả dụng dưới 768 MiB sau khi nạp image; chưa chạy container thử.')
    elif run('image', 'inspect', a.image, '--format', '{{.Id}}') != EXPECTED:
        raise ValueError('Image local không khớp digest đã review.')
    suffix = uuid.uuid4().hex[:12]
    network, frontend, backend = (f'nt548-fe-test-{suffix}', f'nt548-fe-{suffix}', f'nt548-backend-{suffix}')
    with tempfile.TemporaryDirectory(prefix='nt548-fe-smoke-') as temp:
        mock = Path(temp) / 'nginx.conf'
        mock.write_text('pid /tmp/nginx.pid; events {} http { client_body_temp_path /tmp/client; proxy_temp_path /tmp/proxy; fastcgi_temp_path /tmp/fastcgi; uwsgi_temp_path /tmp/uwsgi; scgi_temp_path /tmp/scgi; access_log off; server { listen 8000; location = /ask { default_type application/json; return 200 "{\\"status\\":\\"MOCK_BACKEND_OK\\"}"; } } }', encoding='utf-8')
        config = ROOT / 'gitops/apps/frontend/dev/nginx.conf'
        base = ['--read-only', '--user', '101:101', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                '--memory', '96m', '--pids-limit', '64',
                '--tmpfs', '/tmp:rw,uid=101,gid=101', '--entrypoint', 'nginx']
        try:
            run('network', 'create', network)
            run('run', '-d', '--name', backend, '--network', network, '--network-alias', 'rag-api.rag-dev.svc.cluster.local',
                '--mount', f'type=bind,source={mock},target=/config/nginx.conf,readonly', *base,
                a.image, '-c', '/config/nginx.conf', '-g', 'daemon off;')
            run('run', '-d', '--name', frontend, '--network', network, '--network-alias', 'rag-frontend.rag-dev.svc.cluster.local', '-p', '127.0.0.1::8080',
                '--mount', f'type=bind,source={config},target=/config/nginx.conf,readonly', *base,
                a.image, '-c', '/config/nginx.conf', '-g', 'daemon off;')
            port = run('port', frontend, '8080/tcp').rsplit(':', 1)[-1]
            url = 'http://127.0.0.1:' + port
            for attempt in range(30):
                try:
                    with urllib.request.urlopen(url + '/healthz', timeout=2) as response:
                        if response.read() == b'ok':
                            break
                except OSError:
                    time.sleep(0.5)
            else:
                raise ValueError('Frontend không ready trong container local.')
            with urllib.request.urlopen(url + '/', timeout=5) as response:
                if b'<html' not in response.read().lower():
                    raise ValueError('Frontend không trả HTML.')
            req = urllib.request.Request(url + '/api/ask', data=b'{}', headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=5) as response:
                if json.load(response) != {'status': 'MOCK_BACKEND_OK'}:
                    raise ValueError('Proxy không chuyển đúng đường dẫn /ask.')
            # Chạy đúng BusyBox wget và DNS Service giả như smoke trong Kubernetes.
            result = run('exec', frontend, 'wget', '-qO-', '-T', '10', '--header=Content-Type: application/json',
                         '--post-data={"question":"fixture"}', 'http://rag-frontend.rag-dev.svc.cluster.local:8080/api/ask')
            if json.loads(result) != {'status': 'MOCK_BACKEND_OK'}:
                raise ValueError('BusyBox wget không gọi được proxy qua DNS fixture.')
            print(json.dumps({'status': 'FRONTEND_LOCAL_SMOKE_OK', 'backend': 'mock', 'cloud_changed': False, 'bedrock_called': False}))
        finally:
            for name in (frontend, backend):
                subprocess.run(['docker', 'rm', '-f', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(['docker', 'network', 'rm', network], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
