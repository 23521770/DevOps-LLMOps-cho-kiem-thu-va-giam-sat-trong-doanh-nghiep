"""Thử frontend dev qua Pod với RAG mock; không in câu trả lời."""
import argparse
import json
from pathlib import Path
import subprocess

import preview_frontend_dev as frontend
import smoke_rag_api as rag
import stage_kb_bundle as stage


def require(condition, message):
    if not condition:
        raise ValueError(message)


def smoke(run):
    # Kiểm identity, ConfigMap và Pod RAG mock trước khi gửi traffic thử.
    direct = rag.smoke(run)
    require(direct.get('status') == 'RAG_API_SMOKE_OK' and direct.get('model_version') == 'mock', 'RAG mock chưa đạt.')
    app = json.loads(run(['-n', 'argocd', 'get', 'application', 'rag-frontend-dev', '-o', 'json']))
    require(app.get('status', {}).get('sync', {}).get('status') == 'Synced' and app.get('status', {}).get('health', {}).get('status') == 'Healthy', 'Frontend Argo chưa khỏe.')
    dep = json.loads(run(['-n', 'rag-dev', 'get', 'deployment', 'rag-frontend', '-o', 'json']))
    spec = dep['spec']['template']['spec']
    require(dep['metadata'].get('annotations', {}).get('argocd.argoproj.io/tracking-id') == 'rag-frontend-dev:apps/Deployment:rag-dev/rag-frontend' and
            dep.get('status', {}).get('readyReplicas') == 1 and len(spec.get('containers', [])) == 1 and
            spec['containers'][0].get('image') == frontend.IMAGE, 'Frontend Deployment sai owner/image/ready.')
    service = json.loads(run(['-n', 'rag-dev', 'get', 'service', 'rag-frontend', '-o', 'json']))
    require(service.get('metadata', {}).get('annotations', {}).get('argocd.argoproj.io/tracking-id') == 'rag-frontend-dev:/Service:rag-dev/rag-frontend' and
            service.get('spec', {}).get('type') == 'ClusterIP' and service.get('spec', {}).get('selector') == {'app.kubernetes.io/name': 'rag-frontend'} and
            any(x.get('port') == 80 and x.get('targetPort') == 'http' for x in service.get('spec', {}).get('ports', [])), 'Frontend Service sai.')
    pods = json.loads(run(['-n', 'rag-dev', 'get', 'pods', '-l', 'app.kubernetes.io/name=rag-frontend', '-o', 'json']))['items']
    require(len(pods) == 1 and pods[0].get('status', {}).get('phase') == 'Running' and pods[0].get('status', {}).get('containerStatuses') and
            all(x.get('ready') for x in pods[0]['status']['containerStatuses']) and pods[0]['spec']['containers'][0].get('image') == frontend.IMAGE, 'Frontend Pod chưa ready/sai image.')
    pod = pods[0]
    owners = [x for x in pod['metadata'].get('ownerReferences', []) if x.get('kind') == 'ReplicaSet' and x.get('controller')]
    require(len(owners) == 1, 'Frontend Pod sai owner.')
    rs = json.loads(run(['-n', 'rag-dev', 'get', 'replicaset', owners[0]['name'], '-o', 'json']))
    require(rs['metadata']['uid'] == owners[0]['uid'] and any(x.get('uid') == dep['metadata']['uid'] and x.get('kind') == 'Deployment' and x.get('controller') for x in rs['metadata'].get('ownerReferences', [])), 'Frontend ReplicaSet sai Deployment.')
    pod_name = pod['metadata']['name']
    def wget(*args):
        return run(['-n', 'rag-dev', 'exec', pod_name, '-c', 'frontend', '--', 'wget', '-qO-', '-T', '90', *args])
    # Đi qua DNS và ClusterIP Service, không chỉ gọi localhost của Pod.
    base = 'http://rag-frontend.rag-dev.svc.cluster.local'
    require(wget(base + '/healthz').strip() == 'ok', 'Frontend Service/health lỗi.')
    html = wget(base + '/')
    require('<html' in html.lower(), 'Frontend không trả HTML.')
    ready = json.loads(wget(base + '/api/health/ready'))
    version = json.loads(wget(base + '/api/version'))
    require(ready.get('status') == 'ready' and ready.get('snapshot_id') == stage.SNAPSHOT and version.get('environment') == 'dev' and
            version.get('model_version') == 'mock' and version.get('snapshot_id') == stage.SNAPSHOT and
            version.get('release_id') == rag.candidate.RELEASE_ID, 'Proxy không tới RAG mock đúng snapshot/release; chưa gửi câu hỏi.')
    body = json.dumps({'question': 'Pham vi dieu chinh cua Luat dau thau la gi?'}, separators=(',', ':'))
    answer = json.loads(wget('--header=Content-Type: application/json', '--post-data=' + body, base + '/api/ask'))
    contexts, sources = answer.get('retrieved_contexts') or [], answer.get('sources') or []
    require(answer.get('status') == 'DEMO_MOCK' and answer.get('snapshot_id') == stage.SNAPSHOT and isinstance(contexts, list) and len(contexts) > 0 and isinstance(sources, list) and len(sources) > 0, 'Retrieval qua frontend chưa đạt.')
    return {'status': 'FRONTEND_PROXY_SMOKE_OK', 'snapshot_id': stage.SNAPSHOT, 'contexts': len(contexts), 'sources': len(sources), 'provider': 'mock', 'bedrock_called': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', required=True)
    parser.add_argument('--known-hosts', type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(smoke(stage.Transport(args.host, args.known_hosts).run), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        parser.exit(2, '[ERROR] Frontend smoke chưa đạt; kiểm Argo, Pod và RAG mock. Không in response/credentials.\n')


if __name__ == '__main__':
    main()
