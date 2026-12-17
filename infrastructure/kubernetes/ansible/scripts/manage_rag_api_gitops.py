"""Plan/Apply/Verify bootstrap và Sync RAG API dev qua Argo CD."""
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
import stage_kb_bundle as stage
import preview_rag_api as preview
import rag_api_candidate as candidate
import rag_corpus_compat as corpus
import rag_fake_secret as fake

BOOT = ('gitops/bootstrap/rag-api-dev-project.yaml', 'gitops/bootstrap/rag-api-dev-application.yaml')
SCRIPT = 'infrastructure/kubernetes/ansible/scripts/'
FILES = BOOT + preview.SOURCES + (SCRIPT + 'manage_ebs_csi_bootstrap.py', SCRIPT + 'inspect_kb_handoff.py',
    SCRIPT + 'rag_image_proof.py', SCRIPT + 'stage_kb_bundle.py', SCRIPT + 'preview_rag_api.py',
    SCRIPT + 'prepare_rag_runtime_manifest.py', SCRIPT + 'smoke_rag_api.py', SCRIPT + 'manage_rag_api_gitops.py',
    SCRIPT + 'rag_api_candidate.py', SCRIPT + 'rag_corpus_compat.py', SCRIPT + 'rag_fake_secret.py', SCRIPT + 'fetch_frontend_publication.py',
    'infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml')
APP = 'rag-api-dev'
PROJECT = 'nt548-rag-api-dev'
BASELINE_CONFIGS = {
    'rag-config-7gcfb2hb2b': preview.expected_config(previous=True),
    'rag-config-m5d4828dhk': dict(preview.expected_config(previous=True), RELEASE_ID=candidate.BUDGET_BASELINE_RELEASE_ID),
    'rag-config-47mfkdcg9b': dict(preview.expected_config(), RELEASE_ID=candidate.BUDGET_BASELINE_RELEASE_ID),
    'rag-config-dttfkh42d9': dict(preview.expected_config(), RELEASE_ID=candidate.RECENT_BASELINE_RELEASE_ID),
    candidate.ACTIVE_BASELINE_CONFIG: dict(preview.expected_config(), RELEASE_ID=candidate.ACTIVE_BASELINE_RELEASE_ID)}


def digest(value): return hashlib.sha256(value.replace('\r\n', '\n').encode()).hexdigest()


def prepare(root, hashes, component, kubectl, evidence_dir=None, aws_cli=None, profile='nt548-new', ca_bundle=None):
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    for key, name in [('helper', 'manage_rag_api_gitops.py'), ('common', 'manage_ebs_csi_bootstrap.py'),
                      ('stage', 'stage_kb_bundle.py'), ('oci', 'rag_image_proof.py'), ('preview', 'preview_rag_api.py'),
                      ('candidate', 'rag_api_candidate.py'), ('corpus', 'rag_corpus_compat.py'), ('fake', 'rag_fake_secret.py')]:
        common.require(digest(files[SCRIPT + name]) == hashes[key], 'Helper khác source: ' + key)
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repo.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]) and remote[1] == 'refs/heads/main', 'Không đọc được main.')
    revision = remote[0]
    if git('cat-file', '-e', revision + '^{commit}', allow_missing=True) is None: git('fetch', '--no-tags', 'origin', revision)
    missing = [n for n in FILES if git('show', revision + ':' + n, allow_missing=True) != files[n]]
    objects = preview.render(root, kubectl, {n: files[n] for n in preview.SOURCES})
    preview.validate(objects, files)
    payload = {'docs': [yaml.safe_load(files[n]) for n in BOOT], 'files': files, 'resources': objects,
               'revision': revision, 'published': not missing, 'missing': missing, 'hashes': hashes,
               'source_sha': common.checksum({'files': files, 'hashes': hashes}), 'scan': None}
    if component == 'sync':
        common.require(all(x is not None for x in (evidence_dir, aws_cli, ca_bundle)), 'Sync cần publication evidence, AWS CLI và CA.')
        payload['scan'] = candidate.evidence(evidence_dir, root, aws_cli, profile, ca_bundle)
        candidate.validate_manifest(payload['scan'], json.loads(files['gitops/environments/dev/kb-manifest.json']))
        common.require(git('merge-base', candidate.PUBLICATION_MAIN, revision).strip() == candidate.PUBLICATION_MAIN,
                       'Main không chứa source publisher đã review.')
        context = ('llmops-model-eval-db-design/rag_prototype', 'llmops-model-eval-db-design/.dockerignore',
                   'llmops-model-eval-db-design/datasets_raw/bidding_knowledge_corpus.jsonl')
        common.require(not git('diff', '--name-status', candidate.PUBLICATION_MAIN, revision, '--', *context).strip(),
                       'Context RAG trên main đã đổi; cần candidate CI mới.')
    return payload


