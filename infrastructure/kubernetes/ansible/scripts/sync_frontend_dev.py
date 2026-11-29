"""Plan/Apply/Verify Sync frontend dev qua Argo; không gọi Bedrock."""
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
import bootstrap_frontend_gitops as bootstrap
import preview_frontend_dev as preview

APP = 'rag-frontend-dev'
PROJECT = 'nt548-rag-frontend-dev'
REVISION = '336e19d5cccf13483cb5ff0cf7082a76319fe471'
ACCOUNT = '685623625363'
REGION = 'ap-southeast-2'
REPOSITORY = 'nt548-g5-rag-api'
DIGEST = preview.IMAGE.split('@')[1]
SCRIPTS = 'infrastructure/kubernetes/ansible/scripts/'
HELPERS = {'common': SCRIPTS + 'manage_ebs_csi_bootstrap.py', 'bootstrap': SCRIPTS + 'bootstrap_frontend_gitops.py',
           'preview': SCRIPTS + 'preview_frontend_dev.py', 'helper': SCRIPTS + 'sync_frontend_dev.py'}
FILES = tuple(dict.fromkeys(bootstrap.FILES + preview.SOURCES + tuple(HELPERS.values()) + (
    'frontend/scripts/frontend_image_proof.py', 'infrastructure/kubernetes/ansible/playbooks/87-sync-frontend.yml')))


def sha(text):
    return hashlib.sha256(text.replace('\r\n', '\n').encode()).hexdigest()


def check_ecr(aws_cli, profile, ca_bundle):
    cli = [str(aws_cli), '--profile', profile, '--region', REGION, '--ca-bundle', str(ca_bundle), '--output', 'json']
    def run(*args):
        result = subprocess.run(cli + list(args), capture_output=True, text=True, timeout=60)
        common.require(result.returncode == 0, 'Không kiểm được AWS/ECR; kiểm profile và TLS, không tắt kiểm chứng.')
        return json.loads(result.stdout)
    common.require(run('sts', 'get-caller-identity').get('Account') == ACCOUNT, 'Sai AWS account.')
    result = run('ecr', 'describe-images', '--registry-id', ACCOUNT, '--repository-name', REPOSITORY, '--image-ids', 'imageDigest=' + DIGEST)
    details = result.get('imageDetails', [])
    common.require(len(details) == 1 and details[0].get('imageDigest') == DIGEST and details[0].get('registryId') == ACCOUNT and details[0].get('repositoryName') == REPOSITORY, 'ECR không có đúng image digest.')
    return {'account': ACCOUNT, 'region': REGION, 'repository': REPOSITORY, 'digest': DIGEST}


