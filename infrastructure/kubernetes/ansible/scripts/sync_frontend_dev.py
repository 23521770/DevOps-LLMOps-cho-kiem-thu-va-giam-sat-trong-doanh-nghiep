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
REVISION = 'bb4038a39de0a1b8de5ffb24842894df53535de6'
PUBLICATION_PLAN_SHA = '71c26060559bf887dfa1aeaa28ca263e68656532d30c4ef3e74c2bbdde17022b'
PREVIOUS_IMAGE = '685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api@sha256:06c546a4a2e1cb9f4cb1d0f3e92d33f7691d3bf68ad2cc3c21325aad8c15a1f8'
ACCOUNT = '685623625363'
REGION = 'ap-southeast-2'
REPOSITORY = 'nt548-g5-rag-api'
DIGEST = preview.IMAGE.split('@')[1]
SCRIPTS = 'infrastructure/kubernetes/ansible/scripts/'
HELPERS = {'common': SCRIPTS + 'manage_ebs_csi_bootstrap.py', 'bootstrap': SCRIPTS + 'bootstrap_frontend_gitops.py',
           'preview': SCRIPTS + 'preview_frontend_dev.py', 'helper': SCRIPTS + 'sync_frontend_dev.py'}
FILES = tuple(dict.fromkeys(bootstrap.FILES + preview.SOURCES + tuple(HELPERS.values()) + (
    'infrastructure/kubernetes/ansible/playbooks/87-sync-frontend.yml',
    'infrastructure/kubernetes/ansible/scripts/fetch_frontend_publication.py')))


def sha(text):
    return hashlib.sha256(text.replace('\r\n', '\n').encode()).hexdigest()


def check_ecr(aws_cli, profile, ca_bundle):
    ca_path = str(ca_bundle)
    if str(aws_cli).lower().endswith('.exe') and ca_path.startswith('/mnt/'):
        ca_path = subprocess.check_output(['wslpath', '-w', ca_path], text=True, timeout=10).strip()
    cli = [str(aws_cli), '--profile', profile, '--region', REGION, '--ca-bundle', ca_path, '--output', 'json']
    def run(*args):
        result = subprocess.run(cli + list(args), capture_output=True, text=True, timeout=60)
        common.require(result.returncode == 0, 'Không kiểm được AWS/ECR; kiểm profile và TLS, không tắt kiểm chứng.')
        return json.loads(result.stdout)
    common.require(run('sts', 'get-caller-identity').get('Account') == ACCOUNT, 'Sai AWS account.')
    result = run('ecr', 'describe-images', '--registry-id', ACCOUNT, '--repository-name', REPOSITORY, '--image-ids', 'imageDigest=' + DIGEST)
    details = result.get('imageDetails', [])
    common.require(len(details) == 1 and details[0].get('imageDigest') == DIGEST and details[0].get('registryId') == ACCOUNT and details[0].get('repositoryName') == REPOSITORY, 'ECR không có đúng image digest.')
    result = run('ecr', 'batch-get-image', '--registry-id', ACCOUNT, '--repository-name', REPOSITORY,
                 '--image-ids', 'imageDigest=' + DIGEST, '--accepted-media-types', 'application/vnd.oci.image.manifest.v1+json')
    images = result.get('images') or []
    common.require(not result.get('failures') and isinstance(images, list) and images,
        'Không đọc được manifest OCI từ ECR.')
    # Nhiều tag có thể cùng trỏ một digest; không bỏ qua bản ghi bất thường.
    raw = images[0].get('imageManifest')
    for image in images:
        common.require(image.get('registryId') == ACCOUNT and image.get('repositoryName') == REPOSITORY and
            image.get('imageId', {}).get('imageDigest') == DIGEST and isinstance(raw, str) and
            image.get('imageManifest') == raw and image.get('imageManifestMediaType') == 'application/vnd.oci.image.manifest.v1+json' and
            len(raw) <= 1024 * 1024 and 'sha256:' + hashlib.sha256(raw.encode()).hexdigest() == DIGEST,
            'Hash manifest ECR không khớp digest đã ghim.')
    manifest = json.loads(raw)
    common.require(image.get('imageManifestMediaType') == 'application/vnd.oci.image.manifest.v1+json' and
        manifest.get('schemaVersion') == 2 and manifest.get('mediaType') == 'application/vnd.oci.image.manifest.v1+json' and
        re.fullmatch(r'sha256:[a-f0-9]{64}', manifest.get('config', {}).get('digest', '')), 'Sai định dạng manifest OCI.')
    return {'account': ACCOUNT, 'region': REGION, 'repository': REPOSITORY, 'digest': DIGEST,
            'config_digest': manifest['config']['digest']}