def validate(bundle, hashes):
    common.require(set(bundle) == {'docs', 'files', 'resources', 'revision', 'published', 'missing', 'hashes', 'source_sha', 'scan'}, 'Payload sai schema.')
    common.require(bundle['hashes'] == hashes and all(re.fullmatch(r'[a-f0-9]{64}', x or '') for x in hashes.values()), 'Helper khác source.')
    common.require(re.fullmatch(r'[a-f0-9]{40}', bundle['revision']) and type(bundle['published']) is bool and bundle['published'] == (bundle['missing'] == []), 'Sai revision/publish.')
    files = bundle['files']
    common.require(set(files) == set(FILES) and common.checksum({'files': files, 'hashes': hashes}) == bundle['source_sha'], 'Payload source bị đổi.')
    docs = bundle['docs']
    common.require([yaml.safe_load(files[n]) for n in BOOT] == docs and [common.identity(x) for x in docs] == ['AppProject/' + PROJECT, 'Application/' + APP], 'Sai bootstrap source.')
    for obj in docs:
        meta = obj['metadata']
        common.require(obj['apiVersion'] == 'argoproj.io/v1alpha1' and meta.get('namespace') == 'argocd' and meta.get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap' and not meta.get('ownerReferences') and not meta.get('finalizers'), 'Sai bootstrap owner.')
    project, app = (x['spec'] for x in docs)
    dest = {'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}
    common.require(project.get('sourceRepos') == [common.REPO] and project.get('destinations') == [dest] and project.get('clusterResourceWhitelist') == [] and project.get('namespaceResourceWhitelist') == [{'group': '', 'kind': 'ConfigMap'}, {'group': '', 'kind': 'Service'}, {'group': 'apps', 'kind': 'Deployment'}], 'Project ngoài phạm vi.')
    common.require(app.get('project') == PROJECT and app.get('destination') == dest and app.get('source') == {'repoURL': common.REPO, 'targetRevision': 'main', 'path': 'gitops/environments/dev'} and app.get('syncPolicy') == {'automated': {'prune': True, 'selfHeal': True}, 'syncOptions': ['FailOnSharedResource=true', 'RespectIgnoreDifferences=true', 'PruneLast=true']} and app.get('ignoreDifferences') == fake.IGNORE and set(app) == {'project', 'destination', 'source', 'syncPolicy', 'ignoreDifferences'}, 'Application sai nguồn/policy hoặc ignore quá rộng.')
    preview.validate(bundle['resources'], files)
    return docs


def prerequisite(run):
    common.require(run(['get', '--raw=/readyz']).strip() == 'ok', 'API chưa ready.')
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(ns['metadata']['uid'] == stage.NAMESPACE_UID, 'Sai cluster Sydney.')
    nodes = json.loads(run(['get', 'nodes', '-o', 'json']))['items']
    common.require({x['metadata']['name'] for x in nodes} == {'control-plane', 'worker-1', 'worker-2'} and all(any(c['type'] == 'Ready' and c['status'] == 'True' for c in x['status']['conditions']) for x in nodes), 'Cần ba node Ready.')
    common.require(run(['get', 'namespace', 'rag-dev', '-o', 'name']).strip() == 'namespace/rag-dev', 'Thiếu namespace.')
    run(['-n', 'argocd', 'get', 'secret', 'repo-nt548-github', '-o', 'name'])
    for name in ('qdrant-dev', 'rag-kb-restore-dev'):
        app = json.loads(run(['-n', 'argocd', 'get', 'application', name, '-o', 'json']))
        common.require(app.get('status', {}).get('sync', {}).get('status') == 'Synced' and app.get('status', {}).get('health', {}).get('status') == 'Healthy', name + ' chưa khỏe.')
    job = json.loads(run(['-n', 'rag-dev', 'get', 'job', stage.JOB, '-o', 'json']))
    common.require(job.get('status', {}).get('succeeded') == 1, 'Job restore chưa thành công.')
    logs = run(['-n', 'rag-dev', 'logs', 'job/' + stage.JOB, '-c', 'restore'])
    result = json.loads(logs.strip().splitlines()[-1])
    common.require(result.get('status') == 'KB_RESTORE_VERIFIED' and result.get('snapshot_id') == stage.SNAPSHOT and result.get('documents') == 405 and result.get('chunks') == 21904 and result.get('manifest_canonical_sha256') == preview.CANONICAL, 'Bằng chứng KB khác snapshot.')
    claim = json.loads(run(['-n', 'rag-dev', 'get', 'pvc', 'qdrant-storage-qdrant-0', '-o', 'json']))
    common.require(claim.get('status', {}).get('phase') == 'Bound', 'PVC Qdrant chưa Bound.')
    return {'job_uid': job['metadata']['uid'], 'pvc_uid': claim['metadata']['uid']}


def key(obj): return (obj['apiVersion'].split('/')[0] if '/' in obj['apiVersion'] else '', obj['kind'], obj['metadata'].get('namespace', ''), obj['metadata']['name'])


def validate_scan(scan):
    candidate.validate_scan(scan)


def bootstrap_update(current, desired):
    # Object được bootstrap bằng create; cập nhật có CAS, không chiếm field bằng force SSA.
    meta = current['metadata']
    common.require(meta.get('uid') and meta.get('resourceVersion'), 'Bootstrap thiếu UID/resourceVersion.')
    patch = [{'op': 'test', 'path': '/metadata/uid', 'value': meta['uid']},
             {'op': 'test', 'path': '/metadata/resourceVersion', 'value': meta['resourceVersion']},
             {'op': 'test', 'path': '/spec', 'value': current['spec']},
             {'op': 'replace', 'path': '/spec', 'value': desired['spec']}]
    return ['-n', 'argocd', 'patch', desired['kind'], desired['metadata']['name'], '--type=json',
            '--field-manager=nt548-gitops-bootstrap', '-p', json.dumps(patch), '-o', 'name']


def operate(component, action, bundle, hashes, run=common.kubectl, expected_source='', expected_state=''):
    common.require(component in ('bootstrap', 'sync') and action in ('plan', 'apply', 'verify'), 'Sai component/action.')
    docs = validate(bundle, hashes)
    if action != 'plan': common.require(bundle['published'], 'Source chưa khớp main.')
    kb = prerequisite(run)
    states = [common.get_object(run, obj) for obj in docs]
    for item in states:
        checked = copy.deepcopy(item)
        if checked and component == 'sync' and action == 'verify' and checked.get('kind') == 'Application': checked.pop('operation', None)
        common.owned(checked)
    if component == 'bootstrap':
        if states[1] is None:
            for obj in bundle['resources']:
                k = key(obj); kind = k[1] + ('.' + k[0] if k[0] else '')
                common.require(not run(['-n', 'rag-dev', 'get', kind, k[3], '--ignore-not-found=true', '-o', 'name']).strip(), 'Object đã tồn tại: ' + k[3])
        state = common.checksum({'objects': common.state_hash(states), 'kb': kb})
        ops = [{'object': common.identity(w), 'operation': 'CREATE' if c is None else 'NO_CHANGE' if c['spec'] == w['spec'] else 'UPDATE'} for w, c in zip(docs, states)]
        out = {'status': 'RAG_API_BOOTSTRAP_PLAN', 'changed': False, 'source_sha256': bundle['source_sha'], 'cluster_state_sha256': state, 'revision': bundle['revision'], 'published': bundle['published'], 'missing': bundle['missing'], 'operations': ops, 'sync_requested': False}
        if action == 'verify':
            common.require(all(x['operation'] == 'NO_CHANGE' for x in ops), 'Bootstrap chưa khớp.')
            return dict(out, status='RAG_API_BOOTSTRAP_VERIFIED')
        for want, current, op in zip(docs, states, ops):
            if op['operation'] == 'CREATE':
                run(['create', '--dry-run=server', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], want)
            elif op['operation'] == 'UPDATE':
                run(bootstrap_update(current, want) + ['--dry-run=server'])
        if action == 'plan': return out
        common.require(expected_source == bundle['source_sha'] and expected_state == state, 'Source/state khác Plan.')
        attempted, applied = [], []
        try:
            for want, previous, op in zip(docs, states, ops):
                if op['operation'] == 'NO_CHANGE': continue
                current = common.get_object(run, want); common.owned(current)
                common.require(common.state_hash([current]) == common.state_hash([previous]), 'Object đổi sau Plan.')
                obj = copy.deepcopy(want); attempted.append(common.identity(obj))
                if current is None: run(['create', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], obj)
                else: run(bootstrap_update(current, want))
                applied.append(common.identity(obj))
            for want in docs:
                current = common.get_object(run, want); common.owned(current)
                common.require(current is not None and current['spec'] == want['spec'], 'Bootstrap sau Apply chưa khớp source; đối soát, không retry.')
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            return dict(out, status='PARTIAL_APPLY_REVIEW_REQUIRED', changed=bool(attempted), attempted=attempted, applied=applied, message=str(exc))
        return dict(out, status='RAG_API_BOOTSTRAP_APPLIED', changed=bool(applied), applied=applied)
    return sync(action, bundle, docs, states, kb, run, expected_source, expected_state)


def normalized_deployment(spec):
    """Bỏ đúng các default API đã biết; giữ drift thật để chặn."""
    result = fake.strip_marker(spec)
    def default(obj, name, value):
        if name in obj:
            common.require(obj[name] == value, 'Deployment khác default đã review: ' + name)
            obj.pop(name)
    default(result, 'progressDeadlineSeconds', 600)
    template = result['template']; default(template['metadata'], 'creationTimestamp', None)
    pod = template['spec']
    for name, value in {'dnsPolicy': 'ClusterFirst', 'restartPolicy': 'Always', 'schedulerName': 'default-scheduler',
                        'terminationGracePeriodSeconds': 30}.items(): default(pod, name, value)
    common.require(len(pod['containers']) == 1, 'Deployment có container ngoài phạm vi.')
    container = pod['containers'][0]
    for value in pod['containers'] + pod.get('initContainers', []):
        default(value, 'terminationMessagePath', '/dev/termination-log'); default(value, 'terminationMessagePolicy', 'File')
    for name in ('startupProbe', 'readinessProbe', 'livenessProbe'):
        default(container[name], 'successThreshold', 1); default(container[name], 'initialDelaySeconds', 0)
        default(container[name]['httpGet'], 'scheme', 'HTTP')
    for volume in pod['volumes']:
        if 'configMap' in volume: default(volume['configMap'], 'defaultMode', 420)
        if 'emptyDir' in volume: default(volume['emptyDir'], 'medium', '')
        if 'persistentVolumeClaim' in volume: default(volume['persistentVolumeClaim'], 'readOnly', False)
    return result


def check_workloads(objects, resources, previous_config=None, allow_disconnected=False, allow_unmounted=False):
    wanted = {key(x): x for x in resources}; live = {key(x): x for x in objects if x}
    for ident, want in wanted.items():
        current = live.get(ident)
        if current is None:
            common.require(previous_config is not None and want['kind'] == 'ConfigMap' and
                want.get('data') == preview.expected_config(), 'Thiếu object ngoài ConfigMap mới.')
            continue
        if want['kind'] == 'ConfigMap':
            common.require(current.get('data') == want.get('data') and not current.get('binaryData'), 'ConfigMap drift ngoài release ID.')
        elif want['kind'] == 'Service':
            spec = current.get('spec', {})
            common.require(spec.get('selector') == want['spec']['selector'] and spec.get('ports') == want['spec']['ports'] and
                spec.get('type', 'ClusterIP') == 'ClusterIP' and not any(spec.get(n) for n in ('externalIPs', 'externalName', 'loadBalancerIP')),
                'Service drift hoặc public ngoài phạm vi.')
    deploy = next(x for x in objects if x and x['kind'] == 'Deployment'); status = deploy.get('status', {})
    common.require(status.get('observedGeneration', 0) >= deploy['metadata']['generation'], 'Deployment chưa nhận generation hiện tại.')
    desired = copy.deepcopy(next(x for x in resources if x['kind'] == 'Deployment')['spec'])
    spec = normalized_deployment(deploy['spec']); container = spec['template']['spec']['containers'][0]
    live_pod = spec['template']['spec']
    volume_names = [x.get('name') for x in live_pod.get('volumes', [])]
    mount_names = [x.get('name') for x in container.get('volumeMounts', [])]
    mounted = 'budget-ledger' in volume_names or 'budget-ledger' in mount_names
    if not mounted and (allow_unmounted or previous_config is not None):
        target = desired['template']['spec']
        target['volumes'].remove(preview.BUDGET_VOLUME)
        target['containers'][0]['volumeMounts'].remove(preview.BUDGET_MOUNT)
    connected = fake.connected(deploy)
    if not connected:
        common.require(allow_disconnected or previous_config is not None, 'RAG chưa nạp Secret giả.')
        desired['template']['spec']['containers'][0]['env'] = copy.deepcopy(fake.BASE_ENV)
    if previous_config is not None:
        name = previous_config['metadata']['name']
        if name == candidate.ACTIVE_BASELINE_CONFIG:
            common.require(previous_config.get('data') == BASELINE_CONFIGS[name], 'ConfigMap baseline hiện hành đã đổi.')
            common.require(mounted and connected and status.get('readyReplicas') == 1
                           and status.get('updatedReplicas') == 1, 'Baseline hiện hành chưa Ready/đủ mount.')
            baseline = desired['template']['spec']
            baseline['initContainers'][0]['image'] = candidate.ACTIVE_BASELINE_IMAGE
            baseline['containers'][0]['image'] = candidate.ACTIVE_BASELINE_IMAGE
            baseline['containers'][0]['envFrom'] = [{'configMapRef': {'name': name}}]
            common.require(spec == desired, 'Baseline hiện hành drift ngoài image/config đã review.')
            return connected
        if name in ('rag-config-47mfkdcg9b', 'rag-config-dttfkh42d9'):
            common.require(previous_config.get('data') == BASELINE_CONFIGS[name], 'ConfigMap baseline đã đổi.')
            common.require(status.get('readyReplicas') == 1 and status.get('updatedReplicas') == 1,
                           'Baseline budget chưa Ready ổn định.')
            baseline = desired['template']['spec']
            image = candidate.RECENT_BASELINE_IMAGE if name == 'rag-config-dttfkh42d9' else candidate.BUDGET_BASELINE_IMAGE
            baseline['initContainers'][0]['image'] = image
            baseline['containers'][0]['image'] = image
            baseline['containers'][0]['envFrom'] = [{'configMapRef': {'name': name}}]
            common.require(connected and spec == desired, 'Baseline budget drift ngoài image/config đã review.')
            return connected
        failed_baseline = name == 'rag-config-m5d4828dhk'
        common.require(name in BASELINE_CONFIGS and previous_config.get('data') == BASELINE_CONFIGS[name], 'ConfigMap không phải baseline đã review.')
        expected_image = candidate.BUDGET_BASELINE_IMAGE if failed_baseline else candidate.PREVIOUS_IMAGE
        expected_ready = 0 if failed_baseline else 1
        common.require(status.get('readyReplicas', 0) == expected_ready, 'Baseline readiness khác trạng thái đã review.')
        legacy = desired['template']['spec']; legacy.pop('initContainers')
        legacy['volumes'] = [v for v in legacy['volumes'] if v['name'] != 'runtime-corpus']
        legacy_container = legacy['containers'][0]
        legacy_container['volumeMounts'] = [v for v in legacy_container['volumeMounts'] if v['name'] != 'runtime-corpus']
        legacy_container['image'] = expected_image
        legacy_container['envFrom'] = [{'configMapRef': {'name': name}}]
    else:
        common.require(status.get('readyReplicas') == 1 and status.get('updatedReplicas') == 1, 'RAG chưa Ready ổn định.')
    common.require(spec == desired, 'Deployment drift ngoài bản chuyển đổi corpus đã review; dừng đối soát.')
    return connected


def budget_state(run, mounted):
    """Đối chiếu PVC do Argo sở hữu; không đọc hay khởi tạo ledger."""
    project = json.loads(run(['-n', 'argocd', 'get', 'appproject', 'nt548-rag-budget-dev', '-o', 'json']))
    project_spec = project.get('spec', {})
    common.require(project.get('metadata', {}).get('uid') and project['metadata'].get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap'
        and project_spec.get('sourceRepos') == [common.REPO] and project_spec.get('destinations') == [{'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}]
        and project_spec.get('clusterResourceWhitelist') == [] and project_spec.get('namespaceResourceWhitelist') == [{'group': '', 'kind': 'PersistentVolumeClaim'}],
        'AppProject ledger sai owner hoặc phạm vi.')
    app = json.loads(run(['-n', 'argocd', 'get', 'application', 'rag-budget-dev', '-o', 'json']))
    common.require(app.get('spec', {}).get('project') == 'nt548-rag-budget-dev'
        and app['spec'].get('source') == {'repoURL': common.REPO, 'targetRevision': 'main', 'path': 'gitops/apps/rag-budget/dev'}
        and app.get('status', {}).get('sync', {}).get('status') == 'Synced'
        and 'automated' not in app['spec'].get('syncPolicy', {}) and not app.get('operation')
        and app.get('metadata', {}).get('uid') and app['metadata'].get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap',
        'Application PVC ledger chưa Synced hoặc sai nguồn/owner.')
    csi = json.loads(run(['-n', 'argocd', 'get', 'application', 'platform-ebs-csi', '-o', 'json']))
    common.require(csi.get('status', {}).get('sync', {}).get('status') == 'Synced'
        and csi.get('status', {}).get('health', {}).get('status') == 'Healthy', 'EBS CSI chưa sẵn sàng.')
    sc = json.loads(run(['get', 'storageclass', 'nt548-ebs-gp3-retain', '-o', 'json']))
    common.require(sc.get('provisioner') == 'ebs.csi.aws.com' and sc.get('reclaimPolicy') == 'Retain'
        and sc.get('volumeBindingMode') == 'WaitForFirstConsumer'
        and sc.get('parameters', {}).get('encrypted') == 'true' and sc.get('parameters', {}).get('type') == 'gp3', 'StorageClass ledger sai.')
    claim = json.loads(run(['-n', 'rag-dev', 'get', 'pvc', 'rag-budget-ledger', '-o', 'json']))
    meta, spec = claim['metadata'], claim['spec']
    common.require(meta.get('uid') and meta.get('resourceVersion') and not meta.get('deletionTimestamp')
        and meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == 'rag-budget-dev:/PersistentVolumeClaim:rag-dev/rag-budget-ledger'
        and meta.get('annotations', {}).get('argocd.argoproj.io/sync-options') == 'Prune=false,Delete=false'
        and spec.get('storageClassName') == 'nt548-ebs-gp3-retain' and spec.get('accessModes') == ['ReadWriteOnce']
        and spec.get('resources', {}).get('requests', {}).get('storage') == '1Gi'
        and spec.get('volumeMode', 'Filesystem') == 'Filesystem', 'PVC ledger sai owner hoặc cấu hình.')
    pods = json.loads(run(['-n', 'rag-dev', 'get', 'pods', '-o', 'json']))['items']
    users = [p for p in pods if any(v.get('persistentVolumeClaim', {}).get('claimName') == 'rag-budget-ledger'
                                   for v in p.get('spec', {}).get('volumes', []))]
    state = {'claim_uid': meta['uid'], 'claim_version': meta['resourceVersion'], 'phase': claim.get('status', {}).get('phase'),
             'storage_uid': sc['metadata']['uid'], 'storage_version': sc['metadata']['resourceVersion'],
             'app_uid': app['metadata']['uid'], 'project_uid': project['metadata']['uid']}
    if not mounted:
        common.require(state['phase'] == 'Pending' and not spec.get('volumeName') and not users,
                       'PVC đã được gắn hoặc có Pod dùng; dừng đối soát dữ liệu trước.')
        return state
    common.require(state['phase'] == 'Bound' and spec.get('volumeName') and len(users) == 1,
                   'PVC chưa Bound hoặc có nhiều Pod dùng ledger.')
    pod = users[0]
    common.require(not pod['metadata'].get('deletionTimestamp') and pod['metadata'].get('labels', {}).get('app.kubernetes.io/name') == 'rag-api'
        and any(x.get('kind') == 'ReplicaSet' and x.get('controller') for x in pod['metadata'].get('ownerReferences', []))
        and pod.get('status', {}).get('phase') == 'Running'
        and any(c.get('type') == 'Ready' and c.get('status') == 'True' for c in pod.get('status', {}).get('conditions', [])), 'Pod dùng PVC không phải RAG Ready duy nhất.')
    pv = json.loads(run(['get', 'pv', spec['volumeName'], '-o', 'json']))
    pv_spec = pv['spec']; csi_spec = pv_spec.get('csi', {})
    common.require(pv.get('status', {}).get('phase') == 'Bound' and pv_spec.get('claimRef', {}).get('uid') == meta['uid']
        and pv_spec.get('storageClassName') == 'nt548-ebs-gp3-retain' and pv_spec.get('persistentVolumeReclaimPolicy') == 'Retain'
        and pv_spec.get('capacity', {}).get('storage') == '1Gi' and csi_spec.get('driver') == 'ebs.csi.aws.com'
        and re.fullmatch(r'vol-[0-9a-f]+', csi_spec.get('volumeHandle', '')), 'PV ledger không khớp PVC/EBS Retain.')
    return dict(state, pod_uid=pod['metadata']['uid'], pod_name=pod['metadata']['name'], pv_uid=pv['metadata']['uid'],
                volume_id=csi_spec['volumeHandle'])


def budget_mount_probe(run, pod_name):
    common.require(re.fullmatch(r'rag-api-[a-z0-9-]+', pod_name or ''), 'Sai tên Pod RAG.')
    # Kiểm mount; nếu đã khởi tạo, đọc trạng thái ledger nhưng không reset.
    code = ("import json,os; p='/app/budget'; "
            "print(json.dumps({'mounted':os.path.ismount(p),'writable':os.access(p,os.W_OK|os.X_OK),"
            "'ledger_file_exists':os.path.lexists(p+'/bedrock.sqlite')}))")
    result = json.loads(run(['-n', 'rag-dev', 'exec', pod_name, '-c', 'rag-api', '--', 'python', '-c', code]))
    common.require(isinstance(result, dict) and result.get('mounted') is True and result.get('writable') is True
                   and type(result.get('ledger_file_exists')) is bool and len(result) == 3,
                   'Mount chưa sẵn sàng; dừng đối soát.')
    if result['ledger_file_exists']:
        status = json.loads(run(['-n', 'rag-dev', 'exec', pod_name, '-c', 'rag-api', '--',
                                 'python', '-m', 'rag_prototype.bedrock_budget', '--status',
                                 '--path', '/app/budget/bedrock.sqlite']))
        common.require(isinstance(status, dict) and status.get('status') == 'BUDGET_LEDGER_STATUS'
                       and all(type(status.get(k)) is int for k in ('budget_microusd', 'max_calls', 'reserved_microusd', 'calls_reserved'))
                       and 0 < status['budget_microusd'] <= 5_000_000 and 0 < status['max_calls'] <= 100
                       and 0 <= status['reserved_microusd'] <= status['budget_microusd']
                       and 0 <= status['calls_reserved'] <= status['max_calls'],
                       'Ledger không hợp lệ; dừng đối soát, không reset.')
        result['ledger'] = status
    return result


def sync(action, bundle, docs, states, kb, run, expected_source, expected_state):
    common.require(all(c is not None and c['spec'] == w['spec'] for w, c in zip(docs, states)), 'Bootstrap chưa Verify.')
    validate_scan(bundle['scan'])
    candidate.validate_manifest(bundle['scan'], json.loads(bundle['files']['gitops/environments/dev/kb-manifest.json']))
    secret_metadata = fake.prerequisite(run, metadata_only=True)
    resources = bundle['resources']; app = states[1]
    common.require(not app.get('operation') or action == 'verify', 'Application đang Sync.')
    common.require(app.get('status', {}).get('sync', {}).get('revision') == bundle['revision'], 'Argo chưa compare revision.')
    errors = [x.get('type', '') for x in app.get('status', {}).get('conditions', []) if x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning']
    common.require(not errors, 'Argo có lỗi hoặc shared resource.')
    keys = [key(x) for x in resources]
    inventory = {(x.get('group', ''), x['kind'], x['namespace'], x['name']) for x in app.get('status', {}).get('resources', [])}
    extra = inventory - set(keys)
    missing = set(keys) - inventory
    new_config = next((k for k in keys if k[:3] == ('', 'ConfigMap', 'rag-dev') and k[3].startswith('rag-config-')), None)
    draft_budget = (action == 'plan' and not bundle['published'] and missing == {new_config}
                    and extra in ({('', 'ConfigMap', 'rag-dev', 'rag-config-47mfkdcg9b')}, {('', 'ConfigMap', 'rag-dev', 'rag-config-dttfkh42d9')}, {('', 'ConfigMap', 'rag-dev', candidate.ACTIVE_BASELINE_CONFIG)}))
    common.require((not missing or draft_budget) and len(extra) <= 2 and all(x[:3] == ('', 'ConfigMap', 'rag-dev') and x[3] in BASELINE_CONFIGS for x in extra),
        'Inventory ngoài bốn object mới và tối đa hai ConfigMap baseline đã review.')
    desired = [{'group': k[0], 'kind': k[1], 'namespace': k[2], 'name': k[3]} for k in keys]
    objects = []
    for ident in keys + sorted(extra):
        group, kind, namespace, name = ident
        raw = run(['-n', namespace, 'get', kind + ('.' + group if group else ''), name, '--ignore-not-found=true', '-o', 'json'])
        current = json.loads(raw) if raw.strip() else None
        if current:
            meta = current['metadata']; tracking = f'{APP}:{group}/{kind}:rag-dev/{name}'
            common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == tracking and
                not meta.get('ownerReferences') and not meta.get('deletionTimestamp'), 'Object sai owner hoặc đang bị xóa.')
        objects.append(current)
    previous_objects = objects[len(keys):]
    for previous_obj in previous_objects:
        common.require(previous_obj is not None and previous_obj.get('data') == BASELINE_CONFIGS[previous_obj['metadata']['name']] and
            not previous_obj.get('binaryData'), 'ConfigMap cũ khác baseline; không prune.')
    live_deployment = next((x for x in objects[:len(keys)] if x and x['kind'] == 'Deployment'), None)
    live_pod = live_deployment['spec']['template']['spec'] if live_deployment else {}
    budget_mounted = any(v.get('name') == 'budget-ledger' for v in live_pod.get('volumes', [])) or any(
        v.get('name') == 'budget-ledger' for c in live_pod.get('containers', []) for v in c.get('volumeMounts', []))
    budget_metadata = budget_state(run, mounted=budget_mounted)
    refs = live_deployment['spec']['template']['spec']['containers'][0].get('envFrom', []) if live_deployment else []
    previous = next((x for x in previous_objects if refs == [{'configMapRef': {'name': x['metadata']['name']}}]), None)
    common.require(not extra or previous is not None, 'Chuyển đổi đang dở; không tự lặp Sync.')
    state = common.checksum({'app_uid': app['metadata']['uid'], 'revision': bundle['revision'], 'kb': kb,
        'objects': [None if x is None else {'uid': x['metadata']['uid'], 'version': x['metadata']['resourceVersion']} for x in objects],
        'secret_metadata': secret_metadata, 'budget_metadata': budget_metadata})
    source = common.checksum({'source': bundle['source_sha'], 'scan': bundle['scan'], 'resources': resources})
    out = {'status': 'WOULD_SYNC_RAG_API', 'changed': False, 'source_sha256': source, 'cluster_state_sha256': state,
           'revision': bundle['revision'], 'prune': False, 'provider': 'mock', 'bedrock_called': False, 'new_pvc': False,
           'image': candidate.IMAGE, 'quality_verified': False, 'release_eligible': False, 'published': bundle['published'],
           'secret_metadata': secret_metadata, 'secret_value_logged': False, 'budget_metadata': budget_metadata,
           'ledger_initialized': 'NOT_CHECKED'}
    if action == 'verify':
        common.require(not extra and all(objects) and app.get('status', {}).get('sync', {}).get('status') == 'Synced' and
            app.get('status', {}).get('health', {}).get('status') == 'Healthy', 'API chưa Synced/Healthy hoặc còn ConfigMap cũ.')
        check_workloads(objects, resources)
        mount_check = budget_mount_probe(run, budget_metadata.get('pod_name'))
        return dict(out, status='RAG_API_DEPLOYMENT_VERIFIED', readiness_http_tested=False, retrieval_tested=False,
                    secret_env_tested=False, budget_mount=mount_check)
    if all(x is None for x in objects):
        selected = desired; mode = 'CREATE_ALL'; prune = False
    elif previous is not None:
        check_workloads(objects[:len(keys)], resources, previous)
        new_cm = next(x for x in desired if x['kind'] == 'ConfigMap' and x['name'].startswith('rag-config-'))
        common.require(objects[keys.index(('', 'ConfigMap', 'rag-dev', new_cm['name']))] is None,
                       'ConfigMap mới đã có; đối soát chuyển đổi trước khi Sync lại.')
        prune_resources = [dict(zip(('group', 'kind', 'namespace', 'name'), ident)) for ident in sorted(extra)]
        selected = [new_cm, next(x for x in desired if x['kind'] == 'Deployment'), *prune_resources]
        budget_rollout = previous['metadata']['name'] in ('rag-config-47mfkdcg9b', 'rag-config-dttfkh42d9', candidate.ACTIVE_BASELINE_CONFIG)
        mode = 'UPDATE_BUDGET_IMAGE' if budget_rollout else 'RECOVER_CORPUS_COMPATIBILITY'; prune = True
        new_values = next(x['data'] for x in resources if x['kind'] == 'ConfigMap' and x['metadata']['name'] == new_cm['name'])
        changed_keys = sorted(k for k in new_values if new_values[k] != previous['data'].get(k))
        out.update(status='WOULD_UPDATE_RAG_BUDGET_IMAGE' if budget_rollout else 'WOULD_RECOVER_RAG_CORPUS_COMPATIBILITY', previous_image=live_deployment['spec']['template']['spec']['containers'][0]['image'],
            corpus_source_sha256=corpus.SOURCE_SHA, corpus_kb_sha256=corpus.KB_SHA,
            configmap_change={'create': new_cm['name'], 'prune': [x['name'] for x in prune_resources], 'changed_keys': changed_keys},
            operations=[{'kind':'ConfigMap','name':new_cm['name'],'operation':'CREATE'},
                        {'kind':'Deployment','name':'rag-api','operation':'UPDATE_IMAGE_AND_RELEASE' if budget_rollout else 'UPDATE_IMAGE_CONFIG_CORPUS_AND_FAKE_SECRET'}] +
                       [{'kind':'ConfigMap','name':x['name'],'operation':'PRUNE_LAST'} for x in prune_resources])

    else:
        common.require(all(objects), 'Workload chỉ tồn tại một phần; đối soát trước.')
        connected = check_workloads(objects, resources, allow_disconnected=True, allow_unmounted=True)
        sync_status = app.get('status', {}).get('sync', {}).get('status')
        common.require(app.get('status', {}).get('health', {}).get('status') == 'Healthy', 'Bản đang chạy chưa khỏe; không Sync lại.')
        if connected and budget_mounted:
            common.require(sync_status == 'Synced', 'Bản đã nối Secret chưa Synced; đối soát trước.')
            return dict(out, status='RAG_API_ALREADY_CURRENT', sync_resources=[], mode='NO_CHANGE')
        if connected and not budget_mounted:
            common.require(sync_status in ('Synced', 'OutOfSync'), 'Argo chưa xác định diff của baseline; không Sync.')
            selected = [next(x for x in desired if x['kind'] == 'Deployment')]; mode = 'MOUNT_BUDGET_LEDGER'; prune = False
            out.update(status='WOULD_MOUNT_RAG_BUDGET_LEDGER', restart_required=True, new_ebs_possible=True,
                operations=[{'kind': 'Deployment', 'name': 'rag-api', 'operation': 'MOUNT_BUDGET_PVC'}])
        else:
            common.require(budget_mounted, 'Không nối Secret và mount ledger trong cùng một lượt.')
            # Chỉ xử lý đường nối Secret khi PVC đã gắn, không trộn hai thay đổi.
            common.require(sync_status in ('Synced', 'OutOfSync'), 'Argo chưa xác định diff của baseline; không Sync.')
            selected = [next(x for x in desired if x['kind'] == 'Deployment')]; mode = 'CONNECT_FAKE_SECRET'; prune = False
            out.update(status='WOULD_CONNECT_RAG_FAKE_SECRET', restart_required=True,
                operations=[{'kind': 'Deployment', 'name': 'rag-api', 'operation': 'ADD_SECRET_REF_AND_RELOADER_OPT_IN'}])
    out.update(mode=mode, sync_resources=selected, prune=prune)
    options = list(docs[1]['spec']['syncPolicy']['syncOptions'])
    if prune and 'PruneLast=true' not in options:
        options.append('PruneLast=true')
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'prune': prune,
        'resources': selected, 'syncOptions': options, 'syncStrategy': {'apply': {}}, 'revision': bundle['revision']}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return out
    common.require(expected_source == source and expected_state == state, 'Source/state khác Plan.')
    common.require(fake.prerequisite(run, metadata_only=True) == secret_metadata, 'Secret/ESO/Reloader đổi sau Plan; dừng trước Sync.')
    common.require(budget_state(run, mounted=budget_mounted) == budget_metadata, 'PVC/Pod ledger đổi sau Plan; dừng trước Sync.')
    try: run(args)
    except (ValueError, OSError, subprocess.SubprocessError): return dict(out, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(out, status='RAG_API_SYNC_REQUESTED', changed=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true'); p.add_argument('--component', choices=('bootstrap', 'sync'), required=True)
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan'); p.add_argument('--kubectl', type=Path)
    p.add_argument('--evidence-dir', type=Path); p.add_argument('--aws-cli', type=Path)
    p.add_argument('--aws-profile', default='nt548-new'); p.add_argument('--ca-bundle', type=Path)
    p.add_argument('--expected-source-sha', default=''); p.add_argument('--expected-state-sha', default='')
    a = p.parse_args()
    hashes = {'helper': globals().get('_helper_sha') or digest(Path(__file__).read_text(encoding='utf-8')),
              'common': globals().get('_common_sha') or digest(Path(common.__file__).read_text(encoding='utf-8')),
              'stage': globals().get('_stage_sha') or digest(Path(stage.__file__).read_text(encoding='utf-8')),
              'oci': globals().get('_oci_sha') or digest(Path(stage.oci.__file__).read_text(encoding='utf-8')),
              'preview': globals().get('_preview_sha') or digest(Path(preview.__file__).read_text(encoding='utf-8')),
              'candidate': globals().get('_candidate_sha') or digest(Path(candidate.__file__).read_text(encoding='utf-8')),
              'corpus': globals().get('_corpus_sha') or digest(Path(corpus.__file__).read_text(encoding='utf-8')),
              'fake': globals().get('_fake_sha') or digest(Path(fake.__file__).read_text(encoding='utf-8'))}
    if a.prepare:
        common.require(a.kubectl is not None, 'Cần kubectl để render.')
        result = prepare(Path(__file__).resolve().parents[4], hashes, a.component, a.kubectl, a.evidence_dir, a.aws_cli, a.aws_profile, a.ca_bundle)
    else:
        common.require(os.geteuid() == 0, 'Cần root qua Ansible trên control-plane.')
        result = operate(a.component, a.action, json.load(sys.stdin), hashes, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') in ('PARTIAL_APPLY_REVIEW_REQUIRED', 'SYNC_REQUEST_UNCERTAIN'))


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, IndexError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False)); sys.exit(1)
