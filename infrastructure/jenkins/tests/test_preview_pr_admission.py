import copy
import importlib.util
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("admission", ROOT / "infrastructure/jenkins/scripts/preview_pr_admission.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class AdmissionPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = [mod.DIR / "kustomization.yaml", mod.DIR / "pod-guard.yaml",
                 mod.DIR / "pod-guard-binding.yaml", mod.BOOT / "jenkins-pr-admission-project.yaml",
                 mod.BOOT / "jenkins-pr-admission-application.yaml"]
        cls.source = [yaml.safe_load(path.read_text(encoding="utf-8")) for path in files]

    def setUp(self):
        self.args = copy.deepcopy(self.source)

    def test_baseline(self):
        mod.validate(*self.args)

    def test_binding_cannot_expand_to_all_namespaces(self):
        self.args[2]["spec"]["matchResources"] = {}
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_policy_cannot_ignore_errors(self):
        self.args[1]["spec"]["failurePolicy"] = "Ignore"
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_secret_volume_guard_cannot_be_removed(self):
        self.args[1]["spec"]["validations"][3]["expression"] = "true"
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_automated_sync_rejected(self):
        self.args[4]["spec"]["syncPolicy"]["automated"] = {}
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_skip_match_condition_rejected(self):
        self.args[1]["spec"]["matchConditions"] = [{"name": "skip", "expression": "false"}]
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_extra_source_repository_rejected(self):
        self.args[3]["spec"]["sourceRepos"].append("https://example.invalid/repo")
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_namespaced_resource_blacklist_required(self):
        self.args[3]["spec"]["namespaceResourceBlacklist"] = []
        with self.assertRaises(ValueError):
            mod.validate(*self.args)

    def test_other_cluster_kind_rejected(self):
        self.args[3]["spec"]["clusterResourceWhitelist"].append({"group": "", "kind": "Namespace"})
        with self.assertRaises(ValueError):
            mod.validate(*self.args)


if __name__ == "__main__":
    unittest.main()