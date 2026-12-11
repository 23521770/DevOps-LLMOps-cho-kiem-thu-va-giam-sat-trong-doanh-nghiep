"""Preview chart thật với image minh họa; không kết nối cluster."""

import os
import pathlib
import subprocess
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[3]
VALUES = ROOT / 'gitops/platform/jenkins/values.yaml'


@unittest.skipUnless(os.environ.get('NT548_HELM') and os.environ.get('NT548_JENKINS_CHART'),
                     'Cần NT548_HELM và NT548_JENKINS_CHART đã pin')
class ChartPreview(unittest.TestCase):
    def test_init_mount_and_scope(self):
        override = {'controller': {'customInitContainers': [{
            'name': 'prepare-pinned-plugins',
            'image': 'example.invalid/local-review@sha256:' + 'a' * 64,
            'imagePullPolicy': 'IfNotPresent',
            'command': ['/usr/local/bin/nt548-prepare-plugins'],
            'securityContext': {'runAsUser': 1000, 'runAsNonRoot': True,
                                'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
                                'capabilities': {'drop': ['ALL']}},
            'volumeMounts': [{'name': 'jenkins-home', 'mountPath': '/var/jenkins_home', 'readOnly': True},
                             {'name': 'plugin-dir', 'mountPath': '/var/jenkins_plugins'}],
        }]}}

        def render(extra):
            cmd = [os.environ['NT548_HELM'], 'template', 'nt548-jenkins', os.environ['NT548_JENKINS_CHART'],
                   '--namespace', 'jenkins', '-f', str(VALUES), *extra]
            docs = yaml.safe_load_all(subprocess.check_output(cmd, text=True, timeout=30))
            return {(doc['kind'], doc['metadata']['name']): doc for doc in docs if isinstance(doc, dict)}

        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'override.yaml'
            path.write_text(yaml.safe_dump(override), encoding='utf-8')
            before, after = render([]), render(['-f', str(path)])
        self.assertEqual(set(before), set(after))
        changed = [key for key in before if before[key] != after[key]]
        self.assertEqual(changed, [('StatefulSet', 'nt548-jenkins')])
        pod = after[changed[0]]['spec']['template']['spec']
        self.assertEqual([i['name'] for i in pod['initContainers']][:2], ['prepare-pinned-plugins', 'init'])
        self.assertTrue(pod['initContainers'][0]['volumeMounts'][0]['readOnly'])
        self.assertTrue(any(v['name'] == 'plugin-dir' and 'emptyDir' in v for v in pod['volumes']))


if __name__ == '__main__':
    unittest.main()
