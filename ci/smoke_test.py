"""Smoke-test a running RAG API: readiness, release identity, one /ask contract and /metrics.

Usage: python -m ci.smoke_test --base-url http://127.0.0.1:8000 --expect-release <sha> \
           --expect-status DEMO_MOCK --output smoke.json
Exit 0 only when every check passes. Answer quality is out of scope (that is the evaluator's job).
"""

import argparse
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

QUESTION = "Tư cách hợp lệ của nhà thầu được quy định như thế nào?"
REQUIRED_FIELDS = ("request_id", "status", "answer", "error", "retrieved_contexts", "latency_ms")


def request(base_url, path, payload=None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:  # nosec B310 - URL is a CLI argument
        return response.status, response.read().decode("utf-8")


def wait_ready(base_url, timeout_seconds):
    deadline = time.monotonic() + timeout_seconds
    last_error = "not attempted"
    while time.monotonic() < deadline:
        try:
            status, _ = request(base_url, "/health/ready", timeout=5)
            if status == 200:
                return
            last_error = f"HTTP {status}"
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as error:
            last_error = str(error)
        time.sleep(3)
    raise AssertionError(f"service not ready after {timeout_seconds}s: {last_error}")


def run(base_url, expect_release, expect_status, timeout_seconds):
    checks = {}
    wait_ready(base_url, timeout_seconds)
    checks["ready"] = "passed"

    _, body = request(base_url, "/version")
    version = json.loads(body)
    if expect_release and version.get("release_id") != expect_release:
        raise AssertionError(f"release_id {version.get('release_id')!r} != expected {expect_release!r}")
    checks["version"] = version

    status, body = request(base_url, "/ask", {"question": QUESTION}, timeout=120)
    answer = json.loads(body)
    missing = [field for field in REQUIRED_FIELDS if field not in answer]
    if status != 200 or missing:
        raise AssertionError(f"/ask contract broken: HTTP {status}, missing {missing}")
    if answer["status"] not in expect_status:
        raise AssertionError(f"/ask status {answer['status']} not in {sorted(expect_status)}: {answer.get('error')}")
    if answer["status"] != "ERROR" and not answer["retrieved_contexts"]:
        raise AssertionError("/ask returned no retrieved contexts")
    checks["ask"] = {"status": answer["status"], "contexts": len(answer["retrieved_contexts"]),
                     "latency_ms": answer["latency_ms"], "trace_id_present": bool(answer.get("trace_id"))}

    _, metrics = request(base_url, "/metrics")
    if "rag_requests_total" not in metrics:
        raise AssertionError("/metrics does not expose rag_requests_total")
    checks["metrics"] = "passed"
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--expect-release", default="")
    parser.add_argument("--expect-status", action="append", required=True,
                        help="accepted /ask status; repeat for several (e.g. ANSWERED, INSUFFICIENT_EVIDENCE)")
    parser.add_argument("--timeout", type=int, default=300, help="seconds to wait for readiness")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = {"base_url": args.base_url, "passed": False}
    try:
        result["checks"] = run(args.base_url, args.expect_release, set(args.expect_status), args.timeout)
        result["passed"] = True
    except (AssertionError, OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
        result["error"] = str(error)
        print(f"::error::smoke test failed: {error}", file=sys.stderr)
    if args.output:
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
