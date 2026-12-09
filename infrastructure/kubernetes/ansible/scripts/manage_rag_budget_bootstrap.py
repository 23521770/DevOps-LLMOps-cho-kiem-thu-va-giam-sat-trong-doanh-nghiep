"""Plan/Apply/Verify AppProject và Application ledger RAG; không Sync workload."""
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

GIT = common.REPO
FILES = ('gitops/bootstrap/rag-budget-dev-project.yaml', 'gitops/bootstrap/rag-budget-dev-application.yaml',
         'gitops/apps/rag-budget/dev/kustomization.yaml', 'gitops/apps/rag-budget/dev/pvc.yaml',
         'infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py',
         'infrastructure/kubernetes/ansible/scripts/manage_rag_budget_bootstrap.py',
         'infrastructure/kubernetes/ansible/playbooks/88-bootstrap-rag-budget.yml',
         'infrastructure/kubernetes/ansible/scripts/manage_rag_budget_sync.py',
         'infrastructure/kubernetes/ansible/playbooks/89-sync-rag-budget.yml')


def prepare(root, helper_sha):
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repo Git.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]) and remote[1] == 'refs/heads/main', 'Không đọc được main.')
    revision = remote[0]
    if git('cat-file', '-e', revision + '^{commit}', allow_missing=True) is None:
        git('fetch', '--no-tags', 'origin', revision)
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    validate_storage(yaml.safe_load(files[FILES[2]]), yaml.safe_load(files[FILES[3]]))
    missing = [name for name, value in files.items() if git('show', revision + ':' + name, allow_missing=True) != value]
    return {'docs': [yaml.safe_load(files[name]) for name in FILES[:2]], 'revision': revision,
            'published': not missing, 'missing': missing, 'helper_sha': helper_sha,
            'common_sha': hashlib.sha256(files['infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py'].encode()).hexdigest(),
            'source_sha': common.checksum({'files': files, 'helper_sha': helper_sha})}


def validate_storage(kustomization, pvc):
    common.require(kustomization == {'apiVersion': 'kustomize.config.k8s.io/v1beta1', 'kind': 'Kustomization',
                  'namespace': 'rag-dev', 'resources': ['pvc.yaml']}, 'Kustomization ledger sai phạm vi.')
    meta = pvc.get('metadata', {})
    common.require(pvc.get('apiVersion') == 'v1' and pvc.get('kind') == 'PersistentVolumeClaim'
                   and meta.get('name') == 'rag-budget-ledger' and meta.get('namespace') == 'rag-dev'
                   and meta.get('annotations') == {'argocd.argoproj.io/sync-options': 'Prune=false,Delete=false'}
                   and not meta.get('finalizers') and not meta.get('ownerReferences'), 'PVC ledger sai owner hoặc chính sách giữ dữ liệu.')
    common.require(pvc.get('spec') == {'accessModes': ['ReadWriteOnce'], 'storageClassName': 'nt548-ebs-gp3-retain',
                   'resources': {'requests': {'storage': '1Gi'}}}, 'PVC ledger sai loại hoặc kích thước.')


