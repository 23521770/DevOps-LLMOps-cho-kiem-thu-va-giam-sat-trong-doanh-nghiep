"""Dataset đã khóa version/hash; lựa chọn Dev/Behavior không mở nội dung Holdout."""
import json
from .io import digest, read


class Dataset:
    def __init__(self, directory, split="dev", ids=(), limit=None, allow_holdout=False):
        from pathlib import Path
        self.directory = Path(directory)
        self.manifest_hash = digest(self.directory / "manifest.json")
        self.manifest = read(self.directory / "manifest.json")
        if self.manifest.get("status") != "DATA_READY_FOR_EVALUATION_AI_REVIEWED":
            raise ValueError("Dataset chưa ở trạng thái ready")
        if split == "holdout" and not allow_holdout:
            raise ValueError("Holdout cần opt-in riêng sau khi khóa cấu hình")
        if split not in {"dev", "ci", "behavior", "holdout"}:
            raise ValueError("Split không hợp lệ")
        for name, expected in self.manifest["artifacts_sha256"].items():
            if digest(self.directory / name) != expected:
                raise ValueError("Dataset artifact khác hash: " + name)
        path = self.directory / (split + ".jsonl")
        if digest(path) != self.manifest["files"][split]["sha256"]:
            raise ValueError("Split khác hash")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if len(rows) != self.manifest["files"][split]["count"] or len({row["id"] for row in rows}) != len(rows):
            raise ValueError("Split sai count/ID")
        requested = list(ids)
        if len(set(requested)) != len(requested) or set(requested) - {row["id"] for row in rows}:
            raise ValueError("ID yêu cầu trùng hoặc không thuộc split")
        if limit is not None and (limit < 1 or ids):
            raise ValueError("Chọn ids hoặc limit dương, không dùng cả hai")
        self.cases = ([next(row for row in rows if row["id"] == identity) for identity in requested]
                      if requested else rows[:limit])
        self.rubrics = {row["id"]: row for line in (self.directory / "rubrics.jsonl").read_text(encoding="utf-8").splitlines() if (row := json.loads(line))}
        import hashlib
        for case in self.cases:
            if case.get("dataset_review_status") != "AI_REVIEWED":
                raise ValueError("Case chưa review")
            for field in ("question", "reference"):
                if hashlib.sha256(case[field].encode("utf-8")).hexdigest() != self.rubrics[case["id"]][field + "_sha256"]:
                    raise ValueError("Rubric không đúng case")
        self.split = split


def ragas_input(case, result):
    """Gold chỉ vào reference; contexts lấy từ chính request đã sinh answer."""
    if result.get("question") != case["question"]:
        raise ValueError("Runtime answer thuộc câu hỏi khác")
    from rag_prototype.generator import LLMGenerator
    return {"user_input": case["question"], "response": result.get("answer") or "",
            "retrieved_contexts": [LLMGenerator.format_context_blocks([hit])
                                   for hit in result.get("retrieved_contexts", [])],
            "reference": case["reference"]}
