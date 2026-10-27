"""Kiểm session bằng CLI giả và HOME tạm; không đọc key thật, SSH hoặc gọi AWS."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "ansible/scripts/prepare-session.sh"

# Một shim dùng theo tên executable; chỉ fixture được phép đọc/ghi HOME tạm.
MOCK = r'''#!PYTHON
import json
import os
from pathlib import Path
import sys

tool = Path(sys.argv[0]).name
args = sys.argv[1:]
base = Path(os.environ["SESSION_FIXTURE_ROOT"])
config = json.loads((base / "fixture.json").read_text())
case = config["case"]
with (base / "calls.jsonl").open("a") as stream:
    stream.write(json.dumps({"tool": tool, "args": args}) + "\n")
target = "SHA256:" + "A" * 43
other = "SHA256:" + "B" * 43
loaded = base / "loaded"

if tool == "ansible-playbook":
    local = "--tags" in args
    if case == "local-guard-fails" and local:
        sys.exit(2)
    if case == "final-preflight-fails" and not local:
        sys.exit(2)
    print("FIXTURE local guards" if local else "FIXTURE changed=0 unreachable=0 failed=0")
elif tool == "ansible-inventory":
    if case == "inventory-cli-fails":
        sys.exit(3)
    print(json.dumps(config["inventory"]))
elif tool == "ssh-keygen":
    if case == "key-format-fails":
        sys.exit(1)
    print("256 " + target + " fixture (ED25519)")
elif tool == "ssh-agent":
    if case == "agent-start-fails":
        sys.exit(1)
    print("SSH_AUTH_SOCK=/tmp/fixture-only; export SSH_AUTH_SOCK; SSH_AGENT_PID=42; export SSH_AGENT_PID;")
elif tool == "ssh-add":
    if "-l" in args:
        if case == "agent-query-fails":
            sys.exit(3)
        if case in ("no-agent", "agent-start-fails") and not os.environ.get("SSH_AUTH_SOCK"):
            sys.exit(2)
        if case == "empty-agent" and not loaded.exists():
            sys.exit(1)
        fingerprint = other if case in ("wrong-key", "add-fails", "add-lies", "no-agent") and not loaded.exists() else target
        # Fingerprint mục tiêu xuất hiện trong comment của key khác cũng không được nhận nhầm.
        print("256 " + fingerprint + " fixture-comment " + target + " (ED25519)")
    else:
        if case == "add-fails":
            sys.exit(1)
        if case != "add-lies":
            loaded.write_text("fixture only")
elif tool == "ssh":
    if case == "worker-ssh-fails" and "ubuntu@192.0.2.12" in args:
        print("Host key verification failed.", file=sys.stderr)
        sys.exit(255)
    print("fixture-hostname")
else:
    sys.exit(91)
'''


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "Cần Bash Linux/WSL")
class PrepareSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548 session fixtures ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / "home with spaces"
        self.home.mkdir()
        self.domain = self.base / "repo with spaces/infrastructure/kubernetes/ansible"
        self.entry = self.domain / "scripts/prepare-session.sh"
        self.entry.parent.mkdir(parents=True)
        shutil.copyfile(SOURCE, self.entry)
        (self.domain / "ansible.cfg").write_text("[defaults]\n")
        (self.domain / "inventories/shared").mkdir(parents=True)
        (self.domain / "inventories/shared/hosts.yml").write_text("# fixture only\n")
        (self.domain / "playbooks").mkdir()
        (self.domain / "playbooks/00-preflight.yml").write_text("# fixture only\n")
        self.venv = self.home / ".local/share/nt548/ansible-venv"
        self.bin = self.venv / "bin"
        self.bin.mkdir(parents=True)
        (self.bin / "python").symlink_to(sys.executable)
        (self.bin / "activate").write_text(
            f"export VIRTUAL_ENV={shlex.quote(str(self.venv))}\n"
            f'export PATH={shlex.quote(str(self.bin))}:"$PATH"\n'
        )
        self.key = self.home / ".ssh/key with spaces"
        self.key.parent.mkdir()
        self.key.write_text("NOT_A_PRIVATE_KEY\n")
        self.key.chmod(0o600)
        hosts = {}
        for number, name in enumerate(("control-plane", "worker-1", "worker-2"), 11):
            hosts[name] = dict(
                ansible_host=f"192.0.2.{number}", ec2_instance_id=f"i-{number:017x}",
                ansible_user="ubuntu", ansible_connection="ssh", ansible_ssh_private_key_file=str(self.key),
            )
        self.config = dict(case="ready", inventory={"_meta": {"hostvars": hosts}})
        for tool in ("ansible-playbook", "ansible-inventory", "ssh", "ssh-add", "ssh-keygen", "ssh-agent"):
            executable = self.bin / tool
            executable.write_text(MOCK.replace("#!PYTHON", "#!" + sys.executable, 1))
            executable.chmod(0o700)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("ANSIBLE_", "SSH_", "VIRTUAL_ENV"))}
        self.env.update(HOME=str(self.home), SESSION_FIXTURE_ROOT=str(self.base),
                        PATH=str(self.bin) + os.pathsep + self.env["PATH"])

    def run_session(self, *, case="ready", success=True, rerun=False, mode="source", extra_env=None):
        self.config["case"] = case
        (self.base / "fixture.json").write_text(json.dumps(self.config))
        (self.base / "calls.jsonl").write_text("")
        entry = shlex.quote(str(self.entry))
        if mode == "source":
            command = f'''set -u
previous_directory=$PWD
previous_options=$-
source {entry} || exit $?
test "$PWD" = "$previous_directory" || exit 91
test "$-" = "$previous_options" || exit 92
test "$ANSIBLE_CONFIG" = {shlex.quote(str(self.domain / 'ansible.cfg'))} || exit 93
test "$VIRTUAL_ENV" = {shlex.quote(str(self.venv))} || exit 94
'''
            if rerun:
                command += f"source {entry} || exit $?\n"
        elif mode == "help":
            command = f"source {entry} --help"
        else:
            command = f"bash {entry}"
        env = dict(self.env, **(extra_env or {}))
        result = subprocess.run(["bash", "-c", command], env=env, cwd=self.base,
                                text=True, capture_output=True, timeout=25)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = [json.loads(line) for line in (self.base / "calls.jsonl").read_text().splitlines()]
        self.assertNotIn("NOT_A_PRIVATE_KEY", result.stdout + result.stderr)
        return result, calls

    def test_ready_session_keeps_agent_and_checks_three_hosts_in_order(self):
        result, calls = self.run_session()
        ssh = [call for call in calls if call["tool"] == "ssh"]
        self.assertEqual(len(ssh), 3)
        for number, call in enumerate(ssh, 11):
            args = call["args"]
            for required in ("-n", "HostKeyAlgorithms=ssh-ed25519", "StrictHostKeyChecking=ask",
                             "IdentitiesOnly=yes", "ForwardAgent=no", "ConnectTimeout=10"):
                self.assertIn(required, args)
            self.assertEqual(args[-2:], [f"ubuntu@192.0.2.{number}", "hostname"])
            self.assertEqual(args[args.index("-i") + 1], str(self.key))
        plays = [call for call in calls if call["tool"] == "ansible-playbook"]
        self.assertEqual(len(plays), 2)
        self.assertIn("--tags", plays[0]["args"])
        self.assertNotIn("--tags", plays[1]["args"])
        self.assertFalse(any(call["tool"] == "ssh-agent" for call in calls))
        self.assertFalse(any(call["tool"] == "ssh-add" and "-l" not in call["args"] for call in calls))
        self.assertIn("[KEEP]", result.stdout)

    def test_missing_empty_and_wrong_agent_load_only_the_selected_key(self):
        for case in ("no-agent", "empty-agent", "wrong-key"):
            with self.subTest(case=case):
                (self.base / "loaded").unlink(missing_ok=True)
                _, calls = self.run_session(case=case, rerun=True)
                loads = [call for call in calls if call["tool"] == "ssh-add" and "-l" not in call["args"]]
                self.assertEqual([call["args"] for call in loads], [[str(self.key)]])
                self.assertEqual(sum(call["tool"] == "ssh-agent" for call in calls), int(case == "no-agent"))
                self.assertEqual(sum(call["tool"] == "ssh" for call in calls), 6)

    def test_failure_paths_stop_before_remote_preflight(self):
        for case in ("local-guard-fails", "inventory-cli-fails", "key-format-fails", "agent-query-fails",
                     "agent-start-fails", "add-fails", "add-lies", "worker-ssh-fails"):
            with self.subTest(case=case):
                (self.base / "loaded").unlink(missing_ok=True)
                _, calls = self.run_session(case=case, success=False)
                self.assertFalse(any(call["tool"] == "ansible-playbook" and "--tags" not in call["args"] for call in calls))
                ssh = [call for call in calls if call["tool"] == "ssh"]
                self.assertEqual(len(ssh), 2 if case == "worker-ssh-fails" else 0)

    def test_rejects_invalid_inventory_before_agent_or_ssh(self):
        hosts = self.config["inventory"]["_meta"]["hostvars"]
        original = dict(hosts["worker-1"])
        for field, value in (("ansible_host", "-oProxyCommand=unsafe"), ("ansible_host", "192.0.2.11"),
                             ("ansible_user", "root"), ("ec2_instance_id", "wrong-id"),
                             ("ansible_ssh_private_key_file", "/tmp/different-key"),
                             ("ansible_port", 2222), ("ansible_ssh_common_args", "-oStrictHostKeyChecking=no")):
            with self.subTest(field=field, value=value):
                hosts["worker-1"] = dict(original, **{field: value})
                _, calls = self.run_session(success=False)
                self.assertFalse(any(call["tool"] in ("ssh-agent", "ssh-add", "ssh", "ssh-keygen") for call in calls))
        hosts["worker-1"] = original
        hosts["extra-host"] = dict(original)
        _, calls = self.run_session(success=False)
        self.assertFalse(any(call["tool"] == "ssh" for call in calls))

    def test_final_preflight_failure_is_not_reported_as_success(self):
        result, calls = self.run_session(case="final-preflight-fails", success=False)
        self.assertEqual(sum(call["tool"] == "ssh" for call in calls), 3)
        self.assertNotIn("[OK] Phiên WSL", result.stdout)

    def test_wrong_invocation_help_and_missing_inputs_do_not_connect(self):
        _, calls = self.run_session(mode="execute", success=False)
        self.assertEqual(calls, [])
        _, calls = self.run_session(mode="help")
        self.assertEqual(calls, [])
        _, calls = self.run_session(extra_env={"ANSIBLE_INVENTORY": "/tmp/another-inventory"}, success=False)
        self.assertEqual(calls, [])
        (self.domain / "inventories/shared/hosts.yml").unlink()
        _, calls = self.run_session(success=False)
        self.assertEqual(calls, [])

    @unittest.skipUnless(shutil.which("ssh-keygen"), "Cần ssh-keygen thật cho fixture key")
    def test_openssh_can_read_encrypted_fixture_key_fingerprint_without_unlocking(self):
        # Key giả chỉ sống trong temp; không đụng key EC2 hoặc agent thật.
        key = self.base / "encrypted-fixture-key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "fixture-only", "-f", str(key)],
                       check=True, capture_output=True, timeout=10)
        key.with_suffix(".pub").unlink()
        result = subprocess.run(["ssh-keygen", "-l", "-E", "sha256", "-f", str(key)],
                                stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SHA256:", result.stdout)


if __name__ == "__main__":
    unittest.main()
