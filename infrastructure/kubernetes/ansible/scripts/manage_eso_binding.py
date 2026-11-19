"""Plan/Sync/Verify đúng SecretStore và ExternalSecret dev qua Argo CD."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import yaml
import manage_eso_bootstrap as boot
import manage_eso_sync as sync

APP = 'platform-rag-dev-secrets'
ITEMS = [
    {'group': 'external-secrets.io', 'kind': 'SecretStore', 'namespace': 'rag-dev', 'name': 'rag-aws-secrets-manager'},
    {'group': 'external-secrets.io', 'kind': 'ExternalSecret', 'namespace': 'rag-dev', 'name': 'rag-provider-credentials'},
]


def prepare(root, bootstrap_sha, helper_sha, sync_sha):
    import preview_eso_chart as preview
    bundle = boot.prepare(root, boot.git_reader(root), bootstrap_sha)
    directory = root / 'gitops/platform/environments/dev'
    names = yaml.safe_load((directory / 'kustomization.yaml').read_text())['resources']
    boot.require(names == ['rag-secret-store.yaml', 'rag-provider-external-secret.yaml'], 'Sai nguồn binding.')
    docs = [obj for name in names for obj in yaml.safe_load_all((directory / name).read_text()) if obj]
    preview.inspect_bindings(docs)
    boot.require([sync.resource(x) for x in docs] == ITEMS, 'Sai danh tính binding.')
    return {'bootstrap': bundle, 'helper_sha256': helper_sha, 'sync_sha256': sync_sha}


def operate(action, payload, run=boot.kubectl, source_sha='', state_sha='', bootstrap_sha='', helper_sha='', sync_sha='', wait=300):
    boot.require(action in ('plan', 'apply', 'verify') and 0 <= wait <= 600, 'Sai action hoặc timeout.')
    boot.require(set(payload) == {'bootstrap', 'helper_sha256', 'sync_sha256'} and payload['helper_sha256'] == helper_sha and payload['sync_sha256'] == sync_sha, 'Helper không khớp.')
    bundle = payload['bootstrap']; docs = boot.validate(bundle)
    boot.require(bundle['source_published'] and bundle['helper_sha256'] == bootstrap_sha, 'Nguồn chưa khớp main.')
    baseline = boot.operate('verify', bundle, run=run, helper_sha=bootstrap_sha)
    desired = next(x for x in docs if x['kind'] == 'Application' and x['metadata']['name'] == APP)
    app = sync.read_app(run, desired)
    if action == 'verify':
        end = time.monotonic() + wait
        while not sync.healthy(app):
            boot.require(app.get('status', {}).get('operationState', {}).get('phase') not in ('Failed', 'Error'), 'Argo Sync lỗi; cần đối soát.')
            boot.require(time.monotonic() < end, 'Verify hết thời gian; đối soát, không tự retry.')
            time.sleep(5); app = sync.read_app(run, desired)
    boot.require(not app.get('operation') and sync.revisions(app) == [bundle['source_revision']], 'Application bận hoặc chưa compare main.')
    chart_app = sync.read_app(run, next(x for x in docs if x['kind'] == 'Application' and x['metadata']['name'] == 'platform-external-secrets'))
    boot.require(sync.healthy(chart_app) and sync.revisions(chart_app) == ['2.15.0', bundle['source_revision'], bundle['source_revision']], 'ESO chưa Synced/Healthy hoặc chưa compare đúng source.')
    for name in ('nt548-eso-dev', 'nt548-eso-dev-webhook', 'nt548-eso-dev-cert-controller'):
        deployment = json.loads(run(['-n', 'external-secrets', 'get', 'deployment', name, '-o', 'json']))
        boot.require(deployment.get('status', {}).get('readyReplicas') == 1, 'ESO Deployment chưa Ready.')
    reader = sync.metadata(run, {'group': '', 'kind': 'Secret', 'namespace': 'rag-dev', 'name': 'eso-aws-dev-reader'})
    boot.require(reader is not None and reader.get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-eso-reader-bootstrap' and not reader.get('ownerReferences') and reader.get('resourceVersion'), 'Thiếu hoặc sai owner/version credential bootstrap reader; chưa đọc data.')
    actual = app.get('status', {}).get('resources', [])
    boot.require(len(actual) == 2 and {sync.key(x) for x in actual} == {sync.key(x) for x in ITEMS}, 'Argo inventory sai scope.')
    owners = [sync.check_owner(sync.metadata(run, item), item, APP) for item in ITEMS]
    target = sync.metadata(run, {'group': '', 'kind': 'Secret', 'namespace': 'rag-dev', 'name': 'rag-provider-credentials'})
    if action != 'verify':
        boot.require(target is None, 'Secret đích đã tồn tại; dừng đối soát owner trước Sync.')
    source = boot.checksum({'bootstrap': bundle['source_sha256'], 'helper': helper_sha, 'sync_helper': sync_sha, 'resources': ITEMS})
    state = boot.checksum({'bootstrap': baseline['cluster_state_sha256'], 'app_uid': app['metadata']['uid'], 'revision': bundle['source_revision'], 'owners': owners, 'reader_uid': reader['uid'], 'reader_version': reader['resourceVersion'], 'target': None if target is None else target['uid']})
    report = {'status': 'WOULD_SYNC_DEV_BINDING', 'action': action, 'changed': False, 'source_sha256': source, 'cluster_state_sha256': state, 'source_revision': bundle['source_revision'], 'resource_count': 2, 'prune': False, 'force': False, 'secret_data_read': False, 'bedrock_called': False}
    if action == 'verify':
        external_uid = None
        for item in ITEMS:
            obj = json.loads(run(['-n', 'rag-dev', 'get', item['kind'] + '.external-secrets.io', item['name'], '-o', 'json']))
            boot.require(any(c.get('type') == 'Ready' and c.get('status') == 'True' for c in obj.get('status', {}).get('conditions', [])), item['kind'] + ' chưa Ready.')
            if item['kind'] == 'ExternalSecret': external_uid = obj.get('metadata', {}).get('uid')
        boot.require(external_uid and target is not None and any(x.get('kind') == 'ExternalSecret' and x.get('name') == 'rag-provider-credentials' and x.get('uid') == external_uid for x in target.get('ownerReferences', [])), 'Secret đích thiếu hoặc sai owner.')
        # Dữ liệu chỉ ở tiến trình root trên control plane; không in ra log/stdout.
        secret = json.loads(run(['-n', 'rag-dev', 'get', 'secret', 'rag-provider-credentials', '-o', 'json']))
        data = secret.get('data', {})
        field = 'AWS_BEARER_TOKEN_BEDROCK'
        boot.require(set(data) == {field} and base64.b64decode(data[field], validate=True) == b'nt548-eso-smoke-not-a-real-credential', 'Secret đích chưa khớp giá trị thử; không in dữ liệu.')
        return dict(report, status='BINDING_FAKE_VALUE_VERIFIED', target_secret_present=True, secret_data_read=True, fake_value_matches=True)
    boot.require(not sync.healthy(app), 'Application đã Healthy; đối soát Verify riêng.')
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'revision': bundle['source_revision'], 'prune': False, 'resources': ITEMS, 'syncOptions': desired['spec']['syncPolicy']['syncOptions'], 'syncStrategy': {'apply': {}}}}
    fresh = sync.read_app(run, desired)
    boot.require(fresh['metadata']['uid'] == app['metadata']['uid'] and sync.revisions(fresh) == [bundle['source_revision']] and not fresh.get('operation'), 'Application đã đổi; Plan lại.')
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': fresh['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return report
    boot.require(source == source_sha and state == state_sha, 'Source/state đã đổi; Plan lại.')
    try:
        run(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(report, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(report, status='SYNC_REQUESTED', changed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--action', choices=['plan', 'apply', 'verify'], default='plan')
    parser.add_argument('--source-sha', default=''); parser.add_argument('--state-sha', default='')
    parser.add_argument('--wait', type=int, default=300)
    args = parser.parse_args()
    helper_sha = globals().get('_binding_sha') or hashlib.sha256(Path(__file__).read_text().encode()).hexdigest()
    bootstrap_sha = globals().get('_bootstrap_sha') or hashlib.sha256(Path(boot.__file__).read_text().encode()).hexdigest()
    sync_sha = globals().get('_sync_sha') or hashlib.sha256(Path(sync.__file__).read_text().encode()).hexdigest()
    if args.prepare:
        result = prepare(Path(__file__).resolve().parents[4], bootstrap_sha, helper_sha, sync_sha)
    else:
        result = operate(args.action, json.load(sys.stdin), source_sha=args.source_sha, state_sha=args.state_sha, bootstrap_sha=bootstrap_sha, helper_sha=helper_sha, sync_sha=sync_sha, wait=args.wait)
    print(json.dumps(result, ensure_ascii=False))
    if result.get('status') == 'SYNC_REQUEST_UNCERTAIN': raise SystemExit(1)


if __name__ == '__main__':
    try: main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'changed': False, 'message': str(error)}, ensure_ascii=False))
        raise SystemExit(1)
