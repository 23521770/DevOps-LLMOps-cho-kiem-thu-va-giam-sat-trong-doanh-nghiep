#!/usr/bin/env python3
"""Render Qdrant dev offline; chưa tạo PVC, EBS hoặc gọi Kubernetes."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
PLATFORM = ROOT / 'gitops/platform/qdrant'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(objects, contract):
    identities = [(x['kind'], x['metadata']['name']) for x in objects]
    expected = {('ServiceAccount', 'qdrant'), ('ConfigMap', 'qdrant'),
                ('Service', 'qdrant'), ('Service', 'qdrant-headless'), ('StatefulSet', 'qdrant')}
    require(len(identities) == len(expected) and set(identities) == expected,
            'Object chart khác phạm vi hoặc còn Helm test hooks')
    docs = {identity: obj for identity, obj in zip(identities, objects)}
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
    containers = pod['containers']
    require(len(containers) == 1 and containers[0]['image'] == contract['image_tag'], 'Sai image hoặc sidecar')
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
    count = validate(objects, contract)
    print(json.dumps({'status': 'QDRANT_PREVIEW_OK', 'objects': count, 'helm': version,
                      'chart': contract['chart_version'], 'cluster_changed': False,
                      'runtime_image_digest_pinned': False, 'image_scan_verified': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
