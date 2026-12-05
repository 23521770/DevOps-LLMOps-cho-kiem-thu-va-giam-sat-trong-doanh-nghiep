"""Render chart Reloader đã pin, kiểm RBAC/namespace; không kết nối cluster."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import tarfile

import yaml

ROOT = Path(__file__).resolve().parents[4]
FOLDER = 'gitops/platform/reloader/'
NAME = 'nt548-reloader-dev'
APP = 'platform-reloader-dev'
PROJECT = 'nt548-' + APP
NAMESPACE = 'rag-dev'
REPO = 'git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git'
CHART_REPO = 'https://stakater.github.io/stakater-charts'
IMAGE = 'ghcr.io/stakater/reloader@sha256:790c567fb89e65022f26da2591497c6ead74ba439ec1022a1d64e3bba45bca55'
BOOT = ('gitops/bootstrap/reloader-project.yaml', 'gitops/bootstrap/reloader-application.yaml')
SOURCES = BOOT + tuple(FOLDER + x for x in ('chart-source.json', 'values.yaml', 'access/kustomization.yaml', 'access/rbac.yaml', 'access/network-policy.yaml'))
RULES = [
    {'apiGroups': [''], 'resources': ['secrets'], 'verbs': ['get', 'list', 'watch']},
    {'apiGroups': ['apps'], 'resources': ['deployments', 'daemonsets', 'statefulsets'], 'verbs': ['get', 'list']},
    {'apiGroups': ['apps'], 'resources': ['deployments'], 'resourceNames': ['rag-api'], 'verbs': ['patch', 'update']},
    {'apiGroups': [''], 'resources': ['events'], 'verbs': ['create', 'patch']},
    {'apiGroups': [''], 'resources': ['configmaps'], 'resourceNames': ['reloader-meta-info'], 'verbs': ['get', 'update']},
    {'apiGroups': [''], 'resources': ['configmaps'], 'verbs': ['create']},
]
NETWORK = {'podSelector': {'matchLabels': {'app.kubernetes.io/instance': NAME}}, 'policyTypes': ['Ingress', 'Egress'], 'ingress': [],
    'egress': [{'to': [{'ipBlock': {'cidr': '10.96.0.1/32'}}], 'ports': [{'protocol': 'TCP', 'port': 443}]},
               {'to': [{'ipBlock': {'cidr': '10.50.0.98/32'}}], 'ports': [{'protocol': 'TCP', 'port': 6443}]}]}
ARGS = ['--log-format=json', '--log-level=info', '--resources-to-ignore=configmaps',
        '--ignored-workload-types=jobs,cronjobs', '--reload-strategy=annotations']
KINDS = [{'group': '', 'kind': 'ServiceAccount'}, {'group': 'apps', 'kind': 'Deployment'},
         {'group': 'rbac.authorization.k8s.io', 'kind': 'Role'}, {'group': 'rbac.authorization.k8s.io', 'kind': 'RoleBinding'},
         {'group': 'networking.k8s.io', 'kind': 'NetworkPolicy'}]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def bootstrap_specs():
    destination = {'server': 'https://kubernetes.default.svc', 'namespace': NAMESPACE}
    return [
        {'description': 'Reloader chỉ rag-dev; không cấp quyền cluster hoặc ghi Secret', 'sourceRepos': [CHART_REPO, REPO],
         'destinations': [destination], 'clusterResourceWhitelist': [], 'namespaceResourceWhitelist': KINDS},
        {'project': PROJECT, 'sources': [
            {'repoURL': CHART_REPO, 'chart': 'reloader', 'targetRevision': '2.2.21',
             'helm': {'version': 'v3', 'releaseName': NAME, 'valueFiles': ['$values/' + FOLDER + 'values.yaml']}},
            {'repoURL': REPO, 'targetRevision': 'main', 'path': FOLDER + 'access'},
            {'repoURL': REPO, 'targetRevision': 'main', 'ref': 'values'}],
         'destination': destination, 'syncPolicy': {'syncOptions': ['FailOnSharedResource=true']}},
    ]


def validate_sources(files):
    contract = json.loads(files[FOLDER + 'chart-source.json'])
    require(contract['chart'] == {'name': 'reloader', 'version': '2.2.21', 'appVersion': 'v1.4.25', 'repository': CHART_REPO,
        'url': CHART_REPO + '/reloader-2.2.21.tgz', 'sha256': 'b2582810fd6b0e663d6a15097cde8f4e2c9208da759f1a09352ed077284489e4'}, 'Chart khác bản pin đã review.')
    require(contract['helm'] == {'version': '3.20.0', 'url': 'https://get.helm.sh/helm-v3.20.0-linux-amd64.tar.gz',
        'sha256': 'dbb4c8fc8e19d159d1a63dda8db655f9ffa4aac1b9a6b188b34a40957119b286'}, 'Helm khác pin.')
    require(contract['image'] == {'repository': 'ghcr.io/stakater/reloader', 'tag': 'v1.4.25',
        'digest': IMAGE.split('@')[1], 'platform': 'linux/amd64'}, 'Image chưa pin đúng digest.')
    require(contract['releaseName'] == NAME and contract['namespace'] == NAMESPACE and contract['kubernetesVersion'] == '1.36.5', 'Sai đích chart.')
    docs = [yaml.safe_load(files[path]) for path in BOOT]
    for obj, kind, name, spec in zip(docs, ('AppProject', 'Application'), (PROJECT, APP), bootstrap_specs()):
        require(obj == {'apiVersion': 'argoproj.io/v1alpha1', 'kind': kind,
            'metadata': {'name': name, 'namespace': 'argocd', 'labels': {'app.kubernetes.io/managed-by': 'nt548-bootstrap'}}, 'spec': spec}, 'Bootstrap mở rộng quyền/source/policy.')
    k = yaml.safe_load(files[FOLDER + 'access/kustomization.yaml'])
    require(k == {'apiVersion': 'kustomize.config.k8s.io/v1beta1', 'kind': 'Kustomization', 'resources': ['rbac.yaml', 'network-policy.yaml']}, 'Kustomize access ngoài contract.')
    access = [x for x in yaml.safe_load_all(files[FOLDER + 'access/rbac.yaml']) if x]
    access += [yaml.safe_load(files[FOLDER + 'access/network-policy.yaml'])]
    validate_access(access)
    return contract, docs, access


def validate_access(objects):
    require(len(objects) == 3, 'Access phải có đúng Role, RoleBinding, NetworkPolicy.')
    role, binding, policy = objects
    for obj, kind, name in zip(objects, ('Role', 'RoleBinding', 'NetworkPolicy'), (NAME, NAME, NAME + '-api-only')):
        require(obj['kind'] == kind and obj['metadata'] == {'name': name, 'namespace': NAMESPACE}, 'Access sai namespace/name/owner.')
    require(role == {'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'Role', 'metadata': role['metadata'], 'rules': RULES}, 'Role vượt quyền đã chốt.')
    require(binding == {'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'RoleBinding', 'metadata': binding['metadata'],
        'roleRef': {'apiGroup': 'rbac.authorization.k8s.io', 'kind': 'Role', 'name': NAME},
        'subjects': [{'kind': 'ServiceAccount', 'name': NAME, 'namespace': NAMESPACE}]}, 'RoleBinding sai principal.')
    require(policy == {'apiVersion': 'networking.k8s.io/v1', 'kind': 'NetworkPolicy', 'metadata': policy['metadata'], 'spec': NETWORK}, 'NetworkPolicy ngoài API đã pin.')


def validate_rendered(objects):
    require(len(objects) == 5, 'Chart/access phải render đúng năm object namespaced.')
    require([(x['kind'], x['metadata']['name']) for x in objects] == [('ServiceAccount', NAME), ('Deployment', NAME),
        ('Role', NAME), ('RoleBinding', NAME), ('NetworkPolicy', NAME + '-api-only')], 'Inventory render ngoài contract.')
    require(all(x['metadata'].get('namespace') == NAMESPACE and not x['metadata'].get('ownerReferences') and not x['metadata'].get('finalizers') for x in objects), 'Render vượt namespace hoặc có owner khác.')
    validate_access(objects[2:])
    sa, dep = objects[:2]
    require(set(sa) == {'apiVersion', 'kind', 'metadata'}, 'ServiceAccount có credentials hoặc quyền thêm.')
    require(dep['spec']['replicas'] == 1 and dep['spec']['revisionHistoryLimit'] == 2, 'Sai số replica Reloader.')
    pod = dep['spec']['template']['spec']
    require(set(pod) == {'containers', 'securityContext', 'serviceAccountName', 'volumes'} and pod['serviceAccountName'] == NAME, 'Pod có quyền/volume ngoài contract.')
    require(pod['securityContext'] == {'runAsNonRoot': True, 'runAsUser': 65534, 'seccompProfile': {'type': 'RuntimeDefault'}}, 'Pod không non-root/seccomp.')
    require(pod['volumes'] == [{'emptyDir': {}, 'name': 'tmp-volume'}] and len(pod['containers']) == 1, 'Volume/container ngoài contract.')
    c = pod['containers'][0]
    require(c['name'] == NAME and c['image'] == IMAGE and c['imagePullPolicy'] == 'IfNotPresent' and c['args'] == ARGS, 'Image/flags không đúng phạm vi Secret dev.')
    require(set(c) == {'image', 'imagePullPolicy', 'name', 'env', 'ports', 'livenessProbe', 'readinessProbe', 'securityContext', 'volumeMounts', 'args', 'resources'}, 'Container có command/mount/env nguồn khác.')
    require(c['securityContext'] == {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}}, 'Container thiếu hardening.')
    require(c['volumeMounts'] == [{'mountPath': '/tmp/', 'name': 'tmp-volume'}], 'Mount ngoài tmp.')
    require(c['resources'] == {'limits': {'cpu': '200m', 'memory': '256Mi'}, 'requests': {'cpu': '20m', 'memory': '64Mi'}}, 'Resources khác review.')
    require(c['env'] == [{'name': 'GOMAXPROCS', 'value': '1'}, {'name': 'GOMEMLIMIT', 'valueFrom': {'resourceFieldRef': {'resource': 'limits.memory', 'divisor': '1'}}},
        {'name': 'KUBERNETES_NAMESPACE', 'valueFrom': {'fieldRef': {'fieldPath': 'metadata.namespace'}}},
        {'name': 'RELOADER_NAMESPACE', 'valueFrom': {'fieldRef': {'fieldPath': 'metadata.namespace'}}}, {'name': 'RELOADER_DEPLOYMENT_NAME', 'value': NAME}], 'Không còn giới hạn namespace hoặc có credential env.')
    require(dep['spec']['template']['metadata']['labels']['app.kubernetes.io/instance'] == NAME, 'NetworkPolicy không chọn đúng Pod.')
    require(c['livenessProbe']['httpGet'] == {'path': '/live', 'port': 'http'} and c['readinessProbe']['httpGet'] == {'path': '/metrics', 'port': 'http'}, 'Sai probes.')
    return {'status': 'RELOADER_CHART_PREVIEW_OK', 'objects': 5, 'namespace': NAMESPACE, 'image': IMAGE,
            'workload_write_names': ['rag-api'], 'cluster_resources': 0, 'secret_write': False, 'image_scanned': False, 'cluster_changed': False}


def read_sources(root):
    result = {}
    for name in SOURCES:
        path = root / name
        require(path.is_file() and not path.is_symlink(), 'Thiếu source hoặc symlink: ' + name)
        result[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    return result


def render(root, artifact, ca_bundle=None):
    from preview_eso_chart import cache_file
    files = read_sources(root)
    contract, _, access = validate_sources(files)
    require(artifact.is_absolute() and not artifact.is_symlink(), 'Cache cần đường Linux tuyệt đối, không symlink.')
    artifact = artifact.resolve()
    require(artifact.is_relative_to(Path.home()) and not artifact.is_relative_to(root), 'Cache phải ở Linux home ngoài Git.')
    artifact.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(artifact, 0o700)
    context = ssl.create_default_context(cafile=str(ca_bundle) if ca_bundle else None)
    archives = {key: cache_file(contract[key]['url'], contract[key]['sha256'], artifact / ('helm.tar.gz' if key == 'helm' else 'reloader-2.2.21.tgz'), context) for key in ('helm', 'chart')}
    with tarfile.open(archives['helm']) as archive:
        member = archive.getmember('linux-amd64/helm')
        require(member.isfile() and member.size < 100 * 1024 * 1024, 'Archive Helm không hợp lệ.')
        data = archive.extractfile(member).read()
    binary = artifact / 'helm'
    require(not binary.is_symlink(), 'Helm cache là symlink.')
    if binary.exists(): require(binary.is_file() and binary.read_bytes() == data, 'Helm binary cache bị đổi.')
    else: binary.write_bytes(data)
    binary.chmod(0o700)
    env = dict(os.environ, KUBECONFIG='/dev/null', **{'HELM_' + kind + '_HOME': str(artifact / kind.lower()) for kind in ('CONFIG', 'CACHE', 'DATA')}, HELM_PLUGINS=str(artifact / 'plugins'))
    def helm(*args):
        r = subprocess.run([str(binary), *args], env=env, capture_output=True, text=True, timeout=120)
        require(r.returncode == 0, 'Helm lint/render lỗi; chưa đổi cluster.')
        return r.stdout
    require(helm('version', '--short').startswith('v3.20.0+'), 'Helm version không đúng pin.')
    metadata = yaml.safe_load(helm('show', 'chart', str(archives['chart'])))
    require(metadata['name'] == 'reloader' and metadata['version'] == '2.2.21' and metadata['appVersion'] == 'v1.4.25', 'Chart metadata không khớp.')
    helm('lint', str(archives['chart']), '--strict', '--values', str(root / FOLDER / 'values.yaml'))
    raw = helm('template', NAME, str(archives['chart']), '--namespace', NAMESPACE, '--kube-version', '1.36.5', '--values', str(root / FOLDER / 'values.yaml'))
    objects = [x for x in yaml.safe_load_all(raw) if x] + access
    proof = validate_rendered(objects)
    proof['files_sha256'] = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    (artifact / 'rendered.yaml').write_text(yaml.safe_dump_all(objects, sort_keys=False), encoding='utf-8')
    (artifact / 'preview.json').write_text(json.dumps(proof, sort_keys=True) + '\n')
    return proof


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--artifact-dir', type=Path, default=Path.home() / '.local/share/nt548/reloader-chart-preview')
    p.add_argument('--ca-bundle', type=Path)
    a = p.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(render(ROOT, a.artifact_dir, a.ca_bundle), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError, subprocess.SubprocessError):
        p.exit(2, '[ERROR] Preview Reloader chưa đạt; không kết nối cluster.\n')


if __name__ == '__main__': main()
