import copy
import importlib.util
import subprocess
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("preview", ROOT / "infrastructure/jenkins/scripts/preview_pr_isolation.py")
preview = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preview)


class IsolationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = subprocess.check_output(["kubectl", "kustomize", str(preview.BASE)], text=True, encoding="utf-8")
        cls.objects = list(yaml.safe_load_all(data))
        cls.namespaces = list(yaml.safe_load_all((ROOT / "gitops/platform/namespaces/namespaces.yaml").read_text(encoding="utf-8-sig")))
        cls.project = yaml.safe_load((preview.BOOT / "jenkins-pr-project.yaml").read_text(encoding="utf-8-sig"))
        cls.app = yaml.safe_load((preview.BOOT / "jenkins-pr-application.yaml").read_text(encoding="utf-8-sig"))

    def setUp(self):
        self.args = copy.deepcopy([self.objects, self.namespaces, self.project, self.app])

    def test_accepted_baseline(self):
        preview.validate(*self.args)

    def test_rejects_automounted_token(self):
        next(o for o in self.args[0] if o["kind"] == "ServiceAccount")["automountServiceAccountToken"] = True
        with self.assertRaises(ValueError):
            preview.validate(*self.args)

    def test_rejects_public_network(self):
        next(o for o in self.args[0] if o["kind"] == "NetworkPolicy")["spec"]["egress"].append({"to": [{"ipBlock": {"cidr": "0.0.0.0/0"}}]})
        with self.assertRaises(ValueError):
            preview.validate(*self.args)

    def test_rejects_unrestricted_pod_security(self):
        next(n for n in self.args[1] if n and n["metadata"]["name"] == preview.NS)["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] = "privileged"
        with self.assertRaises(ValueError):
            preview.validate(*self.args)

    def test_rejects_controller_rbac_added_to_project(self):
        self.args[2]["spec"]["namespaceResourceWhitelist"].append({"group": "rbac.authorization.k8s.io", "kind": "RoleBinding"})
        with self.assertRaises(ValueError):
            preview.validate(*self.args)

    def test_rejects_automated_sync(self):
        self.args[3]["spec"]["syncPolicy"]["automated"] = {}
        with self.assertRaises(ValueError):
            preview.validate(*self.args)


if __name__ == "__main__":
    unittest.main()