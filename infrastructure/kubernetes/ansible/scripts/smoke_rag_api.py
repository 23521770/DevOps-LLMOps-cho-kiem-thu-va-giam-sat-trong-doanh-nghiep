"""Kiểm RAG dev với LLM mock; Secret đã nối chỉ được so fixture kín, không in giá trị."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import stage_kb_bundle as stage
import rag_api_candidate as candidate
import rag_fake_secret as fake_secret


def require(ok, message):
    if not ok: raise ValueError(message)


def validate_response(data):
    require(data.get('ready', {}).get('status') == 'ready' and data['ready'].get('snapshot_id') == stage.SNAPSHOT, 'Readiness sai snapshot.')
    version, result = data.get('version', {}), data.get('result', {})
    require(version.get('environment') == 'dev' and version.get('model_version') == 'mock' and version.get('snapshot_id') == stage.SNAPSHOT and version.get('release_id') == candidate.RELEASE_ID, 'Version/provider/release sai.')
    require(result.get('status') == 'DEMO_MOCK' and result.get('snapshot_id') == stage.SNAPSHOT and type(result.get('contexts')) is int and result['contexts'] > 0 and type(result.get('sources')) is int and result['sources'] > 0, 'Retrieval mock chưa đạt.')
    return {'status': 'RAG_API_SMOKE_OK', 'snapshot_id': stage.SNAPSHOT, 'model_version': 'mock', 'release_id': candidate.RELEASE_ID,
            'contexts': result['contexts'], 'sources': result['sources'], 'bedrock_called': False}


def smoke(run, require_fake_secret=False, metadata_only=False):
    ns = json.loads(run(['get', 'namespace', 'kube-system', '-o', 'json']))
    require(ns['metadata']['uid'] == stage.NAMESPACE_UID, 'Sai cluster.')
    app = json.loads(run(['-n', 'argocd', 'get', 'application', 'rag-api-dev', '-o', 'json']))
    require(app.get('status', {}).get('sync', {}).get('status') == 'Synced' and app.get('status', {}).get('health', {}).get('status') == 'Healthy', 'Argo chưa Synced/Healthy.')
    deploy = json.loads(run(['-n', 'rag-dev', 'get', 'deployment', 'rag-api', '-o', 'json']))
    meta, spec = deploy['metadata'], deploy['spec']['template']['spec']
    require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == 'rag-api-dev:apps/Deployment:rag-dev/rag-api', 'Deployment sai owner.')
    require(deploy.get('status', {}).get('readyReplicas') == 1 and len(spec.get('containers', [])) == 1 and spec['containers'][0].get('image') == candidate.IMAGE, 'Deployment chưa ready hoặc sai image.')
    envfrom = spec['containers'][0].get('envFrom', [])
    require(len(envfrom) == 1 and set(envfrom[0]) == {'configMapRef'}, 'Deployment có nguồn envFrom khác dự kiến.')
    connected = fake_secret.connected(deploy)
    require(not (require_fake_secret and metadata_only), 'Không chọn đồng thời hai chế độ Secret.')
    require(connected or not (require_fake_secret or metadata_only), 'RAG chưa nối Secret để nghiệm thu.')
    name = envfrom[0]['configMapRef']['name']
    require(re.fullmatch(r'rag-config-[a-z0-9]{10}', name) is not None, 'Sai ConfigMap.')
    cm = json.loads(run(['-n', 'rag-dev', 'get', 'configmap', name, '-o', 'json']))
    require(cm.get('data', {}).get('LLM_PROVIDER') == 'mock' and cm['data'].get('USE_MOCK_EMBEDDING') == 'false' and cm['data'].get('RELEASE_ID') == candidate.RELEASE_ID, 'Không phải embedding thật + mock LLM.')
    pods = json.loads(run(['-n', 'rag-dev', 'get', 'pods', '-l', 'app.kubernetes.io/name=rag-api', '-o', 'json']))['items']
    require(len(pods) == 1 and pods[0].get('status', {}).get('phase') == 'Running' and all(x.get('ready') for x in pods[0].get('status', {}).get('containerStatuses', [])) and pods[0].get('status', {}).get('containerStatuses'), 'Cần đúng một Pod Ready.')
    pod = pods[0]; owners = [x for x in pod['metadata'].get('ownerReferences', []) if x.get('kind') == 'ReplicaSet' and x.get('controller')]
    require(len(owners) == 1 and pod['spec']['containers'][0].get('image') == candidate.IMAGE, 'Pod sai image/owner.')
    rs = json.loads(run(['-n', 'rag-dev', 'get', 'replicaset', owners[0]['name'], '-o', 'json']))
    require(rs['metadata']['uid'] == owners[0]['uid'] and any(x.get('uid') == meta['uid'] and x.get('kind') == 'Deployment' and x.get('controller') for x in rs['metadata'].get('ownerReferences', [])), 'ReplicaSet không thuộc Deployment.')
    # Chỉ in metadata rút gọn; không in env, câu trả lời hay thông tin credential.
    fake_state = (fake_secret.prerequisite(run, metadata_only=True) if metadata_only else fake_secret.prerequisite(run)) if connected else None
    expected = fake_secret.FAKES[fake_state['fixture_generation']] if connected and not metadata_only else None
    code = 'expected_secret=' + repr(expected) + '\nrequire_present=' + repr(metadata_only) + '\n' + """import json,os,urllib.request
