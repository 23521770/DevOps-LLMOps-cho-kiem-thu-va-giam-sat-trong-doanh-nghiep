"""Kiểm tunnel RAG bằng SSH giả; không kết nối cluster."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/rag/open-api-tunnel.sh'
UID = 'c1c0d4ed-b339-4705-acbc-cbc2993a07c6'
SERVICE = {'metadata': {'name': 'rag-api', 'namespace': 'rag-dev'}, 'spec': {
    'type': 'ClusterIP', 'clusterIP': '10.108.63.212',
    'selector': {'app.kubernetes.io/name': 'rag-api'},
    'ports': [{'port': 8000, 'targetPort': 'http'}]}}


class TunnelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / '.ssh').mkdir()
        (root / '.ssh/nt548-g5-k8s-2026').write_text('fake', encoding='utf-8')
        self.known = root / 'known_hosts'; self.known.write_text('fake', encoding='utf-8')
        self.log = root / 'ssh.jsonl'
        binary = root / 'bin'; binary.mkdir()
        fake = binary / 'ssh'
        fake.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f: f.write(json.dumps(args) + "\\n")
cmd = args[-1]
if "get namespace kube-system" in cmd: print(os.environ["FAKE_UID"])
elif "get service rag-api" in cmd or "get service rag-frontend" in cmd: print(os.environ["FAKE_SERVICE"])
else: sys.exit(int(os.environ.get("FAKE_FORWARD_RC", "0")))
''', encoding='utf-8')
        fake.chmod(0o755)
        self.env = dict(os.environ, HOME=str(root), PATH=str(binary) + os.pathsep + os.environ['PATH'],
                        FAKE_LOG=str(self.log), FAKE_UID=UID, FAKE_SERVICE=json.dumps(SERVICE))

    def run_script(self, host='3.106.226.25', mode=None):
        return subprocess.run(['bash', str(SCRIPT), host, str(self.known)] + ([mode] if mode else []), env=self.env,
                              capture_output=True, text=True, timeout=10)

    def calls(self):
        return [json.loads(x) for x in self.log.read_text(encoding='utf-8').splitlines()] if self.log.exists() else []

    def test_verified_service_binds_only_localhost(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls(); self.assertEqual(len(calls), 3)
        self.assertIn('127.0.0.1:18000:10.108.63.212:8000', calls[-1])
        self.assertIn('ExitOnForwardFailure=yes', calls[-1])

    def test_wrong_cluster_or_service_never_forwards(self):
        self.env['FAKE_UID'] = 'another-cluster'
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(len(self.calls()), 1)
        self.log.unlink(); self.env['FAKE_UID'] = UID
        changed = json.loads(json.dumps(SERVICE)); changed['spec']['ports'][0]['port'] = 9999
        self.env['FAKE_SERVICE'] = json.dumps(changed)
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(len(self.calls()), 2)

    def test_invalid_host_and_forward_failure(self):
        self.assertNotEqual(self.run_script('999.1.2.3').returncode, 0)
        self.assertFalse(self.calls())
        self.env['FAKE_FORWARD_RC'] = '42'
        self.assertEqual(self.run_script().returncode, 42)

    def test_frontend_is_local_only_and_requires_argo_owner(self):
        frontend = {'metadata': {'name': 'rag-frontend', 'namespace': 'rag-dev',
                     'annotations': {'argocd.argoproj.io/tracking-id': 'rag-frontend-dev:/Service:rag-dev/rag-frontend'}},
                    'spec': {'type': 'ClusterIP', 'clusterIP': '10.108.63.50',
                             'selector': {'app.kubernetes.io/name': 'rag-frontend'},
                             'ports': [{'port': 80, 'targetPort': 'http'}]}}
        self.env['FAKE_SERVICE'] = json.dumps(frontend)
        self.assertEqual(self.run_script(mode='frontend').returncode, 0)
        self.assertIn('127.0.0.1:18080:10.108.63.50:80', self.calls()[-1])
        self.log.unlink(); frontend['metadata']['annotations'] = {}
        self.env['FAKE_SERVICE'] = json.dumps(frontend)
        self.assertNotEqual(self.run_script(mode='frontend').returncode, 0)
        self.assertEqual(len(self.calls()), 2)


if __name__ == '__main__':
    unittest.main()
