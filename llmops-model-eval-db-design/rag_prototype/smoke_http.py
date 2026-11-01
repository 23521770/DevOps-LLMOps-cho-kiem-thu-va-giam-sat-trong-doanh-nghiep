"""Smoke HTTP Haiku một ca đã có retrieval report; dùng chung ledger, không đổi server/KB."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

from rag_prototype.config import BEDROCK_MODEL
from rag_prototype.generator import LLMGenerator, SYSTEM_PROMPT
from rag_prototype.smoke_runtime import ledger_lock, reserve
from rag_prototype.snapshots import save_manifest


def run(args, http):
    parsed = urlparse(args.api_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Chỉ hỗ trợ API loopback không credentials")
    if not args.allow_paid:
        raise ValueError("Cần --allow-paid vì API đang gọi Bedrock")
    if args.output.exists():
        raise ValueError("Output đã tồn tại; chọn tên mới")
    report = json.loads(args.retrieval_report.read_text(encoding="utf-8"))
    case = next(case for case in report["cases"] if case["id"] == args.case_id)
    reference = case["result"]
    base = args.api_url.rstrip("/")
    version = http.get(base + "/version", timeout=8)
    version.raise_for_status()
    identity = version.json()
    if identity.get("model_version") != BEDROCK_MODEL or any(identity.get(key) != reference.get(key) for key in ("snapshot_id", "prompt_version", "retriever_version")):
        raise ValueError("API khác model/snapshot/prompt/retriever đã preflight")
    health = {}
    for route in ("/health/live", "/health/ready", "/metrics"):
        response = http.get(base + route, timeout=8)
        response.raise_for_status()
        health[route] = response.status_code
    negative = []
    for body in ({}, {"question": "   "}, {"question": "x" * 4097}):
        response = http.post(base + "/ask", json=body, timeout=8)
        negative.append(response.status_code)
    if negative != [422, 422, 422]:
        raise ValueError("API không từ chối input sai như schema")
    contexts = reference["retrieved_contexts"]
    question = reference["question"]
    prompt = LLMGenerator(provider="mock").build_user_prompt(question, contexts)
    byte_bound = len((SYSTEM_PROMPT + prompt).encode("utf-8")) + 8192
    if byte_bound > 100_000:
        raise ValueError("Prompt vượt giới hạn smoke")
    # Contract đã kiểm trên container: max output 1024, SDK tối đa 3 attempts.
    # Cận bảo thủ dựa trên retrieval cùng query/snapshot; không phải hóa đơn/quota AWS.
    bound = 3 * (byte_bound * 2 + 1024 * 10) / 1_000_000
    result = {"kind": "paid-running-http-smoke", "paid": True, "version": identity,
              "health": health, "invalid_input_statuses": negative,
              "budget_assumptions": {"max_output_tokens": 1024, "max_sdk_attempts": 3,
                                     "input_utf8_byte_bound": byte_bound, "request_reservation_usd": bound},
              "case_id": args.case_id, "quality_review": "NOT_PERFORMED"}
    with ledger_lock(args.ledger):
        total = reserve(args.ledger, bound, args.budget_usd, {"timestamp": datetime.now(timezone.utc).isoformat(),
            "model": BEDROCK_MODEL, "snapshot_id": identity["snapshot_id"], "kind": "paid-http-smoke",
            "max_output_tokens": 1024, "max_sdk_attempts": 3, "input_utf8_byte_bound": byte_bound})
        result["cumulative_reservation_usd"] = total
        # Giữ checkpoint/reservation nếu timeout; không tự retry HTTP.
        result["status"] = "REQUEST_RESERVED"
        save_manifest(args.output, result)
        response = http.post(base + "/ask", json={"question": question}, timeout=330)
        response.raise_for_status()
        answer = response.json()
        result["result"] = answer
    expected_contexts = {hit["payload"]["chunk_id"] for hit in contexts}
    actual_contexts = {hit["payload"]["chunk_id"] for hit in answer.get("retrieved_contexts", [])}
    passed = (answer.get("status") == "ANSWERED" and answer.get("embedding_mode") == "bkai"
              and answer.get("snapshot_id") == identity["snapshot_id"]
              and answer.get("model_version") == BEDROCK_MODEL and bool(answer.get("citations"))
              and bool(expected_contexts)
              and all(citation.get("chunk_id") in actual_contexts
                      and f"[{citation.get('chunk_id')}]" in (answer.get("answer") or "")
                      for citation in answer.get("citations", []))
              and expected_contexts == actual_contexts and not answer.get("error"))
    result["status"] = "ERROR" if answer.get("status") == "ERROR" else ("PASS" if passed else "FAIL")
    usage = answer.get("token_usage") or {}
    result["known_usage_cost_estimate_usd"] = ((usage.get("input") or 0) + 5 * (usage.get("output") or 0)) / 1_000_000
    result["usage_note"] = "Ước tính theo rates tham khảo 25/10/2026 (1/5 USD/MTok), chưa phải hóa đơn. PASS chỉ là smoke contract."
    save_manifest(args.output, result)
    return 2 if result["status"] == "ERROR" else (0 if passed else 1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:18000")
    parser.add_argument("--retrieval-report", type=Path, required=True)
    parser.add_argument("--case-id", default="eligibility", choices=["eligibility", "language"])
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--budget-usd", type=float, default=1)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-paid", action="store_true")
    args = parser.parse_args(argv)
    try:
        import requests
        return run(args, requests)
    except Exception as error:
        print(f"HTTP smoke dừng ({type(error).__name__}); giữ checkpoint và ledger, không retry tự động.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
