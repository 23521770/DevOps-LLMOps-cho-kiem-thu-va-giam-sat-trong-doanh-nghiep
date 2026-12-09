"""Plan/Sync/Verify chỉ PVC ledger qua Argo; không mount hay khởi tạo ledger."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as common
import manage_rag_budget_bootstrap as boot

APP = 'rag-budget-dev'
CLAIM = 'rag-budget-ledger'
CLUSTER_UID = 'c1c0d4ed-b339-4705-acbc-cbc2993a07c6'
RESOURCE = {'group': '', 'kind': 'PersistentVolumeClaim', 'namespace': 'rag-dev', 'name': CLAIM}


def prepare(root, helper_sha, bootstrap_sha):
    bundle = boot.prepare(root, bootstrap_sha)
    return {'bootstrap': bundle, 'helper_sha': helper_sha}


def operate(action, payload, run=common.kubectl, helper_sha='', bootstrap_sha='', common_sha='',
            expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify') and set(payload) == {'bootstrap', 'helper_sha'}, 'Sai action hoặc payload.')
    bundle = payload['bootstrap']
    docs = boot.validate(bundle)
    common.require(payload['helper_sha'] == helper_sha and bundle['helper_sha'] == bootstrap_sha
                   and bundle['common_sha'] == common_sha and re.fullmatch(r'[a-f0-9]{64}', helper_sha), 'Helper không khớp source.')
    common.require(bundle['published'] and not bundle['missing'], 'Source chưa khớp main.')
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(ns['metadata']['uid'] == CLUSTER_UID, 'Sai cluster Sydney.')
    project = common.get_object(run, docs[0])
    common.owned(project)
    common.require(project is not None and project['spec'] == docs[0]['spec'], 'AppProject thiếu hoặc khác source.')
    app = common.get_object(run, docs[1])
    common.owned(app)
    common.require(app is not None and app['spec'] == docs[1]['spec'], 'Application thiếu hoặc khác source.')
    status = app.get('status', {})
    common.require(status.get('sync', {}).get('revision') == bundle['revision'], 'Argo chưa compare main.')
    common.require(not any(x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning'
                           for x in status.get('conditions', [])), 'Argo có lỗi compare hoặc shared resource.')
    actual = status.get('resources', [])
    common.require(len(actual) == 1 and all(actual[0].get(k, '') == v for k, v in RESOURCE.items()), 'Inventory Argo khác PVC đã review.')
    csi = json.loads(run(['-n', 'argocd', 'get', 'application', 'platform-ebs-csi', '-o', 'json']))
    common.require(csi.get('status', {}).get('sync', {}).get('status') == 'Synced'
                   and csi.get('status', {}).get('health', {}).get('status') == 'Healthy', 'CSI chưa Synced/Healthy.')
    sc = json.loads(run(['get', 'storageclass', 'nt548-ebs-gp3-retain', '-o', 'json']))
    common.require(sc.get('provisioner') == 'ebs.csi.aws.com' and sc.get('reclaimPolicy') == 'Retain'
                   and sc.get('volumeBindingMode') == 'WaitForFirstConsumer'
                   and sc.get('parameters', {}).get('encrypted') == 'true' and sc.get('parameters', {}).get('type') == 'gp3', 'StorageClass sai.')
    raw = run(['-n', 'rag-dev', 'get', 'pvc', CLAIM, '--ignore-not-found=true', '-o', 'json'])
    claim = json.loads(raw) if raw.strip() else None
    if claim:
        meta, spec = claim['metadata'], claim['spec']
        common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == 'rag-budget-dev:/PersistentVolumeClaim:rag-dev/rag-budget-ledger'
                       and meta.get('annotations', {}).get('argocd.argoproj.io/sync-options') == 'Prune=false,Delete=false'
                       and meta.get('uid') and meta.get('resourceVersion'), 'PVC đã có nhưng sai owner/chính sách giữ.')
        common.require(spec.get('storageClassName') == 'nt548-ebs-gp3-retain' and spec.get('accessModes') == ['ReadWriteOnce']
                       and spec.get('resources', {}).get('requests', {}).get('storage') == '1Gi', 'PVC đã có nhưng sai spec.')
    state = {'project_uid': project['metadata']['uid'], 'project_spec': project['spec'],
             'app_uid': app['metadata']['uid'], 'revision': bundle['revision'], 'csi_uid': csi['metadata']['uid'],
             'sc_uid': sc['metadata']['uid'], 'sc_version': sc['metadata']['resourceVersion'],
             'claim': None if claim is None else {'uid': claim['metadata']['uid'], 'version': claim['metadata']['resourceVersion']}}
    source_sha = common.checksum({'bootstrap': bundle['source_sha'], 'sync_helper': helper_sha})
    state_sha = common.checksum(state)
    result = {'status': 'WOULD_SYNC_LEDGER_PVC', 'changed': False, 'source_sha256': source_sha,
              'cluster_state_sha256': state_sha, 'revision': bundle['revision'], 'pvc_size_gib': 1,
              'claim_exists': claim is not None, 'prune': False, 'force': False, 'bedrock_called': False}
    if action == 'verify':
        common.require(claim is not None and claim.get('status', {}).get('phase') in ('Pending', 'Bound'), 'PVC chưa tồn tại hoặc sai trạng thái.')
        common.require(status.get('sync', {}).get('status') == 'Synced', 'Argo chưa Synced.')
        return dict(result, status='LEDGER_PVC_VERIFIED', pvc_phase=claim['status']['phase'], ledger_initialized='NOT_CHECKED')
    common.require(claim is None, 'PVC đã tồn tại; Verify và đối soát, không tạo lại.')
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False},
                 'sync': {'prune': False, 'resources': [RESOURCE], 'syncOptions': docs[1]['spec']['syncPolicy']['syncOptions'],
                          'syncStrategy': {'apply': {}}, 'revision': bundle['revision']}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']},
             {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan':
        return result
    common.require(expected_source == source_sha and expected_state == state_sha, 'Source/state khác Plan.')
    try:
        run(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(result, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(result, status='LEDGER_PVC_SYNC_REQUESTED', changed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    parser.add_argument('--expected-source-sha', default='')
    parser.add_argument('--expected-state-sha', default='')
    args = parser.parse_args()
    sha = globals().get('_rag_budget_sync_sha') or hashlib.sha256(Path(__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    bootstrap_sha = globals().get('_rag_budget_source_sha') or hashlib.sha256(Path(boot.__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    if args.prepare:
        result = prepare(Path(__file__).resolve().parents[4], sha, bootstrap_sha)
    else:
        common.require(os.geteuid() == 0, 'Cần chạy trên control plane qua Ansible become.')
        result = operate(args.action, json.load(sys.stdin), helper_sha=sha, bootstrap_sha=bootstrap_sha,
                         common_sha=globals().get('_common_source_sha', ''), expected_source=args.expected_source_sha,
                         expected_state=args.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') == 'SYNC_REQUEST_UNCERTAIN')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
