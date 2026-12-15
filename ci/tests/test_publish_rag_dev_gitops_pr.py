"""Kiểm GitHub giả: không tạo branch/PR thật hoặc gọi cloud."""
import copy
import importlib.util
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('rag_gitops_pr', ROOT / 'ci/publish-rag-dev-gitops-pr.py')
pub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pub)


class FakeApi:
    def __init__(self, plan, before, after):
        self.plan, self.before, self.after = plan, before, after
        self.calls = []
        self.existing = False
        self.main_changed = False
        self.fork_private = True
        self.corrupt_blob = False

    def request(self, method, path, body=None, allow_404=False):
        self.calls.append((method, path, body))
        if path == pub.FORK:
            return {'full_name': pub.FORK_NAME, 'private': self.fork_private, 'fork': True, 'parent': {'full_name': pub.UPSTREAM_NAME}}
        if path.endswith('/git/ref/heads/main'):
            return {'object': {'sha': '0' * 40 if self.main_changed else self.plan['main_commit']}}
        if '/git/ref/heads/codex/' in path:
            return {'ref': 'existing'} if self.existing else None
        if '/git/commits/' in path and method == 'GET':
            return {'sha': self.plan['main_commit'], 'tree': {'sha': '1' * 40}}
        if '/contents/' in path:
            name = path.split('/contents/', 1)[1].split('?')[0]
            return {'path': name, 'type': 'file', 'sha': pub.blob_sha(self.before[name])}
        if path.endswith('/git/blobs'):
            return {'sha': 'f' * 40 if self.corrupt_blob else pub.blob_sha(body['content'])}
        if path.endswith('/git/trees'):
            return {'sha': '2' * 40}
        if path.endswith('/git/commits') and method == 'POST':
            return {'sha': '3' * 40}
        if path.endswith('/git/refs'):
            return {'ref': body['ref'], 'object': {'sha': body['sha']}}
        if path.endswith('/pulls'):
            return {'number': 123, 'html_url': 'https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/pull/123',
                    'head': {'sha': '3' * 40, 'repo': {'full_name': pub.FORK_NAME}}, 'base': {'ref': 'main', 'repo': {'full_name': pub.UPSTREAM_NAME}}, 'draft': True}
        raise AssertionError(path)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.before = {p: 'before:' + p for p in pub.planner.FILES}
        self.after = {p: 'after:' + p for p in pub.planner.FILES}
        self.plan = {'schema_version': 1, 'status': 'RAG_DEV_GITOPS_CHANGE_PLANNED', 'changed': True,
                     'build': 36, 'main_commit': 'a' * 40, 'candidate': 'b' * 40,
                     'image': pub.planner.proof.jenkins.REPOSITORY + '@sha256:' + 'c' * 64,
                     'diff_sha256': 'd' * 64, 'git_changed': False, 'pr_created': False,
                     'deployed': False, 'bedrock_called': False,
                     'changes': {p: {'before_sha256': hashlib.sha256(self.before[p].encode()).hexdigest(),
                                     'after_sha256': hashlib.sha256(self.after[p].encode()).hexdigest()}
                                 for p in pub.planner.FILES}}
        self.sha = pub.planner.plan_sha(self.plan)
        self.api = FakeApi(self.plan, self.before, self.after)

    def open(self, sha=None):
        return pub.open_pr(self.api, self.api, self.plan, sha or self.sha, self.before, self.after)

    def test_success_creates_only_draft_branch_pr_without_main_write(self):
        result = self.open()
        self.assertEqual(result['status'], 'RAG_DEV_GITOPS_PR_CREATED')
        self.assertFalse(result['merged'] or result['deployed'])
        posts = [(p, b) for method, p, b in self.api.calls if method == 'POST']
        refs = [b for p, b in posts if p.endswith('/git/refs')]
        self.assertEqual(len(refs), 1)
        self.assertTrue(refs[0]['ref'].startswith('refs/heads/codex/'))
        trees = [b for p, b in posts if p.endswith('/git/trees')]
        self.assertEqual({x['path'] for x in trees[0]['tree']}, set(pub.planner.FILES))
        self.assertEqual(trees[0]['base_tree'], '1' * 40)
        self.assertEqual(sum(1 for method,p,_ in self.api.calls if method == 'GET' and p.endswith('/git/ref/heads/main')), 3)
        self.assertTrue([b for p,b in posts if p.endswith('/pulls')][0]['draft'])
        self.assertTrue(all(p.startswith(pub.FORK + '/') or p == pub.UPSTREAM + '/pulls' for p, _ in posts))
        self.assertTrue([b for p,b in posts if p.endswith('/pulls')][0]['head'].startswith(pub.FORK_OWNER + ':'))

    def test_wrong_plan_or_file_stops_before_any_api(self):
        for change in ('sha', 'file', 'extra'):
            self.setUp()
            if change == 'file': self.after[pub.planner.FILES[0]] += '!'
            if change == 'extra': self.plan['changes']['other'] = {}
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.open('0' * 64 if change == 'sha' else None)
            self.assertEqual(self.api.calls, [])

    def test_existing_branch_or_moved_main_never_posts(self):
        for change in ('existing', 'main_changed'):
            self.setUp()
            setattr(self.api, change, True)
            with self.subTest(change=change), self.assertRaises(ValueError): self.open()
            self.assertFalse(any(method == 'POST' for method, _, _ in self.api.calls))

    def test_wrong_fork_stops_before_writing(self):
        self.api.fork_private = False
        with self.assertRaisesRegex(ValueError, 'Fork private'): self.open()
        self.assertFalse(any(method == 'POST' for method, _, _ in self.api.calls))

    def test_wrong_blob_stops_before_tree_ref_or_pr(self):
        self.api.corrupt_blob = True
        with self.assertRaises(ValueError): self.open()
        self.assertFalse(any(p.endswith('/git/trees') or p.endswith('/git/refs') or p.endswith('/pulls')
                             for method, p, _ in self.api.calls if method == 'POST'))

    def test_credentials_are_separate_and_noninteractive_missing_fails(self):
        with patch.dict(pub.os.environ, {}, clear=True), patch.object(pub.sys.stdin, 'isatty', return_value=False):
            with self.assertRaises(ValueError): pub.credentials()
        with patch.dict(pub.os.environ, {'NT548_GITHUB_FORK_TOKEN': 'same', 'NT548_GITHUB_PR_TOKEN': 'same'}, clear=True):
            with self.assertRaises(ValueError): pub.credentials()
        with patch.dict(pub.os.environ, {'NT548_GITHUB_FORK_TOKEN': 'fork', 'NT548_GITHUB_PR_TOKEN': 'upstream'}, clear=True):
            self.assertEqual(pub.credentials(), ('fork', 'upstream'))

    def test_upstream_client_refuses_any_git_write(self):
        api = pub.GitHub('fixture-token', pub.UPSTREAM)
        with self.assertRaisesRegex(ValueError, 'Phương thức'):
            api.request('POST', pub.UPSTREAM + '/git/refs', {'ref': 'refs/heads/main'})

    def test_redirect_is_not_followed(self):
        self.assertIsNone(pub.NoRedirect().redirect_request(None, None, 302, 'redirect', {}, 'https://elsewhere.invalid'))


if __name__ == '__main__':
    unittest.main()
