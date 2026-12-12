"""Chạy các kiểm tra hạ tầng còn thiếu trong Jenkins CI; chỉ dùng fixture/offline."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MATRIX = (
    ('infrastructure/kubernetes/tests', 'test_*.py'),
    ('infrastructure/terraform/enviroment/secrets/tests', 'test_*.py'),
    ('infrastructure/terraform/enviroment/eso-reader-sydney/tests', 'test_*.py'),
    ('infrastructure/terraform/enviroment/ebs-csi-sydney/tests', 'test_*.py'),
    ('infrastructure/jenkins/tests', 'test_image_tools.py'),
    ('infrastructure/jenkins/tests', 'test_image_smoke.py'),
    ('infrastructure/jenkins/tests', 'test_ecr_identity.py'),
    ('infrastructure/jenkins/tests', 'test_check_main_poll.py'),
    ('infrastructure/jenkins/tests', 'test_package_pr_snapshot.py'),
    ('infrastructure/jenkins/tests', 'test_pr_dependency_contract.py'),
    ('infrastructure/jenkins/tests', 'test_scan_pr_snapshot.py'),
    ('infrastructure/jenkins/tests', 'test_verify_pr_identity.py'),
    ('infrastructure/jenkins/tests', 'test_prepare_pr_snapshot.py'),
    ('infrastructure/jenkins/tests', 'test_run_pr_source_checks.py'),
    ('infrastructure/jenkins/tests', 'test_skopeo_apt.py'),
    ('infrastructure/jenkins/tests', 'test_skopeo_playbook.py'),
    ('frontend/tests', 'test_ci_image_runtime.py'),
    ('ci/tests', 'test_run_infrastructure_checks.py'),
)


def sanitized_environment(source):
    """Không truyền AWS profile/credential cho fixture; không thay thế cách ly PR."""
    excluded = {'GH_TOKEN', 'GITHUB_TOKEN', 'GIT_ASKPASS', 'SSH_ASKPASS', 'SSH_AUTH_SOCK',
                'DOCKER_CONFIG', 'KUBECONFIG', 'GOOGLE_APPLICATION_CREDENTIALS'}
    env = {key: value for key, value in source.items()
           if not key.upper().startswith('AWS_') and key.upper() not in excluded}
    env.update(AWS_EC2_METADATA_DISABLED='true', AWS_SHARED_CREDENTIALS_FILE=os.devnull,
               AWS_CONFIG_FILE=os.devnull, AWS_PAGER='')
    return env


def commands(python, pwsh, analyzer):
    """Danh sách cố định, không nhận shell command từ tham số người dùng."""
    result = [
        ('bash-quality', ['bash', 'scripts/quality/check-bash.sh']),
        ('powershell-lint', [pwsh, '-NoProfile', '-File', 'ops.ps1', 'lint', 'powershell', '-AnalyzerPath', analyzer]),
        ('powershell-fixtures', [pwsh, '-NoProfile', '-File', 'ops.ps1', 'test', 'powershell']),
        ('inventory-fixtures', [pwsh, '-NoProfile', '-File', 'infrastructure/kubernetes/tests/Test-ClusterInventory.ps1']),
    ]
    result += [(directory + '/' + pattern, [python, '-m', 'unittest', 'discover', '-s', directory, '-p', pattern, '-v'])
               for directory, pattern in MATRIX]
    result.append(('eso-chart-preview', [python, 'infrastructure/kubernetes/ansible/scripts/preview_eso_chart.py']))
    return result


def run_all(python, pwsh, analyzer, *, run=subprocess.run, environ=None):
    env = sanitized_environment(os.environ if environ is None else environ)
    completed = []
    for name, command in commands(python, pwsh, analyzer):
        print('[RUN] ' + name, flush=True)
        result = run(command, cwd=str(ROOT), env=env, check=False)
        if result.returncode:
            print(json.dumps({'status': 'FAILED', 'check': name, 'exit_code': result.returncode,
                              'completed': completed}, ensure_ascii=False), flush=True)
            return 1
        completed.append(name)
    print(json.dumps({'status': 'INFRASTRUCTURE_CHECKS_PASSED', 'checks': completed,
                      'cloud_verified': False, 'pr_isolation_verified': False}, ensure_ascii=False), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analyzer-path', type=Path, required=True)
    args = parser.parse_args()
    analyzer = args.analyzer_path
    if not analyzer.is_absolute() or not analyzer.is_file() or analyzer.is_symlink():
        parser.exit(2, '[ERROR] Cần manifest PSScriptAnalyzer đã pin, đường dẫn tuyệt đối ngoài Git.\n')
    if analyzer.resolve().is_relative_to(ROOT.resolve()):
        parser.exit(2, '[ERROR] Analyzer phải nằm ngoài repo.\n')
    pwsh = shutil.which('pwsh')
    if not pwsh or not shutil.which('shellcheck') or not shutil.which('shfmt'):
        parser.exit(2, '[ERROR] Thiếu pwsh/ShellCheck/shfmt trong PATH của agent.\n')
    return run_all(sys.executable, pwsh, str(analyzer))


if __name__ == '__main__':
    sys.exit(main())