if os.environ.get('LLM_PROVIDER')!='mock' or os.environ.get('USE_MOCK_EMBEDDING')!='false': raise ValueError('unsafe provider')
if expected_secret is not None and os.environ.get('AWS_BEARER_TOKEN_BEDROCK')!=expected_secret: raise ValueError('fake secret env mismatch')
if require_present and not os.environ.get('AWS_BEARER_TOKEN_BEDROCK'): raise ValueError('credential missing')
base='http://127.0.0.1:8000'
def get(path):
 with urllib.request.urlopen(base+path,timeout=10) as r: return json.load(r)
ready=get('/health/ready'); version=get('/version')
body=json.dumps({'question':'Phạm vi điều chỉnh của Luật đấu thầu là gì?'},ensure_ascii=False).encode()
req=urllib.request.Request(base+'/ask',data=body,headers={'Content-Type':'application/json; charset=utf-8'},method='POST')
with urllib.request.urlopen(req,timeout=60) as r: answer=json.load(r)
print(json.dumps({'fake_secret_loaded':expected_secret is not None,'secret_env_present':require_present,'ready':ready,'version':{'environment':version.get('environment'),'release_id':version.get('release_id'),'model_version':version.get('model_version'),'snapshot_id':version.get('snapshot_id')},'result':{'status':answer.get('status'),'snapshot_id':answer.get('snapshot_id'),'contexts':len(answer.get('retrieved_contexts') or []),'sources':len(answer.get('sources') or [])}}))
"""
    output = run(['-n', 'rag-dev', 'exec', pod['metadata']['name'], '-c', 'rag-api', '--', 'python', '-c', code])
    data = json.loads(output)
    require(not connected or metadata_only or data.get('fake_secret_loaded') is True, 'Container chưa xác nhận env fixture giả.')
    require(not metadata_only or data.get('secret_env_present') is True, 'Container chưa xác nhận env Secret.')
    return dict(validate_response(data), fake_secret_loaded=connected and not metadata_only,
                secret_env_present=connected and metadata_only, credential_value_verified=False)


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('--host', required=True); p.add_argument('--known-hosts', type=Path, required=True)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--require-fake-secret', action='store_true')
    mode.add_argument('--metadata-only', action='store_true', help='Kiểm owner/tên key và env có giá trị; không so hoặc in credential.')
    a = p.parse_args()
    try:
        print(json.dumps(smoke(stage.Transport(a.host, a.known_hosts).run, a.require_fake_secret, a.metadata_only), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        p.exit(2, f'[ERROR] Smoke chưa đạt: {exc}\n')


if __name__ == '__main__': main()
