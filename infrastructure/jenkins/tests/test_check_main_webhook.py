import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-main-webhook.py"
spec = importlib.util.spec_from_file_location("check_main_webhook", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

JOB = """<flow-definition>
  <disabled>false</disabled>
  <properties>{properties}</properties>
  <definition class="org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition">
    <scriptPath>Jenkinsfile</scriptPath>
    <scm>
      <userRemoteConfigs><hudson.plugins.git.UserRemoteConfig>
        <url>{url}</url><credentialsId>nt548-github-readonly</credentialsId>
      </hudson.plugins.git.UserRemoteConfig></userRemoteConfigs>
      <branches><hudson.plugins.git.BranchSpec><name>{branch}</name></hudson.plugins.git.BranchSpec></branches>
    </scm>
  </definition>
</flow-definition>"""
GITHUB = "<com.cloudbees.jenkins.GitHubPushTrigger/>"
POLL = "<hudson.triggers.SCMTrigger><spec>H/5 * * * *</spec></hudson.triggers.SCMTrigger>"


class Response:
    def __init__(self, xml):
        self.xml = xml.encode()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _):
        return self.xml


class WebhookTests(unittest.TestCase):
    def execute(self, trigger="", branch="*/main", action="plan"):
        properties = ("<org.jenkinsci.plugins.workflow.job.properties.PipelineTriggersJobProperty>"
                      "<triggers>" + trigger + "</triggers>"
                      "</org.jenkinsci.plugins.workflow.job.properties.PipelineTriggersJobProperty>")
        xml = JOB.format(properties=properties, url=module.REPO_URL, branch=branch)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            password = root / "password"
            password.write_text("synthetic-only")
            password.chmod(0o600)
            ca = root / "ca"
            ca.write_text("synthetic-only")
            args = ["check-main-webhook.py", "--action", action, "--ca-file", str(ca), "--password-file", str(password)]
            opener = unittest.mock.Mock()
            opener.open.return_value = Response(xml)
            stdout = io.StringIO()
            with patch("sys.argv", args), patch.object(module.ssl, "create_default_context"), \
                    patch.object(module.urllib.request, "build_opener", return_value=opener), contextlib.redirect_stdout(stdout):
                module.main()
            return json.loads(stdout.getvalue())

    def test_plan_reveals_missing_trigger(self):
        result = self.execute()
        self.assertEqual(result["status"], "MAIN_WEBHOOK_TRIGGER_PLAN")
        self.assertFalse(result["trigger_configured"])

    def test_verify_requires_github_trigger(self):
        with self.assertRaisesRegex(ValueError, "chưa nạp"):
            self.execute(action="verify")
        self.assertEqual(self.execute(trigger=GITHUB, action="verify")["status"], "MAIN_WEBHOOK_TRIGGER_VERIFIED")

    def test_other_branch_and_periodic_trigger_are_rejected(self):
        with self.assertRaises(ValueError):
            self.execute(trigger=GITHUB, branch="*/feature", action="verify")
        with self.assertRaises(ValueError):
            self.execute(trigger=POLL, action="verify")


if __name__ == "__main__":
    unittest.main()
