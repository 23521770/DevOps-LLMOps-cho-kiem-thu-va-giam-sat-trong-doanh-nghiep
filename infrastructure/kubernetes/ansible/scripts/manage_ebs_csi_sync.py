"""Plan/Sync/Verify EBS CSI qua Argo; không tạo PVC hay đọc Secret value."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as boot

APP = 'platform-ebs-csi'
CHART_VERSION = '2.68.1'
SYNC_FILES = ('infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_sync.py',
              'infrastructure/kubernetes/ansible/playbooks/81-sync-ebs-csi.yml',
              'infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py',
              'infrastructure/kubernetes/ansible/scripts/scan_ebs_csi_images.py')


def resource(obj, cluster_keys):
    version = obj['apiVersion']
    group = version.split('/')[0] if '/' in version else ''
    kind, name = obj['kind'], obj['metadata']['name']
    namespace = '' if (group, kind, name) in cluster_keys else obj['metadata'].get('namespace', 'kube-system')
    return {'group': group, 'kind': kind, 'namespace': namespace, 'name': name}


def key(item):
    return tuple(item.get(name, '') for name in ('group', 'kind', 'namespace', 'name'))


def scan_check(summary, lock):
    refs = []
    for image in lock.get('images', []):
        before, sep, digest = image.partition('@')
        boot.require(sep == '@' and re.fullmatch(r'sha256:[a-f0-9]{64}', digest) is not None, 'Image lock thiếu digest.')
        refs.append(before.rsplit(':', 1)[0] + '@' + digest)
    entries = summary.get('images', [])
    boot.require(summary.get('status') == 'PASS' and summary.get('cluster_changed') is False and len(refs) == len(set(refs)) == len(entries) == 6, 'Scan CSI chưa đạt hoặc thiếu image.')
    boot.require({x.get('image') for x in entries} == set(refs) and all(x.get('high_critical') == 0 for x in entries), 'Scan không đúng sáu digest hoặc có finding.')
    boot.require(re.fullmatch(r'[a-f0-9]{64}', summary.get('database_sha256', '')) is not None, 'Thiếu hash DB scan.')
    stamp = datetime.fromisoformat(summary['scan_time_utc'].replace('Z', '+00:00'))
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    boot.require(0 <= age < 72 * 3600, 'Kết quả scan quá 72 giờ; quét lại.')


def prepare(root, helm, chart, scan_summary, helper_sha, bootstrap_sha):
    import preview_ebs_chart as preview
    boot.require(scan_summary.is_absolute() and scan_summary.is_file() and not scan_summary.is_symlink() and not scan_summary.resolve().is_relative_to(root.resolve()), 'Scan summary phải là file ngoài repo.')
    read_git = boot.git_reader(root)
    bundle = boot.prepare(root, read_git, bootstrap_sha)
    lock = json.loads((root / 'gitops/platform/ebs-csi/images.lock.json').read_text(encoding='utf-8'))
    scan = json.loads(scan_summary.read_text(encoding='utf-8'))
    scan_check(scan, lock)
    chart_contract = json.loads((root / 'gitops/platform/ebs-csi/chart-source.json').read_text(encoding='utf-8'))
    boot.require(chart.is_file() and hashlib.sha256(chart.read_bytes()).hexdigest() == chart_contract['sha256'], 'Chart checksum không khớp.')
    result = subprocess.run([str(helm), 'template', 'nt548-ebs-csi', str(chart), '--namespace', 'kube-system', '--kube-version', '1.36.5', '-f', str(root / 'gitops/platform/ebs-csi/values.yaml')], check=True, text=True, capture_output=True, timeout=120)
    objects = [x for x in yaml.safe_load_all(result.stdout) if x]
    objects.append(yaml.safe_load((root / 'gitops/platform/ebs-csi/storage/storage-class.yaml').read_text(encoding='utf-8')))
    project, app = bundle['manifests']
    preview.validate(objects, project, app, chart_contract)
    preview.validate_image_lock(objects, lock)
    cluster_keys = {(x['group'], x['kind'], x['name']) for x in project['spec']['clusterResourceWhitelist']}
    resources = [resource(obj, cluster_keys) for obj in objects]
    missing = []
    for name in SYNC_FILES:
        path = root / name
        text = path.read_text(encoding='utf-8').replace('\r\n', '\n')
        if read_git('show', bundle['source_revision'] + ':' + name, allow_missing=True) != text:
            missing.append(name)
    return {'bootstrap': bundle, 'resources': resources, 'scan': scan, 'lock': lock,
            'helper_sha256': helper_sha, 'sync_source_published': not missing, 'unpublished_sync_paths': missing}


def metadata(run, item):
    kind = item['kind'] + ('.' + item['group'] if item['group'] else '')
    args = (['-n', item['namespace']] if item['namespace'] else []) + ['get', kind, item['name'], '--ignore-not-found=true', '-o', 'jsonpath-as-json={.metadata}']
    text = run(args)
    if not text.strip():
        return None
    meta = json.loads(text)
    boot.require(isinstance(meta, list) and len(meta) == 1 and isinstance(meta[0], dict), 'Metadata resource sai schema.')
    return meta[0]


def owner(meta, item):
    if meta is None:
        return None
    tracking = meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id')
    token = APP + ':' + item['group'] + '/' + item['kind'] + ':' + item['namespace'] + '/' + item['name']
    # Argo có thể ghi namespace đích trong tracking ID của object cấp cluster.
    tokens = {token}
    if not item['namespace'] and not meta.get('namespace'):
        tokens.add(APP + ':' + item['group'] + '/' + item['kind'] + ':kube-system/' + item['name'])
    labels = meta.get('labels', {})
    boot.require(tracking in tokens if tracking else labels.get('argocd.argoproj.io/instance') == APP, 'Resource đã có owner khác hoặc thiếu tracking: ' + item['kind'] + '/' + item['name'])
    boot.require(bool(meta.get('uid')) and bool(meta.get('resourceVersion')), 'Resource thiếu UID/resourceVersion.')
    return {'uid': meta['uid'], 'resource_version': meta['resourceVersion'], 'tracking': tracking, 'instance': labels.get('argocd.argoproj.io/instance')}


def verify_runtime(run):
    controller = json.loads(run(['-n', 'kube-system', 'get', 'deployment', 'ebs-csi-controller', '-o', 'json']))
    status = controller.get('status', {})
    boot.require(status.get('observedGeneration', 0) >= controller['metadata']['generation'] and status.get('readyReplicas', 0) == 1 and status.get('availableReplicas', 0) == 1, 'CSI controller chưa ready.')
    node = json.loads(run(['-n', 'kube-system', 'get', 'daemonset', 'ebs-csi-node', '-o', 'json']))
    status = node.get('status', {})
    boot.require(status.get('observedGeneration', 0) >= node['metadata']['generation'] and status.get('desiredNumberScheduled') == 2 and status.get('numberReady') == 2 and status.get('updatedNumberScheduled') == 2, 'CSI node chưa ready trên hai worker.')
    driver = json.loads(run(['get', 'csidriver', 'ebs.csi.aws.com', '-o', 'json']))
    storage = json.loads(run(['get', 'storageclass', 'nt548-ebs-gp3-retain', '-o', 'json']))
    boot.require(driver['metadata']['name'] == 'ebs.csi.aws.com' and storage.get('provisioner') == 'ebs.csi.aws.com' and storage.get('reclaimPolicy') == 'Retain' and storage.get('volumeBindingMode') == 'WaitForFirstConsumer' and storage.get('parameters', {}).get('encrypted') == 'true' and storage.get('parameters', {}).get('type') == 'gp3', 'CSI driver/StorageClass khác contract.')
    return {'controller_ready': 1, 'worker_plugins_ready': 2, 'storageclass_verified': True, 'pvc_tested': False}


def operate(action, payload, run=boot.kubectl, helper_sha='', bootstrap_sha='', expected_source='', expected_state=''):
    boot.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    boot.require(set(payload) == {'bootstrap', 'resources', 'scan', 'lock', 'helper_sha256', 'sync_source_published', 'unpublished_sync_paths'}, 'Sai payload.')
    bundle = payload['bootstrap']
    docs = boot.validate(bundle)
    boot.require(payload['helper_sha256'] == helper_sha and bundle['helper_sha256'] == bootstrap_sha, 'Helper local/remote khác SHA.')
    boot.require(bundle['source_published'] and payload['sync_source_published'] and not payload['unpublished_sync_paths'], 'CSI source chưa có đầy đủ trên main; không Sync source local.')
    scan_check(payload['scan'], payload['lock'])
    boot.operate('verify', bundle, run=run, helper_sha=bootstrap_sha)
    secret = metadata(run, {'group': '', 'kind': 'Secret', 'namespace': 'kube-system', 'name': 'ebs-csi-aws-credentials'})
    boot.require(secret is not None and secret.get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-ebs-csi-bootstrap' and bool(secret.get('uid')) and bool(secret.get('resourceVersion')), 'Thiếu Secret CSI hoặc sai owner/UID/resourceVersion.')
    desired = next(x for x in docs if x['kind'] == 'Application')
    app = boot.get_object(run, desired)
    boot.require(app is not None and app['spec'] == desired['spec'] and not app.get('operation'), 'Application thiếu, khác source hoặc đang hoạt động.')
    boot.require(app.get('metadata', {}).get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap', 'Application sai owner.')
    errors = [x.get('type', '') for x in app.get('status', {}).get('conditions', []) if x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning']
    boot.require(not errors, 'Argo comparison có lỗi: ' + ','.join(errors))
    wanted = [CHART_VERSION, bundle['source_revision'], bundle['source_revision']]
    boot.require(app.get('status', {}).get('sync', {}).get('revisions', []) == wanted, 'Argo chưa compare đúng revision.')
    resources = payload['resources']
    project = next(x for x in docs if x['kind'] == 'AppProject')
    cluster = {(x['group'], x['kind'], '', x['name']) for x in project['spec']['clusterResourceWhitelist']}
    allowed = {(x['group'], x['kind']) for x in project['spec']['namespaceResourceWhitelist']}
    keys = {key(x) for x in resources}
    boot.require(len(resources) == len(keys) == 19 and {x for x in keys if not x[2]} == cluster and all(x[2] == 'kube-system' and x[:2] in allowed for x in keys if x[2]), 'Resource inventory ngoài project hoặc không đủ 19.')
    boot.require({key(x) for x in app.get('status', {}).get('resources', [])} == keys, 'Argo inventory khác render.')
    owners = [owner(metadata(run, item), item) for item in resources]
    source_sha = boot.checksum({'source': bundle['source_sha256'], 'helper': helper_sha, 'resources': resources, 'lock': payload['lock'], 'scan': payload['scan']})
    state_sha = boot.checksum({'app_uid': app['metadata']['uid'], 'revisions': wanted, 'owners': owners,
                               'csi_secret_uid': secret['uid'], 'csi_secret_resource_version': secret['resourceVersion']})
    report = {'status': 'WOULD_SYNC_CSI', 'source_sha256': source_sha, 'cluster_state_sha256': state_sha,
              'changed': False, 'prune': False, 'force': False, 'pvc_created': False, 'secret_value_read': False}
    if action == 'verify':
        status = app.get('status', {})
        boot.require(status.get('sync', {}).get('status') == 'Synced' and status.get('health', {}).get('status') == 'Healthy', 'Argo CSI chưa Synced/Healthy.')
        boot.require(all(x is not None for x in owners), 'Thiếu CSI resource đã Sync.')
        return dict(report, status='CSI_RUNTIME_VERIFIED', **verify_runtime(run))
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False},
                 'sync': {'prune': False, 'resources': resources, 'syncOptions': desired['spec']['syncPolicy']['syncOptions'],
                          'syncStrategy': {'apply': {}}, 'revisions': wanted}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']},
             {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return report
    boot.require(expected_source == source_sha and expected_state == state_sha, 'Source/state khác Plan; lập Plan lại.')
    try:
        run(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(report, status='SYNC_REQUEST_UNCERTAIN', changed=True, message='Đối soát Argo trước, không gửi lại mù.')
    return dict(report, status='SYNC_REQUESTED', changed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    parser.add_argument('--helm', type=Path)
    parser.add_argument('--chart', type=Path)
    parser.add_argument('--scan-summary', type=Path)
    parser.add_argument('--expected-source-sha', default='')
    parser.add_argument('--expected-state-sha', default='')
    args = parser.parse_args()
    helper_sha = globals().get('_sync_source_sha') or hashlib.sha256(Path(__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    bootstrap_sha = globals().get('_bootstrap_source_sha') or hashlib.sha256(Path(boot.__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    if args.prepare:
        boot.require(args.helm and args.chart and args.scan_summary, 'Thiếu Helm/chart/scan summary.')
        result = prepare(Path(__file__).resolve().parents[4], args.helm, args.chart, args.scan_summary, helper_sha, bootstrap_sha)
    else:
        import os
        boot.require(os.geteuid() == 0, 'Helper remote cần become root.')
        result = operate(args.action, json.load(sys.stdin), helper_sha=helper_sha, bootstrap_sha=bootstrap_sha,
                         expected_source=args.expected_source_sha, expected_state=args.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get('status') == 'SYNC_REQUEST_UNCERTAIN' else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
