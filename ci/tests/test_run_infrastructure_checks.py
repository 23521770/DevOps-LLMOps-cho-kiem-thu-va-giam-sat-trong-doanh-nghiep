"""Kiểm điều phối fixture Jenkins; không gọi cloud hoặc chạy lệnh thật."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

path = Path(__file__).resolve().parents[1] / 'run_infrastructure_checks.py'
spec = importlib.util.spec_from_file_location('infra_checks', path)
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


class InfrastructureChecksTests(unittest.TestCase):
    def test_matrix_covers_original_nonduplicate_checks(self):
        entries = module.commands('/python', '/pwsh', '/outside/analyzer.psd1')
        names = [name for name, _ in entries]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(names[:4], ['bash-quality', 'powershell-lint', 'powershell-fixtures', 'inventory-fixtures'])
        self.assertIn('infrastructure/kubernetes/tests/test_*.py', names)
        self.assertIn('frontend/tests/test_ci_image_runtime.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_check_main_poll.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_package_pr_snapshot.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_pr_dependency_contract.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_scan_pr_snapshot.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_verify_pr_identity.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_prepare_pr_snapshot.py', names)
        self.assertIn('infrastructure/jenkins/tests/test_run_pr_source_checks.py', names)
        self.assertEqual(names[-1], 'eso-chart-preview')
        self.assertTrue(all(isinstance(cmd, list) for _, cmd in entries))

    def test_aws_and_known_credentials_are_not_inherited(self):
        env = module.sanitized_environment({'AWS_PROFILE': 'fixture', 'AWS_SECRET_ACCESS_KEY': 'fixture',
                                            'GH_TOKEN': 'fixture', 'SSH_AUTH_SOCK': '/tmp/example',
                                            'KUBECONFIG': '/tmp/example', 'PATH': '/bin'})
        self.assertNotIn('AWS_PROFILE', env); self.assertNotIn('AWS_SECRET_ACCESS_KEY', env)
        self.assertNotIn('GH_TOKEN', env); self.assertNotIn('SSH_AUTH_SOCK', env)
        self.assertNotIn('KUBECONFIG', env); self.assertEqual(env['AWS_EC2_METADATA_DISABLED'], 'true')
        self.assertEqual(env['PATH'], '/bin')

    def test_nonzero_stops_and_never_reports_pass(self):
        calls = []
        def runner(command, **kwargs):
            calls.append((command, kwargs)); return SimpleNamespace(returncode=17 if len(calls) == 2 else 0)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = module.run_all('/python', '/pwsh', '/outside/analyzer.psd1', run=runner,
                                    environ={'AWS_SECRET_ACCESS_KEY': 'fixture'})
        self.assertEqual(result, 1); self.assertEqual(len(calls), 2)
        self.assertIn('"status": "FAILED"', output.getvalue())
        self.assertNotIn('INFRASTRUCTURE_CHECKS_PASSED', output.getvalue())
        self.assertNotIn('AWS_SECRET_ACCESS_KEY', calls[0][1]['env'])
        self.assertFalse(calls[0][1]['check'])

    def test_success_runs_every_command(self):
        calls = []
        def runner(command, **kwargs): calls.append(command); return SimpleNamespace(returncode=0)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(module.run_all('/python', '/pwsh', '/outside/analyzer.psd1', run=runner, environ={}), 0)
        self.assertIn('"status": "INFRASTRUCTURE_CHECKS_PASSED"', output.getvalue())
        self.assertEqual(len(calls), len(module.commands('/python', '/pwsh', '/outside/analyzer.psd1')))

    @unittest.skipUnless(os.name == 'posix' and shutil.which('bash') and shutil.which('curl'), 'Cần Linux/Bash/curl.')
    def test_corrupt_cached_tool_blocks_before_extraction_or_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'repo'; (root/'ci').mkdir(parents=True); (root/'.venv/bin').mkdir(parents=True)
            shutil.copyfile(path.parent/'run_jenkins_automation.sh', root/'ci/run_jenkins_automation.sh')
            marker = Path(tmp)/'executed'
            python = root/'.venv/bin/python'; python.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\n')
            python.chmod(0o755)
            cache = Path(tmp)/'home/.cache/nt548-ci-quality'; cache.mkdir(parents=True)
            (cache/'pwsh.tar.gz').write_bytes(b'incorrect fixture')
            env = dict(os.environ, HOME=str(Path(tmp)/'home'))
            result = subprocess.run(['bash', str(root/'ci/run_jenkins_automation.sh')], cwd=root, env=env,
                                    capture_output=True, text=True, timeout=15, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(marker.exists())
            self.assertEqual((cache/'pwsh.tar.gz').read_bytes(), b'incorrect fixture')


if __name__ == '__main__': unittest.main()
