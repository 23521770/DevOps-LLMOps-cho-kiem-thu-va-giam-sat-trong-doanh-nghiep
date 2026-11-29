"""Kiểm hợp đồng render frontend, không kết nối Kubernetes."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

SOURCE = Path(__file__).resolve().parents[2] / 'gitops/apps/frontend/dev'


def render(path):
    result = subprocess.run(['kubectl', 'kustomize', str(path)], check=True,
                            capture_output=True, text=True, encoding='utf-8')
    return {item['kind']: item for item in yaml.safe_load_all(result.stdout) if item}


class FrontendKustomizeTests(unittest.TestCase):
    def test_config_change_updates_pod_reference(self):
        with tempfile.TemporaryDirectory(prefix='frontend-render-') as temp:
            path = Path(temp) / 'dev'
            shutil.copytree(SOURCE, path)
            before = render(path)
            with (path / 'nginx.conf').open('a', encoding='utf-8') as config:
                config.write('\n# thay doi cau hinh\n')
            after = render(path)
            def reference(result):
                return result['Deployment']['spec']['template']['spec']['volumes'][0]['configMap']['name']
            self.assertNotEqual(before['ConfigMap']['metadata']['name'], after['ConfigMap']['metadata']['name'])
            self.assertEqual(reference(before), before['ConfigMap']['metadata']['name'])
            self.assertEqual(reference(after), after['ConfigMap']['metadata']['name'])

    def test_scope_and_hardening(self):
        objects = render(SOURCE)
        self.assertEqual(set(objects), {'ConfigMap', 'Deployment', 'Service'})
        self.assertTrue(all(x['metadata']['namespace'] == 'rag-dev' for x in objects.values()))
        self.assertEqual(objects['Service']['spec']['type'], 'ClusterIP')
        pod = objects['Deployment']['spec']['template']['spec']
        self.assertFalse(pod['automountServiceAccountToken'])
        self.assertTrue(pod['securityContext']['runAsNonRoot'])
        container = pod['containers'][0]
        self.assertTrue(container['securityContext']['readOnlyRootFilesystem'])
        self.assertEqual(container['securityContext']['capabilities']['drop'], ['ALL'])
        self.assertNotIn('envFrom', container)
        self.assertNotIn('env', container)


if __name__ == '__main__':
    unittest.main()