def validate(bundle):
    common.require(set(bundle) == {'docs', 'revision', 'published', 'missing', 'helper_sha', 'common_sha', 'source_sha'}, 'Bundle sai schema.')
    common.require(re.fullmatch(r'[a-f0-9]{40}', bundle['revision']) and re.fullmatch(r'[a-f0-9]{64}', bundle['source_sha']) and re.fullmatch(r'[a-f0-9]{64}', bundle['helper_sha']), 'Thiếu hash source.')
    common.require(type(bundle['published']) is bool and bundle['published'] == (bundle['missing'] == []), 'Trạng thái publish sai.')
    docs = bundle['docs']
    common.require(len(docs) == 2 and [common.identity(x) for x in docs] == ['AppProject/nt548-rag-budget-dev', 'Application/rag-budget-dev'], 'Sai bootstrap objects.')
    for obj in docs:
        meta = obj['metadata']
        common.require(obj['apiVersion'] == 'argoproj.io/v1alpha1' and meta.get('namespace') == 'argocd' and meta.get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap' and not meta.get('finalizers') and not meta.get('ownerReferences'), 'Sai owner/namespace.')
    project, app = (x['spec'] for x in docs)
    destination = {'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}
    allowed = {('', 'PersistentVolumeClaim')}
    common.require(set(project['sourceRepos']) == {GIT} and project['destinations'] == [destination] and project.get('clusterResourceWhitelist') == [] and {(x['group'], x['kind']) for x in project['namespaceResourceWhitelist']} == allowed, 'Project ngoài phạm vi.')
    common.require(app['project'] == 'nt548-rag-budget-dev' and app['destination'] == destination and 'automated' not in app.get('syncPolicy', {}) and 'FailOnSharedResource=true' in app['syncPolicy']['syncOptions'], 'Sai App hoặc Sync policy.')
    common.require(app.get('source') == {'repoURL': GIT, 'targetRevision': 'main', 'path': 'gitops/apps/rag-budget/dev'} and 'sources' not in app, 'Sai Git source.')
    common.require(app['syncPolicy'] == {'syncOptions': ['FailOnSharedResource=true']}, 'Sai Sync policy.')
    common.require(set(app) == {'project', 'source', 'destination', 'syncPolicy'}, 'Application có cấu hình ngoài phạm vi.')
    return docs


def operate(action, bundle, run=common.kubectl, helper_sha='', common_sha='', expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    docs = validate(bundle)
    common.require(bundle['helper_sha'] == helper_sha and bundle['common_sha'] == common_sha and re.fullmatch(r'[a-f0-9]{64}', common_sha), 'Helper khác SHA.')
    if action != 'plan': common.require(bundle['published'], 'Source chưa lên main.')
    common.require(run(['get', '--raw=/readyz']).strip() == 'ok', 'API chưa ready.')
    namespace = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(namespace.get('metadata', {}).get('uid') == 'c1c0d4ed-b339-4705-acbc-cbc2993a07c6', 'Sai cluster Sydney.')
    nodes = json.loads(run(['get', 'nodes', '-o', 'json']))['items']
    common.require({x['metadata']['name'] for x in nodes} == {'control-plane', 'worker-1', 'worker-2'} and all(any(c['type'] == 'Ready' and c['status'] == 'True' for c in x['status']['conditions']) for x in nodes), 'Cần ba node Ready.')
    common.require(run(['get', 'namespace', 'rag-dev', '-o', 'name']).strip() == 'namespace/rag-dev', 'Namespace rag-dev chưa có.')
    run(['-n', 'argocd', 'get', 'secret', 'repo-nt548-github', '-o', 'name'])
    states = [common.get_object(run, obj) for obj in docs]
    for current in states: common.owned(current)
    if states[1] is None:
        common.require(not run(['-n', 'rag-dev', 'get', 'pvc', 'rag-budget-ledger', '--ignore-not-found=true', '-o', 'name']).strip(), 'PVC ledger đã có; đối soát owner trước.')
    state_sha = common.state_hash(states)
    ops = [{'object': common.identity(desired), 'operation': 'CREATE' if current is None else 'NO_CHANGE' if current['spec'] == desired['spec'] else 'UPDATE'} for desired, current in zip(docs, states)]
    result = {'status': 'RAG_BUDGET_BOOTSTRAP_PLAN', 'changed': False, 'source_sha256': bundle['source_sha'], 'cluster_state_sha256': state_sha, 'source_revision': bundle['revision'], 'source_published': bundle['published'], 'unpublished_paths': bundle['missing'], 'operations': ops, 'sync_requested': False, 'pvc_created': False}
    if action == 'verify':
        common.require(all(x['operation'] == 'NO_CHANGE' for x in ops), 'Bootstrap thiếu hoặc khác source.')
        return dict(result, status='RAG_BUDGET_BOOTSTRAP_VERIFIED')
    run(['apply', '--server-side', '--dry-run=server', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], {'apiVersion': 'v1', 'kind': 'List', 'items': docs})
    if action == 'plan': return result
    common.require(expected_source == bundle['source_sha'] and expected_state == state_sha and all(re.fullmatch(r'[a-f0-9]{64}', v or '') for v in (expected_source, expected_state)), 'Plan source/state đổi.')
    attempted, applied = [], []
    try:
        for desired, before, step in zip(docs, states, ops):
            if step['operation'] == 'NO_CHANGE': continue
            current = common.get_object(run, desired)
            common.owned(current)
            common.require(common.state_hash([current]) == common.state_hash([before]), 'Object đổi sau Plan.')
            obj = copy.deepcopy(desired)
            attempted.append(common.identity(obj))
            if current is None: run(['create', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], obj)
            else:
                obj['metadata']['resourceVersion'] = current['metadata']['resourceVersion']
                run(['apply', '--server-side', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], obj)
            applied.append(common.identity(obj))
        for desired in docs:
            current = common.get_object(run, desired)
            common.owned(current)
            common.require(current is not None and current['spec'] == desired['spec'], 'Apply chưa khớp source.')
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        return dict(result, status='PARTIAL_APPLY_REVIEW_REQUIRED', changed=bool(attempted), attempted=attempted, applied=applied, message=str(error))
    return dict(result, status='RAG_BUDGET_BOOTSTRAP_APPLIED', changed=bool(applied), applied=applied)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    parser.add_argument('--expected-source-sha', default='')
    parser.add_argument('--expected-state-sha', default='')
    args = parser.parse_args()
    sha = globals().get('_rag_budget_source_sha') or hashlib.sha256(Path(__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    if args.prepare: result = prepare(Path(__file__).resolve().parents[4], sha)
    else:
        common.require(os.geteuid() == 0, 'Cần chạy trên control plane qua Ansible become.')
        result = operate(args.action, json.load(sys.stdin), helper_sha=sha, common_sha=globals().get('_common_source_sha', ''), expected_source=args.expected_source_sha, expected_state=args.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') == 'PARTIAL_APPLY_REVIEW_REQUIRED')


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
