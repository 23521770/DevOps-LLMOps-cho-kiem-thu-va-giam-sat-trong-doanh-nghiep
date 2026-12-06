"""Plan/Sync/Verify đúng năm object Reloader qua Argo; không đổi RAG hoặc Secret."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import yaml
import manage_reloader_bootstrap as boot
import preview_reloader_chart as preview
import reloader_image as image

common = boot.common
EXTRA = tuple(boot.SCRIPT + x for x in ('manage_reloader_sync.py', 'reloader_image.py')) + ('infrastructure/kubernetes/ansible/playbooks/89-sync-reloader-dev.yml',)
MODULES = {'common': common, 'preview': preview, 'bootstrap': boot, 'image': image}


def hashes():
    return {key: boot.digest(Path(module.__file__).read_text(encoding='utf-8')) for key, module in MODULES.items()} | {'sync': boot.digest(Path(__file__).read_text(encoding='utf-8'))}


def prepare(root, artifact, scan_bundle, module_hashes, ca_bundle=None):
    base_hashes = {'helper': module_hashes['bootstrap'], 'preview': module_hashes['preview'], 'common': module_hashes['common']}
    bootstrap = boot.prepare(root, base_hashes, artifact, ca_bundle)
    resources = [x for x in yaml.safe_load_all((artifact / 'rendered.yaml').read_text(encoding='utf-8')) if x]
    preview.validate_rendered(resources)
    common.require(scan_bundle.is_absolute() and not scan_bundle.resolve().is_relative_to(root.resolve()), 'Scan bundle phải ở ngoài Git.')
    packet = json.loads(image.read(scan_bundle))
    image.validate(packet)
    files = {name: (root / name).read_text(encoding='utf-8').replace('\r\n', '\n') for name in EXTRA if (root / name).is_file() and not (root / name).is_symlink()}
    common.require(set(files) == set(EXTRA), 'Thiếu source Sync hoặc symlink.')
    git = common.git_reader(root)
    missing = bootstrap['missing'] + [name for name in EXTRA if git('show', bootstrap['revision'] + ':' + name, allow_missing=True) != files[name]]
    return {'bootstrap': bootstrap, 'files': files, 'hashes': module_hashes, 'resources': resources, 'scan': packet,
            'published': not missing, 'missing': missing}


def validate(bundle, module_hashes):
    common.require(set(bundle) == {'bootstrap', 'files', 'hashes', 'resources', 'scan', 'published', 'missing'}, 'Sai schema Sync bundle.')
    common.require(bundle['hashes'] == module_hashes and set(module_hashes) == {'common', 'preview', 'bootstrap', 'image', 'sync'}, 'Loader local/remote khác hash.')
    for key, filename in (('sync', 'manage_reloader_sync.py'), ('image', 'reloader_image.py')):
        common.require(boot.digest(bundle['files'][boot.SCRIPT + filename]) == module_hashes[key], 'Helper khác source bundle: ' + key)
    common.require(set(bundle['files']) == set(EXTRA) and type(bundle['published']) is bool and bundle['published'] == (bundle['missing'] == []) and set(bundle['missing']) <= set(boot.FILES + EXTRA), 'Source/publish không nhất quán.')
    b = bundle['bootstrap']
    docs = boot.validate(b, {'helper': module_hashes['bootstrap'], 'preview': module_hashes['preview'], 'common': module_hashes['common']})
    common.require(set(b['missing']) <= set(bundle['missing']) and (not bundle['published'] or b['published']), 'Bootstrap chưa publish.')
    preview.validate_rendered(bundle['resources'])
    return docs, image.validate(bundle['scan'])


def resource(obj):
    version = obj['apiVersion']
    return {'group': version.split('/')[0] if '/' in version else '', 'kind': obj['kind'],
            'namespace': obj['metadata']['namespace'], 'name': obj['metadata']['name']}


def key(item): return tuple(item.get(x, '') for x in ('group', 'kind', 'namespace', 'name'))


def read_object(run, item):
    kind = item['kind'] + ('.' + item['group'] if item['group'] else '')
    raw = run(['-n', item['namespace'], 'get', kind, item['name'], '--ignore-not-found=true', '-o', 'json'])
    return json.loads(raw) if raw.strip() else None


def owner(obj, item):
    if obj is None: return None
    meta = obj['metadata']
    tracking = preview.APP + ':' + item['group'] + '/' + item['kind'] + ':' + item['namespace'] + '/' + item['name']
    common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == tracking and not meta.get('ownerReferences') and not meta.get('finalizers') and not meta.get('deletionTimestamp'), 'Object có owner/finalizer khác hoặc đang xóa: ' + item['kind'])
    return {'uid': meta['uid'], 'resourceVersion': meta['resourceVersion'], 'tracking': tracking}


def read_app(run, desired):
    app = common.get_object(run, desired)
    common.require(app is not None and app['spec'] == desired['spec'], 'Application khác source; Verify bootstrap trước.')
    # Verify đang đợi operation được phép đọc, nhưng không được auto-sync/finalizer.
    common.owned({k: v for k, v in app.items() if k != 'operation'})
    common.require(not any(x['type'].endswith('Error') or x['type'] == 'RepeatedResourceWarning' for x in app.get('status', {}).get('conditions', [])), 'Argo comparison lỗi; chưa Sync.')
    return app


def healthy(app):
    status = app.get('status', {})
    return not app.get('operation') and status.get('sync', {}).get('status') == 'Synced' and status.get('health', {}).get('status') == 'Healthy'


def normalized(obj, desired):
    """Bỏ đúng default API khi Git không khai báo; giữ mọi trường ngoài danh sách."""
    result = copy.deepcopy(obj)
    result.pop('metadata', None); result.pop('status', None)
    expected = copy.deepcopy(desired); expected.pop('metadata')
    def default(target, wanted, name, value):
        if name not in wanted and name in target:
            common.require(target[name] == value, 'Runtime khác default đã review: ' + name)
            target.pop(name)
    if obj['kind'] == 'Deployment':
        spec, wanted = result['spec'], expected['spec']
        default(spec, wanted, 'progressDeadlineSeconds', 600)
        default(spec, wanted, 'strategy', {'type': 'RollingUpdate', 'rollingUpdate': {'maxSurge': '25%', 'maxUnavailable': '25%'}})
        meta = spec['template']['metadata']
        default(meta, wanted['template']['metadata'], 'creationTimestamp', None)
        pod, wpod = spec['template']['spec'], wanted['template']['spec']
        for name, value in {'dnsPolicy': 'ClusterFirst', 'restartPolicy': 'Always', 'schedulerName': 'default-scheduler', 'terminationGracePeriodSeconds': 30, 'serviceAccount': preview.NAME}.items(): default(pod, wpod, name, value)
        common.require(len(pod['containers']) == len(wpod['containers']) == 1, 'Container ngoài phạm vi.')
        c, wc = pod['containers'][0], wpod['containers'][0]
        for name, value in {'terminationMessagePath': '/dev/termination-log', 'terminationMessagePolicy': 'File'}.items(): default(c, wc, name, value)
        for probe in ('readinessProbe', 'livenessProbe'):
            for name, value in {'failureThreshold': 3, 'successThreshold': 1, 'timeoutSeconds': 1, 'initialDelaySeconds': 0}.items(): default(c[probe], wc[probe], name, value)
            default(c[probe]['httpGet'], wc[probe]['httpGet'], 'scheme', 'HTTP')
        for entry, wentry in zip(c['env'], wc['env']):
            if 'fieldRef' in entry.get('valueFrom', {}): default(entry['valueFrom']['fieldRef'], wentry['valueFrom']['fieldRef'], 'apiVersion', 'v1')
        for port, wport in zip(c['ports'], wc['ports']): default(port, wport, 'protocol', 'TCP')
    if obj['kind'] == 'RoleBinding':
        for subject, wanted in zip(result['subjects'], expected['subjects']): default(subject, wanted, 'apiGroup', '')
    if obj['kind'] == 'NetworkPolicy':
        # API bỏ slice rỗng khi serialize; chỉ khôi phục ingress deny-all đã có trong Git.
        if expected['spec'].get('ingress') == [] and 'ingress' not in result['spec']:
            result['spec']['ingress'] = []
    common.require(result == expected, 'Runtime khác manifest đã review: ' + obj['kind'])
    for field in ('labels', 'annotations'):
        common.require(all(obj['metadata'].get(field, {}).get(k) == v for k, v in desired['metadata'].get(field, {}).items()), 'Metadata chart khác source.')
    return result


def can_i(args):
    result = subprocess.run(['/usr/bin/kubectl', '--kubeconfig', '/etc/kubernetes/admin.conf', 'auth', 'can-i', *args, '--request-timeout=30s'], capture_output=True, text=True, timeout=45)
    common.require(result.returncode in (0, 1) and result.stdout.strip() in ('yes', 'no'), 'Không đọc được RBAC impersonation.')
    return result.stdout.strip() == 'yes'


def verify_runtime(objects, resources, run, can):
    for obj, desired in zip(objects, resources):
        common.require(obj is not None, 'Thiếu object Reloader.')
        normalized(obj, desired)
    dep = objects[1]; status = dep.get('status', {})
    common.require(status.get('observedGeneration', 0) >= dep['metadata']['generation'] and status.get('updatedReplicas') == status.get('readyReplicas') == status.get('availableReplicas') == status.get('replicas') == 1, 'Reloader chưa rollout một replica.')
    pods = json.loads(run(['-n', preview.NAMESPACE, 'get', 'pods', '-l', 'app.kubernetes.io/instance=' + preview.NAME, '-o', 'json']))['items']
    common.require(len(pods) == 1 and not pods[0]['metadata'].get('deletionTimestamp'), 'Cần đúng một Pod controller đang chạy.')
    pod = pods[0]; containers = pod['spec']['containers']; statuses = pod.get('status', {}).get('containerStatuses', [])
    common.require(pod['status']['phase'] == 'Running' and pod['spec']['serviceAccountName'] == preview.NAME and len(containers) == len(statuses) == 1 and containers[0]['image'] == preview.IMAGE and statuses[0].get('ready') and statuses[0].get('imageID', '').endswith(preview.IMAGE.split('@')[1]), 'Pod chưa Ready đúng digest/danh tính.')
    parents = pod['metadata'].get('ownerReferences', [])
    common.require(len(parents) == 1 and parents[0].get('controller') is True and parents[0].get('kind') == 'ReplicaSet' and parents[0].get('apiVersion') == 'apps/v1', 'Pod không thuộc ReplicaSet của controller.')
    rs = json.loads(run(['-n', preview.NAMESPACE, 'get', 'replicaset.apps', parents[0]['name'], '-o', 'json']))
    ancestors = rs['metadata'].get('ownerReferences', [])
    common.require(rs['metadata']['uid'] == parents[0]['uid'] and len(ancestors) == 1 and ancestors[0].get('controller') is True and
        ancestors[0].get('apiVersion') == 'apps/v1' and ancestors[0].get('kind') == 'Deployment' and ancestors[0].get('name') == preview.NAME and ancestors[0].get('uid') == dep['metadata']['uid'], 'Chuỗi owner Pod/ReplicaSet/Deployment không khớp UID.')
    identity = ['--as=system:serviceaccount:rag-dev:' + preview.NAME, '--as-group=system:serviceaccounts', '--as-group=system:serviceaccounts:rag-dev', '--as-group=system:authenticated']
    checks = [(verb, target, ns, allowed) for verb, target, ns, allowed in (
        ('get', 'secrets', 'rag-dev', True), ('list', 'secrets', 'rag-dev', True), ('watch', 'secrets', 'rag-dev', True),
        ('patch', 'deployments.apps/rag-api', 'rag-dev', True), ('update', 'deployments.apps/rag-api', 'rag-dev', True),
        ('patch', 'deployments.apps/rag-frontend', 'rag-dev', False), ('patch', 'statefulsets.apps/qdrant', 'rag-dev', False),
        ('update', 'secrets/rag-provider-credentials', 'rag-dev', False), ('create', 'secrets', 'rag-dev', False),
        ('get', 'secrets', 'rag-staging', False), ('get', 'secrets', 'rag-production', False),
        ('create', 'jobs.batch', 'rag-dev', False), ('create', 'clusterrolebindings.rbac.authorization.k8s.io', 'rag-dev', False),
        ('get', 'configmaps/reloader-meta-info', 'rag-dev', True), ('update', 'configmaps/other', 'rag-dev', False))]
    for verb, target, ns, allowed in checks:
        common.require(can([verb, target, '-n', ns, *identity]) == allowed, 'RBAC ngoài giới hạn: ' + verb + ' ' + target + ' ' + ns)
    common.require(not can(['list', 'secrets', '--all-namespaces', *identity]), 'Không được list Secret toàn cluster.')
    common.require(not can(['create', 'serviceaccounts/' + preview.NAME, '--subresource=token', '-n', preview.NAMESPACE, *identity]), 'Không được tạo TokenRequest.')
    meta = json.loads(run(['-n', preview.NAMESPACE, 'get', 'configmap', 'reloader-meta-info', '-o', 'json']))
    common.require(meta['metadata'].get('name') == 'reloader-meta-info' and meta['metadata'].get('namespace') == preview.NAMESPACE and not meta['metadata'].get('ownerReferences') and not meta['metadata'].get('finalizers') and not meta['metadata'].get('annotations', {}).get('argocd.argoproj.io/tracking-id') and meta['metadata'].get('labels', {}).get('reloader.stakater.com/meta-info') == 'reloader', 'ConfigMap runtime có owner khác.')
    common.require(set(meta.get('data', {})) == {'buildInfo', 'reloaderOptions', 'deploymentInfo'} and not meta.get('binaryData'), 'ConfigMap metadata ngoài schema upstream.')
    deployment_info = json.loads(meta['data']['deploymentInfo'])
    # Upstream chỉ ghi hai tên từ env; đây không phải bằng chứng UID/attestation.
    common.require(deployment_info == {'name': preview.NAME, 'namespace': preview.NAMESPACE}, 'Metadata runtime sai tên/namespace controller.')
    common.require(json.loads(meta['data']['buildInfo']).get('releaseVersion') == 'v1.4.25', 'Metadata runtime sai version Reloader.')
    options = json.loads(meta['data']['reloaderOptions'])
    expected_options = {'autoReloadAll': False, 'reloadStrategy': 'annotations', 'reloadOnCreate': False, 'reloadOnDelete': False,
        'syncAfterRestart': False, 'enableHA': False, 'enableCSIIntegration': False, 'resourcesToIgnore': ['configmaps'],
        'workloadTypesToIgnore': ['jobs', 'cronjobs'], 'enablePProf': False}
    common.require(all(key in options and options[key] == value and type(options[key]) is type(value) for key, value in expected_options.items()), 'Metadata runtime khác flags Secret-only đã review.')
    return {'runtime_verified': True, 'ready_replicas': 1, 'rbac_impersonation_checks': len(checks) + 2, 'rag_opt_in_changed': False}


def operate(action, bundle, module_hashes, run=common.kubectl, can=can_i, expected_source='', expected_state='', wait_seconds=300):
    common.require(action in ('plan', 'apply', 'verify') and 0 <= wait_seconds <= 600, 'Sai action hoặc wait.')
    docs, scan = validate(bundle, module_hashes)
    if action != 'plan': common.require(bundle['published'], 'Sync source chưa ở main; chưa Apply/Verify.')
    boot.prerequisite(run)
    for desired in docs:
        obj = common.get_object(run, desired)
        common.require(obj is not None and obj['spec'] == desired['spec'], 'Bootstrap chưa khớp source.')
        common.owned({k: v for k, v in obj.items() if k != 'operation'})
    desired = docs[1]; app = read_app(run, desired)
    if action == 'verify':
        deadline = time.monotonic() + wait_seconds
        while not healthy(app):
            common.require(app.get('status', {}).get('operationState', {}).get('phase') not in ('Failed', 'Error'), 'Sync lỗi; đối soát trước, không retry/force.')
            common.require(time.monotonic() < deadline, 'Hết thời gian Verify; không tự gửi lại operation.')
            time.sleep(5); app = read_app(run, desired)
    common.require(not app.get('operation'), 'Đã có operation; không Sync chồng.')
    revisions = ['2.2.21', bundle['bootstrap']['revision'], bundle['bootstrap']['revision']]
    common.require(app.get('status', {}).get('sync', {}).get('revisions') == revisions, 'Argo chưa compare đúng main; chờ rồi Plan lại.')
    resources = bundle['resources']; items = [resource(x) for x in resources]
    actual = app.get('status', {}).get('resources', [])
    common.require(len(actual) == 5 and {key(x) for x in actual} == {key(x) for x in items}, 'Inventory Argo không đúng năm object namespaced.')
    objects = [read_object(run, x) for x in items]
    owners = [owner(obj, item) for obj, item in zip(objects, items)]
    existing = sum(x is not None for x in objects)
    common.require(existing in (0, 5), 'Sync dở dang; không Apply lại, đọc operation và Verify trước.')
    if existing == 0:
        common.require(not run(['-n', preview.NAMESPACE, 'get', 'configmap', 'reloader-meta-info', '--ignore-not-found=true', '-o', 'name']).strip(), 'Có metadata Reloader cũ; đối soát trước Sync.')
    source_sha = common.checksum(bundle)
    state_sha = common.checksum({'application_uid': app['metadata']['uid'], 'revisions': revisions, 'owners': owners})
    report = {'status': 'WOULD_CREATE_RELOADER', 'source_sha256': source_sha, 'cluster_state_sha256': state_sha, 'revision': revisions[1],
              'published': bundle['published'], 'missing': bundle['missing'], 'resources': items, 'scan': scan, 'changed': False,
              'sync_requested': False, 'prune': False, 'force': False, 'secret_value_read': False, 'bedrock_called': False, 'runtime_verified': False}
    if action == 'apply': common.require(expected_source == source_sha and expected_state == state_sha, 'Source/state khác Plan; chưa gửi Sync.')
    if existing == 5:
        common.require(healthy(app), 'Objects đã có nhưng App chưa Synced/Healthy; đối soát, không tự Sync lại.')
        return dict(report, status='RELOADER_SYNC_VERIFIED', **verify_runtime(objects, resources, run, can))
    common.require(action != 'verify', 'Chưa có controller để Verify.')
    fresh = read_app(run, desired)
    common.require(fresh['metadata']['uid'] == app['metadata']['uid'] and fresh.get('status', {}).get('sync', {}).get('revisions') == revisions and not fresh.get('operation'), 'Application đổi trong lúc Plan; dừng.')
    # Kiểm lại owner ngay trước operation; không takeover object phát sinh giữa hai lần đọc.
    common.require([owner(read_object(run, x), x) for x in items] == owners, 'Object đổi sau đọc state; Plan lại.')
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'prune': False, 'resources': items,
                 'revisions': revisions, 'syncOptions': desired['spec']['syncPolicy']['syncOptions'], 'syncStrategy': {'apply': {}}}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': fresh['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', preview.APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return report
    try: run(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(report, status='SYNC_REQUEST_UNCERTAIN', changed=True, sync_requested=True)
    return dict(report, status='RELOADER_SYNC_REQUESTED', changed=True, sync_requested=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true')
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    p.add_argument('--artifact-dir', type=Path, default=Path.home() / '.local/share/nt548/reloader-chart-preview')
    p.add_argument('--scan-bundle', type=Path)
    p.add_argument('--ca-bundle', type=Path)
    p.add_argument('--expected-source-sha', default=''); p.add_argument('--expected-state-sha', default='')
    p.add_argument('--wait-seconds', type=int, default=300)
    a = p.parse_args(); module_hashes = globals().get('_module_hashes') or hashes()
    if a.prepare:
        common.require(a.scan_bundle is not None, 'Cần scan-bundle ngoài Git.')
        result = prepare(Path(__file__).resolve().parents[4], a.artifact_dir, a.scan_bundle, module_hashes, a.ca_bundle)
    else:
        common.require(os.geteuid() == 0, 'Remote helper cần Ansible become.')
        result = operate(a.action, json.load(sys.stdin), module_hashes, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha, wait_seconds=a.wait_seconds)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get('status') == 'SYNC_REQUEST_UNCERTAIN' else 0


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'changed': False}, ensure_ascii=False)); sys.exit(2)
