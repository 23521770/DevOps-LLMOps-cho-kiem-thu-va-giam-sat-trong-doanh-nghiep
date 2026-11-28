"""Plan/Apply/Verify bootstrap và manual Sync Job KB qua Argo CD."""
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
import tempfile

import yaml
import manage_ebs_csi_bootstrap as common
import stage_kb_bundle as stage

BOOT = ('gitops/bootstrap/rag-kb-restore-dev-project.yaml', 'gitops/bootstrap/rag-kb-restore-dev-application.yaml')
FILES = BOOT + ('gitops/apps/rag/kb-restore/dev/kustomization.yaml', 'gitops/apps/rag/kb-restore/dev/job.yaml',
    'gitops/apps/rag/kb-restore/dev/runner.py', 'infrastructure/kubernetes/ansible/scripts/inspect_kb_handoff.py',
    'infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py', 'infrastructure/kubernetes/ansible/scripts/rag_image_proof.py', 'infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py',
    'infrastructure/kubernetes/ansible/scripts/manage_kb_restore_gitops.py', 'infrastructure/kubernetes/ansible/playbooks/84-manage-kb-restore.yml')
PROJECT = 'nt548-rag-kb-restore-dev'
APP = stage.APP
JOB = stage.JOB
UID = stage.NAMESPACE_UID


def digest(source):
    return hashlib.sha256(source.replace('\r\n', '\n').encode()).hexdigest()


def prepare(root, helper_sha, common_sha, stage_sha, oci_sha, component, kubectl_path=None, report=None, proof_path=None, db_metadata_path=None):
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    common.require(digest(files['infrastructure/kubernetes/ansible/scripts/manage_kb_restore_gitops.py']) == helper_sha and digest(files['infrastructure/kubernetes/ansible/scripts/manage_ebs_csi_bootstrap.py']) == common_sha and digest(files['infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py']) == stage_sha and digest(files['infrastructure/kubernetes/ansible/scripts/rag_image_proof.py']) == oci_sha, 'Helper khác source.')
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repo.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]) and remote[1] == 'refs/heads/main', 'Không đọc được main.')
    revision = remote[0]
    if git('cat-file', '-e', revision + '^{commit}', allow_missing=True) is None: git('fetch', '--no-tags', 'origin', revision)
    missing = [n for n in FILES if git('show', revision + ':' + n, allow_missing=True) != files[n]]
    payload = {'docs': [yaml.safe_load(files[n]) for n in BOOT], 'revision': revision,
               'published': not missing, 'missing': missing, 'helper_sha': helper_sha, 'common_sha': common_sha,
               'stage_sha': stage_sha, 'oci_sha': oci_sha, 'source_sha': common.checksum({'files': files, 'helper': helper_sha}),
               'resources': [], 'scan': None, 'files': files}
    if component == 'sync':
        common.require(kubectl_path and report, 'Sync cần kubectl render và Trivy report.')
        report_sha = stage.check_scan(report, proof_path=proof_path, db_metadata_path=db_metadata_path)
        scan = json.loads(report.read_text(encoding='utf-8'))
        _, proof_sha = stage.load_proof(proof_path) if proof_path else (None, None)
        proof_raw = proof_path.read_text(encoding='utf-8') if proof_path else None
        _, db_sha = stage.load_db_metadata(db_metadata_path) if db_metadata_path else (None, None)
        db_raw = db_metadata_path.read_text(encoding='utf-8') if db_metadata_path else None
        rendered = render_kustomize(root, kubectl_path, files)
        payload['resources'] = [o for o in yaml.safe_load_all(rendered) if o]
        payload['scan'] = {'sha256': report_sha, 'created_at': scan['CreatedAt'], 'image': stage.IMAGE_DIGEST,
                           'report_image': scan['Metadata']['ImageID'], 'artifact': scan['ArtifactName'], 'proof': proof_raw, 'proof_sha': proof_sha,
                           'db_metadata': db_raw, 'db_sha': db_sha}
        validate_render(payload['resources'], files['gitops/apps/rag/kb-restore/dev/runner.py'], yaml.safe_load(files['gitops/apps/rag/kb-restore/dev/job.yaml']))
    return payload


