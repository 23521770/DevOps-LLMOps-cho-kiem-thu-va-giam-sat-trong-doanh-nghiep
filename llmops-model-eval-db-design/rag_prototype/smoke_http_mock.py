"""HTTP smoke retrieval thật/generator mock; tuyệt đối không gửi câu hợp lệ tới paid API."""
from urllib.parse import urlparse
from .config import BEDROCK_MODEL
from .generator import PROMPT_VERSION
from .retrieval import RETRIEVER_VERSION
from .smoke_contract import result_issues


def run(url, fixture, max_cases=8, expected_snapshot=None):
    import requests
    parsed = urlparse(url)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("HTTP mock smoke chỉ nhận loopback không credentials")
    base = url.rstrip("/")
    with requests.Session() as http:
        response = http.get(base + "/version", timeout=8)
        response.raise_for_status()
        identity = response.json()
        if identity.get("model_version") != "mock":
            raise ValueError("API phải dùng mock generator; không gửi request có phí")
        snapshot = expected_snapshot or fixture["snapshot_id"]
        report = {"kind": "runtime-http-mock-smoke", "paid": False, "version": identity,
                  "fixture_version": fixture["fixture_version"], "cases": [], "issues": []}
        for key, value in (("snapshot_id", snapshot), ("prompt_version", PROMPT_VERSION),
                           ("retriever_version", RETRIEVER_VERSION)):
            if identity.get(key) != value:
                report["issues"].append(key + " khác kỳ vọng")
        if report["issues"]:
            report["status"] = "FAIL"
            return report
        for route in ("/health/live", "/health/ready", "/metrics"):
            response = http.get(base + route, timeout=8)
            response.raise_for_status()
        invalid = []
        for body in ({}, {"question": "   "}, {"question": "x" * 4097}):
            invalid.append(http.post(base + "/ask", json=body, timeout=8).status_code)
        report["invalid_input_statuses"] = invalid
        if invalid != [422, 422, 422]:
            report["issues"].append("API không từ chối input sai theo schema")
        for case in fixture["cases"][:max_cases]:
            response = http.post(base + "/ask", json={"question": case["question"]}, timeout=90)
            response.raise_for_status()
            result = response.json()
            issues = result_issues(result, case, snapshot, "mock", mock=True)
            report["cases"].append({"id": case["id"], "issues": issues, "result": result})
            if result.get("status") == "ERROR":
                report["status"] = "ERROR"
                return report
        report["status"] = "FAIL" if report["issues"] or any(c["issues"] for c in report["cases"]) else "PASS"
        return report
