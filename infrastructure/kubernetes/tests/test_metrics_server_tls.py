"""Kiểm Plan/Apply/Verify của Secret TLS bằng kubectl giả, không kết nối cluster."""

import base64
import contextlib
import importlib.util
import io
import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "ansible/scripts/metrics_server_tls.py"
spec = importlib.util.spec_from_file_location("metrics_server_tls", SCRIPT)
tls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tls)


class FakeCluster:
    def __init__(self):
        self.secret = None
        self.deployment = None
        self.apiservice = None
        self.writes = 0
        self.real_run = tls.run

    def run(self, argv, *, input_text=None):
        if argv[0] == "openssl":
            return self.real_run(argv, input_text=input_text)
        if "get" in argv:
            kind, name = argv[argv.index("get") + 1:argv.index("get") + 3]
            obj = {
                ("secret", tls.SECRET): self.secret,
                ("deployment", "metrics-server"): self.deployment,
                ("apiservice", "v1beta1.metrics.k8s.io"): self.apiservice,
            }[(kind, name)]
            return json.dumps(obj) if obj is not None else ""
        if "--dry-run=client" in argv:
            data = {}
            for arg in argv:
                if arg.startswith("--from-file="):
                    name, path = arg.removeprefix("--from-file=").split("=", 1)
                    data[name] = base64.b64encode(Path(path).read_bytes()).decode()
            return json.dumps({"metadata": {"name": tls.SECRET},
                               "type": "kubernetes.io/tls", "data": data})
        if "create" in argv and "-f" in argv:
            if self.secret is not None:
                raise RuntimeError("Secret xuất hiện giữa Plan và Apply.")
            self.secret = json.loads(input_text)
            self.writes += 1
            return "created"
        raise AssertionError(argv)


@unittest.skipUnless(shutil.which("openssl"), "Cần OpenSSL cho fixture chứng chỉ thật")
class MetricsServerTlsTests(unittest.TestCase):
    def setUp(self):
        self.cluster = FakeCluster()
        self.patcher = mock.patch.object(tls, "run", side_effect=self.cluster.run)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def call(self, action):
        with mock.patch.object(sys, "argv", [str(SCRIPT), "--action", action,
                                               "--kubectl", "kubectl-fake"]):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    code = tls.main()
        return code, out.getvalue(), err.getvalue()

    def test_plan_apply_verify_and_rerun(self):
        code, output, _ = self.call("plan")
        self.assertEqual((code, self.cluster.writes), (0, 0))
        self.assertIn("WOULD_CREATE", output)
        code, _, _ = self.call("verify")
        self.assertEqual(code, 1)
        code, output, _ = self.call("apply")
        self.assertEqual((code, self.cluster.writes), (0, 1))
        self.assertIn("CREATED", output)
        self.assertNotIn("PRIVATE KEY", output)
        for action in ("plan", "apply", "verify"):
            code, output, _ = self.call(action)
            self.assertEqual((code, self.cluster.writes), (0, 1))
            self.assertIn("READY", output)

    def test_existing_deployment_blocks_secret_creation(self):
        self.cluster.deployment = {"metadata": {"name": "metrics-server"}}
        code, _, error = self.call("apply")
        self.assertEqual((code, self.cluster.writes), (1, 0))
        self.assertIn("dừng đối soát", error)

    def test_foreign_or_invalid_secret_is_never_overwritten(self):
        self.cluster.secret = {"type": "kubernetes.io/tls", "metadata": {"labels": {}},
                               "data": {}}
        code, _, error = self.call("apply")
        self.assertEqual((code, self.cluster.writes), (1, 0))
        self.assertIn("không tiếp quản", error)

    def test_invalid_cert_is_rejected_on_rerun(self):
        self.assertEqual(self.call("apply")[0], 0)
        self.cluster.secret["data"]["tls.crt"] = base64.b64encode(b"invalid").decode()
        code, _, error = self.call("verify")
        self.assertEqual((code, self.cluster.writes), (1, 1))
        self.assertIn("openssl", error)


if __name__ == "__main__":
    unittest.main()