def render_kustomize(root, kubectl_path, files):
    # Git Windows có thể checkout CRLF. Argo đọc Git blob LF trên Linux; render
    # từ bản sao LF ngoài Git để ConfigMap hash và nội dung giống đúng Argo.
    prefix = 'gitops/apps/rag/kb-restore/dev/'
    with tempfile.TemporaryDirectory(prefix='.nt548-kb-render-', dir=root.parent) as directory:
        folder = Path(directory)
        for name in ('kustomization.yaml', 'job.yaml', 'runner.py'):
            (folder / name).write_bytes(files[prefix + name].encode('utf-8'))
        render_path = str(folder)
        if str(kubectl_path).lower().endswith('.exe') and render_path.startswith('/mnt/'):
            render_path = subprocess.check_output(['wslpath', '-w', render_path], text=True).strip()
        return subprocess.run([str(kubectl_path), 'kustomize', render_path], capture_output=True, text=True, check=True, timeout=90).stdout


def validate(bundle):
    common.require(set(bundle) == {'docs', 'revision', 'published', 'missing', 'helper_sha', 'common_sha', 'stage_sha', 'oci_sha', 'source_sha', 'resources', 'scan', 'files'}, 'Payload sai schema.')
    common.require(re.fullmatch(r'[a-f0-9]{40}', bundle['revision']) and all(re.fullmatch(r'[a-f0-9]{64}', bundle[x] or '') for x in ('helper_sha', 'common_sha', 'stage_sha', 'oci_sha', 'source_sha')), 'Sai hash source.')
    common.require(type(bundle['published']) is bool and bundle['published'] == (bundle['missing'] == []), 'Trạng thái publish sai.')
    files = bundle['files']
    common.require(set(files) == set(FILES) and common.checksum({'files': files, 'helper': bundle['helper_sha']}) == bundle['source_sha'], 'Payload source bị thay đổi.')
    common.require([yaml.safe_load(files[n]) for n in BOOT] == bundle['docs'], 'Bootstrap khác source.')
    docs = bundle['docs']
    common.require(len(docs) == 2 and [common.identity(x) for x in docs] == ['AppProject/' + PROJECT, 'Application/' + APP], 'Sai bootstrap objects.')
    for obj in docs:
        meta = obj['metadata']
        common.require(obj['apiVersion'] == 'argoproj.io/v1alpha1' and meta.get('namespace') == 'argocd' and meta.get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap' and not meta.get('ownerReferences') and not meta.get('finalizers'), 'Sai owner bootstrap.')
    project, app = (x['spec'] for x in docs)
    dest = {'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}
    common.require(project.get('sourceRepos') == [common.REPO] and project.get('destinations') == [dest] and project.get('clusterResourceWhitelist') == [] and project.get('namespaceResourceWhitelist') == [{'group': '', 'kind': 'ConfigMap'}, {'group': 'batch', 'kind': 'Job'}], 'Project ngoài phạm vi.')
    common.require(app.get('project') == PROJECT and app.get('destination') == dest and app.get('source') == {'repoURL': common.REPO, 'targetRevision': 'main', 'path': 'gitops/apps/rag/kb-restore/dev'} and app.get('syncPolicy') == {'syncOptions': ['FailOnSharedResource=true']}, 'Application sai nguồn hoặc sync policy.')
    return docs


def validate_render(objects, runner, desired_job):
    common.require(len(objects) == 2 and {x['kind'] for x in objects} == {'ConfigMap', 'Job'}, 'Render không đúng hai object.')
    cm = next(x for x in objects if x['kind'] == 'ConfigMap')
    job = next(x for x in objects if x['kind'] == 'Job')
    name = cm['metadata']['name']
    common.require(re.fullmatch(r'rag-kb-restore-runner-[a-z0-9]{10}', name) and cm['metadata'].get('namespace') == 'rag-dev' and cm.get('data') == {'runner.py': runner}, 'ConfigMap runner sai.')
    wanted = copy.deepcopy(desired_job)
    wanted['spec']['template']['spec']['volumes'][0]['configMap']['name'] = name
    common.require(job == wanted and job['metadata']['name'] == JOB, 'Job render khác source đã review.')
    container = job['spec']['template']['spec']['containers'][0]
    common.require(container['image'] == stage.IMAGE and job['spec']['backoffLimit'] == 0 and job['spec']['template']['spec']['automountServiceAccountToken'] is False, 'Job sai image hoặc bảo vệ.')
    return cm, job


def key(obj):
    return (obj['apiVersion'].split('/')[0] if '/' in obj['apiVersion'] else '', obj['kind'], obj['metadata'].get('namespace', ''), obj['metadata']['name'])


def operate(component, action, bundle, run=common.kubectl, helper_sha='', common_sha='', stage_sha='', oci_sha='', expected_source='', expected_state=''):
    common.require(component in ('bootstrap', 'sync') and action in ('plan', 'apply', 'verify'), 'Sai component/action.')
    docs = validate(bundle)
    common.require((bundle['helper_sha'], bundle['common_sha'], bundle['stage_sha'], bundle['oci_sha']) == (helper_sha, common_sha, stage_sha, oci_sha), 'Helper khác source.')
    if action != 'plan' or component == 'sync': common.require(bundle['published'], 'Source chưa khớp main.')
    common.require(run(['get', '--raw=/readyz']).strip() == 'ok', 'API chưa ready.')
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(ns['metadata']['uid'] == UID, 'Sai cluster Sydney.')
    nodes = json.loads(run(['get', 'nodes', '-o', 'json']))['items']
    common.require({x['metadata']['name'] for x in nodes} == {'control-plane', 'worker-1', 'worker-2'} and all(any(c['type'] == 'Ready' and c['status'] == 'True' for c in x['status']['conditions']) for x in nodes), 'Cần ba node Ready.')
    common.require(run(['get', 'namespace', 'rag-dev', '-o', 'name']).strip() == 'namespace/rag-dev', 'Thiếu namespace rag-dev.')
    run(['-n', 'argocd', 'get', 'secret', 'repo-nt548-github', '-o', 'name'])
    states = [common.get_object(run, obj) for obj in docs]
    for current in states:
        checked = copy.deepcopy(current)
        if checked and component == 'sync' and action == 'verify' and checked.get('kind') == 'Application': checked.pop('operation', None)
        common.owned(checked)
    if component == 'bootstrap':
        if states[1] is None:
            common.require(not run(['-n', 'rag-dev', 'get', 'job', JOB, '--ignore-not-found=true', '-o', 'name']).strip(), 'Job đã tồn tại ngoài Application; đối soát owner.')
        state = common.state_hash(states)
        ops = [{'object': common.identity(want), 'operation': 'CREATE' if actual is None else 'NO_CHANGE' if actual['spec'] == want['spec'] else 'UPDATE'} for want, actual in zip(docs, states)]
        out = {'status': 'KB_BOOTSTRAP_PLAN', 'changed': False, 'source_sha256': bundle['source_sha'], 'cluster_state_sha256': state, 'revision': bundle['revision'], 'published': bundle['published'], 'missing': bundle['missing'], 'operations': ops, 'sync_requested': False}
        if action == 'verify':
            common.require(all(x['operation'] == 'NO_CHANGE' for x in ops), 'Bootstrap chưa khớp source.')
            return dict(out, status='KB_BOOTSTRAP_VERIFIED')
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
        return dict(out, status='KB_BOOTSTRAP_APPLIED', changed=bool(applied), applied=applied)
    return sync(action, bundle, docs, states, run, expected_source, expected_state)


def sync(action, bundle, docs, states, run, expected_source, expected_state):
    common.require(all(actual is not None and actual['spec'] == want['spec'] for want, actual in zip(docs, states)), 'Bootstrap chưa Verify.')
    common.require(stage.IMAGE_DIGEST == stage.oci.INDEX, 'OCI proof khác digest của Job.')
    scan = bundle['scan']
    common.require(isinstance(scan, dict) and scan.get('image') == stage.IMAGE_DIGEST and re.fullmatch(r'[a-f0-9]{64}', scan.get('sha256', '')), 'Thiếu scan image.')
    if scan.get('report_image') == stage.oci.CONFIG:
        common.require(scan.get('artifact') == stage.oci.REPOSITORY + '@' + stage.oci.CHILD and re.fullmatch(r'[a-f0-9]{64}', scan.get('proof_sha') or ''), 'Thiếu proof cho report config digest.')
        raw = scan.get('proof')
        common.require(isinstance(raw, str) and hashlib.sha256(raw.encode('utf-8')).hexdigest() == scan['proof_sha'], 'OCI proof khác hash.')
        stage.oci.verify(json.loads(raw))
        db_raw = scan.get('db_metadata')
        common.require(isinstance(db_raw, str) and hashlib.sha256(db_raw.encode('utf-8')).hexdigest() == scan.get('db_sha'), 'Metadata DB khác hash.')
        updated = datetime.fromisoformat(json.loads(db_raw)['UpdatedAt'].replace('Z', '+00:00'))
        db_age = (datetime.now(timezone.utc) - updated).total_seconds()
        common.require(0 <= db_age < 72 * 3600, 'DB lỗ hổng quá 72 giờ.')
    else:
        common.require(scan.get('report_image') == stage.IMAGE_DIGEST, 'Report sai image digest.')
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(scan['created_at'].replace('Z', '+00:00'))).total_seconds()
    common.require(0 <= age < 72 * 3600, 'Scan quá 72 giờ.')
    resources = bundle['resources']
    cm, job = validate_render(resources, bundle['files']['gitops/apps/rag/kb-restore/dev/runner.py'], yaml.safe_load(bundle['files']['gitops/apps/rag/kb-restore/dev/job.yaml']))
    common.require([x['kind'] for x in resources] == ['ConfigMap', 'Job'], 'Sai thứ tự resource.')
    app = states[1]
    common.require(not app.get('operation') or action == 'verify', 'Application đang Sync.')
    common.require(app.get('status', {}).get('sync', {}).get('revision') == bundle['revision'], 'Argo chưa compare đúng revision.')
    errors = [x.get('type', '') for x in app.get('status', {}).get('conditions', []) if x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning']
    common.require(not errors, 'Argo có lỗi hoặc shared resource.')
    desired = [{'group': k[0], 'kind': k[1], 'namespace': k[2], 'name': k[3]} for k in map(key, resources)]
    common.require({(x.get('group', ''), x['kind'], x['namespace'], x['name']) for x in app.get('status', {}).get('resources', [])} == set(map(key, resources)), 'Inventory Argo khác render.')
    qdrant = json.loads(run(['-n', 'argocd', 'get', 'application', 'qdrant-dev', '-o', 'json']))
    common.require(qdrant.get('status', {}).get('sync', {}).get('status') == 'Synced' and qdrant.get('status', {}).get('health', {}).get('status') == 'Healthy', 'Qdrant chưa Synced/Healthy.')
    objects = []
    for item in desired:
        kind = item['kind'] + ('.' + item['group'] if item['group'] else '')
        raw = run(['-n', 'rag-dev', 'get', kind, item['name'], '--ignore-not-found=true', '-o', 'json'])
        current = json.loads(raw) if raw.strip() else None
        if current:
            tracking = f"{APP}:{item['group']}/{item['kind']}:rag-dev/{item['name']}"
            common.require(current['metadata'].get('annotations', {}).get('argocd.argoproj.io/tracking-id') == tracking, 'Object có owner khác.')
        objects.append(current)
    state = common.checksum({'app_uid': app['metadata']['uid'], 'revision': bundle['revision'], 'objects': [None if x is None else {'uid': x['metadata']['uid'], 'resourceVersion': x['metadata']['resourceVersion']} for x in objects], 'qdrant_uid': qdrant['metadata']['uid']})
    source = common.checksum({'source': bundle['source_sha'], 'scan': scan, 'resources': resources})
    out = {'status': 'WOULD_SYNC_KB_JOB', 'changed': False, 'source_sha256': source, 'cluster_state_sha256': state, 'revision': bundle['revision'], 'prune': False, 'restore_started': False, 'bedrock_called': False}
    if action == 'verify':
        common.require(all(objects) and app.get('status', {}).get('sync', {}).get('status') == 'Synced', 'Job chưa Synced.')
        common.require(objects[0].get('data') == cm.get('data') and objects[1]['spec']['template']['spec']['containers'][0]['image'] == stage.IMAGE and objects[1].get('status', {}).get('active') == 1, 'Job/runner chưa sẵn sàng.')
        logs = run(['-n', 'rag-dev', 'logs', 'job/' + JOB, '-c', 'restore'])
        common.require('KB_RESTORE_WAITING_FOR_BUNDLE' in logs and 'KB_RESTORE_BUNDLE_RECEIVED' not in logs, 'Job chưa đợi bundle hoặc đã nhận bundle.')
        return dict(out, status='KB_JOB_WAITING_VERIFIED')
    common.require(all(x is None for x in objects), 'Job/ConfigMap đã có; đối soát trước, không tự chạy lại.')
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'prune': False, 'resources': desired, 'syncOptions': docs[1]['spec']['syncPolicy']['syncOptions'], 'syncStrategy': {'apply': {}}, 'revision': bundle['revision']}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return out
    common.require(expected_source == source and expected_state == state, 'Source/state khác Plan.')
    try: run(args)
    except (ValueError, OSError, subprocess.SubprocessError): return dict(out, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(out, status='KB_SYNC_REQUESTED', changed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true'); parser.add_argument('--component', choices=('bootstrap', 'sync'), required=True)
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    parser.add_argument('--kubectl', type=Path); parser.add_argument('--trivy-report', type=Path); parser.add_argument('--oci-proof', type=Path); parser.add_argument('--trivy-db-metadata', type=Path)
    parser.add_argument('--expected-source-sha', default=''); parser.add_argument('--expected-state-sha', default='')
    a = parser.parse_args()
    sha = globals().get('_kb_sha') or digest(Path(__file__).read_text(encoding='utf-8'))
    common_sha = globals().get('_common_sha') or digest(Path(common.__file__).read_text(encoding='utf-8'))
    stage_sha = globals().get('_stage_sha') or digest(Path(stage.__file__).read_text(encoding='utf-8'))
    oci_sha = globals().get('_oci_sha') or digest(Path(stage.oci.__file__).read_text(encoding='utf-8'))
    if a.prepare: result = prepare(Path(__file__).resolve().parents[4], sha, common_sha, stage_sha, oci_sha, a.component, a.kubectl, a.trivy_report, a.oci_proof, a.trivy_db_metadata)
    else:
        common.require(os.geteuid() == 0, 'Cần root trên control-plane qua Ansible.')
        result = operate(a.component, a.action, json.load(sys.stdin), helper_sha=sha, common_sha=common_sha, stage_sha=stage_sha, oci_sha=oci_sha, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') in ('PARTIAL_APPLY_REVIEW_REQUIRED', 'SYNC_REQUEST_UNCERTAIN'))


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
