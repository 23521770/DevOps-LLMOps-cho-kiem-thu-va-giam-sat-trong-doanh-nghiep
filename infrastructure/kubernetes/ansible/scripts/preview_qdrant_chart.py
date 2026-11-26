#!/usr/bin/env python3
"""Render Qdrant dev offline; chưa tạo PVC, EBS hoặc gọi Kubernetes."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
PLATFORM = ROOT / 'gitops/platform/qdrant'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_bootstrap(project, app, contract):
    git = 'git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git'
    require(project['metadata']['name'] == 'nt548-qdrant-dev' and app['metadata']['name'] == 'qdrant-dev', 'Sai tên bootstrap')
    require(all(x['metadata'].get('namespace') == 'argocd' and
                x['metadata'].get('labels', {}).get('app.kubernetes.io/managed-by') == 'nt548-bootstrap' and
                not x['metadata'].get('finalizers') for x in (project, app)), 'Sai owner bootstrap')
    p = project['spec']
    require(set(p['sourceRepos']) == {contract['repository'], git} and p['destinations'] == [
        {'server': 'https://kubernetes.default.svc', 'namespace': 'rag-dev'}] and
        p.get('clusterResourceWhitelist') == [], 'Project sai source hoặc destination')
    require({(x['group'], x['kind']) for x in p['namespaceResourceWhitelist']} == {
        ('', 'ServiceAccount'), ('', 'ConfigMap'), ('', 'Service'), ('apps', 'StatefulSet'),
        ('networking.k8s.io', 'NetworkPolicy')}, 'Project cấp quyền ngoài phạm vi')
    spec = app['spec']
    require(spec['project'] == 'nt548-qdrant-dev' and spec['destination'] == p['destinations'][0] and
            'automated' not in spec.get('syncPolicy', {}) and
            'FailOnSharedResource=true' in spec['syncPolicy']['syncOptions'], 'Sai Application hoặc Sync policy')
    sources = spec['sources']
    require(len(sources) == 3 and sources[0] == {
        'repoURL': contract['repository'], 'chart': 'qdrant', 'targetRevision': contract['chart_version'],
        'helm': {'releaseName': 'qdrant', 'skipTests': True, 'valueFiles': ['$values/gitops/platform/qdrant/values.yaml']}}
        and sources[1] == {'repoURL': git, 'targetRevision': 'main', 'path': 'gitops/platform/qdrant/access'}
        and sources[2] == {'repoURL': git, 'targetRevision': 'main', 'ref': 'values'}, 'Sai nguồn chart hoặc Git')


def validate(objects, contract):
    identities = [(x['kind'], x['metadata']['name']) for x in objects]
    expected = {('ServiceAccount', 'qdrant'), ('ConfigMap', 'qdrant'), ('NetworkPolicy', 'qdrant-allow-rag'),
                ('Service', 'qdrant'), ('Service', 'qdrant-headless'), ('StatefulSet', 'qdrant')}
    require(len(identities) == len(expected) and set(identities) == expected,
            'Object chart khác phạm vi hoặc còn Helm test hooks')
    docs = {identity: obj for identity, obj in zip(identities, objects)}
    account = docs[('ServiceAccount', 'qdrant')]
    require(account.get('automountServiceAccountToken') is False and account['metadata'].get('namespace') == 'rag-dev',
            'ServiceAccount phải tắt mount token và thuộc rag-dev')
    policy = docs[('NetworkPolicy', 'qdrant-allow-rag')]
    require(all(x['metadata'].get('annotations', {}).get('argocd.argoproj.io/sync-wave') == '-1'
                for x in (account, policy)), 'Access cần áp dụng trước workload')
    require(policy['metadata'].get('namespace') == 'rag-dev' and policy['spec'] == {
        'podSelector': {'matchLabels': {'app.kubernetes.io/name': 'qdrant', 'app.kubernetes.io/instance': 'qdrant'}},
        'policyTypes': ['Ingress'], 'ingress': [{'from': [{'podSelector': {'matchLabels': {
            'app.kubernetes.io/part-of': 'nt548-rag'}}}], 'ports': [{'protocol': 'TCP', 'port': 6333}]}]},
        'NetworkPolicy Qdrant sai phạm vi')
    service = docs[('Service', 'qdrant')]
    require(service['spec'].get('type') == 'ClusterIP' and
            any(p.get('port') == 6333 for p in service['spec']['ports']), 'Sai Service Qdrant')
    config = yaml.safe_load(docs[('ConfigMap', 'qdrant')]['data']['production.yaml'])
    require(config['cluster']['enabled'] is False, 'Qdrant phải single-node cho bundle')
    stateful = docs[('StatefulSet', 'qdrant')]
    require(stateful['spec']['replicas'] == 1 and stateful['spec']['serviceName'] == 'qdrant-headless',
            'Sai số replica hoặc Service discovery')
    pod = stateful['spec']['template']['spec']
    require(not pod.get('hostNetwork', False) and not pod.get('initContainers'), 'Không cho phép host network hoặc init root')
    require(pod.get('serviceAccountName') == 'qdrant' and pod.get('automountServiceAccountToken') is not True,
            'Sai ServiceAccount hoặc bật mount token ở Pod')
    containers = pod['containers']
    require(len(containers) == 1 and containers[0]['image'] == contract['image_tag'] and
            re.fullmatch(r'[^@]+@sha256:[a-f0-9]{64}', contract['image_tag']) is not None and
            contract.get('observed_index_digest') == contract['image_tag'].split('@')[1], 'Sai image, digest hoặc sidecar')
    c = containers[0]
    require(c.get('args') == ['./entrypoint.sh'], 'Không dùng bootstrap distributed của chart')
    sc = c['securityContext']
    require(sc.get('runAsNonRoot') is True and sc.get('runAsUser') == 1000 and
            sc.get('allowPrivilegeEscalation') is False and sc.get('readOnlyRootFilesystem') is True,
            'Thiếu security context Qdrant')
    claim = stateful['spec']['volumeClaimTemplates']
    require(len(claim) == 1 and claim[0]['spec']['storageClassName'] == 'nt548-ebs-gp3-retain' and
            claim[0]['spec']['resources']['requests']['storage'] == '5Gi' and
            claim[0]['spec']['accessModes'] == ['ReadWriteOnce'], 'Sai PVC dev')
    require(c.get('readinessProbe', {}).get('httpGet', {}).get('path') == '/readyz', 'Thiếu readiness probe')
    return len(objects)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--helm', required=True, type=Path)
    parser.add_argument('--chart', required=True, type=Path)
    args = parser.parse_args()
    contract = json.loads((PLATFORM / 'chart-source.json').read_text(encoding='utf-8'))
    project = yaml.safe_load((ROOT / 'gitops/bootstrap/qdrant-dev-project.yaml').read_text(encoding='utf-8'))
    app = yaml.safe_load((ROOT / 'gitops/bootstrap/qdrant-dev-application.yaml').read_text(encoding='utf-8'))
    validate_bootstrap(project, app, contract)
    require(hashlib.sha256(args.chart.read_bytes()).hexdigest() == contract['sha256'], 'Sai checksum chart')
    helm = str(args.helm.resolve())
    version = subprocess.run([helm, 'version', '--short'], text=True, capture_output=True, check=True).stdout.strip()
    require(version.startswith('v3.'), 'Cần Helm v3')
    subprocess.run([helm, 'lint', str(args.chart.resolve()), '-f', str(PLATFORM / 'values.yaml')],
                   check=True, capture_output=True, text=True)
    result = subprocess.run([helm, 'template', 'qdrant', str(args.chart.resolve()), '--namespace', 'rag-dev',
                             '--kube-version', '1.36.5', '--skip-tests', '-f', str(PLATFORM / 'values.yaml')],
                            check=True, capture_output=True, text=True)
    objects = [x for x in yaml.safe_load_all(result.stdout) if x]
    access = PLATFORM / 'access'
    kustomization = yaml.safe_load((access / 'kustomization.yaml').read_text(encoding='utf-8'))
    require(kustomization.get('namespace') == 'rag-dev' and
            kustomization.get('resources') == ['service-account.yaml', 'network-policy.yaml'],
            'Kustomization access sai phạm vi')
    objects.extend(yaml.safe_load((access / name).read_text(encoding='utf-8')) for name in kustomization['resources'])
    count = validate(objects, contract)
    print(json.dumps({'status': 'QDRANT_PREVIEW_OK', 'objects': count, 'helm': version,
                      'chart': contract['chart_version'], 'cluster_changed': False,
                      'rendered_image_digest_pinned': True, 'image_scan_verified': False,
                      'network_policy_runtime_verified': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