def fresh(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    common.require(stamp.tzinfo is not None and 0 <= (datetime.now(timezone.utc) - stamp).total_seconds() < 72 * 3600, 'Scan/DB thiếu thời gian hoặc quá 72 giờ.')
    return stamp


def validate_scan(scan):
    common.require(set(scan) == {'publication', 'report', 'db', 'ecr'}, 'Sai scan bundle.')
    publication = scan['publication']
    plan = publication['plan']
    plan_sha = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    common.require(publication.get('state') == 'verified' and publication.get('plan_sha256') == PUBLICATION_PLAN_SHA
        and plan_sha == PUBLICATION_PLAN_SHA and plan.get('schema_version') == 1, 'Publication chưa verified hoặc khác Plan đã review.')
    binding = plan['binding']
    artifact, oci = binding['artifact'], binding['oci']
    common.require(plan['inputs']['candidate'] == REVISION and artifact.get('source_commit') == REVISION and
        binding['source'].get('candidate_commit') == REVISION and binding.get('repository') == preview.IMAGE.split('@')[0] and
        binding.get('tag') == 'frontend-' + REVISION[:12] and oci.get('oci_manifest_digest') == DIGEST and artifact.get('high_critical') == 0,
        'Publication khác candidate/repository/digest đã chọn.')
    common.require(scan['ecr'] == {'account': ACCOUNT, 'region': REGION, 'repository': REPOSITORY, 'digest': DIGEST,
        'config_digest': oci['oci_config_digest']}, 'Chưa kiểm đúng manifest/config ECR.')
    # Giữ nguyên byte report/DB; config Docker đã được publisher đối chiếu nội dung với config OCI.
    for name, key in (('report', 'report_sha256'), ('db', 'db_metadata_sha256')):
        raw = scan[name]
        common.require(isinstance(raw, str) and len(raw.encode()) <= 8 * 1024 * 1024 and
            'sha256:' + hashlib.sha256(raw.encode()).hexdigest() == artifact[key], 'Hash report/DB khác publication.')
    report, db = json.loads(scan['report']), json.loads(scan['db'])
    updated_at = db['VulnerabilityDB']['UpdatedAt']
    created, updated = fresh(report['CreatedAt']), fresh(updated_at)
    common.require(db.get('Version') == '0.76.2' and report.get('SchemaVersion') == 2 and
        updated <= created and report.get('ArtifactType') == 'container_image' and
        report.get('Metadata', {}).get('ImageID') == artifact['config_digest'] and
        report['CreatedAt'] == artifact['scanned_at'] and updated_at == artifact['db_updated_at'], 'Report khác image/DB.')
    results = report.get('Results')
    common.require(report.get('Metadata', {}).get('OS', {}).get('Family') == 'alpine' and isinstance(results, list) and
        sum(len(x.get('Packages') or []) for x in results if x.get('Class') == 'os-pkgs' and x.get('Type') == 'alpine') > 0,
        'Thiếu inventory scan Alpine.')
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
    def read_evidence(name):
        path = evidence_dir / name
        common.require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 8 * 1024 * 1024,
                       'Thiếu evidence hoặc file không hợp lệ: ' + name)
        return path.read_bytes().decode('utf-8')
    publication = json.loads(read_evidence('publication.json'))
    report = read_evidence('trivy-report.json')
    db = read_evidence('trivy-db-metadata.json')
    ecr = check_ecr(aws_cli, profile, ca_bundle)
    scan = {'publication': publication, 'report': report, 'db': db, 'ecr': ecr}
    validate_scan(scan)
    published_main = publication['plan']['inputs']['main']
    common.require(git('merge-base', published_main, rev).strip() == published_main and
        git('rev-parse', published_main + ':frontend').strip() == git('rev-parse', rev + ':frontend').strip(),
        'Frontend trên main đã đổi sau candidate; cần build/scan/publish lại.')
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


