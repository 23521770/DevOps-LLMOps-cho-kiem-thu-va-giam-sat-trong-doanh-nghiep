import copy
import importlib.util
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("identity", ROOT / "infrastructure/jenkins/scripts/verify_pr_identity.py")
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)


class PrIdentityTests(unittest.TestCase):
    def setUp(self):
        self.head = "a" * 40
        self.base = "b" * 40
        self.pr = {"number": 82, "state": "open",
                   "base": {"repo": {"full_name": identity.REPO}, "ref": "main", "sha": self.base},
                   "head": {"repo": {"full_name": "other/fork"}, "sha": self.head}}

    def check(self, payload=None):
        return identity.evaluate(self.pr if payload is None else payload, 82, self.head, self.base, "main")

    def test_matching_head_and_base_does_not_claim_merge_or_runtime(self):
        result = self.check()
        self.assertEqual(result["status"], "PR_HEAD_BASE_MATCH")
        self.assertFalse(result["merge_commit_tested"])
        self.assertTrue(result["post_check_race_possible"])
        self.assertFalse(result["snapshot_hash_verified"])

    def test_head_or_base_move_is_blocked(self):
        for key in ("head", "base"):
            payload = copy.deepcopy(self.pr)
            payload[key]["sha"] = "c" * 40
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(payload)

    def test_wrong_target_or_closed_pr_is_blocked(self):
        for change in ("repo", "ref", "state", "number", "deleted_fork"):
            payload = copy.deepcopy(self.pr)
            if change == "repo":
                payload["base"]["repo"]["full_name"] = "other/repo"
            elif change == "ref":
                payload["base"]["ref"] = "other"
            elif change == "state":
                payload["state"] = "closed"
            elif change == "number":
                payload["number"] = 83
            else:
                payload["head"]["repo"] = None
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check(payload)

    def test_invalid_sha_or_ref_is_blocked(self):
        for head, base, ref in (("a"*7, self.base, "main"), (self.head, "B"*40, "main"),
                                (self.head, self.base, "bad/../ref")):
            with self.assertRaises(ValueError):
                identity.evaluate(self.pr, 82, head, base, ref)

    def test_invalid_token_rejected_before_http(self):
        for token in ("", "a\nb", "x"*4097):
            with self.assertRaises(ValueError):
                identity.fetch(82, token)

    def test_redirect_rejected(self):
        handler = identity.NoRedirect()
        req = urllib.request.Request("https://api.github.com")
        with self.assertRaises(ValueError):
            handler.redirect_request(req, None, 302, "", {}, "https://elsewhere.invalid")


if __name__ == "__main__":
    unittest.main()