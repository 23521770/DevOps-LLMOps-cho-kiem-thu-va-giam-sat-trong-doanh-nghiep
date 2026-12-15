#!/usr/bin/env python3
"""Plan/Apply tạo PR GitOps RAG dev; không merge hoặc Sync."""
import argparse
import getpass
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('rag_dev_plan', ROOT / 'ci/plan-rag-dev-gitops.py')
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)
API = 'https://api.github.com'
UPSTREAM = '/repos/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep'
FORK = '/repos/phandinhphuc1234/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep'
UPSTREAM_NAME = UPSTREAM.removeprefix('/repos/')
FORK_NAME = FORK.removeprefix('/repos/')
FORK_OWNER = 'phandinhphuc1234'
MAX_RESPONSE = 4 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def blob_sha(data):
    raw = data.encode('utf-8')
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHub:
    def __init__(self, token, repository):
        require(isinstance(token, str) and 0 < len(token) <= 4096 and
                '\n' not in token and '\r' not in token, 'Thiếu token GitHub hợp lệ.')
        require(repository in (UPSTREAM, FORK), 'Sai repository GitHub.')
        self.token = token
        self.repository = repository
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, method, path, body=None, allow_404=False):
        require((path == self.repository or path.startswith(self.repository + '/')) and '\n' not in path and '\r' not in path,
                'Sai đường dẫn GitHub.')
        require(method == 'GET' or (method == 'POST' and
                (self.repository == FORK and path.startswith(FORK + '/git/') or
                 self.repository == UPSTREAM and path == UPSTREAM + '/pulls')),
                'Phương thức ngoài quyền của runner.')
        data = None if body is None else json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode()
        request = urllib.request.Request(API + path, data=data, method=method, headers={
            'Accept': 'application/vnd.github+json',
            'Authorization': 'Bearer ' + self.token,
            'X-GitHub-Api-Version': '2022-11-28',
            'Content-Type': 'application/json',
            'User-Agent': 'nt548-rag-gitops-promotion'})
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read(MAX_RESPONSE + 1)
        except urllib.error.HTTPError as error:
            if error.code == 404 and allow_404:
                return None
            raise ValueError('GitHub từ chối yêu cầu HTTP ' + str(error.code) + '; đối soát branch/PR trước khi chạy lại.') from None
        require(len(raw) <= MAX_RESPONSE, 'Phản hồi GitHub quá lớn.')
        return json.loads(raw)


def check_plan(plan, expected):
    require(isinstance(expected, str) and re.fullmatch(r'[a-f0-9]{64}', expected)
            and planner.plan_sha(plan) == expected, 'Plan SHA không khớp Plan hiện tại.')
    require(plan.get('schema_version') == 1 and plan.get('status') == 'RAG_DEV_GITOPS_CHANGE_PLANNED'
            and plan.get('changed') is True and plan.get('git_changed') is False
            and plan.get('pr_created') is False and plan.get('deployed') is False
            and plan.get('bedrock_called') is False, 'Plan chưa cho phép tạo PR.')
    require(type(plan.get('build')) is int and 1 <= plan['build'] <= 999999999
            and re.fullmatch(r'[a-f0-9]{40}', plan.get('main_commit', ''))
            and re.fullmatch(r'[a-f0-9]{40}', plan.get('candidate', ''))
            and re.fullmatch(r'[a-f0-9]{64}', plan.get('diff_sha256', '')),
            'Danh tính Plan sai.')
    require(isinstance(plan.get('changes'), dict) and set(plan['changes']) == set(planner.FILES),
            'PR chỉ được thay đúng ba file đã định.')
    return 'codex/rag-dev-b' + str(plan['build']) + '-' + plan['candidate'][:12]


