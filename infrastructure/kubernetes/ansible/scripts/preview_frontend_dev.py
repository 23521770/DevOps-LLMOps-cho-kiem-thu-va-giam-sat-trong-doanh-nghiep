"""Render và kiểm hợp đồng frontend dev; không kết nối cluster."""
from pathlib import Path
import re
import subprocess
import tempfile

import yaml

SOURCES = tuple('gitops/apps/frontend/dev/' + x for x in ('kustomization.yaml', 'deployment.yaml', 'service.yaml', 'nginx.conf'))
IMAGE = '685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api@sha256:122a9c9c0a55d338ccab68e104df7cc8c9c09d318e23c6f72c2db45fb6499ab9'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def render(root, kubectl, files):
    # Dùng LF giống Git/Argo dù worktree Windows dùng CRLF.
    with tempfile.TemporaryDirectory(prefix='.nt548-fe-render-', dir=root.parent) as tmp:
        base = Path(tmp)
        for name in SOURCES:
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(files[name].replace('\r\n', '\n').encode())
        path = str(base / 'gitops/apps/frontend/dev')
        if str(kubectl).lower().endswith('.exe') and path.startswith('/mnt/'):
            path = subprocess.check_output(['wslpath', '-w', path], text=True, timeout=10).strip()
        raw = subprocess.run([str(kubectl), 'kustomize', path], capture_output=True, text=True, check=True, timeout=90).stdout
        return [x for x in yaml.safe_load_all(raw) if x]


def key(obj):
    return (obj['apiVersion'].split('/')[0] if '/' in obj['apiVersion'] else '', obj['kind'], obj['metadata'].get('namespace', ''), obj['metadata']['name'])


def validate(resources, files):
    require(len(resources) == 3 and {x['kind'] for x in resources} == {'ConfigMap', 'Service', 'Deployment'}, 'Frontend phải có ba object.')
    require(all(x['metadata'].get('namespace') == 'rag-dev' for x in resources), 'Sai namespace.')
    config = next(x for x in resources if x['kind'] == 'ConfigMap')
    cm_name = config['metadata']['name']
    require(re.fullmatch(r'rag-frontend-nginx-[a-z0-9]{10}', cm_name) is not None and config.get('data') == {'nginx.conf': files[SOURCES[3]].replace('\r\n', '\n')}, 'ConfigMap sai nội dung/tên.')
    service = next(x for x in resources if x['kind'] == 'Service')
    expected_service = yaml.safe_load(files[SOURCES[2]])
    expected_service['metadata']['namespace'] = 'rag-dev'
    require(service == expected_service and service['metadata']['name'] == 'rag-frontend' and service['spec']['type'] == 'ClusterIP', 'Service sai hoặc public.')
    deployment = next(x for x in resources if x['kind'] == 'Deployment')
    expected = yaml.safe_load(files[SOURCES[1]])
    expected['metadata']['namespace'] = 'rag-dev'
    expected['spec']['template']['spec']['volumes'][0]['configMap']['name'] = cm_name
    require(deployment == expected and deployment['metadata']['name'] == 'rag-frontend', 'Deployment khác source.')
    pod = expected['spec']['template']['spec']
    container = pod['containers'][0]
    require(len(pod['containers']) == 1 and not pod.get('initContainers') and pod.get('automountServiceAccountToken') is False and
            pod.get('securityContext') == {'runAsNonRoot': True, 'runAsUser': 101, 'runAsGroup': 101, 'fsGroup': 101, 'seccompProfile': {'type': 'RuntimeDefault'}} and
            container['image'] == IMAGE and container.get('securityContext') == {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}} and
            container.get('command') == ['nginx', '-c', '/config/nginx.conf', '-g', 'daemon off;'] and
            not container.get('envFrom') and not container.get('env') and
            not any(x.get('secret') or x.get('projected') or x.get('hostPath') for x in pod.get('volumes', [])), 'Sai image, quyền hoặc nhận Secret ngoài phạm vi.')
    require('proxy_pass http://rag-api.rag-dev.svc.cluster.local:8000/;' in config['data']['nginx.conf'], 'Frontend không trỏ RAG Service.')
    return {'image': IMAGE, 'configmap': cm_name}
