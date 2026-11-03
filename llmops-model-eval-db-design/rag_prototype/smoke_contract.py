"""Fixture và assertions smoke dùng chung; không gọi model, không quyết định retrieval."""
import hashlib
import json
from pathlib import Path

DEFAULT_FIXTURE = Path(__file__).parent / "fixtures/runtime-smoke.v1.json"


def load_fixture(path=DEFAULT_FIXTURE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    if (data.get("schema_version") != 1 or not data.get("fixture_version") or len(cases) != 8
            or len({case["id"] for case in cases}) != 8):
        raise ValueError("Fixture smoke sai schema/count/ID")
    for case in cases:
        if not case.get("question") or case.get("expected_status") not in {"ANSWERED", "INSUFFICIENT_EVIDENCE"}:
            raise ValueError("Fixture thiếu question/status")
    return data


def fixture_hash(path=DEFAULT_FIXTURE):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def result_issues(result, case, snapshot, model, mock=False):
    issues = []
    contexts = result.get("retrieved_contexts", [])
    expected = ("DEMO_MOCK" if contexts else "INSUFFICIENT_EVIDENCE") if mock else case["expected_status"]
    for key, value in (("question", case["question"]), ("status", expected), ("snapshot_id", snapshot),
                       ("model_version", model), ("embedding_mode", "bkai")):
        if result.get(key) != value:
            issues.append(key + " khác kỳ vọng")
    if result.get("error"):
        issues.append("Runtime trả error")
    ids = {hit["payload"]["chunk_id"] for hit in contexts}
    citations = result.get("citations", [])
    if expected in {"ANSWERED", "DEMO_MOCK"} and not citations:
        issues.append("Thiếu citations")
    for citation in citations:
        if citation.get("chunk_id") not in ids or f"[{citation.get('chunk_id')}]" not in (result.get("answer") or ""):
            issues.append("Citation không có trong answer/contexts")
    if len(contexts) > 4:
        issues.append("Vượt context budget top_k=4")
    for source in case.get("required_sources", []):
        matches = [hit["payload"]["chunk_id"] for hit in contexts
                   if all(str(hit["payload"].get(key)) == str(value) for key, value in source.items())]
        if not matches:
            issues.append("Thiếu context bắt buộc: " + json.dumps(source, ensure_ascii=False))
        elif expected in {"ANSWERED", "DEMO_MOCK"} and not any(c.get("chunk_id") in matches for c in citations):
            issues.append("Chưa dẫn context bắt buộc: " + json.dumps(source, ensure_ascii=False))
    return issues
