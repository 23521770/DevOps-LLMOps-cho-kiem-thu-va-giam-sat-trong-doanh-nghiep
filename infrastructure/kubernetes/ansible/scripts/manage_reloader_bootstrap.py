"""Bootstrap Project/Application Reloader dev; không Sync hoặc đọc giá trị Secret."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as common
import preview_reloader_chart as preview

SCRIPT = 'infrastructure/kubernetes/ansible/scripts/'
FILES = preview.SOURCES + tuple(SCRIPT + x for x in ('manage_reloader_bootstrap.py', 'preview_reloader_chart.py', 'preview_eso_chart.py', 'manage_ebs_csi_bootstrap.py')) + ('infrastructure/kubernetes/ansible/playbooks/88-bootstrap-reloader-dev.yml',)
CLUSTER_UID = 'c1c0d4ed-b339-4705-acbc-cbc2993a07c6'


def digest(value):
    return hashlib.sha256(value.replace('\r\n', '\n').encode()).hexdigest()


def prepare(root, hashes, artifact, ca_bundle=None):
    rendered = preview.render(root, artifact, ca_bundle)
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source hoặc symlink: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    common.require(rendered['files_sha256'] == common.checksum({name: files[name] for name in preview.SOURCES}), 'Source đổi sau render; chuẩn bị lại.')
    for key, name in (('helper', 'manage_reloader_bootstrap.py'), ('preview', 'preview_reloader_chart.py'), ('common', 'manage_ebs_csi_bootstrap.py')):
        common.require(digest(files[SCRIPT + name]) == hashes[key], 'Helper khác source: ' + key)
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repository origin.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch('[a-f0-9]{40}', remote[0]) and remote[1] == 'refs/heads/main', 'Không đọc được main.')
    revision = remote[0]
    if git('cat-file', '-e', revision + '^{commit}', allow_missing=True) is None: git('fetch', '--no-tags', 'origin', revision)
    missing = [name for name in FILES if git('show', revision + ':' + name, allow_missing=True) != files[name]]
    return {'files': files, 'hashes': hashes, 'source_sha256': common.checksum({'files': files, 'hashes': hashes}),
            'revision': revision, 'published': not missing, 'missing': missing}


def validate(bundle, hashes):
    common.require(set(bundle) == {'files', 'hashes', 'source_sha256', 'revision', 'published', 'missing'}, 'Bundle sai schema.')
    common.require(bundle['hashes'] == hashes and set(hashes) == {'helper', 'preview', 'common'} and
        all(re.fullmatch('[a-f0-9]{64}', x or '') for x in hashes.values()), 'Helper local/remote khác hash.')
    files = bundle['files']
    common.require(set(files) == set(FILES) and bundle['source_sha256'] == common.checksum({'files': files, 'hashes': hashes}), 'Source bundle bị đổi.')
    for key, name in (('helper', 'manage_reloader_bootstrap.py'), ('preview', 'preview_reloader_chart.py'), ('common', 'manage_ebs_csi_bootstrap.py')):
        common.require(digest(files[SCRIPT + name]) == hashes[key], 'Source helper trong bundle khác hash.')
    common.require(re.fullmatch('[a-f0-9]{40}', bundle['revision']) and type(bundle['published']) is bool and
        bundle['published'] == (bundle['missing'] == []) and set(bundle['missing']) <= set(FILES), 'Publish/revision không nhất quán.')
    return preview.validate_sources(files)[1]


def prerequisite(run):
    common.require(run(['get', '--raw=/readyz']).strip() == 'ok', 'API chưa ready.')
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(ns['metadata']['uid'] == CLUSTER_UID, 'Sai cluster Sydney.')
    nodes = json.loads(run(['get', 'nodes', '-o', 'json']))['items']
    common.require({x['metadata']['name'] for x in nodes} == {'control-plane', 'worker-1', 'worker-2'} and
        all(any(c['type'] == 'Ready' and c['status'] == 'True' for c in x['status']['conditions']) for x in nodes), 'Cần ba node Ready.')
    run(['get', 'namespace', preview.NAMESPACE, '-o', 'name'])
    run(['-n', 'argocd', 'get', 'secret', 'repo-nt548-github', '-o', 'name'])
    service = json.loads(run(['-n', 'default', 'get', 'service', 'kubernetes', '-o', 'json']))
    endpoints = json.loads(run(['-n', 'default', 'get', 'endpoints', 'kubernetes', '-o', 'json']))
    common.require(service['spec']['clusterIP'] == '10.96.0.1' and endpoints.get('subsets') ==
        [{'addresses': [{'ip': '10.50.0.98'}], 'ports': [{'name': 'https', 'port': 6443, 'protocol': 'TCP'}]}], 'API endpoint đổi; review NetworkPolicy trước.')


def operate(action, bundle, hashes, run=common.kubectl, expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action bootstrap.')
    docs = validate(bundle, hashes)
    if action != 'plan': common.require(bundle['published'], 'Source chưa ở main; chưa Apply/Verify.')
    prerequisite(run)
    states = [common.get_object(run, doc) for doc in docs]
    for state in states: common.owned(state)
    if states[1] is None:
        for kind, name in (('deployment', preview.NAME), ('serviceaccount', preview.NAME), ('role', preview.NAME),
                           ('rolebinding', preview.NAME), ('networkpolicy', preview.NAME + '-api-only'), ('configmap', 'reloader-meta-info')):
            common.require(not run(['-n', preview.NAMESPACE, 'get', kind, name, '--ignore-not-found=true', '-o', 'name']).strip(), 'Đã có Reloader/object trước Application; đối soát owner, không takeover.')
    state_sha = common.state_hash(states)
    operations = [{'object': common.identity(doc), 'operation': 'CREATE' if state is None else 'NO_CHANGE' if doc['spec'] == state['spec'] else 'UPDATE'} for doc, state in zip(docs, states)]
    report = {'status': 'RELOADER_BOOTSTRAP_PLAN', 'changed': False, 'revision': bundle['revision'],
        'source_sha256': bundle['source_sha256'], 'cluster_state_sha256': state_sha, 'published': bundle['published'], 'missing': bundle['missing'],
        'operations': operations, 'sync_requested': False, 'secret_value_read': False, 'bedrock_called': False, 'runtime_verified': False}
    if action == 'verify':
        common.require(all(x['operation'] == 'NO_CHANGE' for x in operations), 'Bootstrap chưa khớp source.')
        return dict(report, status='RELOADER_BOOTSTRAP_VERIFIED')
    run(['apply', '--server-side', '--dry-run=server', '--field-manager=' + common.MANAGER, '-f', '-', '-o', 'name'], {'apiVersion': 'v1', 'kind': 'List', 'items': docs})
    if action == 'plan': return report
    common.require(expected_source == bundle['source_sha256'] and expected_state == state_sha, 'Source/state khác Plan; không Apply.')
    applied, attempted = [], []
    try:
        for doc, before, step in zip(docs, states, operations):
            if step['operation'] == 'NO_CHANGE': continue
            current = common.get_object(run, doc)
            common.owned(current)
            common.require(common.state_hash([current]) == common.state_hash([before]), 'Object đổi sau Plan; dừng trước ghi.')
            payload = copy.deepcopy(doc)
            attempted.append(common.identity(doc))
            if current is None: run(['create', '--field-manager=' + common.MANAGER, '-f', '-', '-o', 'name'], payload)
            else:
                payload['metadata']['resourceVersion'] = current['metadata']['resourceVersion']
                run(['apply', '--server-side', '--field-manager=' + common.MANAGER, '-f', '-', '-o', 'name'], payload)
            applied.append(common.identity(doc))
        for doc in docs:
            current = common.get_object(run, doc)
            common.owned(current)
            common.require(current is not None and current['spec'] == doc['spec'], 'Sau Apply chưa khớp; đối soát.')
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(report, status='PARTIAL_APPLY_REVIEW_REQUIRED', changed=bool(attempted), applied=applied, attempted=attempted)
    return dict(report, status='RELOADER_BOOTSTRAP_APPLIED', changed=bool(applied), applied=applied)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true')
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    p.add_argument('--expected-source-sha', default='')
    p.add_argument('--expected-state-sha', default='')
    p.add_argument('--artifact-dir', type=Path, default=Path.home() / '.local/share/nt548/reloader-chart-preview')
    p.add_argument('--ca-bundle', type=Path)
    a = p.parse_args()
    hashes = {name: globals().get('_' + name + '_sha') or digest(Path(path).read_text(encoding='utf-8')) for name, path in
        (('helper', __file__), ('preview', preview.__file__), ('common', common.__file__))}
    try:
        if a.prepare: result = prepare(Path(__file__).resolve().parents[4], hashes, a.artifact_dir, a.ca_bundle)
        else:
            common.require(os.geteuid() == 0, 'Remote helper cần Ansible become.')
            result = operate(a.action, json.load(sys.stdin), hashes, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha)
        print(json.dumps(result, ensure_ascii=False))
        return 1 if result.get('status') == 'PARTIAL_APPLY_REVIEW_REQUIRED' else 0
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'changed': False}, ensure_ascii=False))
        return 2


if __name__ == '__main__': sys.exit(main())
