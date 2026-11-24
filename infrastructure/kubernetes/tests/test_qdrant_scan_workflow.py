"""Kiểm job so sánh không bỏ qua gate hoặc trộn hai phiên bản vulnerability DB."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / '.github/workflows/qdrant-image-scan.yml'


class QdrantScanWorkflowTests(unittest.TestCase):
    def run_step(self, current, candidate, mutate_db=False):
        workflow = yaml.load(WORKFLOW.read_text(encoding='utf-8'), Loader=yaml.BaseLoader)
        step = next(x for x in workflow['jobs']['qdrant-image']['steps'] if x.get('name') ==
                    'Scan current and research candidate using one vulnerability DB')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / 'python3'
            fake.write_text('''#!/bin/sh
set -eu
mkdir -p "$RUNNER_TEMP/trivy-cache/db"
case "$*" in
  *candidate-1.20.2.json*)
    echo candidate >> "$RUNNER_TEMP/order"
    if [ "$FAKE_CHANGE_DB" = 1 ]; then printf changed > "$RUNNER_TEMP/trivy-cache/db/trivy.db"; fi
    exit "$FAKE_CANDIDATE"
    ;;
  *)
    printf initial > "$RUNNER_TEMP/trivy-cache/db/trivy.db"
    echo current >> "$RUNNER_TEMP/order"
    exit "$FAKE_CURRENT"
    ;;
esac
''', encoding='utf-8')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'], RUNNER_TEMP=directory,
                       FAKE_CURRENT=str(current), FAKE_CANDIDATE=str(candidate), FAKE_CHANGE_DB=str(int(mutate_db)))
            result = subprocess.run(['bash', '-c', step['run']], env=env, cwd=ROOT, capture_output=True, text=True)
            order_file = root / 'order'
            return result.returncode, order_file.read_text().splitlines() if order_file.exists() else []

    def test_current_findings_fail_gate_and_still_scan_candidate(self):
        self.assertEqual(self.run_step(1, 0), (1, ['current', 'candidate']))

    def test_candidate_findings_are_reported_without_changing_current_gate(self):
        self.assertEqual(self.run_step(0, 1), (0, ['current', 'candidate']))

    def test_error_and_database_change_fail_closed(self):
        self.assertEqual(self.run_step(0, 2), (2, ['current', 'candidate']))
        self.assertEqual(self.run_step(0, 0, mutate_db=True), (2, ['current', 'candidate']))
        self.assertEqual(self.run_step(2, 0), (2, ['current']))


if __name__ == '__main__':
    unittest.main()
