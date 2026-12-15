"""Fixture contract RAG dev; không cần cluster hoặc tải model."""
import copy
import getpass
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import yaml
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import preview_rag_api as m


def fixture():
    files = m.sources(ROOT)
    values = {}
    for line in files['gitops/environments/dev/.env.config'].splitlines():
        if line and not line.startswith('#'):
            k, v = line.split('=', 1); values[k] = v
    config = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'rag-config-123456789a', 'namespace': 'rag-dev'}, 'data': values}
    kb = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'rag-kb-manifest-123456789a', 'namespace': 'rag-dev'}, 'data': {'kb-full.json': files['gitops/environments/dev/kb-manifest.json']}}
    service = yaml.safe_load(files['gitops/apps/rag/base/service.yaml']); service['metadata']['namespace'] = 'rag-dev'
    deployment = yaml.safe_load(files['gitops/apps/rag/base/deployment.yaml']); deployment['metadata']['namespace'] = 'rag-dev'
    deployment = m.apply_budget_mount(m.fake.apply_patch(deployment))
    pod = deployment['spec']['template']['spec']
    pod['initContainers'][0]['image'] = m.candidate.IMAGE
    pod['containers'][0]['image'] = m.candidate.IMAGE
    pod['containers'][0]['envFrom'][0]['configMapRef']['name'] = config['metadata']['name']
    pod['volumes'][0]['configMap']['name'] = kb['metadata']['name']
    return [config, kb, service, deployment], files


class PreviewTests(unittest.TestCase):
    def test_valid_snapshot_and_mock_provider(self):
        objects, files = fixture(); result = m.validate(objects, files)
        self.assertEqual(result['snapshot_id'], m.stage.SNAPSHOT)
        self.assertEqual(result['chunks'], 21904)

    def test_secret_or_bedrock_rejected(self):
        objects, files = fixture(); objects[0]['data']['AWS_BEARER_TOKEN_BEDROCK'] = 'fixture'
        with self.assertRaises(ValueError): m.validate(objects, files)
        objects, files = fixture(); objects[0]['data']['LLM_PROVIDER'] = 'bedrock'
        with self.assertRaises(ValueError): m.validate(objects, files)

    def test_budget_mount_does_not_allow_other_claim_or_path(self):
        objects, files = fixture()
        objects[3]['spec']['template']['spec']['volumes'][-1]['persistentVolumeClaim']['claimName'] = 'other'
        with self.assertRaises(ValueError): m.validate(objects, files)
        objects, files = fixture()
        objects[3]['spec']['template']['spec']['containers'][0]['volumeMounts'][-1]['mountPath'] = '/other'
        with self.assertRaises(ValueError): m.validate(objects, files)
    def test_nonroot_username_works_without_passwd_entry(self):
        objects, files = fixture()
        env = objects[3]['spec']['template']['spec']['containers'][0]['env']
        values = {item['name']: item['value'] for item in env if 'value' in item}
        with patch.dict(os.environ, values, clear=True), patch('pwd.getpwuid', side_effect=KeyError('uid absent')):
            self.assertEqual(getpass.getuser(), 'rag-api')
        self.assertEqual(values['TORCHINDUCTOR_CACHE_DIR'], '/cache/torchinductor')
        m.validate(objects, files)
    def test_wrong_manifest_or_reference_rejected(self):
        objects, files = fixture(); objects[1]['data']['kb-full.json'] = '{}'
        with self.assertRaises(ValueError): m.validate(objects, files)
        objects, files = fixture(); objects[3]['spec']['template']['spec']['volumes'][0]['configMap']['name'] = 'other'
        with self.assertRaises(ValueError): m.validate(objects, files)

    def test_unapproved_image_and_qdrant_label_rejected_even_if_source_changed(self):
        objects, files = fixture(); desired = yaml.safe_load(files['gitops/apps/rag/base/deployment.yaml'])
        desired['spec']['template']['spec']['containers'][0]['image'] = 'untrusted'
        files['gitops/apps/rag/base/deployment.yaml'] = yaml.safe_dump(desired)
        objects[3]['spec']['template']['spec']['containers'][0]['image'] = 'untrusted'
        with self.assertRaises(ValueError): m.validate(objects, files)
        objects, files = fixture(); desired = yaml.safe_load(files['gitops/apps/rag/base/deployment.yaml'])
        desired['spec']['template']['metadata']['labels']['app.kubernetes.io/part-of'] = 'wrong'
        files['gitops/apps/rag/base/deployment.yaml'] = yaml.safe_dump(desired)
        objects[3]['spec']['template']['metadata']['labels']['app.kubernetes.io/part-of'] = 'wrong'
        with self.assertRaises(ValueError): m.validate(objects, files)

    def test_object_scope_rejected(self):
        objects, files = fixture(); objects.append(copy.deepcopy(objects[0]))
        with self.assertRaises(ValueError): m.validate(objects, files)

    def test_corpus_init_cannot_skip_hash_or_write_into_api_root(self):
        objects,files=fixture(); desired=yaml.safe_load(files['gitops/apps/rag/base/deployment.yaml'])
        desired['spec']['template']['spec']['initContainers'][0]['args'][0]='print("skip")'
        files['gitops/apps/rag/base/deployment.yaml']=yaml.safe_dump(desired)
        objects[3]['spec']['template']['spec']['initContainers'][0]['args'][0]='print("skip")'
        with self.assertRaises(ValueError):m.validate(objects,files)


if __name__ == '__main__': unittest.main()
