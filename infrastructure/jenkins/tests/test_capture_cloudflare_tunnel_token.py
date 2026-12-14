import base64
import importlib.util
import json
from pathlib import Path
import stat
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "capture-cloudflare-tunnel-token.py"
spec = importlib.util.spec_from_file_location("capture_tunnel_token", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def token(tunnel_id=module.TUNNEL_ID):
    payload = json.dumps({"a": "account", "t": tunnel_id, "s": "fixture-only"}).encode()
    return base64.urlsafe_b64encode(payload).decode()


class CaptureTests(unittest.TestCase):
    def test_save_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private" / "token"
            module.save_token(path, token())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                module.save_token(path, token())
            self.assertEqual(path.read_text(), token())

    def test_reject_other_tunnel_and_invalid(self):
        for value in (token("wrong-tunnel"), "not-a-token", token() + " extra"):
            with self.subTest(value=value[:8]), self.assertRaises(ValueError):
                module.validate_token(value)

    def test_admin_tunnel_requires_its_own_token(self):
        admin_id = "e38da93d-b9bd-481b-ab04-a16a24a84e9a"
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "private" / "admin-token"
            with self.assertRaises(ValueError):
                module.save_token(destination, token(), admin_id)
            self.assertFalse(destination.exists())
            module.save_token(destination, token(admin_id), admin_id)
            self.assertEqual(destination.read_text(), token(admin_id))

    def test_extract_only_without_running_command(self):
        value = token()
        self.assertEqual(module.extract_token("docker run image tunnel run --token " + value), value)
        self.assertEqual(module.extract_token(value), value)
        with self.assertRaises(ValueError):
            module.extract_token("docker run image --token x --token y")

    def test_reject_public_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "public"
            path.mkdir(mode=0o755)
            with self.assertRaises(ValueError):
                module.save_token(path / "token", token())


if __name__ == "__main__":
    unittest.main()