def normalized_deployment(spec):
    """Chỉ bỏ các default API đã biết; field khác vẫn bị so sánh với Git."""
    result = copy.deepcopy(spec)
    def default(obj, key, expected):
        if key in obj:
            common.require(obj[key] == expected, 'Runtime khác default đã review: ' + key)
            obj.pop(key)
    default(result, 'progressDeadlineSeconds', 600)
    default(result, 'strategy', {'type': 'RollingUpdate', 'rollingUpdate': {'maxSurge': '25%', 'maxUnavailable': '25%'}})
    template = result['template']
    default(template['metadata'], 'creationTimestamp', None)
    pod = template['spec']
    for key, value in {'dnsPolicy': 'ClusterFirst', 'restartPolicy': 'Always', 'schedulerName': 'default-scheduler',
                       'terminationGracePeriodSeconds': 30}.items():
        default(pod, key, value)
    common.require(len(pod['containers']) == 1, 'Frontend có container ngoài phạm vi.')
    container = pod['containers'][0]
    default(container, 'terminationMessagePath', '/dev/termination-log')
    default(container, 'terminationMessagePolicy', 'File')
    for name in ('readinessProbe', 'livenessProbe'):
        probe = container[name]
        for key, value in {'failureThreshold': 3, 'successThreshold': 1, 'timeoutSeconds': 1, 'initialDelaySeconds': 0}.items():
            default(probe, key, value)
        default(probe['httpGet'], 'scheme', 'HTTP')
    for volume in pod['volumes']:
        if 'configMap' in volume:
            default(volume['configMap'], 'defaultMode', 420)
        if 'emptyDir' in volume:
            default(volume['emptyDir'], 'medium', '')
    return result


def check_workloads(objects, resources, allow_previous=False):
    live = {x['kind']: x for x in objects}
    wanted = {x['kind']: x for x in resources}
    common.require(live['ConfigMap'].get('data') == wanted['ConfigMap'].get('data') and not live['ConfigMap'].get('binaryData'),
                   'ConfigMap khác source; không cập nhật cùng image.')
    service = live['Service'].get('spec', {})
    common.require(all(service.get(key) == wanted['Service']['spec'].get(key) for key in ('selector', 'type', 'ports')) and
        not any(service.get(key) for key in ('externalIPs', 'externalName', 'loadBalancerIP')), 'Service khác source hoặc public.')
    deployment = live['Deployment']
    status = deployment.get('status', {})
    common.require(status.get('observedGeneration', 0) >= deployment['metadata']['generation'] and
        status.get('readyReplicas') == 1 and status.get('updatedReplicas') == 1, 'Frontend hiện tại chưa Ready ổn định.')
    spec = normalized_deployment(deployment['spec'])
    container = spec['template']['spec']['containers'][0]
    image = container.get('image')
    common.require(image == preview.IMAGE or allow_previous and image == PREVIOUS_IMAGE, 'Image hiện tại ngoài bản chuyển đổi đã review.')
    container['image'] = preview.IMAGE
    common.require(spec == wanted['Deployment']['spec'], 'Deployment khác source ngoài trường image; dừng đối soát.')
    return image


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
            common.require(not current['metadata'].get('ownerReferences') and not current['metadata'].get('deletionTimestamp'),
                           'Workload có controller khác hoặc đang bị xóa.')
        objects.append(current)
    state = common.checksum({'app_uid': app['metadata']['uid'], 'revision': bundle['revision'],
        'rag_uid': rag['metadata']['uid'], 'service_uid': service['metadata']['uid'],
        'objects': [None if x is None else {'uid': x['metadata']['uid'], 'version': x['metadata']['resourceVersion']} for x in objects]})
    out = {'status': 'WOULD_SYNC_FRONTEND', 'changed': False, 'source_sha256': bundle['source_sha'], 'cluster_state_sha256': state,
           'revision': bundle['revision'], 'image': preview.IMAGE, 'sync_resources': desired, 'prune': False, 'bedrock_called': False}
    if action == 'verify':
        common.require(all(objects) and status.get('sync', {}).get('status') == 'Synced' and status.get('health', {}).get('status') == 'Healthy', 'Frontend chưa Synced/Healthy.')
        check_workloads(objects, resources)
        return dict(out, status='FRONTEND_DEPLOYMENT_VERIFIED', http_tested=False, retrieval_tested=False)
    if all(objects):
        current_image = check_workloads(objects, resources, allow_previous=True)
        if current_image == preview.IMAGE:
            common.require(status.get('sync', {}).get('status') == 'Synced' and status.get('health', {}).get('status') == 'Healthy',
                           'Image đã đúng nhưng Argo chưa ổn định; đối soát trước khi chạy lại.')
            return dict(out, status='FRONTEND_ALREADY_CURRENT', sync_resources=[])
        desired = [x for x in desired if x['kind'] == 'Deployment']
        out.update(status='WOULD_UPDATE_FRONTEND_IMAGE', previous_image=current_image, sync_resources=desired)
    else:
        common.require(all(x is None for x in objects), 'Frontend có trạng thái một phần; dừng đối soát.')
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
