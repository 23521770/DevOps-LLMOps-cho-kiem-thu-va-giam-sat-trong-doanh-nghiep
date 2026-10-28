"""Kiểm inventory/guard bằng Ansible thật và SSH giả; không dùng AWS hoặc key thật."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


KUBERNETES = Path(__file__).resolve().parents[1]
ANSIBLE_SOURCE = KUBERNETES / "ansible"
HAS_ANSIBLE = importlib.util.find_spec("ansible") is not None


def isolated_environment(home):
    """Giữ toolchain local, bỏ phiên AWS/TF/Ansible của người gọi trong process test."""
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("AWS_", "TF_", "ANSIBLE_"))
    }
    env.update(HOME=str(home), ANSIBLE_NOCOLOR="1")
    return env


@unittest.skipUnless(os.name == "posix" and HAS_ANSIBLE, "Cần Linux và ansible-core theo requirements-controller.txt")
class InventoryPreflightTests(unittest.TestCase):
    def setUp(self):
        import yaml
        self.yaml = yaml
        self.temp = tempfile.TemporaryDirectory(prefix="nt548 ansible test ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / "repo"
        self.domain = self.repo / "infrastructure/kubernetes/ansible"
        (self.domain / "playbooks").mkdir(parents=True)
        self.inventory = self.domain / "inventories/shared/hosts.yml"
        self.inventory.parent.mkdir(parents=True)
        shutil.copyfile(ANSIBLE_SOURCE / "ansible.cfg", self.domain / "ansible.cfg")
        shutil.copyfile(ANSIBLE_SOURCE / "playbooks/00-preflight.yml", self.domain / "playbooks/00-preflight.yml")
        self.home = self.base / "home"
        self.home.mkdir()
        self.key = self.home / "dummy-key"
        self.key.write_text("NOT_A_PRIVATE_KEY\n", encoding="utf-8")
        self.key.chmod(0o600)
        self.ssh_marker = self.base / "ssh-called"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        ssh = self.bin / "ssh"
        ssh.write_text('#!/bin/sh\nprintf called > "$SSH_TEST_CALLS"\nexit 91\n', encoding="utf-8")
        ssh.chmod(0o700)
        self.env = isolated_environment(self.home)
        self.env.update(
            ANSIBLE_CONFIG=str(self.domain / "ansible.cfg"),
            PATH=str(self.bin) + os.pathsep + self.env["PATH"],
            SSH_TEST_CALLS=str(self.ssh_marker),
        )
        self.data = self.yaml.safe_load((ANSIBLE_SOURCE / "inventories/shared/hosts.yml.example").read_text())
        group = self.data["all"]["children"]["kubernetes"]
        group["vars"]["ansible_ssh_private_key_file"] = str(self.key)
        self.nodes = {}
        for child in group["children"].values():
            self.nodes.update(child["hosts"])
        for number, node in enumerate(self.nodes.values(), 11):
            node.update(
                ansible_host=f"192.0.2.{number}",
                node_private_ip=f"10.50.0.{number}",
                ec2_instance_id=f"i-{number:017x}",
            )

    def run_play(self, *, extra=(), remote=False, expected_success=True):
        self.inventory.write_text(self.yaml.safe_dump(self.data, sort_keys=False), encoding="utf-8")
        command = [
            sys.executable, "-m", "ansible.cli.playbook",
            "-i", str(self.inventory), str(self.domain / "playbooks/00-preflight.yml"),
        ]
        if not remote:
            command += ["--tags", "inventory"]
        result = subprocess.run(command + list(extra), env=self.env, text=True, capture_output=True, timeout=45)
        if expected_success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        if not remote:
            self.assertFalse(self.ssh_marker.exists(), "Guard/inventory check đã gọi SSH ngoài dự kiến")
        return result

    def test_valid_inventory_is_read_only_and_can_run_twice(self):
        for _ in range(2):
            result = self.run_play()
            self.assertIn("changed=0", result.stdout)
            self.assertIn("control-plane", result.stdout)

    def test_wrong_groups_and_empty_inventory_fail(self):
        original = copy.deepcopy(self.data)
        variants = [
            {},
            {"all": {"hosts": {"unrelated": {}}}},
            copy.deepcopy(original),
        ]
        variants[-1]["all"]["children"]["kubernetes"]["children"]["control_plane"]["hosts"]["worker-1"] = {}
        for data in variants:
            with self.subTest(data=data):
                self.data = data
                self.run_play(expected_success=False)

    def test_duplicate_targets_fail_before_ssh(self):
        original = copy.deepcopy(self.data)
        for field in ("ansible_host", "node_private_ip", "ec2_instance_id"):
            with self.subTest(field=field):
                self.data = copy.deepcopy(original)
                children = self.data["all"]["children"]["kubernetes"]["children"]
                children["workers"]["hosts"]["worker-1"][field] = children["control_plane"]["hosts"]["control-plane"][field]
                self.run_play(expected_success=False)

    def test_placeholder_and_invalid_addresses_fail(self):
        node = self.nodes["control-plane"]
        original = dict(node)
        for field, value in [
            ("ansible_host", "REPLACE_PUBLIC_IPV4"),
            ("ansible_host", "999.1.2.3"),
            ("node_private_ip", "10.20.0.11"),
            ("node_private_ip", "10.50.0.2"),
            ("ec2_instance_id", "REPLACE_INSTANCE_ID"),
        ]:
            with self.subTest(field=field, value=value):
                node.clear()
                node.update(original)
                node[field] = value
                self.run_play(expected_success=False)

    def test_wrong_transport_user_and_python_fail(self):
        variables = self.data["all"]["children"]["kubernetes"]["vars"]
        original = dict(variables)
        for field, value in [("ansible_connection", "local"), ("ansible_user", "root"), ("ansible_python_interpreter", "/wrong/python")]:
            with self.subTest(field=field):
                variables.clear()
                variables.update(original)
                variables[field] = value
                self.run_play(expected_success=False)

    def test_missing_key_and_loose_permissions_fail(self):
        self.key.chmod(0o644)
        self.run_play(expected_success=False)
        self.key.unlink()
        self.run_play(expected_success=False)

    def test_key_inside_repo_fails(self):
        key = self.repo / "dummy-key"
        key.write_text("NOT_A_PRIVATE_KEY\n", encoding="utf-8")
        key.chmod(0o600)
        self.data["all"]["children"]["kubernetes"]["vars"]["ansible_ssh_private_key_file"] = str(key)
        self.run_play(expected_success=False)

    def test_limit_and_check_mode_do_not_report_pass(self):
        for args in [("--limit", "control-plane"), ("--limit", "nonexistent"), ("--check",)]:
            with self.subTest(args=args):
                self.run_play(extra=args, expected_success=False)

    def test_disabled_host_key_checking_is_rejected(self):
        self.env["ANSIBLE_HOST_KEY_CHECKING"] = "False"
        self.run_play(expected_success=False)

    def test_ssh_failure_is_not_hidden(self):
        self.run_play(remote=True, expected_success=False)
        self.assertTrue(self.ssh_marker.exists())

    def test_syntax_and_selected_hosts(self):
        self.run_play(extra=("--syntax-check",))
        result = self.run_play(extra=("--list-hosts",))
        self.assertIn("hosts (3)", result.stdout)


# CLI giả chỉ tạo venv giả và ghi arguments; tuyệt đối không chạy pip/network thật.
PYTHON_MOCK = r'''import json, os
from pathlib import Path
import sys
args = sys.argv[1:]
with open(os.environ["SETUP_CALLS"], "a") as stream:
    stream.write(json.dumps(args) + "\n")
case = os.environ.get("SETUP_CASE", "ok")
if args[:1] == ["-c"]:
    sys.exit(1 if case == "old_python" else 0)
if args[:2] == ["-m", "venv"]:
    if case == "no_ensurepip": sys.exit(1)
    path = Path(args[2]); (path / "bin").mkdir(parents=True, exist_ok=True)
    (path / "pyvenv.cfg").write_text("fixture=true\n")
    target = path / "bin/python"
    target.write_text(Path(__file__).read_text()); target.chmod(0o700)
    ansible = path / "bin/ansible"
    ansible.write_text("#!/bin/sh\nprintf 'ansible fixture 2.21.5\\n'\n"); ansible.chmod(0o700)
    galaxy = path / "bin/ansible-galaxy"
    galaxy.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$SETUP_GALAXY_CALLS\"\n"
                      "[ \"$SETUP_CASE\" != galaxy_error ]\n")
    galaxy.chmod(0o700)
elif args[:3] == ["-m", "pip", "install"]:
    sys.exit(1 if case == "pip_error" else 0)
elif args[:3] == ["-m", "pip", "check"]:
    sys.exit(0)
else:
    sys.exit(92)
'''


@unittest.skipUnless(os.name == "posix", "Chạy setup-controller tests trên Linux/WSL")
class ControllerSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548 controller test ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.repo = self.base / "repo"
        self.domain = self.repo / "infrastructure/kubernetes/ansible"
        self.script = self.domain / "scripts/setup-controller.sh"
        self.script.parent.mkdir(parents=True)
        self.script.write_bytes((ANSIBLE_SOURCE / "scripts/setup-controller.sh").read_bytes())
        self.inventory = self.domain / "inventories/shared/hosts.yml"
        self.inventory.parent.mkdir(parents=True)
        for name in ("ansible.cfg", "requirements-controller.txt",
                     "requirements-collections.yml", "inventories/shared/hosts.yml.example"):
            shutil.copyfile(ANSIBLE_SOURCE / name, self.domain / name)
        self.bin = self.base / "bin"
        self.bin.mkdir()
        mock = self.bin / "python3"
        mock.write_text("#!" + sys.executable + "\n" + PYTHON_MOCK, encoding="utf-8")
        mock.chmod(0o700)
        self.log = self.base / "calls.jsonl"
        self.galaxy_log = self.base / "galaxy-calls.txt"
        self.env = isolated_environment(self.home)
        self.env.update(PATH=str(self.bin) + os.pathsep + self.env["PATH"],
                        SETUP_CALLS=str(self.log), SETUP_GALAXY_CALLS=str(self.galaxy_log))
        self.venv = self.home / ".local/share/nt548/ansible-venv"

    def run_setup(self, *args, success=True):
        result = subprocess.run(["bash", str(self.script), *args], env=self.env, text=True, capture_output=True, timeout=15)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_setup_and_rerun_preserve_inventory(self):
        self.run_setup()
        self.inventory.write_text("USER_INPUT_KEEP\n", encoding="utf-8")
        self.run_setup()
        self.assertEqual(self.inventory.read_text(), "USER_INPUT_KEEP\n")
        self.assertTrue(self.venv.is_dir())
        self.assertEqual(
            self.galaxy_log.read_text().splitlines(),
            [f"collection install --requirements-file {self.domain / 'requirements-collections.yml'}"] * 2,
        )

    def test_bad_arguments_do_not_install(self):
        for args in [("--unknown",), ("--venv",), ("--key-source",)]:
            with self.subTest(args=args):
                self.run_setup(*args, success=False)
        self.assertFalse(self.venv.exists())

    def test_unsafe_venv_paths_fail(self):
        for path in (self.repo / "env", self.home, Path("/mnt/not-allowed")):
            with self.subTest(path=path):
                self.run_setup("--venv", str(path), success=False)
        self.assertFalse(self.venv.exists())

    def test_old_python_and_missing_ensurepip_fail(self):
        for case in ("old_python", "no_ensurepip"):
            with self.subTest(case=case):
                self.env["SETUP_CASE"] = case
                self.run_setup(success=False)
        self.assertFalse(self.inventory.exists())

    def test_pip_error_does_not_prepare_inventory(self):
        self.env["SETUP_CASE"] = "pip_error"
        self.run_setup(success=False)
        self.assertFalse(self.inventory.exists())

    def test_collection_install_error_does_not_prepare_inventory(self):
        self.env["SETUP_CASE"] = "galaxy_error"
        self.run_setup(success=False)
        self.assertFalse(self.inventory.exists())

    def test_optional_key_copy_and_rerun_do_not_overwrite(self):
        source = self.base / "windows-key-fixture"
        source.write_text("NOT_A_PRIVATE_KEY\n", encoding="utf-8")
        self.run_setup("--key-source", str(source))
        target = self.home / ".ssh/nt548-g5-k8s-2026"
        self.assertEqual(target.read_text(), source.read_text())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.run_setup("--key-source", str(source))
        source.write_text("DIFFERENT_FIXTURE\n", encoding="utf-8")
        self.run_setup("--key-source", str(source), success=False)
        self.assertEqual(target.read_text(), "NOT_A_PRIVATE_KEY\n")

    def test_key_in_repo_is_rejected(self):
        source = self.repo / "key-fixture"
        source.write_text("NOT_A_PRIVATE_KEY\n", encoding="utf-8")
        self.run_setup("--key-source", str(source), success=False)
        self.assertFalse(self.venv.exists())

    def test_symlink_venv_is_rejected(self):
        target = self.base / "venv-link"
        target.symlink_to(self.home, target_is_directory=True)
        self.run_setup("--venv", str(target), success=False)
        self.assertFalse(self.inventory.exists())

    def test_symlink_key_target_is_rejected(self):
        source = self.base / "key-fixture"
        source.write_text("NOT_A_PRIVATE_KEY\n", encoding="utf-8")
        target = self.home / ".ssh/nt548-g5-k8s-2026"
        target.parent.mkdir()
        target.symlink_to(source)
        self.run_setup("--key-source", str(source), success=False)
        self.assertTrue(target.is_symlink())


if __name__ == "__main__":
    unittest.main()
