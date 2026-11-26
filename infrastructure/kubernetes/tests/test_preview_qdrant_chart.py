"""Guard single-node, dữ liệu bền và giới hạn quyền của Qdrant dev."""
import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('preview_qdrant_chart', ROOT / 'infrastructure/kubernetes/ansible/scripts/preview_qdrant_chart.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class QdrantPreviewTests(unittest.TestCase):
    def setUp(self):
        self.contract = {'image_tag': 'example/qdrant:v1.19.2@sha256:' + 'a' * 64,
                         'observed_index_digest': 'sha256:' + 'a' * 64}
        self.objects = [
            {'kind': 'ServiceAccount', 'metadata': {'name': 'qdrant', 'namespace': 'rag-dev',
                'annotations': {'argocd.argoproj.io/sync-wave': '-1'}}, 'automountServiceAccountToken': False},
            {'kind': 'NetworkPolicy', 'metadata': {'name': 'qdrant-allow-rag', 'namespace': 'rag-dev',
                'annotations': {'argocd.argoproj.io/sync-wave': '-1'}}, 'spec': {
                'podSelector': {'matchLabels': {'app.kubernetes.io/name': 'qdrant', 'app.kubernetes.io/instance': 'qdrant'}},
                'policyTypes': ['Ingress'], 'ingress': [{'from': [{'podSelector': {'matchLabels': {
                    'app.kubernetes.io/part-of': 'nt548-rag'}}}], 'ports': [{'protocol': 'TCP', 'port': 6333}]}]}},
            {'kind': 'ConfigMap', 'metadata': {'name': 'qdrant'}, 'data': {'production.yaml': 'cluster:\n  enabled: false\n'}},
            {'kind': 'Service', 'metadata': {'name': 'qdrant'}, 'spec': {'type': 'ClusterIP', 'ports': [{'port': 6333}]}},
            {'kind': 'Service', 'metadata': {'name': 'qdrant-headless'}},
            {'kind': 'StatefulSet', 'metadata': {'name': 'qdrant'}, 'spec': {
                'replicas': 1, 'serviceName': 'qdrant-headless',
                'template': {'spec': {'serviceAccountName': 'qdrant', 'containers': [{'image': self.contract['image_tag'], 'args': ['./entrypoint.sh'],
                    'securityContext': {'runAsNonRoot': True, 'runAsUser': 1000, 'allowPrivilegeEscalation': False,
                                        'readOnlyRootFilesystem': True},
                    'readinessProbe': {'httpGet': {'path': '/readyz'}}}]}},
                'volumeClaimTemplates': [{'spec': {'storageClassName': 'nt548-ebs-gp3-retain',
                    'accessModes': ['ReadWriteOnce'], 'resources': {'requests': {'storage': '5Gi'}}}}]}}
        ]

    def test_expected_chart_contract(self):
        self.assertEqual(module.validate(self.objects, self.contract), 6)

    def test_distributed_or_wrong_storage_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects[2]['data']['production.yaml'] = 'cluster:\n  enabled: true\n'
        with self.assertRaisesRegex(ValueError, 'single-node'):
            module.validate(objects, self.contract)
        objects = copy.deepcopy(self.objects)
        objects[-1]['spec']['volumeClaimTemplates'][0]['spec']['storageClassName'] = 'other'
        with self.assertRaisesRegex(ValueError, 'PVC'):
            module.validate(objects, self.contract)

    def test_hooks_or_privileged_init_are_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects.append({'kind': 'Pod', 'metadata': {'name': 'qdrant-test'}})
        with self.assertRaisesRegex(ValueError, 'hooks'):
            module.validate(objects, self.contract)
        objects = copy.deepcopy(self.objects)
        objects[-1]['spec']['template']['spec']['initContainers'] = [{'name': 'root'}]
        with self.assertRaisesRegex(ValueError, 'init root'):
            module.validate(objects, self.contract)

    def test_wrong_image_or_root_user_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects[-1]['spec']['template']['spec']['containers'][0]['image'] = 'other'
        with self.assertRaisesRegex(ValueError, 'Sai image'):
            module.validate(objects, self.contract)
        objects = copy.deepcopy(self.objects)
        objects[-1]['spec']['template']['spec']['containers'][0]['securityContext']['runAsUser'] = 0
        with self.assertRaisesRegex(ValueError, 'security context'):
            module.validate(objects, self.contract)

    def test_mutable_image_or_mismatched_digest_is_rejected(self):
        objects = copy.deepcopy(self.objects)
        contract = dict(self.contract, image_tag='example/qdrant:latest')
        objects[-1]['spec']['template']['spec']['containers'][0]['image'] = contract['image_tag']
        with self.assertRaisesRegex(ValueError, 'digest'):
            module.validate(objects, contract)
        with self.assertRaisesRegex(ValueError, 'digest'):
            module.validate(self.objects, dict(self.contract, observed_index_digest='sha256:' + 'b' * 64))

    def test_service_account_token_or_unrestricted_network_is_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects[0]['automountServiceAccountToken'] = True
        with self.assertRaisesRegex(ValueError, 'mount token'):
            module.validate(objects, self.contract)
        objects = copy.deepcopy(self.objects)
        objects[1]['spec']['ingress'][0]['from'] = [{}]
        with self.assertRaisesRegex(ValueError, 'NetworkPolicy'):
            module.validate(objects, self.contract)

    def test_bootstrap_rejects_auto_sync_or_unbounded_kind(self):
        project = module.yaml.safe_load((ROOT / 'gitops/bootstrap/qdrant-dev-project.yaml').read_text(encoding='utf-8'))
        app = module.yaml.safe_load((ROOT / 'gitops/bootstrap/qdrant-dev-application.yaml').read_text(encoding='utf-8'))
        contract = {'repository': 'https://qdrant.github.io/qdrant-helm', 'chart_version': '1.20.1'}
        module.validate_bootstrap(project, app, contract)
        changed = copy.deepcopy(app)
        changed['spec']['syncPolicy']['automated'] = {}
        with self.assertRaisesRegex(ValueError, 'Sync policy'):
            module.validate_bootstrap(project, changed, contract)
        changed = copy.deepcopy(project)
        changed['spec']['namespaceResourceWhitelist'].append({'group': '', 'kind': 'Secret'})
        with self.assertRaisesRegex(ValueError, 'ngoài phạm vi'):
            module.validate_bootstrap(changed, app, contract)


if __name__ == '__main__':
    unittest.main()
