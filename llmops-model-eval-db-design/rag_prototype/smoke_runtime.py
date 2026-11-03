"""Smoke runtime có ledger chi phí cộng dồn; mặc định chỉ retrieval, không gọi AWS."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_prototype import RAGConfig, RAGPipeline
from rag_prototype.config import BASE_DIR, BEDROCK_MODEL
from rag_prototype.generator import SYSTEM_PROMPT, ProviderError
from rag_prototype.snapshots import save_manifest

from rag_prototype.smoke_contract import DEFAULT_FIXTURE, load_fixture, fixture_hash, result_issues

# Giữ giao diện cũ cho callers; câu hỏi chỉ lấy từ một fixture có version.
CASES = [(c["id"], c["kind"], c["question"]) for c in load_fixture()["cases"]]


def reserve(ledger, bound_usd, budget_usd, metadata, *, ceiling_usd=5):
    """Không hoàn lại reservation khi lỗi/timeout: chưa biết provider đã tính phí chưa."""
    if not 0 < budget_usd <= ceiling_usd <= 50 or not 0 < bound_usd < 5:
        raise ValueError("Ngân sách vượt trần reservation đã cấu hình.")
    data = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else {"schema_version": 1, "reservations": []}
    entries = data.get("reservations")
    if data.get("schema_version") != 1 or not isinstance(entries, list):
        raise ValueError("Ledger sai schema; không tự reset chi phí.")
    import math
    values = [x.get("settled_usd", x["upper_bound_usd"]) for x in entries]
    if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in values):
        raise ValueError("Ledger có chi phí không hợp lệ.")
    if sum(values) + bound_usd > budget_usd:
        raise ValueError("Đã tới giới hạn chi phí cộng dồn; hỏi Phú trước khi tăng ngân sách.")
    entries.append({**metadata, "upper_bound_usd": bound_usd})
    save_manifest(ledger, data)
    return round(sum(values) + bound_usd, 6)


@contextmanager
def ledger_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + ".lock")
    with lock.open("x", encoding="utf-8") as stream:
        stream.write("smoke writer\n")
    try:
        yield
    finally:
        lock.unlink()


def check_api(url, manifest):
    from rag_prototype.smoke_http_mock import run
    return run(url, load_fixture(), expected_snapshot=manifest["snapshot_id"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--paid", action="store_true", help="Cho phép tối đa 8 request Haiku thật; có phí.")
    parser.add_argument("--max-cases", type=int, choices=range(1, 9), default=8)
    parser.add_argument("--budget-usd", type=float, default=1.0)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, default=BASE_DIR.parent / "artifacts/stage3-cost-ledger.json")
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--expected-snapshot", help="Kỳ vọng identity; đặt sai để kiểm FAIL an toàn.")
    parser.add_argument("--api-url", help="Kiểm HTTP server local đang chạy, chỉ chấp nhận mock generator.")
    args = parser.parse_args(argv)
    if args.api_url and args.paid:
        parser.error("API smoke chỉ kiểm mock; không kết hợp --paid.")
    cfg = RAGConfig(kb_manifest_path=str(args.manifest.resolve()), llm_provider="mock")
    if args.paid and cfg.bedrock_model_id != BEDROCK_MODEL:
        parser.error("Smoke paid chỉ hỗ trợ model Haiku baseline đã định giá; không tự đổi model.")
    p = None
    try:
        if args.output.exists():
            raise ValueError("Output đã tồn tại; chọn tên mới")
        fixture = load_fixture(args.fixture)
        expected_snapshot = args.expected_snapshot or fixture["snapshot_id"]
        if args.api_url:
            from rag_prototype.snapshots import load_manifest
            from rag_prototype.smoke_http_mock import run
            load_manifest(args.manifest, cfg)
            report = run(args.api_url, fixture, args.max_cases, expected_snapshot)
            report["fixture_sha256"] = fixture_hash(args.fixture)
            save_manifest(args.output, report)
            print("HTTP smoke:", report["status"])
            return {"PASS": 0, "FAIL": 1, "ERROR": 2}[report["status"]]
        p = RAGPipeline(cfg)
        if args.paid:
            import boto3
            from botocore.config import Config
            p.generator.provider = "bedrock"
            p.cfg.llm_provider = "bedrock"
            p.generator.max_tokens = 1024
            p.generator._bedrock_client = boto3.client("bedrock-runtime", region_name=cfg.aws_region,
                config=Config(connect_timeout=10, read_timeout=90, retries={"total_max_attempts": 1}))
        original = p.generator._generate_bedrock
        provider_responses = []
        last_call = [0.0]

        def guarded(prompt):
            # UTF-8 bytes + dư địa wrapper là cận bảo thủ; rates 2/10 cao hơn
            # giá tham khảo Haiku 1/5 USD/MTok. Đây là reservation, không phải hóa đơn.
            byte_bound = len((SYSTEM_PROMPT + prompt).encode("utf-8")) + 8192
            if byte_bound > 100_000:
                raise ProviderError("PROMPT_BUDGET", "Prompt vượt giới hạn smoke; không gọi provider.")
            bound = (byte_bound * 2 + 1024 * 10) / 1_000_000
            with ledger_lock(args.ledger):
                try:
                    total = reserve(args.ledger, bound, args.budget_usd, {
                        "timestamp": datetime.now(timezone.utc).isoformat(), "model": cfg.bedrock_model_id,
                        "snapshot_id": p.snapshot_id, "input_utf8_byte_bound": byte_bound, "max_output_tokens": 1024})
                except ValueError as exc:
                    raise ProviderError("BUDGET_BLOCKED", str(exc)) from exc
                print(f"[Budget] reservation cộng dồn {total:.6f} USD", flush=True)
                import time
                time.sleep(max(0, 6 - (time.monotonic() - last_call[0])))
                last_call[0] = time.monotonic()
                answer, usage = original(prompt)
                provider_responses.append({"answer": answer, "token_usage": usage})
                return answer, usage

        if args.paid:
            p.generator._generate_bedrock = guarded
        report = {"kind": "stage3-development-smoke", "paid": args.paid,
            "snapshot_id": p.snapshot_id, "collection": p.collection_name,
            "fixture_version": fixture["fixture_version"], "fixture_sha256": fixture_hash(args.fixture),
            "status": "RUNNING", "semantic_review": "NOT_PERFORMED",
            "usage_cost_note": "Cost estimate dùng rates tham khảo, không phải AWS billed cost.",
            "pricing_source": "https://www.anthropic.com/news/claude-haiku-4-5",
            "pricing_as_of": "2026-10-25", "input_usd_per_million": 1, "output_usd_per_million": 5,
            "cases": []}
        for case in fixture["cases"][:args.max_cases]:
            case_id, scenario, question = case["id"], case["kind"], case["question"]
            responses_before = len(provider_responses)
            result = p.query(question)
            report["cases"].append({"id": case_id, "scenario": scenario,
                "review_status": "NOT_PERFORMED", "result": result,
                "issues": result_issues(result, case, expected_snapshot, cfg.bedrock_model_id if args.paid else "mock", mock=not args.paid)})
            if args.paid and result["status"] == "ERROR" and len(provider_responses) > responses_before:
                # Chỉ text đáp án của bộ smoke công khai, không SDK body/prompt/token xác thực.
                report["cases"][-1]["provider_response_for_debug"] = provider_responses[-1]
            usages = [x["result"].get("token_usage") or x.get("provider_response_for_debug", {}).get("token_usage")
                      for x in report["cases"]]
            report["known_usage_cost_usd"] = sum((u.get("input", 0) or 0) + 5*(u.get("output", 0) or 0)
                for u in usages if isinstance(u, dict)) / 1_000_000
            save_manifest(args.output, report)
            print(f"[Smoke] {case_id}: {result['status']}", flush=True)
            if result["status"] == "ERROR":
                print(f"[Stop] {result['error']['code']}; không tự retry.", flush=True)
                report["status"] = "ERROR"
                save_manifest(args.output, report)
                return 2
        report["status"] = "FAIL" if any(c["issues"] for c in report["cases"]) else "PASS"
        save_manifest(args.output, report)
        return 0 if report["status"] == "PASS" else 1
    except Exception as error:
        # Không dump SDK response hoặc credentials.
        print(f"Smoke thất bại ({type(error).__name__}); xem GUIDE_HANDOFF.md.", file=sys.stderr)
        return 2
    finally:
        if p:
            p.close()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
