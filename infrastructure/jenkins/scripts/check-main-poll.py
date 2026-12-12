#!/usr/bin/env python3
"""Plan/Verify chỉ đọc cho Jenkins SCM polling main; không chạy hoặc sửa job."""
import argparse
import contextlib
import ipaddress
import json
import os
import pathlib
import re
import socket
import ssl
import stat
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

JOB = 'ci-root-tests'
SCHEDULE = 'H/5 * * * *'
SHA = re.compile(r'[0-9a-f]{40}')
TRIGGER = 'hudson.triggers.SCMTrigger'
CAUSE = 'hudson.triggers.SCMTrigger$SCMTriggerCause'


def job_state(xml_bytes):
    root = ET.fromstring(xml_bytes)
    definition = root.find('definition')
    if root.tag != 'flow-definition' or definition is None or definition.get('class') != 'org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition':
        raise ValueError('Job không phải Pipeline từ SCM dự kiến')
    if root.findtext('disabled') != 'false' or definition.findtext('scriptPath') != 'Jenkinsfile':
        raise ValueError('Job disabled hoặc sai script path')
    branches = [e.text for e in definition.findall('./scm/branches/hudson.plugins.git.BranchSpec/name')]
    if branches != ['*/main']:
        raise ValueError('Job không chỉ trỏ main')
    scm = definition.find('scm')
    remotes = scm.findall('./userRemoteConfigs/hudson.plugins.git.UserRemoteConfig') if scm is not None else []
    if len(remotes) != 1 or remotes[0].findtext('url') != 'https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git' or remotes[0].findtext('credentialsId') != 'nt548-github-readonly':
        raise ValueError('SCM URL hoặc credential ID không khớp')
    properties = root.find('properties')
    props = [] if properties is None else [x for x in properties if x.tag.endswith('PipelineTriggersJobProperty')]
    if len(props) > 1:
        raise ValueError('Trigger property trùng')
    trigger_list = props[0].find('triggers') if props else None
    triggers = list(trigger_list) if trigger_list is not None else []
    if any(x.tag != TRIGGER for x in triggers) or len(triggers) > 1:
        raise ValueError('Có trigger khác; cần review thủ công')
    return {'branch': 'main', 'poll_schedule': triggers[0].findtext('spec') if triggers else None}


def build_state(build):
    revisions, causes = [], []
    for action in build.get('actions', []):
        if not isinstance(action, dict):
            continue
        revision = action.get('lastBuiltRevision')
        if isinstance(revision, dict) and revision.get('SHA1'):
            revisions.append(revision['SHA1'])
        causes.extend(c.get('_class') for c in action.get('causes', []) if isinstance(c, dict))
    return {'number': build.get('number'), 'result': build.get('result'),
            'building': build.get('building'), 'revisions': sorted(set(revisions)),
            'poll_cause': CAUSE in causes}


def evaluate(action, job, build, expected=None):
    if action == 'plan':
        return {'status': 'MAIN_POLL_PLAN', 'job': JOB, 'branch': job['branch'],
                'current_schedule': job['poll_schedule'], 'desired_schedule': SCHEDULE,
                'last_build': build, 'changed': False, 'github_status_verified': False}
    if not expected or not SHA.fullmatch(expected):
        raise ValueError('Verify cần --expected-commit là SHA-1 đầy đủ')
    if job['poll_schedule'] != SCHEDULE:
        raise ValueError('SCM polling chưa có lịch mong đợi')
    if build['building'] or build['result'] != 'SUCCESS' or build['revisions'] != [expected] or not build['poll_cause']:
        raise ValueError('Build mới nhất chưa chứng minh SCM polling thành công trên commit mong đợi')
    return {'status': 'MAIN_POLL_VERIFIED', 'job': JOB, 'branch': 'main', 'schedule': SCHEDULE,
            'build': build['number'], 'commit': expected, 'poll_cause': True,
            'github_status_verified': False, 'pr_ci_verified': False}


@contextlib.contextmanager
def tunnel(host, known_hosts, alias):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    cmd = ['ssh', '-F', '/dev/null', '-N', '-o', 'BatchMode=yes', '-o', 'ExitOnForwardFailure=yes',
           '-o', 'StrictHostKeyChecking=yes', '-o', 'HostKeyAlgorithms=ssh-ed25519',
           '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'ConnectTimeout=15',
           '-o', 'HostKeyAlias=' + alias, '-o', 'UserKnownHostsFile=' + str(known_hosts),
           '-L', f'127.0.0.1:{port}:10.50.0.15:32080', 'ubuntu@' + host]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if p.poll() is not None:
                raise RuntimeError('SSH tunnel không thành công')
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=.5):
                    break
            except OSError:
                time.sleep(.2)
        else:
            raise RuntimeError('SSH tunnel chưa sẵn sàng')
        yield port
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=5)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Từ chối HTTP redirect để bảo vệ Jenkins credential')


def validate_password_file(path):
    if path.is_symlink() or not path.is_file() or any((d / '.git').exists() for d in path.resolve().parents):
        raise ValueError('Password file phải là file thường ngoài Git')
    st = path.stat()
    if st.st_uid != os.getuid() or not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
        raise ValueError('Password file phải thuộc user và có quyền riêng')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', required=True, choices=('plan', 'verify'))
    parser.add_argument('--host', required=True)
    parser.add_argument('--known-hosts', required=True, type=pathlib.Path)
    parser.add_argument('--host-key-alias', required=True)
    parser.add_argument('--ca-file', required=True, type=pathlib.Path)
    parser.add_argument('--password-file', required=True, type=pathlib.Path)
    parser.add_argument('--expected-commit')
    args = parser.parse_args()
    if ipaddress.ip_address(args.host).version != 4 or ipaddress.ip_address(args.host_key_alias).version != 4:
        raise ValueError('Host và alias cần IPv4')
    for path in (args.known_hosts, args.ca_file, args.password_file):
        if path.is_symlink() or not path.is_file():
            raise ValueError('File input không hợp lệ')
    validate_password_file(args.password_file)
    if args.action == 'verify' and (not args.expected_commit or not SHA.fullmatch(args.expected_commit)):
        raise ValueError('Verify cần --expected-commit hợp lệ')
    import base64
    auth = 'Basic ' + base64.b64encode(('admin:' + args.password_file.read_text().rstrip('\r\n')).encode()).decode()
    ctx = ssl.create_default_context(cafile=str(args.ca_file))
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    with tunnel(args.host, args.known_hosts, args.host_key_alias) as port:
        def get(path):
            req = urllib.request.Request(f'https://localhost:{port}' + path, headers={'Authorization': auth})
            with opener.open(req, timeout=25) as response:
                data = response.read(2_000_001)
                if len(data) > 2_000_000:
                    raise ValueError('Response Jenkins quá lớn')
                return data
        job = job_state(get('/job/ci-root-tests/config.xml'))
        data = json.loads(get('/job/ci-root-tests/lastBuild/api/json?tree=number,result,building,actions[lastBuiltRevision[SHA1],causes[_class]]'))
        print(json.dumps(evaluate(args.action, job, build_state(data), args.expected_commit), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ET.ParseError, urllib.error.URLError, subprocess.SubprocessError):
        raise SystemExit('[ERROR] Chưa xác nhận được polling; kiểm kết nối hoặc job, không in credential.')