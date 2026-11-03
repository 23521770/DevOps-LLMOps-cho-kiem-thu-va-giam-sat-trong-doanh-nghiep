"""Dùng ledger chung hiện có; mọi model call runtime/judge phải reserve trước."""
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from .io import read


class BudgetExceeded(RuntimeError):
    pass


class IncompleteResponse(RuntimeError):
    pass


def remaining(path, anchor, cap):
    if not 0 < cap <= 5 or not math.isfinite(anchor) or anchor < 0:
        raise ValueError("Cap trong (0,5] USD; anchor + cap không vượt 5 USD cumulative")
    ledger = read(path)
    if ledger.get("schema_version") != 1:
        raise ValueError("Ledger sai schema")
    values = [entry["upper_bound_usd"] for entry in ledger["reservations"]]
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0 for value in values):
        raise ValueError("Ledger có số tiền không hợp lệ")
    total = sum(values)
    if total + 1e-9 < anchor or anchor + cap > 5:
        raise ValueError("Mốc ledger không đúng lịch sử")
    return anchor + cap - total


class Budget:
    def __init__(self, ledger, anchor, cap=1, interval=6):
        self.ledger, self.anchor, self.cap = Path(ledger), anchor, cap
        remaining(self.ledger, anchor, cap)
        self.interval, self.last = max(6, interval), 0
        self.mutex = threading.Lock()
        self.calls = []

    def invoke(self, client, model, system, prompt, max_tokens, phase):
        from rag_prototype.smoke_runtime import reserve, ledger_lock
        byte_bound = len((system + prompt).encode("utf-8")) + 8192
        if byte_bound > 100_000 or not 1 <= max_tokens <= 1024:
            raise BudgetExceeded("Prompt/output vượt contract budget")
        bound = (byte_bound * 2 + max_tokens * 10) / 1_000_000
        with self.mutex:
            with ledger_lock(self.ledger):
                if remaining(self.ledger, self.anchor, self.cap) + 1e-9 < bound:
                    raise BudgetExceeded("Ngân sách đợt đã duyệt không đủ; không gọi model")
                reserve(self.ledger, bound, self.anchor + self.cap, {"timestamp": datetime.now(timezone.utc).isoformat(),
                    "kind": "evaluation-v1", "phase": phase, "model": model, "max_output_tokens": max_tokens, "max_sdk_attempts": 1})
            time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            record = {"phase": phase, "reservation_usd": bound, "status": "RESERVED"}
            self.calls.append(record)
            response = client.converse(modelId=model, system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": max_tokens, "temperature": 0.0})
            record.update({"status": "RETURNED", "usage": response.get("usage", {}),
                           "stop_reason": response.get("stopReason"),
                           "request_id": response.get("ResponseMetadata", {}).get("RequestId")})
            if response.get("stopReason") != "end_turn":
                raise IncompleteResponse("Model dừng trước khi hoàn tất; không tự retry")
            return response

    def summary(self):
        return {"calls": self.calls, "remaining_reservation_usd": remaining(self.ledger, self.anchor, self.cap),
                "known_usage_estimate_usd": sum((call.get("usage", {}).get("inputTokens", 0)*1.1
                    + call.get("usage", {}).get("outputTokens", 0)*5.5) for call in self.calls)/1_000_000,
                "price_note": "US regional 1.1/5.5 USD/MTok tham khảo 01/11/2026, chưa phải hóa đơn"}
