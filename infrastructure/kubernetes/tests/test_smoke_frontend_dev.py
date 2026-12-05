"""Thử guard proxy frontend với Kubernetes giả; không gọi Bedrock."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import smoke_frontend_dev as m


class Fake:
    def __init__(self): self.posts = 0; self.urls = []; self.model = 'mock'; self.bad_owner = False; self.release = m.rag.candidate.RELEASE_ID
    def __call__(self, args):
        if args[:4] == ['-n', 'argocd', 'get', 'application']:
            return json.dumps({'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}})
        if args[:4] == ['-n', 'rag-dev', 'get', 'deployment']:
            return json.dumps({'metadata': {'uid': 'dep-uid', 'annotations': {'argocd.argoproj.io/tracking-id': 'wrong' if self.bad_owner else 'rag-frontend-dev:apps/Deployment:rag-dev/rag-frontend'}},
                'status': {'readyReplicas': 1}, 'spec': {'template': {'spec': {'containers': [{'image': m.frontend.IMAGE}]}}}})
        if args[:4] == ['-n', 'rag-dev', 'get', 'service']:
            return json.dumps({'metadata': {'annotations': {'argocd.argoproj.io/tracking-id': 'rag-frontend-dev:/Service:rag-dev/rag-frontend'}},
                'spec': {'type': 'ClusterIP', 'selector': {'app.kubernetes.io/name': 'rag-frontend'}, 'ports': [{'port': 80, 'targetPort': 'http'}]}})
        if args[:4] == ['-n', 'rag-dev', 'get', 'pods']:
            return json.dumps({'items': [{'metadata': {'name': 'frontend-pod', 'ownerReferences': [{'kind': 'ReplicaSet', 'name': 'rs', 'uid': 'rs-uid', 'controller': True}]},
                'status': {'phase': 'Running', 'containerStatuses': [{'ready': True}]}, 'spec': {'containers': [{'image': m.frontend.IMAGE}]}}]})
        if args[:4] == ['-n', 'rag-dev', 'get', 'replicaset']:
            return json.dumps({'metadata': {'uid': 'rs-uid', 'ownerReferences': [{'kind': 'Deployment', 'uid': 'dep-uid', 'controller': True}]}})
        if 'wget' in args:
            url = args[-1]
            self.urls.append(url)
            if '/api/ask' in url:
                self.posts += 1
                return json.dumps({'status': 'DEMO_MOCK', 'snapshot_id': m.stage.SNAPSHOT, 'retrieved_contexts': ['fixture'], 'sources': ['fixture']})
            if '/api/health/ready' in url: return json.dumps({'status': 'ready', 'snapshot_id': m.stage.SNAPSHOT})
            if '/api/version' in url: return json.dumps({'environment': 'dev', 'model_version': self.model, 'snapshot_id': m.stage.SNAPSHOT, 'release_id': self.release})
            if url.endswith('/healthz'): return 'ok'
            return '<html></html>'
        raise AssertionError(args)


class SmokeTests(unittest.TestCase):
    @patch.object(m.rag, 'smoke', return_value={'status': 'RAG_API_SMOKE_OK', 'model_version': 'mock'})
    def test_frontend_mock_and_retrieval(self, _):
        fake = Fake(); result = m.smoke(fake)
        self.assertEqual(result['status'], 'FRONTEND_PROXY_SMOKE_OK')
        self.assertFalse(result['bedrock_called'])
        self.assertEqual(fake.posts, 1)
        self.assertTrue(all(x.startswith('http://rag-frontend.rag-dev.svc.cluster.local/') for x in fake.urls))

    @patch.object(m.rag, 'smoke', return_value={'status': 'RAG_API_SMOKE_OK', 'model_version': 'mock'})
    def test_non_mock_or_wrong_owner_stops_before_post(self, _):
        for issue in ('model', 'owner', 'release'):
            fake = Fake()
            if issue == 'model': fake.model = 'bedrock'
            elif issue == 'owner': fake.bad_owner = True
            else: fake.release = m.rag.candidate.PREVIOUS_RELEASE_ID
            with self.assertRaises(ValueError): m.smoke(fake)
            self.assertEqual(fake.posts, 0)

    @patch.object(m.rag, 'smoke', side_effect=ValueError('provider not mock'))
    def test_rag_guard_stops_frontend_traffic(self, _):
        fake = Fake()
        with self.assertRaises(ValueError): m.smoke(fake)
        self.assertEqual(fake.posts, 0)


if __name__ == '__main__': unittest.main()
