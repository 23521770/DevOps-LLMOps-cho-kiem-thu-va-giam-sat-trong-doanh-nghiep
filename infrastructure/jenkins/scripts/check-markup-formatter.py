#!/usr/bin/env python3
"""Đọc lựa chọn Markup Formatter của Jenkins qua SSH/TLS; không sửa cấu hình."""

import argparse
import base64
import html.parser
import ipaddress
import json
import os
import pathlib
import socket
import ssl
import stat
import subprocess
import time
import urllib.error
import urllib.request


class MarkupParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.label = False
        self.want_select = False
        self.in_select = False
        self.in_option = False
        self.selected = False
        self.text = ''
        self.results = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div' and 'jenkins-form-label' in attrs.get('class', '').split():
            self.label = True
        elif tag == 'select' and self.want_select:
            self.in_select = True
            self.want_select = False
        elif tag == 'option' and self.in_select:
            self.in_option = True
            self.selected = 'selected' in attrs
            self.text = ''

    def handle_data(self, data):
        if self.label and data.strip() == 'Markup Formatter':
            self.want_select = True
        if self.in_option:
            self.text += data

    def handle_endtag(self, tag):
        if tag == 'div' and self.label:
            self.label = False
        elif tag == 'option' and self.in_option:
            if self.selected:
                self.results.append(self.text.strip())
            self.in_option = False
        elif tag == 'select' and self.in_select:
            self.in_select = False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_password(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('File password phải thuộc user hiện tại và chỉ owner được truy cập')
        password = stream.read(4097).rstrip(b'\r\n')
    if not password or len(password) > 4096:
        raise ValueError('File password rỗng hoặc quá lớn')
    return password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control-ip', required=True)
    parser.add_argument('--host-alias', required=True)
    parser.add_argument('--known-hosts', type=pathlib.Path, required=True)
    parser.add_argument('--ssh-key', type=pathlib.Path, required=True)
    parser.add_argument('--cert', type=pathlib.Path, required=True)
    parser.add_argument('--password-file', type=pathlib.Path, required=True)
    args = parser.parse_args()
    ipaddress.IPv4Address(args.control_ip)
    ipaddress.IPv4Address(args.host_alias)
    for path in (args.known_hosts, args.ssh_key, args.cert, args.password_file):
        if path.is_symlink() or not path.is_file():
            raise ValueError('Đầu vào phải là file thường, không symlink')
    password = read_password(args.password_file)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    ssh = ['ssh', '-F', '/dev/null', '-N', '-o', 'BatchMode=yes', '-o', 'ExitOnForwardFailure=yes',
           '-o', 'StrictHostKeyChecking=yes', '-o', 'HostKeyAlgorithms=ssh-ed25519',
           '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'UserKnownHostsFile=' + str(args.known_hosts),
           '-o', 'HostKeyAlias=' + args.host_alias, '-o', 'ConnectTimeout=15', '-i', str(args.ssh_key),
           '-L', f'127.0.0.1:{port}:10.50.0.15:32080', 'ubuntu@' + args.control_ip]
    process = subprocess.Popen(ssh, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if process.poll() is not None:
                raise ValueError('SSH tunnel không khởi động được')
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=.5):
                    break
            except OSError:
                time.sleep(.2)
        else:
            raise ValueError('SSH tunnel chưa sẵn sàng')
        auth = base64.b64encode(b'admin:' + password).decode('ascii')
        context = ssl.create_default_context(cafile=str(args.cert))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                             urllib.request.HTTPSHandler(context=context), NoRedirect())
        request = urllib.request.Request(f'https://localhost:{port}/manage/configureSecurity/',
                                         headers={'Authorization': 'Basic ' + auth})
        with opener.open(request, timeout=20) as response:
            body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError('Trang cấu hình quá lớn')
        formatter = MarkupParser()
        formatter.feed(body.decode('utf-8'))
        if len(formatter.results) != 1 or formatter.results[0] not in ('Plain text', 'Safe HTML'):
            raise ValueError('Không xác định duy nhất lựa chọn Markup Formatter')
        print(json.dumps({'status': 'MARKUP_FORMATTER_VERIFIED', 'selected': formatter.results[0],
                          'cve_waived': False, 'jenkins_changed': False}))
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, UnicodeError, urllib.error.URLError) as exc:
        raise SystemExit('[FAIL] Không xác minh được formatter: ' + type(exc).__name__) from exc
