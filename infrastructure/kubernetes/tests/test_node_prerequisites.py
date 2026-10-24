"""Kiểm script bằng CLI giả; không SSH, gọi mạng hay thay cấu hình hệ thống."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/linux/check-node-prerequisites.sh"
MOCK = r'''#!/usr/bin/env python3
import os
from pathlib import Path
import sys

tool = Path(sys.argv[0]).name
case = os.environ.get("NODE_TEST_CASE", "healthy")
args = sys.argv[1:]
with open(os.environ["NODE_TEST_CALLS"], "a") as log:
    log.write(tool + " " + " ".join(args) + "\n")

if tool == "cat":
    if args == ["/etc/os-release"]:
        print('ID=ubuntu\nVERSION_ID="' + ("22.04" if case == "os" else "24.04") + '"')
    elif args == ["/proc/meminfo"]:
        print("MemTotal: " + ("1000000" if case == "ram" else "8000000") + " kB")
    else:
        sys.exit(90)
elif tool == "hostname": print("ip-10-50-0-79")
elif tool == "uname": print("aarch64" if case == "arch" else "x86_64")
elif tool == "nproc": print("1" if case == "cpu" else "2")
elif tool == "df":
    print("Filesystem 1024-blocks Used Available Capacity Mounted on")
    print("/dev/root 30000000 2000000 " + ("1000000" if case == "disk" else "28000000") + " 7% /")
elif tool == "cloud-init":
    print("status: " + {"running": "running", "degraded": "done"}.get(case, "done"))
    sys.exit(2 if case == "degraded" else 0)
elif tool == "swapon":
    if case == "swap": print("/swapfile file 1024 0 -2")
    sys.exit(1 if case == "swap_error" else 0)
elif tool == "timedatectl": print("no" if case == "time" else "yes")
elif tool == "stat": print("tmpfs" if case == "cgroup" else "cgroup2fs")
elif tool == "ip":
    if "address" in args: print("ens5 UP 10.50.0.79/24")
    elif case != "route": print("default via 10.50.0.1 dev ens5")
elif tool == "curl":
    registry = args[-1] == "https://registry.k8s.io/v2/"
    code = "200"
    if registry and case.startswith("registry_"):
        code = case.split("_")[1]
    elif not registry and case.startswith("github_"):
        code = case.split("_")[1]
    if case == "redirect_stale_challenge" and registry:
        print('HTTP/1.1 302 Found\r\nDocker-Distribution-API-Version: registry/2.0\r\nWWW-Authenticate: Bearer realm="https://registry.example/token"\r\n\r\n', end="")
        code = "401"
    # Mô phỏng đúng curl --fail cũ: HTTP >= 400 sẽ exit 22.
    if "--fail" in args and int(code) >= 400:
        sys.exit(22)
    print("HTTP/2 " + code + "\r")
    if registry and code == "401" and case != "redirect_stale_challenge":
        if case != "registry_401_no_api":
            print("DoCkEr-DiStRiBuTiOn-ApI-VeRsIoN: registry/2.0\r")
        if case != "registry_401_no_auth":
            auth = "   " if case == "registry_401_empty_auth" else 'Bearer realm="https://registry.example/token"'
            print("WwW-AuThEnTiCaTe: " + auth + "\r")
    print("\r\n" + code, end="")
    sys.exit({"https": 28, "dns": 6, "tls": 60}.get(case, 0))
else:
    sys.exit(91)
'''


class NodePrerequisitesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-node-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.mock = self.root / "mock.py"
        self.mock.write_text(MOCK, encoding="utf-8")
        self.mock.chmod(0o755)
        (self.root / "python3").symlink_to(Path(sys.executable))
        (self.root / "awk").symlink_to("/usr/bin/awk")
        for name in ("cat", "uname", "hostname", "nproc", "df", "swapon", "cloud-init", "ip", "timedatectl", "curl", "stat"):
            (self.root / name).symlink_to(self.mock)
        self.calls = self.root / "calls.txt"

    def run_case(self, case="healthy", args=()):
        # PATH giới hạn: không thể rơi về curl/CLI thật khi một mock bị thiếu.
        env = dict(os.environ, PATH=str(self.root), NODE_TEST_CASE=case, NODE_TEST_CALLS=str(self.calls))
        # Gọi đúng bash; mọi lệnh đọc máy/HTTPS của script đều trỏ tới CLI giả.
        return subprocess.run(["/bin/bash", str(SCRIPT), *args], env=env, text=True, capture_output=True, timeout=10)

    def test_healthy_and_rerun(self):
        for _ in range(2):
            result = self.run_case()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("KẾT QUẢ: PASS", result.stdout)
        calls = self.calls.read_text()
        self.assertEqual(calls.count("curl "), 4)

    def test_missing_tool_stops_before_probes(self):
        (self.root / "curl").unlink()
        result = self.run_case()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Thiếu công cụ: curl", result.stdout)
        self.assertFalse(self.calls.exists())

    def test_each_failed_prerequisite_blocks_success(self):
        for case in ("os", "arch", "cpu", "ram", "disk", "running", "degraded", "swap", "swap_error", "time", "cgroup", "route", "https"):
            with self.subTest(case=case):
                result = self.run_case(case)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("KẾT QUẢ: FAIL", result.stdout)
                self.assertNotIn("KẾT QUẢ: PASS", result.stdout)

    def test_registry_auth_challenge_proves_reachability_only(self):
        for _ in range(2):
            result = self.run_case("registry_401")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("KẾT QUẢ: PASS", result.stdout)
            self.assertIn("HTTP 401", result.stdout)
            self.assertIn("chưa xác nhận quyền truy cập hoặc pull image", result.stdout)
        calls = self.calls.read_text()
        self.assertIn("--dump-header -", calls)
        self.assertIn("--proto =https --proto-redir =https", calls)

    def test_http_errors_and_invalid_challenges_block_success(self):
        for case in ("registry_401_no_api", "registry_401_no_auth", "registry_401_empty_auth", "registry_403", "registry_404", "registry_429", "registry_500", "registry_000", "github_401", "github_500", "redirect_stale_challenge", "dns", "tls"):
            with self.subTest(case=case):
                result = self.run_case(case)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("KẾT QUẢ: FAIL", result.stdout)
                self.assertNotIn("KẾT QUẢ: PASS", result.stdout)

    def test_unexpected_argument_stops_before_probes(self):
        result = self.run_case(args=("--install",))
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
