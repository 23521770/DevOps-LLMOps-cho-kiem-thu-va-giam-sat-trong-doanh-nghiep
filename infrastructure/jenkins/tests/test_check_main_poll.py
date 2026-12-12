"""Kiểm Plan/Verify polling bằng fixture; không kết nối Jenkins hoặc GitHub."""
import importlib.util
import pathlib
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts/check-main-poll.py'
spec = importlib.util.spec_from_file_location('main_poll', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def xml(branch='*/main', trigger='', disabled='false'):
    return f'''<flow-definition><properties>{trigger}</properties><definition class="org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition"><scm><userRemoteConfigs><hudson.plugins.git.UserRemoteConfig><url>https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git</url><credentialsId>nt548-github-readonly</credentialsId></hudson.plugins.git.UserRemoteConfig></userRemoteConfigs><branches><hudson.plugins.git.BranchSpec><name>{branch}</name></hudson.plugins.git.BranchSpec></branches></scm><scriptPath>Jenkinsfile</scriptPath></definition><disabled>{disabled}</disabled></flow-definition>'''.encode()


POLL = '''<org.jenkinsci.plugins.workflow.job.properties.PipelineTriggersJobProperty><triggers><hudson.triggers.SCMTrigger><spec>H/5 * * * *</spec></hudson.triggers.SCMTrigger></triggers></org.jenkinsci.plugins.workflow.job.properties.PipelineTriggersJobProperty>'''
COMMIT = 'a' * 40


class MainPollTests(unittest.TestCase):
    def setUp(self):
        self.build = {'number': 23, 'result': 'SUCCESS', 'building': False,
                      'actions': [{'lastBuiltRevision': {'SHA1': COMMIT}},
                                  {'causes': [{'_class': module.CAUSE}]}]}

    def test_plan_reports_absent_trigger_without_changes(self):
        state = module.job_state(xml())
        result = module.evaluate('plan', state, module.build_state(self.build))
        self.assertIsNone(result['current_schedule'])
        self.assertFalse(result['changed'])
        self.assertFalse(result['github_status_verified'])

    def test_verify_requires_poll_cause_and_correct_commit(self):
        job = module.job_state(xml(trigger=POLL))
        build = module.build_state(self.build)
        result = module.evaluate('verify', job, build, COMMIT)
        self.assertEqual(result['status'], 'MAIN_POLL_VERIFIED')
        self.assertTrue(result['poll_cause'])
        self.assertFalse(result['pr_ci_verified'])
        with self.assertRaisesRegex(ValueError, 'chưa chứng minh'):
            module.evaluate('verify', job, dict(build, poll_cause=False), COMMIT)
        with self.assertRaisesRegex(ValueError, 'chưa chứng minh'):
            module.evaluate('verify', job, build, 'b' * 40)
        with self.assertRaisesRegex(ValueError, 'chưa chứng minh'):
            module.evaluate('verify', job, dict(build, result='FAILURE'), COMMIT)

    def test_missing_trigger_wrong_branch_and_other_trigger_fail_closed(self):
        with self.assertRaisesRegex(ValueError, 'chưa có lịch'):
            module.evaluate('verify', module.job_state(xml()), module.build_state(self.build), COMMIT)
        with self.assertRaisesRegex(ValueError, 'chỉ trỏ main'):
            module.job_state(xml(branch='*/feature'))
        bad = POLL.replace('hudson.triggers.SCMTrigger', 'hudson.triggers.TimerTrigger')
        with self.assertRaisesRegex(ValueError, 'trigger khác'):
            module.job_state(xml(trigger=bad))
        with self.assertRaisesRegex(ValueError, 'disabled'):
            module.job_state(xml(disabled='true'))

    def test_block_redirect_and_extra_scm_remote(self):
        with self.assertRaisesRegex(ValueError, 'redirect'):
            module.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://example.invalid')
        extra = b'<hudson.plugins.git.UserRemoteConfig><url>https://example.invalid</url></hudson.plugins.git.UserRemoteConfig>'
        bad = xml().replace(b'</userRemoteConfigs>', extra + b'</userRemoteConfigs>')
        with self.assertRaisesRegex(ValueError, 'SCM URL'):
            module.job_state(bad)

    def test_password_permissions_and_git_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / 'password'
            path.write_text('fixture')
            path.chmod(0o600)
            module.validate_password_file(path)
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, 'quyền riêng'):
                module.validate_password_file(path)
            path.chmod(0o600)
            (path.parent / '.git').write_text('gitdir: fixture')
            with self.assertRaisesRegex(ValueError, 'ngoài Git'):
                module.validate_password_file(path)
    def test_wrong_scm_and_invalid_commit_fail_closed(self):
        bad = xml().replace(b'nt548-github-readonly', b'wrong-id')
        with self.assertRaisesRegex(ValueError, 'SCM URL'):
            module.job_state(bad)
        with self.assertRaisesRegex(ValueError, 'SHA-1'):
            module.evaluate('verify', module.job_state(xml(trigger=POLL)), module.build_state(self.build), 'abc')


if __name__ == '__main__':
    unittest.main()