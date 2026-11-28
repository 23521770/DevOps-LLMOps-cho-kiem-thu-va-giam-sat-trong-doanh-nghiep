"""Plan/Apply/Verify bootstrap và Sync RAG API dev qua Argo CD."""
import argparse
import copy
from datetime import datetime, timezone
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

BOOT = ('gitops/bootstrap/rag-api-dev-project.yaml', 'gitops/bootstrap/rag-api-dev-application.yaml')
SCRIPT = 'infrastructure/kubernetes/ansible/scripts/'
FILES = BOOT + preview.SOURCES + (SCRIPT + 'manage_ebs_csi_bootstrap.py', SCRIPT + 'inspect_kb_handoff.py',
    SCRIPT + 'rag_image_proof.py', SCRIPT + 'stage_kb_bundle.py', SCRIPT + 'preview_rag_api.py',
    SCRIPT + 'prepare_rag_runtime_manifest.py', SCRIPT + 'smoke_rag_api.py', SCRIPT + 'manage_rag_api_gitops.py',
    'infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml')
APP = 'rag-api-dev'
PROJECT = 'nt548-rag-api-dev'


def digest(value): return hashlib.sha256(value.replace('\r\n', '\n').encode()).hexdigest()


def prepare(root, hashes, component, kubectl, report=None, proof_path=None, db_metadata=None):
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    for key, name in [('helper', 'manage_rag_api_gitops.py'), ('common', 'manage_ebs_csi_bootstrap.py'),
                      ('stage', 'stage_kb_bundle.py'), ('oci', 'rag_image_proof.py'), ('preview', 'preview_rag_api.py')]:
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
        common.require(report is not None, 'Sync cần report Trivy.')
        report_sha = stage.check_scan(report, proof_path=proof_path, db_metadata_path=db_metadata)
        data = json.loads(report.read_text(encoding='utf-8'))
        _, proof_sha = stage.load_proof(proof_path) if proof_path else (None, None)
        _, db_sha = stage.load_db_metadata(db_metadata) if db_metadata else (None, None)
        payload['scan'] = {'sha256': report_sha, 'created_at': data['CreatedAt'], 'image': stage.IMAGE_DIGEST,
            'report_image': data['Metadata']['ImageID'], 'artifact': data['ArtifactName'],
            'proof': proof_path.read_text(encoding='utf-8') if proof_path else None, 'proof_sha': proof_sha,
            'db_metadata': db_metadata.read_text(encoding='utf-8') if db_metadata else None, 'db_sha': db_sha}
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
    common.require(app.get('project') == PROJECT and app.get('destination') == dest and app.get('source') == {'repoURL': common.REPO, 'targetRevision': 'main', 'path': 'gitops/environments/dev'} and app.get('syncPolicy') == {'syncOptions': ['FailOnSharedResource=true']}, 'Application sai nguồn/policy.')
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
    common.require(isinstance(scan, dict) and scan.get('image') == stage.IMAGE_DIGEST == stage.oci.INDEX and re.fullmatch(r'[a-f0-9]{64}', scan.get('sha256', '')), 'Thiếu scan image.')
    if scan.get('report_image') == stage.oci.CONFIG:
        common.require(scan.get('artifact') == stage.oci.REPOSITORY + '@' + stage.oci.CHILD, 'Sai artifact.')
        for raw_key, hash_key in [('proof', 'proof_sha'), ('db_metadata', 'db_sha')]:
            raw = scan.get(raw_key)
            common.require(isinstance(raw, str) and hashlib.sha256(raw.encode()).hexdigest() == scan.get(hash_key), 'Proof/DB khác hash.')
        stage.oci.verify(json.loads(scan['proof']))
        db_time = datetime.fromisoformat(json.loads(scan['db_metadata'])['UpdatedAt'].replace('Z', '+00:00'))
        common.require(0 <= (datetime.now(timezone.utc) - db_time).total_seconds() < 72 * 3600, 'DB cũ.')
    else: common.require(scan.get('report_image') == stage.IMAGE_DIGEST, 'Report sai digest.')
    stamp = datetime.fromisoformat(scan['created_at'].replace('Z', '+00:00'))
    common.require(0 <= (datetime.now(timezone.utc) - stamp).total_seconds() < 72 * 3600, 'Report scan cũ.')


