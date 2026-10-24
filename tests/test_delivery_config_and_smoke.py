import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ci import delivery_config, smoke_test

VALID = {
    "enabled": True,
    "aws_region": "ap-southeast-1",
    "aws_account_id": "123456789012",
    "ecr_repository": "nt548/rag-api",
    "publish_role_arn": "arn:aws:iam::123456789012:role/nt548-github-publish",
    "evaluate_role_arn": "arn:aws:iam::123456789012:role/nt548-github-evaluate",
    "evidence_bucket": "nt548-delivery-evidence",
}


def write(tmp_path, data):
    path = tmp_path / "delivery-config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_committed_config_is_valid_and_disabled_until_terraform_outputs_are_filled():
    assert delivery_config.load() == (False, {})


def test_enabled_config_derives_registry(tmp_path):
    enabled, values = delivery_config.load(write(tmp_path, VALID))
    assert enabled is True
    assert values["image_repository"] == "123456789012.dkr.ecr.ap-southeast-1.amazonaws.com/nt548/rag-api"


@pytest.mark.parametrize("field, value", [
    ("aws_account_id", "000000000000"),
    ("aws_region", "REPLACE_WITH_REGION"),
    ("publish_role_arn", "arn:aws:iam::999999999999:role/other-account"),
    ("evidence_bucket", ""),
    ("ecr_repository", "Upper/Case"),
])
def test_enabled_config_rejects_placeholders_and_foreign_roles(tmp_path, field, value):
    with pytest.raises(ValueError):
        delivery_config.load(write(tmp_path, {**VALID, field: value}))


class StubRag(BaseHTTPRequestHandler):
    release_id = "e" * 40
    ask_status = "DEMO_MOCK"

    def reply(self, body, content_type="application/json"):
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/health/ready":
            self.reply('{"status":"ready"}')
        elif self.path == "/version":
            self.reply(json.dumps({"service": "rag-api", "environment": "dev", "release_id": self.release_id}))
        else:
            self.reply("rag_requests_total 1\n", "text/plain")

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.reply(json.dumps({"request_id": "r", "trace_id": "t", "status": self.ask_status, "answer": "x",
                               "error": None, "retrieved_contexts": [{"payload": {}}], "latency_ms": 5}))

    def log_message(self, *args):
        pass


@pytest.fixture
def stub_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), StubRag)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_smoke_passes_for_matching_release(stub_url, tmp_path):
    output = tmp_path / "smoke.json"
    code = smoke_test.main(["--base-url", stub_url, "--expect-release", StubRag.release_id,
                            "--expect-status", "DEMO_MOCK", "--timeout", "5", "--output", str(output)])
    result = json.loads(output.read_text(encoding="utf-8"))
    assert code == 0 and result["checks"]["ask"]["status"] == "DEMO_MOCK"


def test_smoke_fails_for_other_release_or_status(stub_url, capsys):
    assert smoke_test.main(["--base-url", stub_url, "--expect-release", "f" * 40,
                            "--expect-status", "DEMO_MOCK", "--timeout", "5"]) == 1
    assert smoke_test.main(["--base-url", stub_url, "--expect-status", "ANSWERED", "--timeout", "5"]) == 1
    capsys.readouterr()


def test_smoke_fails_when_service_never_becomes_ready(capsys):
    assert smoke_test.main(["--base-url", "http://127.0.0.1:9", "--expect-status", "DEMO_MOCK",
                            "--timeout", "1"]) == 1
    capsys.readouterr()
