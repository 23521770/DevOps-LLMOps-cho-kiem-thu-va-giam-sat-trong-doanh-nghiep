import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WRAPPER = ROOT / "infrastructure/jenkins/scripts/plan_pr_plugins_windows.ps1"


@unittest.skipUnless(os.name == "nt", "Wrapper dùng PowerShell và đường dẫn Windows")
class WindowsPluginPlanTests(unittest.TestCase):
    def test_invalid_ca_stops_before_java(self):
        with tempfile.TemporaryDirectory() as tmp:
            ca = Path(tmp) / "bad.pem"
            ca.write_text("not a certificate", encoding="utf-8")
            command = [
                "pwsh", "-NoProfile", "-File", str(WRAPPER),
                "-JavaHome", str(Path(tmp) / "missing-java"),
                "-Manager", "manager.jar", "-ManagerSha256", "0" * 64,
                "-War", "jenkins.war", "-WarSha256", "0" * 64,
                "-Lock", "plugins.json", "-CaPem", str(ca),
            ]
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("PEM", result.stderr)


if __name__ == "__main__":
    unittest.main()