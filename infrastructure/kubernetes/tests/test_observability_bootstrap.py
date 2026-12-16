"""Contract tests for the Argo observability source and bootstrap boundary."""
import json
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT_DIR = ROOT / "infrastructure/kubernetes/ansible/scripts"
sys.path.insert(0, str(SCRIPT_DIR))
import manage_observability_bootstrap as bootstrap  # noqa: E402


class ObservabilitySourceTests(unittest.TestCase):
    def test_bootstrap_objects_are_manual_and_scoped(self):
        docs = [yaml.safe_load((ROOT / path).read_text(encoding="utf-8")) for path in (
            "gitops/bootstrap/observability-project.yaml",
            "gitops/bootstrap/observability-application.yaml",
        )]
        bootstrap.validate(docs)
        self.assertEqual(docs[1]["spec"]["syncPolicy"], {"syncOptions": ["FailOnSharedResource=true"]})

    def test_kustomization_has_expected_components(self):
        doc = yaml.safe_load((ROOT / "gitops/platform/observability/kustomization.yaml").read_text(encoding="utf-8"))
        self.assertEqual(doc["namespace"], "observability")
        self.assertEqual(set(doc["resources"]), {"namespace.yaml", "prometheus.yaml", "node-exporter.yaml", "phoenix.yaml", "grafana.yaml", "network-policy.yaml"})

    def test_no_secret_or_host_port_is_in_source(self):
        source = "\n".join((ROOT / "gitops/platform/observability" / path).read_text(encoding="utf-8") for path in (
            "prometheus.yaml", "node-exporter.yaml", "phoenix.yaml", "grafana.yaml"))
        self.assertNotIn("kind: Secret", source)
        self.assertNotIn("type: NodePort", source)
        self.assertIn("GF_AUTH_ANONYMOUS_ENABLED", source)

    def test_grafana_rollout_revision_is_declared(self):
        docs = list(yaml.safe_load_all((ROOT / "gitops/platform/observability/grafana.yaml").read_text(encoding="utf-8")))
        deployment = next(doc for doc in docs if doc.get("kind") == "Deployment")
        annotations = deployment["spec"]["template"]["metadata"]["annotations"]
        self.assertEqual(annotations["nt548.io/observability-config-revision"], "v1")


if __name__ == "__main__":
    unittest.main()
