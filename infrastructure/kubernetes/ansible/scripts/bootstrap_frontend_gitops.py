"""Plan/Apply/Verify bootstrap Argo frontend dev; chưa Sync workload."""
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

UID = 'c1c0d4ed-b339-4705-acbc-cbc2993a07c6'
BOOT = ('gitops/bootstrap/rag-frontend-dev-project.yaml', 'gitops/bootstrap/rag-frontend-dev-application.yaml')
FILES = BOOT + tuple('gitops/apps/frontend/dev/' + x for x in ('kustomization.yaml', 'deployment.yaml', 'service.yaml', 'nginx.conf')) + (
    'infrastructure/kubernetes/ansible/scripts/bootstrap_frontend_gitops.py',
    'infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py',
    'infrastructure/kubernetes/ansible/playbooks/86-bootstrap-frontend.yml')
PROJECT, APP = 'nt548-rag-frontend-dev', 'rag-frontend-dev'


def sha(text):
    return hashlib.sha256(text.replace('\r\n', '\n').encode()).hexdigest()


def prepare(root, hashes):
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    for key, name in [('helper', FILES[-3]), ('common', FILES[-2])]:
        common.require(sha(files[name]) == hashes[key], 'Helper khác source: ' + key)
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai origin.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]) and remote[1] == 'refs/heads/main', 'Không đọc được main.')
    rev = remote[0]
    if git('cat-file', '-e', rev + '^{commit}', allow_missing=True) is None:
        git('fetch', '--no-tags', 'origin', rev)
    missing = [name for name in FILES if git('show', rev + ':' + name, allow_missing=True) != files[name]]
    return {'files': files, 'docs': [yaml.safe_load(files[n]) for n in BOOT], 'revision': rev,
            'published': not missing, 'missing': missing, 'hashes': hashes,
            'source_sha': common.checksum({'files': files, 'hashes': hashes})}


