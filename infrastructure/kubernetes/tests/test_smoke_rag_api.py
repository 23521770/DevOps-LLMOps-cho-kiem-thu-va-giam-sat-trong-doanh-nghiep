"""Kiểm smoke mock bằng fake kubectl; không gọi LLM hoặc cluster."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import smoke_rag_api as m


class Fake:
    def __init__(self): self.provider = 'mock'; self.status = 'DEMO_MOCK'; self.calls = []
    def __call__(self, args):
        self.calls.append(args)
        if args[:3] == ['get', 'namespace', 'kube-system']: x = {'metadata': {'uid': m.stage.NAMESPACE_UID}}
        elif 'application' in args: x = {'status': {'sync': {'status': 'Synced'}, 'health': {'status': 'Healthy'}}}
        elif 'deployment' in args: x = {'metadata': {'uid': 'dep', 'annotations': {'argocd.argoproj.io/tracking-id': 'rag-api-dev:apps/Deployment:rag-dev/rag-api'}}, 'status': {'readyReplicas': 1}, 'spec': {'template': {'spec': {'containers': [{'image': m.candidate.IMAGE, 'envFrom': [{'configMapRef': {'name': 'rag-config-123456789a'}}], 'env': [{'name': 'USER', 'value': 'rag-api'}, {'name': 'TORCHINDUCTOR_CACHE_DIR', 'value': '/cache/torchinductor'}]}]}}}}
        elif 'configmap' in args: x = {'data': {'LLM_PROVIDER': self.provider, 'USE_MOCK_EMBEDDING': 'false', 'RELEASE_ID': m.candidate.RELEASE_ID}}
        elif 'pods' in args: x = {'items': [{'metadata': {'name': 'rag-pod', 'ownerReferences': [{'kind': 'ReplicaSet', 'name': 'rs', 'uid': 'rs-uid', 'controller': True}]}, 'status': {'phase': 'Running', 'containerStatuses': [{'ready': True}]}, 'spec': {'containers': [{'image': m.candidate.IMAGE}]}}]}
        elif 'replicaset' in args: x = {'metadata': {'uid': 'rs-uid', 'ownerReferences': [{'kind': 'Deployment', 'uid': 'dep', 'controller': True}]}}
        elif 'exec' in args: x = {'ready': {'status': 'ready', 'snapshot_id': m.stage.SNAPSHOT}, 'version': {'environment': 'dev', 'model_version': 'mock', 'release_id': m.candidate.RELEASE_ID, 'snapshot_id': m.stage.SNAPSHOT}, 'result': {'status': self.status, 'snapshot_id': m.stage.SNAPSHOT, 'contexts': 3, 'sources': 3}}
        else: raise AssertionError(args)
        return json.dumps(x)


class SmokeTests(unittest.TestCase):
    def test_smoke_only_returns_metadata(self):
        fake = Fake(); result = m.smoke(fake)
        self.assertEqual(result['status'], 'RAG_API_SMOKE_OK'); self.assertFalse(result['bedrock_called'])
        self.assertNotIn('answer', result)
        command = next(x for x in fake.calls if 'exec' in x)
        compile(command[-1], '<pod smoke>', 'exec')

    def test_bedrock_provider_blocks_before_query(self):
        fake = Fake(); fake.provider = 'bedrock'
        with self.assertRaises(ValueError): m.smoke(fake)
        self.assertFalse(any('exec' in x for x in fake.calls))

    def test_missing_retrieval_is_not_success(self):
        fake = Fake(); fake.status = 'ERROR'
        with self.assertRaises(ValueError): m.smoke(fake)

    def test_old_release_id_cannot_pass_new_image_smoke(self):
        data = json.loads(Fake()(['exec']))
        data['version']['release_id'] = m.candidate.PREVIOUS_RELEASE_ID
        with self.assertRaises(ValueError): m.validate_response(data)

    def test_other_snapshot_is_rejected(self):
        with self.assertRaises(ValueError): m.validate_response({'ready': {'status': 'ready', 'snapshot_id': 'wrong'}})


if __name__ == '__main__': unittest.main()
