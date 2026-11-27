"""Plan/Sync/Verify Qdrant dev qua Argo; Sync tạo PVC EBS có phí."""
import argparse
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
import manage_qdrant_bootstrap as boot

APP = 'qdrant-dev'
ACCOUNT = '685623625363'
REPO = 'nt548-g5-rag-api'
DIGEST = 'sha256:7d30104e621203800aa6aedcb3e1b30c34917b80e58fa05a4174bfdb23a8eba7'
IMAGE = '685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api:qdrant-v1.19.2-ci45417104338@' + DIGEST
SYNC_FILES = ('infrastructure/kubernetes/ansible/scripts/manage_qdrant_sync.py',
              'infrastructure/kubernetes/ansible/playbooks/83-sync-qdrant.yml',
              'infrastructure/kubernetes/ansible/scripts/manage_ebs_smoke.py',
              'infrastructure/kubernetes/ansible/scripts/ebs_smoke_contract.py')


def check_scan(account, report):
    common.require(account == ACCOUNT and report.get('imageId', {}).get('imageDigest') == DIGEST, 'Sai account hoặc image ECR.')
    common.require(report.get('imageScanStatus', {}).get('status') == 'COMPLETE', 'ECR Basic Scan chưa hoàn tất.')
    findings = report.get('imageScanFindings', {})
    counts = findings.get('findingSeverityCounts', {})
    common.require(isinstance(counts, dict) and all(type(counts.get(x, 0)) is int and counts.get(x, 0) == 0 for x in ('HIGH', 'CRITICAL')), 'ECR Basic Scan có HIGH/CRITICAL.')
    stamp = datetime.fromisoformat(findings['imageScanCompletedAt'].replace('Z', '+00:00'))
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    common.require(0 <= age < 72 * 3600, 'ECR Basic Scan quá 72 giờ; cần scan lại.')
    return {'account': account, 'digest': DIGEST, 'completed_at': findings['imageScanCompletedAt'], 'high': counts.get('HIGH', 0), 'critical': counts.get('CRITICAL', 0)}


def check_trivy(report, registry):
    common.require(report.get('SchemaVersion') == 2 and report.get('ArtifactType') == 'container_image' and isinstance(report.get('Results'), list) and len(report['Results']) > 0, 'Trivy report sai schema/thiếu kết quả.')
    images = registry.get('images', [])
    common.require(len(images) == 1 and images[0].get('imageId', {}).get('imageDigest') == DIGEST, 'ECR manifest sai digest.')
    raw = images[0]['imageManifest']
    common.require('sha256:' + hashlib.sha256(raw.encode()).hexdigest() == DIGEST, 'Hash manifest ECR không khớp digest.')
    image_id = json.loads(raw).get('config', {}).get('digest')
    common.require(re.fullmatch(r'sha256:[a-f0-9]{64}', image_id or '') and report.get('Metadata', {}).get('ImageID') == image_id, 'Trivy image config khác ECR.')
    stamp = datetime.fromisoformat(report['CreatedAt'].replace('Z', '+00:00'))
    common.require(0 <= (datetime.now(timezone.utc) - stamp).total_seconds() < 72 * 3600, 'Trivy report quá 72 giờ.')
    count = sum(1 for item in report['Results'] for vulnerability in (item.get('Vulnerabilities') or []) if vulnerability.get('Severity') in ('HIGH', 'CRITICAL'))
    common.require(count == 0, 'Trivy phát hiện HIGH/CRITICAL.')
    return {'image_id': image_id, 'created_at': report['CreatedAt'], 'high_critical': count, 'report_sha256': common.checksum(report)}


