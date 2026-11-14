"""Dùng ledger chung hiện có; mọi model call runtime/judge phải reserve trước."""
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from .io import read, save


class BudgetExceeded(RuntimeError):
    pass


class IncompleteResponse(RuntimeError):
    pass


EVALUATION_CEILING_USD = 50
SONNET_MAX_OUTPUT_TOKENS = 8192


def remaining(path, anchor, cap):
    if not 0 < cap <= EVALUATION_CEILING_USD or not math.isfinite(anchor) or anchor < 0:
        raise ValueError("Cap không hợp lệ; tổng reservation tối đa 50 USD")
    ledger = read(path)
    if ledger.get("schema_version") != 1:
        raise ValueError("Ledger sai schema")
    values = [entry.get("settled_usd", entry["upper_bound_usd"]) for entry in ledger["reservations"]]
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0 for value in values):
        raise ValueError("Ledger có số tiền không hợp lệ")
    total = sum(values)
    if total + 1e-9 < anchor or anchor + cap > EVALUATION_CEILING_USD:
        raise ValueError("Mốc ledger không đúng lịch sử")
    return anchor + cap - total


class Budget:
    def __init__(self, ledger, anchor, cap=1, interval=6):
        self.ledger, self.anchor, self.cap = Path(ledger), anchor, cap
        remaining(self.ledger, anchor, cap)
        self.interval, self.last = max(1, interval), 0
        self.mutex = threading.Lock()
        self.calls = []

    def invoke(self, client, model, system, prompt, max_tokens, phase):
        from rag_prototype.smoke_runtime import reserve, ledger_lock
        byte_bound = len((system + prompt).encode("utf-8")) + 8192
        sonnet = model == "global.anthropic.claude-sonnet-4-5-20250929-v1:0"
        input_rate, output_rate = (3, 15) if sonnet else (1.1, 5.5)
        max_output = SONNET_MAX_OUTPUT_TOKENS
        if byte_bound > 100_000 or not 1 <= max_tokens <= max_output:
            raise BudgetExceeded("Prompt/output vượt contract budget")
        bound = (byte_bound * (4 if sonnet else 2) + max_tokens * (20 if sonnet else 10)) / 1_000_000
        with self.mutex:
            with ledger_lock(self.ledger):
                if remaining(self.ledger, self.anchor, self.cap) + 1e-9 < bound:
                    raise BudgetExceeded("Ngân sách đợt đã duyệt không đủ; không gọi model")
                index = len(read(self.ledger)["reservations"])
                reserve(self.ledger, bound, self.anchor + self.cap, {"timestamp": datetime.now(timezone.utc).isoformat(),
                    "kind": "evaluation-v1", "phase": phase, "model": model, "max_output_tokens": max_tokens, "max_sdk_attempts": 1},
                    ceiling_usd=EVALUATION_CEILING_USD)
            time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            record = {"phase": phase, "model": model, "reservation_usd": bound, "status": "RESERVED"}
            self.calls.append(record)
            response = None
            for attempt in range(4):
                try:
                    response = client.converse(modelId=model, system=[{"text": system}],
                        messages=[{"role": "user", "content": [{"text": prompt}]}],
                        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.0})
                    break
                except Exception as ex:
                    ex_name = type(ex).__name__
                    if attempt < 3 and any(err in ex_name for err in ("ServiceUnavailable", "Throttling", "Timeout", "EndpointConnection")):
                        time.sleep(3 * (attempt + 1))
                        continue
                    raise
            record.update({"status": "RETURNED", "usage": response.get("usage", {}),
                           "stop_reason": response.get("stopReason"),
                           "request_id": response.get("ResponseMetadata", {}).get("RequestId")})
            usage = record["usage"]
            record["usage_estimate_usd"] = (
                usage.get("inputTokens", 0) * input_rate + usage.get("outputTokens", 0) * output_rate
            ) / 1_000_000
            if response.get("stopReason") != "end_turn":
                raise IncompleteResponse("Model dừng trước khi hoàn tất; không tự retry")
            tokens = [usage.get(key) for key in ("inputTokens", "outputTokens")]
            if record["request_id"] and all(type(value) is int and value > 0 for value in tokens):
                input_tokens, output_tokens = tokens
                # Dùng cùng đơn giá bảo thủ như lúc reserve, giữ cận trên để đối soát.
                settled = (input_tokens * (4 if sonnet else 2) + output_tokens * (20 if sonnet else 10)) / 1_000_000
                if settled <= bound and not usage.get("cacheWriteInputTokens"):
                    with ledger_lock(self.ledger):
                        ledger = read(self.ledger)
                        ledger["reservations"][index].update(
                            settled_usd=settled, request_id=record["request_id"], usage=usage)
                        save(self.ledger, ledger)
                    record["settled_usd"] = settled
            return response

    def summary(self):
        return {"calls": self.calls, "remaining_reservation_usd": remaining(self.ledger, self.anchor, self.cap),
                "known_usage_estimate_usd": sum(call.get("usage_estimate_usd", 0) for call in self.calls),
                "price_note": "Haiku 1.1/5.5; Sonnet 3/15 USD/MTok. Ước tính, chưa phải hóa đơn"}