def fresh(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    common.require(stamp.tzinfo is not None and 0 <= (datetime.now(timezone.utc) - stamp).total_seconds() < 72 * 3600, 'Scan/DB thiếu thời gian hoặc quá 72 giờ.')
    return stamp


def validate_scan(scan):
    common.require(set(scan) == {'image', 'report', 'db', 'ecr'}, 'Sai scan bundle.')
    image, report, db = scan['image'], scan['report'], scan['db']
    common.require(image.get('manifest_digest') == DIGEST and image.get('revision') == REVISION and re.fullmatch(r'[a-f0-9]{64}', image.get('archive_sha256', '')), 'Proof image khác candidate.')
    common.require(scan['ecr'] == {'account': ACCOUNT, 'region': REGION, 'repository': REPOSITORY, 'digest': DIGEST}, 'Chưa kiểm đúng ECR.')
    created, updated = fresh(report['CreatedAt']), fresh(db['UpdatedAt'])
    common.require(updated <= created and report.get('ArtifactType') == 'container_image' and report.get('Metadata', {}).get('ImageID') == DIGEST, 'Report khác image/DB.')
    results = report.get('Results')
    common.require(isinstance(results, list) and any(x.get('Class') == 'os-pkgs' and x.get('Type') == 'alpine' for x in results), 'Thiếu kết quả scan Alpine.')
    common.require(not any(v.get('Severity') in ('HIGH', 'CRITICAL') for x in results for v in (x.get('Vulnerabilities') or [])), 'Image có HIGH/CRITICAL.')


def prepare(root, hashes, kubectl, evidence_dir, aws_cli, profile, ca_bundle):
    common.require(evidence_dir.is_absolute() and evidence_dir.is_dir() and not evidence_dir.is_symlink() and
                   not evidence_dir.resolve().is_relative_to(root.resolve()), 'Evidence phải nằm ngoài repo và không là symlink.')
    files = {}
    for name in FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    for key, name in HELPERS.items():
        common.require(sha(files[name]) == hashes[key], 'Helper khác source: ' + key)
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repository.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]) and remote[1] == 'refs/heads/main', 'Không đọc được main.')
    rev = remote[0]
    if git('cat-file', '-e', rev + '^{commit}', allow_missing=True) is None:
        git('fetch', '--no-tags', 'origin', rev)
    missing = [name for name in FILES if git('show', rev + ':' + name, allow_missing=True) != files[name]]
    resources = preview.render(root, kubectl, files)
    preview.validate(resources, files)
    # Archive/report nằm ngoài Git; hash và nội dung report được bind vào source SHA.
    sys.path.insert(0, str(root / 'frontend/scripts'))
    import frontend_image_proof as image_proof
    image = image_proof.image_proof(evidence_dir / 'frontend-image.tar', REVISION)
    image_proof.scan_proof(evidence_dir / 'trivy-report.json', evidence_dir / 'trivy-db-metadata.json', DIGEST)
    report = json.loads((evidence_dir / 'trivy-report.json').read_text(encoding='utf-8'))
    db = json.loads((evidence_dir / 'trivy-db-metadata.json').read_text(encoding='utf-8'))
    ecr = check_ecr(aws_cli, profile, ca_bundle)
    scan = {'image': image, 'report': report, 'db': db, 'ecr': ecr}
    validate_scan(scan)
    source_sha = common.checksum({'files': files, 'hashes': hashes, 'resources': resources, 'scan': scan})
    return {'files': files, 'docs': [yaml.safe_load(files[n]) for n in bootstrap.BOOT], 'resources': resources,
            'revision': rev, 'published': not missing, 'missing': missing, 'hashes': hashes, 'source_sha': source_sha, 'scan': scan}


def validate(bundle, hashes):
    common.require(set(bundle) == {'files', 'docs', 'resources', 'revision', 'published', 'missing', 'hashes', 'source_sha', 'scan'}, 'Sai bundle.')
    common.require(bundle['hashes'] == hashes and all(re.fullmatch(r'[a-f0-9]{64}', v or '') for v in hashes.values()), 'Helper khác source.')
    common.require(re.fullmatch(r'[a-f0-9]{40}', bundle['revision']) and type(bundle['published']) is bool and bundle['published'] == (bundle['missing'] == []), 'Sai revision/publish.')
    files = bundle['files']
    common.require(set(files) == set(FILES) and common.checksum({'files': files, 'hashes': hashes, 'resources': bundle['resources'], 'scan': bundle['scan']}) == bundle['source_sha'], 'Source/scan bị thay đổi.')
    mini_files = {x: files[x] for x in bootstrap.FILES}
    mini_hashes = {'helper': hashes['bootstrap'], 'common': hashes['common']}
    mini = {'files': mini_files, 'docs': bundle['docs'], 'revision': bundle['revision'], 'published': bundle['published'],
            'missing': bundle['missing'], 'hashes': mini_hashes, 'source_sha': common.checksum({'files': mini_files, 'hashes': mini_hashes})}
    bootstrap.validate(mini, mini_hashes)
    preview.validate(bundle['resources'], files)
    validate_scan(bundle['scan'])
    return bundle['docs']