def operate(component, action, bundle, hashes, run=common.kubectl, expected_source='', expected_state=''):
    common.require(component in ('bootstrap', 'sync') and action in ('plan', 'apply', 'verify'), 'Sai component/action.')
    docs = validate(bundle, hashes)
    if action != 'plan' or component == 'sync': common.require(bundle['published'], 'Source chưa khớp main.')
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
        run(['apply', '--server-side', '--dry-run=server', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], {'apiVersion': 'v1', 'kind': 'List', 'items': docs})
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
                else:
                    obj['metadata']['resourceVersion'] = current['metadata']['resourceVersion']
                    run(['apply', '--server-side', '--field-manager=nt548-gitops-bootstrap', '-f', '-', '-o', 'name'], obj)
                applied.append(common.identity(obj))
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            return dict(out, status='PARTIAL_APPLY_REVIEW_REQUIRED', changed=bool(attempted), attempted=attempted, applied=applied, message=str(exc))
        return dict(out, status='RAG_API_BOOTSTRAP_APPLIED', changed=bool(applied), applied=applied)
    return sync(action, bundle, docs, states, kb, run, expected_source, expected_state)


def sync(action, bundle, docs, states, kb, run, expected_source, expected_state):
    common.require(all(c is not None and c['spec'] == w['spec'] for w, c in zip(docs, states)), 'Bootstrap chưa Verify.')
    validate_scan(bundle['scan'])
    resources = bundle['resources']; app = states[1]
    common.require(not app.get('operation') or action == 'verify', 'Application đang Sync.')
    common.require(app.get('status', {}).get('sync', {}).get('revision') == bundle['revision'], 'Argo chưa compare revision.')
    errors = [x.get('type', '') for x in app.get('status', {}).get('conditions', []) if x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning']
    common.require(not errors, 'Argo có lỗi hoặc shared resource.')
    keys = [key(x) for x in resources]
    common.require({(x.get('group', ''), x['kind'], x['namespace'], x['name']) for x in app.get('status', {}).get('resources', [])} == set(keys), 'Inventory Argo khác render.')
    desired = [{'group': k[0], 'kind': k[1], 'namespace': k[2], 'name': k[3]} for k in keys]
    objects = []
    for item in desired:
        kind = item['kind'] + ('.' + item['group'] if item['group'] else '')
        raw = run(['-n', 'rag-dev', 'get', kind, item['name'], '--ignore-not-found=true', '-o', 'json'])
        current = json.loads(raw) if raw.strip() else None
        if current:
            tracking = f"{APP}:{item['group']}/{item['kind']}:rag-dev/{item['name']}"
            common.require(current['metadata'].get('annotations', {}).get('argocd.argoproj.io/tracking-id') == tracking, 'Object có owner khác.')
        objects.append(current)
    state = common.checksum({'app_uid': app['metadata']['uid'], 'revision': bundle['revision'], 'kb': kb,
        'objects': [None if x is None else {'uid': x['metadata']['uid'], 'version': x['metadata']['resourceVersion']} for x in objects]})
    source = common.checksum({'source': bundle['source_sha'], 'scan': bundle['scan'], 'resources': resources})
    out = {'status': 'WOULD_SYNC_RAG_API', 'changed': False, 'source_sha256': source, 'cluster_state_sha256': state,
           'revision': bundle['revision'], 'prune': False, 'provider': 'mock', 'bedrock_called': False, 'new_pvc': False}
    if action == 'verify':
        common.require(all(objects) and app.get('status', {}).get('sync', {}).get('status') == 'Synced' and app.get('status', {}).get('health', {}).get('status') == 'Healthy', 'API chưa Synced/Healthy.')
        for desired_obj, actual in zip(resources, objects):
            if desired_obj['kind'] == 'ConfigMap': common.require(actual.get('data') == desired_obj.get('data'), 'ConfigMap khác source.')
        deployment = next(x for x in objects if x['kind'] == 'Deployment')
        status = deployment.get('status', {})
        container = deployment['spec']['template']['spec']['containers'][0]
        common.require(status.get('observedGeneration', 0) >= deployment['metadata']['generation'] and status.get('readyReplicas') == 1 and status.get('updatedReplicas') == 1 and container['image'] == stage.IMAGE and container.get('env') == [{'name': 'USER', 'value': 'rag-api'}, {'name': 'TORCHINDUCTOR_CACHE_DIR', 'value': '/cache/torchinductor'}], 'Deployment chưa Ready/đúng image/cấu hình.')
        return dict(out, status='RAG_API_DEPLOYMENT_VERIFIED', readiness_http_tested=False, retrieval_tested=False)
    if all(x is None for x in objects):
        selected = desired
        mode = 'CREATE_ALL'
    else:
        common.require(all(objects), 'Workload chỉ tồn tại một phần; đối soát trước.')
        for want, current in zip(resources, objects):
            if want['kind'] == 'ConfigMap':
                common.require(current.get('data') == want.get('data'), 'ConfigMap khác source; đối soát trước.')
            elif want['kind'] == 'Service':
                common.require(current.get('spec', {}).get('selector') == want['spec']['selector'] and current['spec'].get('ports') == want['spec']['ports'] and current['spec'].get('type', 'ClusterIP') == 'ClusterIP', 'Service khác source; đối soát trước.')
        current_deployment = next(x for x in objects if x['kind'] == 'Deployment')
        current_container = current_deployment['spec']['template']['spec']['containers']
        common.require(len(current_container) == 1 and current_container[0].get('image') == stage.IMAGE, 'Deployment hiện tại sai image; đối soát trước.')
        selected = [x for x in desired if x['group'] == 'apps' and x['kind'] == 'Deployment' and x['name'] == 'rag-api']
        common.require(len(selected) == 1, 'Thiếu Deployment mong muốn.')
        mode = 'UPDATE_DEPLOYMENT'
    out.update(mode=mode, sync_resources=selected)
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'prune': False, 'resources': selected, 'syncOptions': docs[1]['spec']['syncPolicy']['syncOptions'], 'syncStrategy': {'apply': {}}, 'revision': bundle['revision']}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return out
    common.require(expected_source == source and expected_state == state, 'Source/state khác Plan.')
    try: run(args)
    except (ValueError, OSError, subprocess.SubprocessError): return dict(out, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(out, status='RAG_API_SYNC_REQUESTED', changed=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true'); p.add_argument('--component', choices=('bootstrap', 'sync'), required=True)
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan'); p.add_argument('--kubectl', type=Path)
    p.add_argument('--trivy-report', type=Path); p.add_argument('--oci-proof', type=Path); p.add_argument('--trivy-db-metadata', type=Path)
    p.add_argument('--expected-source-sha', default=''); p.add_argument('--expected-state-sha', default='')
    a = p.parse_args()
    hashes = {'helper': globals().get('_helper_sha') or digest(Path(__file__).read_text(encoding='utf-8')),
              'common': globals().get('_common_sha') or digest(Path(common.__file__).read_text(encoding='utf-8')),
              'stage': globals().get('_stage_sha') or digest(Path(stage.__file__).read_text(encoding='utf-8')),
              'oci': globals().get('_oci_sha') or digest(Path(stage.oci.__file__).read_text(encoding='utf-8')),
              'preview': globals().get('_preview_sha') or digest(Path(preview.__file__).read_text(encoding='utf-8'))}
    if a.prepare:
        common.require(a.kubectl is not None, 'Cần kubectl để render.')
        result = prepare(Path(__file__).resolve().parents[4], hashes, a.component, a.kubectl, a.trivy_report, a.oci_proof, a.trivy_db_metadata)
    else:
        common.require(os.geteuid() == 0, 'Cần root qua Ansible trên control-plane.')
        result = operate(a.component, a.action, json.load(sys.stdin), hashes, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') in ('PARTIAL_APPLY_REVIEW_REQUIRED', 'SYNC_REQUEST_UNCERTAIN'))


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, IndexError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False)); sys.exit(1)
