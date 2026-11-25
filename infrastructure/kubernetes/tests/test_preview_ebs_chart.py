"""Chặn credential tùy chọn và object cluster ngoài Argo Project."""
import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('preview_ebs_chart', ROOT / 'infrastructure/kubernetes/ansible/scripts/preview_ebs_chart.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PreviewEbsTests(unittest.TestCase):
    def setUp(self):
        self.contract = {'chart': 'aws-ebs-csi-driver', 'chart_version': '2.68.1', 'repository': 'https://charts.example'}
        self.project = {'metadata': {'name': 'ebs'}, 'spec': {'sourceRepos': ['https://charts.example'],
            'destinations': [{'server': 'https://kubernetes.default.svc', 'namespace': 'kube-system'}],
            'clusterResourceWhitelist': [{'group': 'storage.k8s.io', 'kind': 'StorageClass', 'name': 'nt548-ebs-gp3-retain'}],
            'namespaceResourceWhitelist': [{'group': 'apps', 'kind': 'Deployment'}, {'group': 'apps', 'kind': 'DaemonSet'}]}}
        self.app = {'spec': {'project': 'ebs', 'destination': {'namespace': 'kube-system'}, 'syncPolicy': {},
                             'sources': [{'chart': self.contract['chart'], 'targetRevision': '2.68.1', 'repoURL': 'https://charts.example'}]}}
        env = [{'name': k, 'valueFrom': {'secretKeyRef': {'name': 'ebs-csi-aws-credentials', 'key': k, 'optional': False}}}
               for k in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY')]
        self.objects = [
            {'apiVersion': 'apps/v1', 'kind': 'Deployment', 'metadata': {'name': 'ebs-csi-controller'},
             'spec': {'template': {'spec': {'containers': [{'name': 'ebs-plugin', 'env': env,
                                                            'args': ['--extra-tags=Project=nt548-llmops']}]}}}},
            {'apiVersion': 'apps/v1', 'kind': 'DaemonSet', 'metadata': {'name': 'ebs-csi-node'},
             'spec': {'template': {'spec': {'hostNetwork': True, 'affinity': {'nodeAffinity': {
                 'requiredDuringSchedulingIgnoredDuringExecution': {'nodeSelectorTerms': [{'matchExpressions': [
                     {'key': 'node-role.kubernetes.io/control-plane', 'operator': 'DoesNotExist'}]}]}}}}}}},
            {'apiVersion': 'storage.k8s.io/v1', 'kind': 'StorageClass', 'metadata': {'name': 'nt548-ebs-gp3-retain'},
             'parameters': {'type': 'gp3', 'encrypted': 'true'}, 'provisioner': 'ebs.csi.aws.com',
             'reclaimPolicy': 'Retain', 'volumeBindingMode': 'WaitForFirstConsumer', 'allowVolumeExpansion': True},
        ]

    def test_expected_contract_passes(self):
        self.assertEqual(module.validate(self.objects, self.project, self.app, self.contract), 3)

    def test_optional_credential_fails_closed(self):
        objects = copy.deepcopy(self.objects)
        objects[0]['spec']['template']['spec']['containers'][0]['env'][0]['valueFrom']['secretKeyRef']['optional'] = True
        with self.assertRaisesRegex(ValueError, 'không bắt buộc'):
            module.validate(objects, self.project, self.app, self.contract)

    def test_unapproved_cluster_object_is_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects.append({'apiVersion': 'storage.k8s.io/v1', 'kind': 'StorageClass', 'metadata': {'name': 'other'}})
        with self.assertRaisesRegex(ValueError, 'không cho phép'):
            module.validate(objects, self.project, self.app, self.contract)

    def test_controller_host_network_and_delete_reclaim_are_rejected(self):
        for index, mutate in ((0, lambda x: x['spec']['template']['spec'].update(hostNetwork=True)),
                              (2, lambda x: x.update(reclaimPolicy='Delete'))):
            objects = copy.deepcopy(self.objects)
            mutate(objects[index])
            with self.assertRaises(ValueError):
                module.validate(objects, self.project, self.app, self.contract)

    def test_missing_ownership_tag_is_rejected(self):
        objects = copy.deepcopy(self.objects)
        objects[0]['spec']['template']['spec']['containers'][0]['args'] = []
        with self.assertRaisesRegex(ValueError, 'thiếu tag IAM'):
            module.validate(objects, self.project, self.app, self.contract)

    def test_source_not_allowed_by_project_is_rejected(self):
        self.project['spec']['sourceRepos'] = []
        with self.assertRaisesRegex(ValueError, 'source không đúng phạm vi'):
            module.validate(self.objects, self.project, self.app, self.contract)

    def test_extra_cluster_allowlist_is_rejected(self):
        self.project['spec']['clusterResourceWhitelist'].append({'group': '', 'kind': 'Namespace', 'name': '*'})
        with self.assertRaisesRegex(ValueError, 'cấp thừa cluster'):
            module.validate(self.objects, self.project, self.app, self.contract)

    def test_node_plugin_must_exclude_control_plane(self):
        objects = copy.deepcopy(self.objects)
        objects[1]['spec']['template']['spec']['affinity'] = {}
        with self.assertRaisesRegex(ValueError, 'chưa loại control plane'):
            module.validate(objects, self.project, self.app, self.contract)

    def test_image_inventory_includes_init_and_cronjob_and_deduplicates(self):
        pod = {'containers': [{'name': 'main', 'image': 'example/app:v1'}],
               'initContainers': [{'name': 'init', 'image': 'example/init:v1'}]}
        objects = [
            {'kind': 'Deployment', 'spec': {'template': {'spec': pod}}},
            {'kind': 'CronJob', 'spec': {'jobTemplate': {'spec': {'template': {'spec': pod}}}}},
            {'kind': 'ConfigMap'},
        ]
        self.assertEqual(module.image_inventory(objects), ['example/app:v1', 'example/init:v1'])

    def test_image_inventory_rejects_missing_image(self):
        objects = [{'kind': 'Job', 'spec': {'template': {'spec': {'containers': [{'name': 'x'}]}}}}]
        with self.assertRaisesRegex(ValueError, 'thiếu image'):
            module.image_inventory(objects)

    def test_image_lock_rejects_unpinned_or_changed_image(self):
        images = ['public.ecr.aws/example/image' + str(i) + ':v1@sha256:' + str(i) * 64 for i in range(6)]
        objects = [{'kind': 'Deployment', 'spec': {'template': {'spec': {'containers': [{'image': image} for image in images]}}}}]
        self.assertEqual(module.validate_image_lock(objects, {'images': images}), 6)
        objects[0]['spec']['template']['spec']['containers'][0]['image'] = 'public.ecr.aws/example/image0:v1'
        with self.assertRaises(ValueError):
            module.validate_image_lock(objects, {'images': images})


if __name__ == '__main__':
    unittest.main()