def prepare(root, helm, chart, aws_cli, profile, trivy_report, helper_sha, bootstrap_sha):
    import manage_ebs_smoke as ebs
    import preview_qdrant_chart as preview
    bundle = boot.prepare(root, bootstrap_sha)
    git = common.git_reader(root)
    source = {}
    for name in SYNC_FILES:
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source Sync: ' + name)
        source[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    missing = [name for name, value in source.items() if git('show', bundle['revision'] + ':' + name, allow_missing=True) != value]
    contract = json.loads((root / 'gitops/platform/qdrant/chart-source.json').read_text())
    common.require(contract.get('image_tag') == IMAGE and contract.get('observed_index_digest') == DIGEST, 'Contract không trỏ đúng image ECR đã scan.')
    common.require(chart.is_file() and hashlib.sha256(chart.read_bytes()).hexdigest() == contract['sha256'], 'Checksum chart sai.')
    result = subprocess.run([str(helm), 'template', 'qdrant', str(chart), '--namespace', 'rag-dev', '--kube-version', '1.36.5', '--skip-tests', '-f', str(root / 'gitops/platform/qdrant/values.yaml')], capture_output=True, text=True, timeout=120, check=True)
    objects = [x for x in yaml.safe_load_all(result.stdout) if x]
    access = root / 'gitops/platform/qdrant/access'
    objects.extend(yaml.safe_load((access / name).read_text(encoding='utf-8')) for name in ('service-account.yaml', 'network-policy.yaml'))
    preview.validate(objects, contract)
    resources = [{'group': x['apiVersion'].split('/')[0] if '/' in x['apiVersion'] else '', 'kind': x['kind'], 'namespace': x['metadata'].get('namespace', 'rag-dev'), 'name': x['metadata']['name']} for x in objects]
    ops = object.__new__(ebs.Transport)
    common.require(profile == 'nt548-new', 'Sai profile.')
    common.require(not any(os.environ.get(x) for x in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN')) and not any(v for k, v in os.environ.items() if k.startswith('AWS_ENDPOINT_URL')), 'Bỏ credential/endpoint override.')
    ops.aws_cli, ops.profile = aws_cli, profile
    account = ops.aws(['sts', 'get-caller-identity']).get('Account')
    scan = ops.aws(['ecr', 'describe-image-scan-findings', '--repository-name', REPO, '--image-id', 'imageDigest=' + DIGEST])
    evidence = check_scan(account, scan)
    common.require(trivy_report.is_absolute() and trivy_report.is_file() and not trivy_report.is_symlink() and not trivy_report.resolve().is_relative_to(root.resolve()) and trivy_report.stat().st_size <= 50 * 1024 * 1024, 'Trivy report phải ở ngoài repo và không phải symlink.')
    report = json.loads(trivy_report.read_text(encoding='utf-8'))
    registry = ops.aws(['ecr', 'batch-get-image', '--repository-name', REPO, '--image-ids', 'imageDigest=' + DIGEST, '--accepted-media-types', 'application/vnd.docker.distribution.manifest.v2+json', 'application/vnd.oci.image.manifest.v1+json'])
    trivy = check_trivy(report, registry)
    return {'bootstrap': bundle, 'resources': resources, 'contract': contract, 'scan': evidence, 'trivy': trivy,
            'sync_published': not missing, 'missing': missing,
            'helper_sha': helper_sha, 'sync_source_sha': common.checksum(source)}


def key(item): return tuple(item.get(name, '') for name in ('group', 'kind', 'namespace', 'name'))


def metadata(run, item):
    kind = item['kind'] + ('.' + item['group'] if item['group'] else '')
    result = run(['-n', 'rag-dev', 'get', kind, item['name'], '--ignore-not-found=true', '-o', 'jsonpath-as-json={.metadata}'])
    if not result.strip(): return None
    value = json.loads(result)
    common.require(isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict), 'Metadata sai schema.')
    return value[0]


def owner(meta, item):
    if meta is None: return None
    token = APP + ':' + item['group'] + '/' + item['kind'] + ':rag-dev/' + item['name']
    common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == token and meta.get('uid') and meta.get('resourceVersion'), 'Object Qdrant sai owner/tracking.')
    return {'uid': meta['uid'], 'version': meta['resourceVersion'], 'tracking': token}


def operate(action, payload, run=common.kubectl, helper_sha='', bootstrap_sha='', common_sha='', expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify') and set(payload) == {'bootstrap', 'resources', 'contract', 'scan', 'trivy', 'sync_published', 'missing', 'helper_sha', 'sync_source_sha'}, 'Payload/action sai.')
    bundle = payload['bootstrap']; docs = boot.validate(bundle)
    common.require(bundle['published'] and payload['sync_published'] and not payload['missing'], 'Source Sync chưa khớp main.')
    common.require(payload['helper_sha'] == helper_sha and bundle['helper_sha'] == bootstrap_sha and bundle['common_sha'] == common_sha, 'Helper SHA khác source.')
    common.require(payload['contract'].get('image_tag') == IMAGE and payload['contract'].get('observed_index_digest') == DIGEST, 'Contract image khác digest đã scan.')
    common.require(payload['scan']['account'] == ACCOUNT and payload['scan']['digest'] == DIGEST and payload['scan']['high'] == payload['scan']['critical'] == 0, 'Scan sai image/account.')
    completed = datetime.fromisoformat(payload['scan']['completed_at'].replace('Z', '+00:00'))
    common.require(0 <= (datetime.now(timezone.utc) - completed).total_seconds() < 72 * 3600, 'Scan cũ; lập lại Plan.')
    trivy = payload['trivy']; trivy_stamp = datetime.fromisoformat(trivy['created_at'].replace('Z', '+00:00'))
    common.require(trivy['high_critical'] == 0 and re.fullmatch(r'sha256:[a-f0-9]{64}', trivy['image_id']) and re.fullmatch(r'[a-f0-9]{64}', trivy['report_sha256']) and 0 <= (datetime.now(timezone.utc) - trivy_stamp).total_seconds() < 72 * 3600, 'Trivy report sai hoặc cũ.')
    app = common.get_object(run, docs[1]); common.owned(app)
    common.require(app is not None and app['spec'] == docs[1]['spec'] and not app.get('operation'), 'Qdrant Application thiếu/đổi hoặc đang Sync.')
    revisions = ['1.20.1', bundle['revision'], bundle['revision']]
    common.require(app.get('status', {}).get('sync', {}).get('revisions') == revisions, 'Argo chưa compare đúng revision.')
    errors = [x.get('type', '') for x in app.get('status', {}).get('conditions', []) if x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning']
    common.require(not errors, 'Argo có lỗi compare hoặc shared resource.')
    resources = payload['resources']; keys = {key(x) for x in resources}
    allowed = {('', 'ServiceAccount', 'rag-dev', 'qdrant'), ('', 'ConfigMap', 'rag-dev', 'qdrant'), ('', 'Service', 'rag-dev', 'qdrant'), ('', 'Service', 'rag-dev', 'qdrant-headless'), ('apps', 'StatefulSet', 'rag-dev', 'qdrant'), ('networking.k8s.io', 'NetworkPolicy', 'rag-dev', 'qdrant-allow-rag')}
    common.require(len(resources) == len(keys) == 6 and keys == allowed and {key(x) for x in app.get('status', {}).get('resources', [])} == keys, 'Inventory Argo khác render.')
    owners = [owner(metadata(run, x), x) for x in resources]
    csi = json.loads(run(['-n', 'argocd', 'get', 'application', 'platform-ebs-csi', '-o', 'json']))
    common.require(csi.get('status', {}).get('sync', {}).get('status') == 'Synced' and csi.get('status', {}).get('health', {}).get('status') == 'Healthy', 'CSI chưa Synced/Healthy.')
    sc = json.loads(run(['get', 'storageclass', 'nt548-ebs-gp3-retain', '-o', 'json']))
    common.require(sc.get('provisioner') == 'ebs.csi.aws.com' and sc.get('reclaimPolicy') == 'Retain' and sc.get('volumeBindingMode') == 'WaitForFirstConsumer' and sc.get('parameters', {}).get('encrypted') == 'true' and sc.get('parameters', {}).get('type') == 'gp3', 'StorageClass sai.')
    pvc = run(['-n', 'rag-dev', 'get', 'pvc', 'qdrant-storage-qdrant-0', '--ignore-not-found=true', '-o', 'json'])
    claim = json.loads(pvc) if pvc.strip() else None
    if action != 'verify': common.require(claim is None, 'PVC Qdrant đã tồn tại; đối soát dữ liệu trước.')
    source_sha = common.checksum({'bootstrap': bundle['source_sha'], 'sync': payload['sync_source_sha'], 'helper': helper_sha, 'resources': resources, 'contract': payload['contract'], 'scan': payload['scan'], 'trivy': trivy})
    state_sha = common.checksum({'app_uid': app['metadata']['uid'], 'revisions': revisions, 'owners': owners, 'csi_uid': csi['metadata']['uid'], 'storage_uid': sc['metadata']['uid'], 'storage_version': sc['metadata']['resourceVersion'], 'pvc': claim})
    result = {'status': 'WOULD_SYNC_QDRANT', 'changed': False, 'source_sha256': source_sha, 'cluster_state_sha256': state_sha, 'prune': False, 'force': False, 'pvc_size_gib': 5, 'reclaim': 'Retain', 'bedrock_called': False}
    if action == 'verify':
        common.require(app['status']['sync']['status'] == 'Synced' and app['status']['health']['status'] == 'Healthy' and all(x is not None for x in owners), 'Qdrant chưa Synced/Healthy.')
        sts = json.loads(run(['-n', 'rag-dev', 'get', 'statefulset', 'qdrant', '-o', 'json']))
        status = sts.get('status', {})
        common.require(status.get('observedGeneration', 0) >= sts['metadata']['generation'] and status.get('readyReplicas') == 1 and status.get('updatedReplicas') == 1 and sts['spec']['template']['spec']['containers'][0]['image'] == payload['contract']['image_tag'], 'Qdrant chưa cập nhật/Ready hoặc sai image.')
        common.require(claim is not None and claim.get('status', {}).get('phase') == 'Bound' and claim['spec'].get('storageClassName') == 'nt548-ebs-gp3-retain', 'PVC Qdrant chưa Bound.')
        return dict(result, status='QDRANT_RUNTIME_VERIFIED', kb_restored=False, rag_tested=False)
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False}, 'sync': {'prune': False, 'resources': resources, 'syncOptions': docs[1]['spec']['syncPolicy']['syncOptions'], 'syncStrategy': {'apply': {}}, 'revisions': revisions}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': app['metadata']['resourceVersion']}, {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return result
    common.require(expected_source == source_sha and expected_state == state_sha, 'Source/state khác Plan.')
    try: run(args)
    except (ValueError, OSError, subprocess.SubprocessError): return dict(result, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(result, status='SYNC_REQUESTED', changed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), default='plan')
    parser.add_argument('--helm', type=Path); parser.add_argument('--chart', type=Path)
    parser.add_argument('--aws-cli'); parser.add_argument('--aws-profile', default='nt548-new')
    parser.add_argument('--trivy-report', type=Path)
    parser.add_argument('--expected-source-sha', default=''); parser.add_argument('--expected-state-sha', default='')
    args = parser.parse_args()
    helper_sha = globals().get('_qdrant_sync_sha') or hashlib.sha256(Path(__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    bootstrap_sha = globals().get('_qdrant_bootstrap_sha') or hashlib.sha256(Path(boot.__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    common_sha = globals().get('_common_source_sha') or hashlib.sha256(Path(common.__file__).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
    if args.prepare:
        common.require(args.helm and args.chart and args.aws_cli and args.trivy_report, 'Thiếu Helm/chart/AWS CLI/Trivy report.')
        result = prepare(Path(__file__).resolve().parents[4], args.helm, args.chart, args.aws_cli, args.aws_profile, args.trivy_report, helper_sha, bootstrap_sha)
    else:
        import os
        common.require(os.geteuid() == 0, 'Remote helper cần become root.')
        result = operate(args.action, json.load(sys.stdin), helper_sha=helper_sha, bootstrap_sha=bootstrap_sha, common_sha=common_sha, expected_source=args.expected_source_sha, expected_state=args.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') == 'SYNC_REQUEST_UNCERTAIN')


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
