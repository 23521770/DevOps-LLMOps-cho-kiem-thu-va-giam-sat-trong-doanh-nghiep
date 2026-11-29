"""Thử cấu hình frontend Kubernetes bằng hai container local, không gọi cloud."""
import argparse
import json
from pathlib import Path
import subprocess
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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image', default=IMAGE, help='Image local đã build cùng digest')
    a = p.parse_args()
    if run('image', 'inspect', a.image, '--format', '{{.Id}}') != EXPECTED:
        raise ValueError('Image local không khớp digest đã review.')
    suffix = uuid.uuid4().hex[:12]
    network, frontend, backend = (f'nt548-fe-test-{suffix}', f'nt548-fe-{suffix}', f'nt548-backend-{suffix}')
    with tempfile.TemporaryDirectory(prefix='nt548-fe-smoke-') as temp:
        mock = Path(temp) / 'nginx.conf'
        mock.write_text('pid /tmp/nginx.pid; events {} http { client_body_temp_path /tmp/client; proxy_temp_path /tmp/proxy; fastcgi_temp_path /tmp/fastcgi; uwsgi_temp_path /tmp/uwsgi; scgi_temp_path /tmp/scgi; access_log off; server { listen 8000; location = /ask { default_type application/json; return 200 "{\\"status\\":\\"MOCK_BACKEND_OK\\"}"; } } }', encoding='utf-8')
        config = ROOT / 'gitops/apps/frontend/dev/nginx.conf'
        base = ['--read-only', '--user', '101:101', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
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
