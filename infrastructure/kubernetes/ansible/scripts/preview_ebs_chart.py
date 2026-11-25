#!/usr/bin/env python3
"""Render EBS CSI offline, kiểm identity bắt buộc và phạm vi Argo Project."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
PLATFORM = ROOT / 'gitops/platform/ebs-csi'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def group_of(obj):
    version = obj['apiVersion']
    return version.split('/', 1)[0] if '/' in version else ''


def image_inventory(objects):
    """Liệt kê image workload để review; không khẳng định đã quét CVE."""
    images = set()
    for obj in objects:
        if obj.get('kind') not in ('Deployment', 'DaemonSet', 'StatefulSet', 'Job', 'CronJob'):
            continue
        spec = obj['spec']
        if obj['kind'] == 'CronJob':
            spec = spec['jobTemplate']['spec']
        pod = spec['template']['spec']
        for container in pod.get('initContainers', []) + pod.get('containers', []):
            image = container.get('image')
            require(isinstance(image, str) and image.strip(), 'Container thiếu image')
            images.add(image)
    return sorted(images)


def validate_image_lock(objects, lock):
    expected = lock.get('images')
    require(isinstance(expected, list) and len(expected) == 6 and len(set(expected)) == 6, 'Image lock phải có đúng sáu image riêng.')
    require(all(isinstance(x, str) and re.fullmatch(r'public\.ecr\.aws/[a-z0-9./_-]+:[a-zA-Z0-9._-]+@sha256:[a-f0-9]{64}', x) for x in expected), 'Image lock thiếu registry/tag/digest hợp lệ.')
    require(image_inventory(objects) == sorted(expected), 'Image render khác danh sách digest đã review.')
    return len(expected)


def validate(objects, project, app, contract):
    require(app['spec']['project'] == project['metadata']['name'], 'Sai Argo Project')
    require(app['spec']['destination']['namespace'] == 'kube-system', 'Sai namespace CSI')
    sources = app['spec']['sources']
    require(set(x.get('repoURL') for x in sources) == set(project['spec']['sourceRepos']), 'Project source không đúng phạm vi')
    require(project['spec']['destinations'] == [{'server': 'https://kubernetes.default.svc', 'namespace': 'kube-system'}],
            'Project chưa cho phép destination')
    require(any(x.get('chart') == contract['chart'] and x.get('targetRevision') == contract['chart_version']
                and x.get('repoURL') == contract['repository'] for x in sources), 'Sai chart/version')
    require(not app['spec']['syncPolicy'].get('automated'), 'Không được bật auto sync')
    cluster = {(x['group'], x['kind'], x.get('name')) for x in project['spec']['clusterResourceWhitelist']}
    namespaced = {(x['group'], x['kind']) for x in project['spec']['namespaceResourceWhitelist']}
    cluster_kinds = {'ClusterRole', 'ClusterRoleBinding', 'CSIDriver', 'StorageClass'}
    seen = set()
    for obj in objects:
        kind, name, group = obj['kind'], obj['metadata']['name'], group_of(obj)
        key = (group, kind, name)
        require(key not in seen, f'Trùng object {kind}/{name}')
        seen.add(key)
        if kind in cluster_kinds:
            require(key in cluster, f'Project không cho phép {kind}/{name}')
        else:
            require((group, kind) in namespaced, f'Project không cho phép kind {kind}')
            require(obj['metadata'].get('namespace', 'kube-system') == 'kube-system', 'Sai namespace')
    require(cluster == {key for key in seen if key[1] in cluster_kinds}, 'Project cấp thừa cluster resource')
    require(namespaced == {(group, kind) for group, kind, _ in seen if kind not in cluster_kinds}, 'Project cấp thừa namespace kind')
    controller = next((x for x in objects if x['kind'] == 'Deployment' and x['metadata']['name'] == 'ebs-csi-controller'), None)
    daemon = next((x for x in objects if x['kind'] == 'DaemonSet' and x['metadata']['name'] == 'ebs-csi-node'), None)
    storage = next((x for x in objects if x['kind'] == 'StorageClass' and x['metadata']['name'] == 'nt548-ebs-gp3-retain'), None)
    require(controller and daemon and storage, 'Thiếu controller, node hoặc StorageClass')
    c_spec = controller['spec']['template']['spec']
    require(not c_spec.get('hostNetwork', False), 'Controller không dùng hostNetwork')
    plugin = next(x for x in c_spec['containers'] if x['name'] == 'ebs-plugin')
    require('--extra-tags=Project=nt548-llmops' in plugin.get('args', []), 'Controller thiếu tag IAM bắt buộc')
    for key in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY'):
        matches = [x for x in plugin.get('env', []) if x['name'] == key]
        require(len(matches) == 1, f'Thiếu hoặc trùng biến {key}')
        ref = matches[0].get('valueFrom', {}).get('secretKeyRef', {})
        require(ref.get('name') == 'ebs-csi-aws-credentials' and ref.get('key') == key
                and ref.get('optional') is False, f'Credential {key} không bắt buộc')
    node_spec = daemon['spec']['template']['spec']
    require(node_spec.get('hostNetwork') is True, 'Node thiếu hostNetwork cho IMDSv2')
    terms = node_spec.get('affinity', {}).get('nodeAffinity', {}).get('requiredDuringSchedulingIgnoredDuringExecution', {}).get('nodeSelectorTerms', [])
    require(terms and all(any(rule.get('key') == 'node-role.kubernetes.io/control-plane' and rule.get('operator') == 'DoesNotExist'
                              for rule in term.get('matchExpressions', [])) for term in terms), 'Node plugin chưa loại control plane')
    require(storage['provisioner'] == 'ebs.csi.aws.com' and storage['parameters'].get('encrypted') == 'true'
            and storage['parameters'].get('type') == 'gp3' and storage['reclaimPolicy'] == 'Retain'
            and storage['volumeBindingMode'] == 'WaitForFirstConsumer' and storage.get('allowVolumeExpansion') is True
            and storage['metadata'].get('annotations', {}).get('storageclass.kubernetes.io/is-default-class') != 'true',
            'StorageClass sai contract')
    require(not any(x.get('kind') == 'Secret' for x in objects), 'Không render credential vào Git')
    return len(objects)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--helm', required=True, type=Path, help='Helm v3 local')
    parser.add_argument('--chart', required=True, type=Path, help='Chart tgz đã tải từ upstream')
    args = parser.parse_args()
    contract = json.loads((PLATFORM / 'chart-source.json').read_text(encoding='utf-8'))
    require(args.chart.is_file() and hashlib.sha256(args.chart.read_bytes()).hexdigest() == contract['sha256'], 'Chart sai checksum')
    helm = str(args.helm.resolve())
    version = subprocess.run([helm, 'version', '--short'], text=True, capture_output=True, check=True).stdout.strip()
    require(version.startswith('v3.'), 'Cần Helm v3')
    subprocess.run([helm, 'lint', str(args.chart.resolve()), '-f', str(PLATFORM / 'values.yaml')], check=True, capture_output=True, text=True)
    result = subprocess.run([helm, 'template', 'nt548-ebs-csi', str(args.chart.resolve()), '--namespace', 'kube-system',
                             '--kube-version', '1.36.5', '-f', str(PLATFORM / 'values.yaml')], check=True, capture_output=True, text=True)
    objects = [x for x in yaml.safe_load_all(result.stdout) if x]
    objects.append(yaml.safe_load((PLATFORM / 'storage/storage-class.yaml').read_text(encoding='utf-8')))
    validate_image_lock(objects, json.loads((PLATFORM / 'images.lock.json').read_text(encoding='utf-8')))
    project = yaml.safe_load((ROOT / 'gitops/bootstrap/ebs-csi-project.yaml').read_text(encoding='utf-8'))
    app = yaml.safe_load((ROOT / 'gitops/bootstrap/ebs-csi-application.yaml').read_text(encoding='utf-8'))
    count = validate(objects, project, app, contract)
    print(f'PREVIEW_OK objects={count} helm={version} chart={contract["chart_version"]} cluster_changed=false')
    print(json.dumps({'images': image_inventory(objects), 'image_cve_scan_verified': False}, sort_keys=True))


if __name__ == '__main__':
    main()