def open_pr(upstream, fork, plan, expected, before, after):
    branch = check_plan(plan, expected)
    require(set(before) == set(after) == set(planner.FILES), 'Sai danh sách file.')
    for path in planner.FILES:
        before_hash = hashlib.sha256(before[path].encode()).hexdigest()
        after_hash = hashlib.sha256(after[path].encode()).hexdigest()
        require(plan['changes'][path] == {'before_sha256': before_hash, 'after_sha256': after_hash},
                'Nội dung file đã đổi sau Plan.')
    fork_info = fork.request('GET', FORK)
    require(fork_info.get('full_name') == FORK_NAME and fork_info.get('private') is True
            and fork_info.get('fork') is True and fork_info.get('parent', {}).get('full_name') == UPSTREAM_NAME,
            'Fork private không đúng repo gốc.')
    main_ref = UPSTREAM + '/git/ref/heads/main'
    def check_main():
        live = upstream.request('GET', main_ref)
        require(live.get('object', {}).get('sha') == plan['main_commit'], 'Main đã thay đổi; lập Plan mới.')
    check_main()
    ref_path = FORK + '/git/ref/heads/' + branch
    require(fork.request('GET', ref_path, allow_404=True) is None,
            'Branch fork đã tồn tại; đối soát PR và commit, không ghi đè.')
    commit = upstream.request('GET', UPSTREAM + '/git/commits/' + plan['main_commit'])
    tree = commit.get('tree', {}).get('sha')
    require(re.fullmatch(r'[a-f0-9]{40}', tree or '') is not None, 'Không đọc được tree main.')
    fork_base = fork.request('GET', FORK + '/git/commits/' + plan['main_commit'])
    require(fork_base.get('sha') == plan['main_commit'] and fork_base.get('tree', {}).get('sha') == tree,
            'Fork chưa có commit main đúng; cần đồng bộ fork trước.')
    for path in planner.FILES:
        encoded = urllib.parse.quote(path, safe='/')
        result = upstream.request('GET', UPSTREAM + '/contents/' + encoded + '?ref=' + plan['main_commit'])
        require(result.get('type') == 'file' and result.get('path') == path
                and result.get('sha') == blob_sha(before[path]), 'File main khác Plan.')
    entries = []
    for path in planner.FILES:
        expected_sha = blob_sha(after[path])
        blob = fork.request('POST', FORK + '/git/blobs', {'content': after[path], 'encoding': 'utf-8'})
        require(blob.get('sha') == expected_sha, 'GitHub blob khác Plan.')
        entries.append({'path': path, 'mode': '100644', 'type': 'blob', 'sha': expected_sha})
    result = fork.request('POST', FORK + '/git/trees', {'base_tree': tree, 'tree': entries})
    tree_sha = result.get('sha')
    require(isinstance(tree_sha, str) and re.fullmatch(r'[a-f0-9]{40}', tree_sha), 'Sai tree mới.')
    result = fork.request('POST', FORK + '/git/commits', {
        'message': 'Promote RAG candidate to dev GitOps', 'tree': tree_sha, 'parents': [plan['main_commit']]})
    commit_sha = result.get('sha')
    require(isinstance(commit_sha, str) and re.fullmatch(r'[a-f0-9]{40}', commit_sha), 'Sai commit mới.')
    check_main()
    created = fork.request('POST', FORK + '/git/refs', {'ref': 'refs/heads/' + branch, 'sha': commit_sha})
    require(created.get('ref') == 'refs/heads/' + branch
            and created.get('object', {}).get('sha') == commit_sha, 'Branch tạo ra không khớp Plan.')
    check_main()
    body = ('Candidate đã qua Jenkins và kiểm evidence ECR/scan/KB.\n\n'
            'Jenkins build: ' + str(plan['build']) + '\nCommit nguồn: ' + plan['candidate'] +
            '\nImage: ' + plan['image'] + '\nPlan SHA-256: ' + expected +
            '\n\nPR chỉ cập nhật GitOps dev và pin guard; chưa Sync, kiểm runtime hoặc quality release.')
    pr = upstream.request('POST', UPSTREAM + '/pulls', {'title': 'Promote RAG candidate to dev',
        'head': FORK_OWNER + ':' + branch, 'base': 'main', 'body': body, 'draft': True})
    number, url = pr.get('number'), pr.get('html_url')
    expected_prefix = 'https://github.com/' + UPSTREAM_NAME + '/pull/'
    require(type(number) is int and number > 0 and url == expected_prefix + str(number)
            and pr.get('head', {}).get('sha') == commit_sha
            and pr.get('head', {}).get('repo', {}).get('full_name') == FORK_NAME
            and pr.get('base', {}).get('ref') == 'main'
            and pr.get('base', {}).get('repo', {}).get('full_name') == UPSTREAM_NAME
            and pr.get('draft') is True,
            'PR chưa xác nhận đúng; đối soát branch/PR trước khi chạy lại.')
    return {'status': 'RAG_DEV_GITOPS_PR_CREATED', 'pr': url, 'branch': branch, 'fork': FORK_NAME,
            'commit': commit_sha, 'plan_sha256': expected, 'merged': False, 'deployed': False}


def credentials():
    fork_token = os.environ.get('NT548_GITHUB_FORK_TOKEN', '')
    pr_token = os.environ.get('NT548_GITHUB_PR_TOKEN', '')
    if (not fork_token or not pr_token) and sys.stdin.isatty():
        if not fork_token:
            fork_token = getpass.getpass('Token ghi fork (không hiện): ')
        if not pr_token:
            pr_token = getpass.getpass('Token mở PR repo gốc (không hiện): ')
    require(fork_token and pr_token and not hmac.compare_digest(fork_token, pr_token),
            'Cần hai token tách biệt cho fork và quyền PR trên repo gốc.')
    return fork_token, pr_token


def main():
    parser = planner.parser_for_cli()
    parser.description = __doc__
    parser.add_argument('--action', choices=('plan', 'apply'), required=True)
    parser.add_argument('--plan-sha')
    args = parser.parse_args()
    try:
        plan, diff, before, after = planner.build_plan(args)
        sha = planner.plan_sha(plan)
        if args.action == 'plan':
            result = {'plan': plan, 'plan_sha256': sha, 'diff': diff}
        else:
            check_plan(plan, args.plan_sha)
            fork_token, pr_token = credentials()
            result = open_pr(GitHub(pr_token, UPSTREAM), GitHub(fork_token, FORK),
                             plan, args.plan_sha, before, after)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'RAG_DEV_GITOPS_PR_ERROR', 'error': message,
                          'note': 'Nếu Apply bị gián đoạn, đối soát branch/PR trước khi chạy lại.'},
                         ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