def validate(bundle, hashes):
    common.require(set(bundle) == {'files', 'docs', 'revision', 'published', 'missing', 'hashes', 'source_sha'}, 'Sai bundle.')
    common.require(bundle['hashes'] == hashes and all(re.fullmatch(r'[a-f0-9]{64}', v or '') for v in hashes.values()), 'Helper sai hash.')
    common.require(re.fullmatch(r'[a-f0-9]{40}', bundle['revision']) and type(bundle['published']) is bool and bundle['published'] == (bundle['missing'] == []), 'Sai revision/publish.')
    files = bundle['files']
    common.require(set(files) == set(FILES) and common.checksum({'files': files, 'hashes': hashes}) == bundle['source_sha'], 'Source đã đổi.')
    docs = bundle['docs']
    common.require([yaml.safe_load(files[n]) for n in BOOT] == docs and [common.identity(x) for x in docs] == ['AppProject/' + PROJECT, 'Application/' + APP], 'Sai bootstrap.')
    for obj in docs:
        meta = obj['metadata']
        common.require(obj['apiVersion'] == 'argoproj.io/v1alpha1' and meta.get('namespace') == 'argocd' and meta.get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap' and not meta.get('ownerReferences') and not meta.get('finalizers'), 'Sai owner.')
    project, app = (x['spec'] for x in docs)
    destination = {'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}
    common.require(project == {'description': 'Frontend RAG noi bo cho rag-dev', 'sourceRepos': [common.REPO], 'destinations': [destination], 'clusterResourceWhitelist': [], 'namespaceResourceWhitelist': [{'group': '', 'kind': 'ConfigMap'}, {'group': '', 'kind': 'Service'}, {'group': 'apps', 'kind': 'Deployment'}]}, 'Project sai phạm vi.')
    common.require(app == {'project': PROJECT, 'source': {'repoURL': common.REPO, 'targetRevision': 'main', 'path': 'gitops/apps/frontend/dev'}, 'destination': destination, 'syncPolicy': {'syncOptions': ['FailOnSharedResource=true']}}, 'Application sai phạm vi.')
    return docs


def operate(action, bundle, hashes, run=common.kubectl, expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    docs = validate(bundle, hashes)
    if action != 'plan':
        common.require(bundle['published'], 'Source chưa khớp main.')
    common.require(run(['get', '--raw=/readyz']).strip() == 'ok', 'API chưa ready.')
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(ns['metadata']['uid'] == UID, 'Sai cluster Sydney.')
    nodes = json.loads(run(['get', 'nodes', '-o', 'json']))['items']
    common.require({x['metadata']['name'] for x in nodes} == {'control-plane', 'worker-1', 'worker-2'} and all(any(c['type'] == 'Ready' and c['status'] == 'True' for c in x['status']['conditions']) for x in nodes), 'Cần ba node Ready.')
    common.require(run(['get', 'namespace', 'rag-dev', '-o', 'name']).strip() == 'namespace/rag-dev', 'Thiếu namespace.')
    run(['-n', 'argocd', 'get', 'secret', 'repo-nt548-github', '-o', 'name'])
    states = [common.get_object(run, obj) for obj in docs]
    for state in states:
        common.owned(state)
    if states[1] is None:
        for kind, name in [('deployment', 'rag-frontend'), ('service', 'rag-frontend')]:
            common.require(not run(['-n', 'rag-dev', 'get', kind, name, '--ignore-not-found=true', '-o', 'name']).strip(), 'Object frontend đã có owner cần đối soát.')
        configs = run(['-n', 'rag-dev', 'get', 'configmap', '-o', 'name']).splitlines()
        common.require(not any(x.startswith('configmap/rag-frontend-nginx-') for x in configs), 'ConfigMap frontend đã tồn tại.')
    state_sha = common.state_hash(states)
    ops = [{'object': common.identity(w), 'operation': 'CREATE' if c is None else 'NO_CHANGE' if c['spec'] == w['spec'] else 'UPDATE'} for w, c in zip(docs, states)]
    out = {'status': 'FRONTEND_BOOTSTRAP_PLAN', 'changed': False, 'source_sha256': bundle['source_sha'], 'cluster_state_sha256': state_sha,
           'revision': bundle['revision'], 'published': bundle['published'], 'missing': bundle['missing'], 'operations': ops, 'sync_requested': False}
    if action == 'verify':
        common.require(all(x['operation'] == 'NO_CHANGE' for x in ops), 'Bootstrap chưa khớp.')
        return dict(out, status='FRONTEND_BOOTSTRAP_VERIFIED')
    run(['apply', '--server-side', '--dry-run=server', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], {'apiVersion': 'v1', 'kind': 'List', 'items': docs})
    if action == 'plan':
        return out
    common.require(expected_source == bundle['source_sha'] and expected_state == state_sha, 'Source/state đã đổi so với Plan.')
    attempted, applied = [], []
    try:
        for want, before, op in zip(docs, states, ops):
            if op['operation'] == 'NO_CHANGE':
                continue
            current = common.get_object(run, want)
            common.owned(current)
            common.require(common.state_hash([current]) == common.state_hash([before]), 'Object đổi sau Plan.')
            obj = copy.deepcopy(want)
            attempted.append(common.identity(obj))
            if current is None:
                run(['create', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], obj)
            else:
                obj['metadata']['resourceVersion'] = current['metadata']['resourceVersion']
                run(['apply', '--server-side', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], obj)
            applied.append(common.identity(obj))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return dict(out, status='PARTIAL_APPLY_REVIEW_REQUIRED', changed=bool(attempted), attempted=attempted, applied=applied, message=str(exc))
    return dict(out, status='FRONTEND_BOOTSTRAP_APPLIED', changed=bool(applied), applied=applied)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true')
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    p.add_argument('--expected-source-sha', default='')
    p.add_argument('--expected-state-sha', default='')
    a = p.parse_args()
    hashes = {'helper': globals().get('_helper_sha') or sha(Path(__file__).read_text(encoding='utf-8')),
              'common': globals().get('_common_sha') or sha(Path(common.__file__).read_text(encoding='utf-8'))}
    if a.prepare:
        result = prepare(Path(__file__).resolve().parents[4], hashes)
    else:
        common.require(os.geteuid() == 0, 'Cần become trên control plane.')
        result = operate(a.action, json.load(sys.stdin), hashes, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get('status') == 'PARTIAL_APPLY_REVIEW_REQUIRED' else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
