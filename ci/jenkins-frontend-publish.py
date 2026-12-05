#!/usr/bin/env python3
"""Nối Plan/Apply/Verify frontend với build Jenkins; không triển khai Kubernetes."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SPEC = importlib.util.spec_from_file_location('jenkins_frontend_publisher', HERE / 'publish-frontend-ecr.py')
PUBLISH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PUBLISH)
require = PUBLISH.require
REPOS = ('https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git',
         'git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git')
AGENT = Path('/var/lib/jenkins-agent')
RUN = re.compile(r'/var/lib/jenkins-agent/frontend-image-reviews/run-[A-Za-z0-9_-]+')
RECEIPT = re.compile(r'/var/lib/jenkins-agent/frontend-publish-source-jenkins-[A-Za-z0-9_-]+/publish-plan.json')


def context():
    require(os.geteuid() != 0 and os.environ.get('JOB_NAME') == 'ci-root-tests', 'Cần user thường của job ci-root-tests.')
    require(not any(os.environ.get(k) for k in ('CHANGE_ID', 'CHANGE_URL', 'TAG_NAME'))
            and os.environ.get('BRANCH_NAME', 'main') == 'main'
            and os.environ.get('CI_SOURCE_BRANCH') in ('main', 'origin/main'), 'Chỉ publish trusted main, không PR/tag.')
    build = os.environ.get('BUILD_NUMBER', '')
    commit = os.environ.get('CI_SOURCE_COMMIT', '')
    require(re.fullmatch(r'[1-9][0-9]{0,8}', build) and re.fullmatch(r'[a-f0-9]{40}', commit), 'Sai build/commit Jenkins.')
    workspace = os.environ.get('WORKSPACE', '')
    require(workspace and Path(workspace).is_absolute() and not Path(workspace).is_symlink()
            and Path(workspace).resolve() == ROOT
            and os.environ.get('CI_SOURCE_URL') in REPOS, 'Sai checkout hoặc repository Jenkins.')
    require(PUBLISH.PLAN.git(ROOT, 'remote', 'get-url', 'origin')[1] in REPOS, 'Sai origin.')
    PUBLISH.PLAN.source_proof(ROOT, commit, commit)
    return {'job': 'ci-root-tests', 'build': build, 'commit': commit}


def paths(ctx, create=False):
    directory = ROOT / '.ci-frontend-publication'
    if create and not directory.exists() and not directory.is_symlink():
        directory.mkdir(mode=0o700)
    PUBLISH.private(directory, directory=True)
    prefix = directory / ('build-' + ctx['build'])
    return {name: Path(str(prefix) + suffix) for name, suffix in (
        ('build', '-result.json'), ('state', '-plan.json'), ('result', '-publication.json'))}


def read_json(path):
    PUBLISH.private(path)
    require(path.stat().st_size <= 64 * 1024, 'Metadata build quá lớn.')
    return PUBLISH.OCI.unique_json(path.read_bytes())


def write_json(path, data):
    PUBLISH.private(path.parent, directory=True)
    if path.exists() or path.is_symlink():
        PUBLISH.private(path)
    fd, temporary = tempfile.mkstemp(prefix='.publication-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(PUBLISH.canonical(data) + b'\n')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def review_text(state):
    return ('Jenkins {job} #{build}\nCommit: {commit}\n'
            'Repository: {repository}\nTag: {tag}\nDigest: {registry_digest}\nPlan SHA-256: {plan_sha256}\n'
            'Các stage test/scan trước đã đạt; đây chưa phải kết quả cuối của job.\n'
            'Chỉ publish candidate ECR, không deploy/đổi ConfigMap/Secret/gọi Bedrock.\n'
            'Apply kiểm lại source, artifact, scan và hạn Plan hai giờ; Abort/timeout không push.'
            ).format(**state['context'], **state)


def prepare():
    ctx = context()
    local = paths(ctx, create=True)
    require(not any(local[key].exists() or local[key].is_symlink() for key in ('state', 'build')),
            'Build đã có Plan; đối soát receipt, không tạo lại hoặc replay mù.')
    raw = os.environ.get('CI_FRONTEND_BUILD_RESULT', '')
    require(0 < len(raw.encode()) <= 64 * 1024, 'Thiếu metadata build từ controller Jenkins.')
    build = PUBLISH.OCI.unique_json(raw.encode())
    require(build.get('status') == 'PASS' and build.get('scope') == 'frontend_build_scan_only'
            and build.get('source_commit') == ctx['commit'] and build.get('high_critical') == 0,
            'Build/scan chưa PASS hoặc khác commit.')
    run = build.get('artifacts', '')
    require(isinstance(run, str) and RUN.fullmatch(run), 'Sai namespace artifact frontend.')
    oci = PUBLISH.OCI.prepare(Path(run), AGENT / 'frontend-image-reviews', ctx['commit'])
    directory = Path(tempfile.mkdtemp(prefix='frontend-publish-source-jenkins-', dir=AGENT))
    receipt = directory / 'publish-plan.json'
    inputs = {'repo': str(ROOT), 'run_dir': run, 'oci_dir': oci['candidate_dir'],
              'candidate': ctx['commit'], 'main': ctx['commit']}
    result = PUBLISH.prepare(PUBLISH.PLAN.session_from_instance_role(), inputs, receipt)
    state = {'schema_version': 1, 'context': ctx, 'receipt': str(receipt),
             'plan_sha256': result['plan_sha256'], 'tag': result['tag'],
             'registry_digest': result['registry_digest'], 'repository': PUBLISH.PLAN.URI,
             'pushed': False, 'jenkins_job_success_verified': False}
    write_json(local['build'], build)
    write_json(local['state'], state)
    return state


def execute(action, expected):
    ctx = context()
    local = paths(ctx)
    state = read_json(local['state'])
    require(re.fullmatch(r'[a-f0-9]{64}', expected or '')
            and state.get('schema_version') == 1 and state.get('context') == ctx
            and state.get('plan_sha256') == expected and RECEIPT.fullmatch(state.get('receipt', '')),
            'Plan khác bản được duyệt trong Jenkins hoặc khác build.')
    receipt = Path(state['receipt'])
    PUBLISH.private(receipt.parent, directory=True)
    saved = PUBLISH.read_receipt(receipt, expected)
    inputs = saved['plan']['inputs']
    require(inputs['repo'] == str(ROOT) and inputs['candidate'] == inputs['main'] == ctx['commit'],
            'Receipt không thuộc checkout/commit hiện tại.')
    result = PUBLISH.execute(PUBLISH.PLAN.session_from_instance_role(), receipt, expected, action)
    require(result['registry_digest'] == state['registry_digest'] and result['tag'] == state['tag'],
            'Registry khác candidate trong Plan.')
    result = dict(result, context=ctx, receipt=str(receipt), plan_sha256=expected)
    write_json(local['result'], result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), required=True)
    parser.add_argument('--plan-sha')
    parser.add_argument('--output', choices=('json', 'review'), default='json')
    args = parser.parse_args()
    previous = os.umask(0o077)
    try:
        require(args.output != 'review' or args.action == 'plan', 'Review chỉ dùng cho Plan.')
        result = prepare() if args.action == 'plan' else execute(args.action, args.plan_sha)
        if args.output == 'review':
            # Một stdout gắn review và SHA để controller giữ nguyên tới bước input.
            print(result['plan_sha256'] + '\n' + review_text(result))
        else:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'JENKINS_FRONTEND_PUBLICATION_ERROR', 'error': message}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        os.umask(previous)


if __name__ == '__main__':
    sys.exit(main())
