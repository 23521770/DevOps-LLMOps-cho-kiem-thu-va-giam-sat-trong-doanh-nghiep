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
        self.contract = {'image_tag': 'example/qdrant:v1.19.2-unprivileged'}
        self.objects = [
            {'kind': 'ServiceAccount', 'metadata': {'name': 'qdrant'}},
            {'kind': 'ConfigMap', 'metadata': {'name': 'qdrant'}, 'data': {'production.yaml': 'cluster:\n  enabled: false\n'}},
            {'kind': 'Service', 'metadata': {'name': 'qdrant'}, 'spec': {'type': 'ClusterIP', 'ports': [{'port': 6333}]}},
            {'kind': 'Service', 'metadata': {'name': 'qdrant-headless'}},
            {'kind': 'StatefulSet', 'metadata': {'name': 'qdrant'}, 'spec': {
                'replicas': 1, 'serviceName': 'qdrant-headless',
                'template': {'spec': {'containers': [{'image': self.contract['image_tag'], 'args': ['./entrypoint.sh'],
                    'securityContext': {'runAsNonRoot': True, 'runAsUser': 1000, 'allowPrivilegeEscalation': False,
                                        'readOnlyRootFilesystem': True},
                    'readinessProbe': {'httpGet': {'path': '/readyz'}}}]}},
                'volumeClaimTemplates': [{'spec': {'storageClassName': 'nt548-ebs-gp3-retain',
                    'accessModes': ['ReadWriteOnce'], 'resources': {'requests': {'storage': '5Gi'}}}}]}}
        ]

    def test_expected_chart_contract(self):
        self.assertEqual(module.validate(self.objects, self.contract), 5)

    def test_distributed_or_wrong_storage_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects[1]['data']['production.yaml'] = 'cluster:\n  enabled: true\n'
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


if __name__ == '__main__':
    unittest.main()