def operate(action, bundle, hashes, run=common.kubectl, expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    docs = validate(bundle, hashes)
    common.require(bundle['published'], 'Source chưa khớp main; chưa Sync.')
    common.require(run(['get', '--raw=/readyz']).strip() == 'ok', 'Kubernetes API chưa ready.')
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    common.require(ns['metadata']['uid'] == bootstrap.UID, 'Sai cluster Sydney.')
    nodes = json.loads(run(['get', 'nodes', '-o', 'json']))['items']
    common.require({x['metadata']['name'] for x in nodes} == {'control-plane', 'worker-1', 'worker-2'} and all(any(c['type'] == 'Ready' and c['status'] == 'True' for c in x['status']['conditions']) for x in nodes), 'Cần ba node Ready.')
    rag = json.loads(run(['-n', 'rag-dev', 'get', 'deployment', 'rag-api', '-o', 'json']))
    common.require(rag.get('status', {}).get('readyReplicas') == 1 and rag.get('status', {}).get('observedGeneration', 0) >= rag['metadata']['generation'], 'RAG API chưa Ready.')
    service = json.loads(run(['-n', 'rag-dev', 'get', 'service', 'rag-api', '-o', 'json']))
    common.require(service.get('spec', {}).get('type') == 'ClusterIP' and any(x.get('port') == 8000 for x in service.get('spec', {}).get('ports', [])), 'Sai RAG Service.')
    states = [common.get_object(run, x) for x in docs]
    for current in states:
        checked = copy.deepcopy(current)
        if checked and action == 'verify' and checked['kind'] == 'Application':
            checked.pop('operation', None)
        common.owned(checked)
    common.require(all(x is not None and x.get('spec') == y['spec'] for x, y in zip(states, docs)), 'Bootstrap chưa Verify.')
    app = states[1]
    common.require(not app.get('operation') or action == 'verify', 'Application đang Sync.')
    status = app.get('status', {})
    common.require(status.get('sync', {}).get('revision') == bundle['revision'], 'Argo chưa compare main.')
    common.require(not any(x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning' for x in status.get('conditions', [])), 'Argo báo lỗi hoặc shared resource.')
    resources = bundle['resources']
    keys = [preview.key(x) for x in resources]
    inventory = {(x.get('group', ''), x['kind'], x['namespace'], x['name']) for x in status.get('resources', [])}
    common.require(inventory == set(keys), 'Inventory Argo khác render; đối soát trước.')
    desired = [{'group': a, 'kind': b, 'namespace': c, 'name': d} for a, b, c, d in keys]
    objects = []
    for item in desired:
        kind = item['kind'] + ('.' + item['group'] if item['group'] else '')
        raw = run(['-n', 'rag-dev', 'get', kind, item['name'], '--ignore-not-found=true', '-o', 'json'])
        current = json.loads(raw) if raw.strip() else None
        if current:
            tracking = f"{APP}:{item['group']}/{item['kind']}:rag-dev/{item['name']}"
            common.require(current['metadata'].get('annotations', {}).get('argocd.argoproj.io/tracking-id') == tracking, 'Workload có owner khác.')
        objects.append(current)
    state = common.checksum({'app_uid': app['metadata']['uid'], 'revision': bundle['revision'],
        'rag_uid': rag['metadata']['uid'], 'service_uid': service['metadata']['uid'],
        'objects': [None if x is None else {'uid': x['metadata']['uid'], 'version': x['metadata']['resourceVersion']} for x in objects]})
    out = {'status': 'WOULD_SYNC_FRONTEND', 'changed': False, 'source_sha256': bundle['source_sha'], 'cluster_state_sha256': state,
           'revision': bundle['revision'], 'image': preview.IMAGE, 'sync_resources': desired, 'prune': False, 'bedrock_called': False}
    if action == 'verify':
        common.require(all(objects) and status.get('sync', {}).get('status') == 'Synced' and status.get('health', {}).get('status') == 'Healthy', 'Frontend chưa Synced/Healthy.')
        by_kind = {obj['kind']: obj for obj in objects}
        wanted = {obj['kind']: obj for obj in resources}
        common.require(by_kind['ConfigMap'].get('data') == wanted['ConfigMap'].get('data'), 'ConfigMap khác source.')
        svc = by_kind['Service'].get('spec', {})
        common.require(svc.get('selector') == wanted['Service']['spec']['selector'] and svc.get('type') == 'ClusterIP' and svc.get('ports') == wanted['Service']['spec']['ports'], 'Service khác source.')
        dep = by_kind['Deployment']
        pod = dep['spec']['template']['spec']
        st = dep.get('status', {})
        common.require(st.get('observedGeneration', 0) >= dep['metadata']['generation'] and st.get('readyReplicas') == 1 and st.get('updatedReplicas') == 1 and len(pod['containers']) == 1 and pod['containers'][0].get('image') == preview.IMAGE, 'Deployment chưa Ready hoặc sai image.')
        container = pod['containers'][0]
        security = container.get('securityContext', {})
        expected_pod = wanted['Deployment']['spec']['template']['spec']
        common.require(pod.get('automountServiceAccountToken') is False and
            all(pod.get('securityContext', {}).get(k) == v for k, v in expected_pod['securityContext'].items()) and
            container.get('command') == expected_pod['containers'][0]['command'] and
            security.get('allowPrivilegeEscalation') is False and security.get('readOnlyRootFilesystem') is True and
            security.get('privileged', False) is False and security.get('capabilities', {}).get('drop') == ['ALL'] and
            not security.get('capabilities', {}).get('add') and not container.get('env') and not container.get('envFrom') and
            {v['name'] for v in pod.get('volumes', [])} == {'nginx-config', 'tmp'} and
            next(v for v in pod['volumes'] if v['name'] == 'nginx-config').get('configMap', {}).get('name') == wanted['ConfigMap']['metadata']['name'] and
            'emptyDir' in next(v for v in pod['volumes'] if v['name'] == 'tmp'), 'Deployment runtime sai bảo vệ/config.')
        return dict(out, status='FRONTEND_DEPLOYMENT_VERIFIED', http_tested=False, retrieval_tested=False)
    # Lần đầu chỉ tạo ba object; cập nhật hay trạng thái một phần cần review riêng.
    common.require(all(x is None for x in objects), 'Frontend đã tồn tại/một phần; dừng đối soát, không tự cập nhật.')
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'prune': False, 'resources': desired,
        'syncOptions': docs[1]['spec']['syncPolicy']['syncOptions'], 'syncStrategy': {'apply': {}}, 'revision': bundle['revision']}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan':
        return out
    common.require(expected_source == bundle['source_sha'] and expected_state == state, 'Source/state khác Plan.')
    try:
        run(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(out, status='FRONTEND_SYNC_UNCERTAIN', changed=True)
    return dict(out, status='FRONTEND_SYNC_REQUESTED', changed=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true')
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    p.add_argument('--kubectl', type=Path)
    p.add_argument('--evidence-dir', type=Path)
    p.add_argument('--aws-cli', type=Path)
    p.add_argument('--aws-profile', default='nt548-new')
    p.add_argument('--ca-bundle', type=Path)
    p.add_argument('--expected-source-sha', default='')
    p.add_argument('--expected-state-sha', default='')
    a = p.parse_args()
    hashes = {key: globals().get('_' + key + '_sha') or sha(Path(module.__file__).read_text(encoding='utf-8')) for key, module in [('common', common), ('bootstrap', bootstrap), ('preview', preview)]}
    hashes['helper'] = globals().get('_helper_sha') or sha(Path(__file__).read_text(encoding='utf-8'))
    if a.prepare:
        common.require(all(x is not None for x in (a.kubectl, a.evidence_dir, a.aws_cli, a.ca_bundle)), 'Thiếu tool/evidence/CA.')
        result = prepare(Path(__file__).resolve().parents[4], hashes, a.kubectl, a.evidence_dir, a.aws_cli, a.aws_profile, a.ca_bundle)
    else:
        common.require(os.geteuid() == 0, 'Cần become trên control plane.')
        result = operate(a.action, json.load(sys.stdin), hashes, expected_source=a.expected_source_sha, expected_state=a.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get('status') == 'FRONTEND_SYNC_UNCERTAIN' else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
