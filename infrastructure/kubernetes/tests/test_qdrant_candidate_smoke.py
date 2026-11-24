"""Kiểm smoke chỉ dọn container nó tạo, kể cả khi HTTP giả báo lỗi."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SMOKE = ROOT / 'infrastructure/kubernetes/qdrant-candidate/smoke.sh'


class CandidateSmokeTests(unittest.TestCase):
    def run_smoke(self, fail_count=False, image='nt548-qdrant-candidate:fixture'):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docker = root / 'docker'
            docker.write_text('''#!/bin/bash
set -eu
echo "$*" >> "$FAKE_LOG"
case "$1" in
  image) echo '1000:2000' ;;
  run) if [[ "$2" == '-d' ]]; then echo owned-container; fi ;;
  port) echo '127.0.0.1:23456' ;;
  rm) ;;
  *) exit 3 ;;
esac
''', encoding='utf-8')
            curl = root / 'curl'
            curl.write_text('''#!/bin/bash
set -eu
case "$*" in
  *'/readyz'*) echo ok ;;
  *'/dashboard/'*) printf 404 ;;
  *'/points/count'*) if [[ "$FAIL_COUNT" == 1 ]]; then exit 22; fi; echo '{"result":{"count":1}}' ;;
  *'/collections/'*) echo '{}' ;;
  *) echo '{"version":"1.19.2"}' ;;
esac
''', encoding='utf-8')
            docker.chmod(0o755)
            curl.chmod(0o755)
            log = root / 'docker.log'
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'], FAKE_LOG=str(log),
                       FAIL_COUNT=str(int(fail_count)))
            result = subprocess.run(['bash', str(SMOKE), image], cwd=ROOT, env=env, capture_output=True, text=True)
            calls = log.read_text().splitlines() if log.exists() else []
            return result, calls

    def test_success_and_failed_request_cleanup_only_owned_container(self):
        for fail in (False, True):
            result, calls = self.run_smoke(fail_count=fail)
            self.assertEqual(result.returncode == 0, not fail, result.stderr)
            self.assertEqual([x for x in calls if x.startswith('rm ')], ['rm -f owned-container'])
            self.assertEqual('QDRANT_CANDIDATE_SMOKE_OK' in result.stdout, not fail)

    def test_unrelated_image_is_rejected_before_docker(self):
        result, calls = self.run_smoke(image='postgres:latest')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
