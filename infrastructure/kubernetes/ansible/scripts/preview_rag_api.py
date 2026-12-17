"""Render và kiểm hợp đồng GitOps RAG dev; không kết nối cluster."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import yaml
import stage_kb_bundle as stage
import rag_api_candidate as candidate
import rag_corpus_compat as corpus
import rag_fake_secret as fake

ROOT = Path(__file__).resolve().parents[4]
SOURCES = ('gitops/apps/rag/base/kustomization.yaml', 'gitops/apps/rag/base/deployment.yaml',
           'gitops/apps/rag/base/service.yaml', 'gitops/environments/dev/kustomization.yaml',
           'gitops/environments/dev/.env.config', 'gitops/environments/dev/kb-manifest.json',
           'gitops/environments/dev/rag-provider-secret.yaml', 'gitops/environments/dev/rag-budget-mount.yaml')
CANONICAL = '21ab8e0e72a4a46dc3e1ef0c323702e3ca39f82be48c878119d51e6f52614a09'
BUDGET_VOLUME = {'name': 'budget-ledger', 'persistentVolumeClaim': {'claimName': 'rag-budget-ledger'}}
BUDGET_MOUNT = {'name': 'budget-ledger', 'mountPath': '/app/budget'}
BUDGET_PATCH = [{'op': 'add', 'path': '/spec/template/spec/volumes/-', 'value': BUDGET_VOLUME},
                {'op': 'add', 'path': '/spec/template/spec/containers/0/volumeMounts/-', 'value': BUDGET_MOUNT}]


def apply_budget_mount(deployment):
    result = copy.deepcopy(deployment)
    pod = result['spec']['template']['spec']
    pod['volumes'].append(copy.deepcopy(BUDGET_VOLUME))
    pod['containers'][0]['volumeMounts'].append(copy.deepcopy(BUDGET_MOUNT))
    return result


def require(ok, message):
    if not ok: raise ValueError(message)


def sources(root):
    files = {}
    for name in SOURCES:
        path = root / name
        require(path.is_file() and not path.is_symlink(), 'Thiếu source: ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    return files


def render(root, kubectl, files):
    # Render LF giống Git blob trên Argo, kể cả khi Git Windows checkout CRLF.
    with tempfile.TemporaryDirectory(prefix='.nt548-rag-render-', dir=root.parent) as tmp:
        folder = Path(tmp)
        for name, contents in files.items():
            dest = folder / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(contents.encode('utf-8'))
        path = str(folder / 'gitops/environments/dev')
        if str(kubectl).lower().endswith('.exe') and path.startswith('/mnt/'):
            path = subprocess.check_output(['wslpath', '-w', path], text=True).strip()
        raw = subprocess.run([str(kubectl), 'kustomize', path], capture_output=True, text=True, check=True, timeout=90).stdout
        return [x for x in yaml.safe_load_all(raw) if x]


def expected_config(previous=False):
    return {'ENVIRONMENT': 'dev', 'RELEASE_ID': candidate.PREVIOUS_RELEASE_ID if previous else candidate.RELEASE_ID, 'LLM_PROVIDER': 'mock',
        'LLM_MAX_TOKENS': '1024', 'AWS_REGION': 'us-east-1', 'BEDROCK_MODEL_ID': 'us.anthropic.claude-haiku-4-5-20251001-v1:0',
        'CORPUS_PATH': '/app/datasets_raw/bidding_knowledge_corpus.jsonl' if previous else corpus.CORPUS_PATH, 'QDRANT_MODE': 'docker',
        'QDRANT_URL': 'http://qdrant:6333', 'QDRANT_COLLECTION': 'bidding_prototype_v2',
        'KB_MANIFEST_PATH': '/config/kb/kb-full.json', 'EMBEDDING_CACHE_PATH': '/cache/model',
        'EMBEDDING_DEVICE': 'cpu', 'EMBEDDING_BATCH_SIZE': '8', 'EMBEDDING_REVISION': '84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0',
        'USE_MOCK_EMBEDDING': 'false', 'USE_PYVI': 'true', 'HF_HOME': '/cache/hf', 'HOME': '/cache', 'TMPDIR': '/tmp',
        'RAG_TRAFFIC_CLASS': 'synthetic', 'OTEL_SERVICE_NAME': 'rag-api',
        'OTEL_EXPORTER_OTLP_TRACES_ENDPOINT': 'http://phoenix.observability.svc.cluster.local:6006/v1/traces',
        'OTEL_TRACES_SAMPLER_ARG': '1.0', 'RAG_LATENCY_TARGET_SECONDS': '15', 'LLM_PRICING_USD_PER_1M_TOKENS_JSON': '{}'}


def validate(objects, files):
    require(yaml.safe_load(files['gitops/environments/dev/rag-provider-secret.yaml']) == fake.patch(), 'Patch Secret dev ngoài hợp đồng.')
    require(yaml.safe_load(files['gitops/environments/dev/rag-budget-mount.yaml']) == BUDGET_PATCH, 'Patch mount ledger ngoài hợp đồng.')
    require(yaml.safe_load(files['gitops/environments/dev/kustomization.yaml']) ==
        {'apiVersion': 'kustomize.config.k8s.io/v1beta1', 'kind': 'Kustomization', 'namespace': 'rag-dev',
         'resources': ['../../apps/rag/base'], 'images': [{'name': candidate.IMAGE.split('@')[0], 'digest': candidate.DIGEST}], 'patches': [{'path': 'rag-provider-secret.yaml'},
          {'path': 'rag-budget-mount.yaml', 'target': {'group': 'apps', 'version': 'v1', 'kind': 'Deployment', 'name': 'rag-api'}}],
         'configMapGenerator': [{'name': 'rag-config', 'envs': ['.env.config']}, {'name': 'rag-kb-manifest', 'files': ['kb-full.json=kb-manifest.json']}]}, 'Overlay có nguồn/patch ngoài phạm vi.')
    require(len(objects) == 4 and [x['kind'] for x in objects].count('ConfigMap') == 2 and
            {x['kind'] for x in objects} == {'ConfigMap', 'Service', 'Deployment'}, 'Overlay phải render đúng 4 object.')
    require(all(x['metadata'].get('namespace') == 'rag-dev' for x in objects), 'Sai namespace.')
    cms = [x for x in objects if x['kind'] == 'ConfigMap']
    config = next((x for x in cms if re.fullmatch(r'rag-config-[a-z0-9]{10}', x['metadata']['name'])), None)
    kb = next((x for x in cms if re.fullmatch(r'rag-kb-manifest-[a-z0-9]{10}', x['metadata']['name'])), None)
    require(config is not None and kb is not None and set(kb.get('data', {})) == {'kb-full.json'}, 'Sai ConfigMap.')
    values = config.get('data', {})
    expected = expected_config()
    require(values == expected, 'Cấu hình sai hoặc có key không được duyệt.')
    manifest = json.loads(kb['data']['kb-full.json'])
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    require(hashlib.sha256(canonical).hexdigest() == CANONICAL and manifest.get('snapshot_id') == stage.SNAPSHOT and
            manifest.get('documents') == 405 and manifest.get('chunks') == 21904, 'Manifest không khớp bản restore đã Verify.')
    service = next(x for x in objects if x['kind'] == 'Service')
    desired_svc = yaml.safe_load(files['gitops/apps/rag/base/service.yaml']); desired_svc['metadata']['namespace'] = 'rag-dev'
    require(service == desired_svc, 'Service khác source.')
    deployment = next(x for x in objects if x['kind'] == 'Deployment')
    desired = yaml.safe_load(files['gitops/apps/rag/base/deployment.yaml']); desired['metadata']['namespace'] = 'rag-dev'
    desired = apply_budget_mount(fake.apply_patch(desired))
    pod = desired['spec']['template']['spec']
    # Kustomize images chỉ thay digest trên overlay dev, gồm init và API.
    pod['initContainers'][0]['image'] = candidate.IMAGE
    pod['containers'][0]['image'] = candidate.IMAGE
    pod['containers'][0]['envFrom'][0]['configMapRef']['name'] = config['metadata']['name']
    pod['volumes'][0]['configMap']['name'] = kb['metadata']['name']
    require(deployment == desired, 'Deployment khác source/ref ConfigMap.')
    container = pod['containers'][0]
    init = pod.get('initContainers', [])
    require(len(init) == 1 and init[0] == {'name': 'prepare-kb-corpus', 'image': candidate.IMAGE, 'imagePullPolicy': 'IfNotPresent',
        'command': ['python', '-c'], 'args': [corpus.PROGRAM.rstrip('\n'), '/app/datasets_raw/bidding_knowledge_corpus.jsonl',
        '/config/kb/kb-full.json', corpus.CORPUS_PATH],
        'securityContext': {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}},
        'resources': {'requests': {'cpu':'100m','memory':'128Mi','ephemeral-storage':'32Mi'},
                      'limits': {'cpu':'1','memory':'256Mi','ephemeral-storage':'64Mi'}},
        'volumeMounts': [{'name':'kb-manifest','mountPath':'/config/kb','readOnly':True},
                        {'name':'runtime-corpus','mountPath':'/runtime-corpus'}]}, 'Init corpus khác code/hash/hardening đã review.')
    require(pod['volumes'] == [{'name':'kb-manifest','configMap':{'name':kb['metadata']['name']}},
        {'name':'model-cache','emptyDir':{'sizeLimit':'3Gi'}}, {'name':'tmp','emptyDir':{'sizeLimit':'512Mi'}},
        {'name':'runtime-corpus','emptyDir':{'sizeLimit':'32Mi'}}, BUDGET_VOLUME] and
        container['volumeMounts'] == [{'name':'kb-manifest','mountPath':'/config/kb','readOnly':True},
        {'name':'model-cache','mountPath':'/cache'}, {'name':'tmp','mountPath':'/tmp'},
        {'name':'runtime-corpus','mountPath':'/runtime-corpus','readOnly':True}, BUDGET_MOUNT], 'Volume corpus/KB ngoài phạm vi.')
    require(len(pod['containers']) == 1 and container['image'] == candidate.IMAGE and
            pod['automountServiceAccountToken'] is False and pod['securityContext'] == {'runAsNonRoot': True, 'runAsUser': 1000,
                'runAsGroup': 1000, 'fsGroup': 1000, 'seccompProfile': {'type': 'RuntimeDefault'}} and
            container['securityContext'] == {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}} and
            container.get('env') == fake.BASE_ENV + [fake.ENV] and
            container.get('envFrom') == [{'configMapRef': {'name': config['metadata']['name']}}] and
            not container.get('command') and not container.get('args') and
            desired['spec']['template']['metadata']['labels'].get('app.kubernetes.io/part-of') == 'nt548-rag', 'Sai image, hardening hoặc NetworkPolicy label.')
    require(desired['metadata'].get('annotations') == {fake.OPT_IN: fake.SECRET} and not desired['spec']['template']['metadata'].get('annotations'), 'Source khai báo annotation ngoài opt-in hoặc chứa marker runtime.')
    return {'snapshot_id': manifest['snapshot_id'], 'documents': manifest['documents'], 'chunks': manifest['chunks'],
            'image': candidate.IMAGE, 'configmap': config['metadata']['name'], 'kb_configmap': kb['metadata']['name']}


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('--kubectl', type=Path, required=True)
    a = p.parse_args()
    try:
        files = sources(ROOT); objects = render(ROOT, a.kubectl, files); result = validate(objects, files)
        print(json.dumps(dict(result, status='RAG_API_PREVIEW_OK', cluster_changed=False, bedrock_called=False)))
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        p.exit(2, f'[ERROR] {exc}\n')


if __name__ == '__main__': main()
