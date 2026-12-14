import runpy
from pathlib import Path
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify-admin-ui-access.py"
verify = runpy.run_path(str(SCRIPT))["verify"]

LOGIN_HOST = "nt548-team.cloudflareaccess.com"
LOGIN_URL = f"https://{LOGIN_HOST}/cdn-cgi/access/login/jenkins.flashsale123.tech"


class AccessProbeTests(unittest.TestCase):
    def test_admin_paths_require_team_login_and_webhook_status_matches(self):
        def headers(_opener, host, path, method):
            if host == "ci-hook.flashsale123.tech":
                self.assertEqual(method, "HEAD")
                return (405 if path == "/github-webhook/" else 404), ""
            self.assertEqual(method, "GET")
            return 302, LOGIN_URL

        with patch.dict(verify.__globals__, {"get_headers": headers}):
            results = verify(None, LOGIN_HOST)
        self.assertEqual(len(results), 7)
        self.assertTrue(all(check["ok"] for check in results))

    def test_direct_ui_and_wrong_access_team_fail(self):
        responses = iter([
            (200, ""), (302, LOGIN_URL.replace(LOGIN_HOST, "other.cloudflareaccess.com")),
            (302, LOGIN_URL), (302, LOGIN_URL.replace(LOGIN_HOST, f"{LOGIN_HOST}.example")),
            (404, ""), (404, ""), (405, ""),
        ])
        with patch.dict(verify.__globals__, {"get_headers": lambda *_: next(responses)}):
            self.assertEqual([c["ok"] for c in verify(None, LOGIN_HOST)],
                             [False, False, True, False, True, True, True])


if __name__ == "__main__":
    unittest.main()
