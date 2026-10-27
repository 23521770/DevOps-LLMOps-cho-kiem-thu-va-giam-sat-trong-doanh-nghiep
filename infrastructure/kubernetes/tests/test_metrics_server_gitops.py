"""Kiểm hợp đồng Helm/GitOps bằng source local, không truy cập cluster."""

import base64
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[3]
BOOTSTRAP = ROOT / "gitops/bootstrap"
TEMPLATE = ROOT / "gitops/platform/metrics-server/values.yaml.j2"
PUBLIC_CA = "-----BEGIN CERTIFICATE-----\nZm9v\n-----END CERTIFICATE-----\n"


class MetricsServerGitOpsTests(unittest.TestCase):
    def setUp(self):
        self.project = yaml.safe_load((BOOTSTRAP / "metrics-server-project.yaml").read_text())
        self.application = yaml.safe_load((BOOTSTRAP / "metrics-server-application.yaml").read_text())
        self.values_text = jinja2.Template(TEMPLATE.read_text()).render(ca_pem=PUBLIC_CA)
        self.values = yaml.safe_load(self.values_text)

    def test_source_and_tls_contract(self):
        self.assertEqual(self.values["apiService"]["caBundle"], PUBLIC_CA)
        self.assertIs(self.values["apiService"]["insecureSkipTLSVerify"], False)
        self.assertEqual(self.values["tls"]["type"], "existingSecret")
        self.assertEqual(self.values["tls"]["existingSecret"]["name"],
                         "metrics-server-serving-tls")
        self.assertIs(self.values["tls"]["existingSecret"]["lookup"], False)
        self.assertNotIn("--kubelet-insecure-tls", self.values["args"])
        self.assertIn("--kubelet-preferred-address-types=InternalIP",
                      self.values["defaultArgs"])
        self.assertEqual(self.application["spec"]["sources"][0]["targetRevision"],
                         "3.14.0")
        self.assertEqual(self.application["spec"]["sources"][0]["helm"]["valueFiles"],
                         ["$values/gitops/platform/metrics-server/values.yaml"])
        self.assertEqual(self.application["spec"]["sources"][1]["ref"], "values")
        self.assertEqual(self.application["spec"]["destination"]["namespace"],
                         "kube-system")
        self.assertNotIn("automated", self.application["spec"]["syncPolicy"])
        self.assertEqual(set(self.project["spec"]["sourceRepos"]),
                         {source["repoURL"] for source in self.application["spec"]["sources"]})

    @unittest.skipUnless(os.environ.get("NT548_HELM") and os.environ.get("NT548_METRICS_CHART"),
                         "Chart/Helm local chưa được cấp cho kiểm render")
    def test_pinned_chart_render_and_project_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            values_path = Path(tmp) / "values.yaml"
            values_path.write_text(self.values_text)
            rendered = subprocess.run(
                [os.environ["NT548_HELM"], "template", "metrics-server",
                 os.environ["NT548_METRICS_CHART"], "--namespace", "kube-system",
                 "--kube-version", "1.36.5", "--values", str(values_path)],
                text=True, capture_output=True, check=True,
            ).stdout
        objects = [obj for obj in yaml.safe_load_all(rendered) if obj]
        cluster_allow = {(r["group"], r["kind"], r["name"])
                         for r in self.project["spec"]["clusterResourceWhitelist"]}
        namespace_allow = {(r["group"], r["kind"])
                           for r in self.project["spec"]["namespaceResourceWhitelist"]}
        for obj in objects:
            kind = obj["kind"]
            group = obj["apiVersion"].split("/")[0] if "/" in obj["apiVersion"] else ""
            name = obj["metadata"]["name"]
            if kind in {"ClusterRole", "ClusterRoleBinding", "APIService"}:
                self.assertIn((group, kind, name), cluster_allow)
            else:
                self.assertIn((group, kind), namespace_allow)
                self.assertEqual(obj["metadata"].get("namespace", "kube-system"),
                                 "kube-system")
        self.assertNotIn("Secret", {obj["kind"] for obj in objects})
        api = next(obj for obj in objects if obj["kind"] == "APIService")
        self.assertIs(api["spec"].get("insecureSkipTLSVerify", False), False)
        self.assertEqual(base64.b64decode(api["spec"]["caBundle"]).decode(), PUBLIC_CA)
        deployment = next(obj for obj in objects if obj["kind"] == "Deployment")
        pod = deployment["spec"]["template"]["spec"]
        args = pod["containers"][0]["args"]
        self.assertIn("--kubelet-certificate-authority=/var/run/secrets/kubernetes.io/serviceaccount/ca.crt", args)
        self.assertFalse(any("insecure" in arg for arg in args))
        self.assertEqual(next(v for v in pod["volumes"] if v["name"] == "certs")
                         ["secret"]["secretName"], "metrics-server-serving-tls")


if __name__ == "__main__":
    unittest.main()
