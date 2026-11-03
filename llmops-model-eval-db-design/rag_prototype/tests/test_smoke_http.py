"""Không gửi request có phí khi thiếu opt-in, khác identity hoặc hết ngân sách."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from rag_prototype.config import BEDROCK_MODEL
from rag_prototype.smoke_http import run


def setup(tmp_path):
    args = SimpleNamespace(api_url="http://127.0.0.1:8000", allow_paid=True, output=tmp_path / "out.json",
                           retrieval_report=tmp_path / "retrieval.json", case_id="eligibility", ledger=tmp_path / "ledger.json", budget_usd=1)
    identity = {"model_version": BEDROCK_MODEL, "snapshot_id": "s", "prompt_version": "p", "retriever_version": "r"}
    result = {**identity, "question": "Câu mẫu", "answer": "Đáp án [doc:s:0:10]",
              "retrieved_contexts": [{"payload": {"chunk_id": "doc:s:0:10", "text_raw": "Nguồn."}}],
              "status": "ANSWERED", "embedding_mode": "bkai", "citations": [{"chunk_id": "doc:s:0:10"}]}
    args.retrieval_report.write_text(json.dumps({"cases": [{"id": "eligibility", "result": result}]}), encoding="utf-8")
    http = Mock()
    http.get.return_value.json.return_value = identity
    http.get.return_value.status_code = 200
    invalid, valid = Mock(status_code=422), Mock(status_code=200)
    valid.json.return_value = result
    http.post.side_effect = [invalid, invalid, invalid, valid]
    return args, http, identity


def test_opt_in_and_model_mismatch_never_post(tmp_path):
    args, http, identity = setup(tmp_path)
    args.allow_paid = False
    with pytest.raises(ValueError):
        run(args, http)
    http.post.assert_not_called()
    args.allow_paid = True
    identity["model_version"] = "other"
    with pytest.raises(ValueError):
        run(args, http)
    http.post.assert_not_called()


def test_budget_blocks_valid_query(tmp_path):
    args, http, _ = setup(tmp_path)
    args.budget_usd = 0.001
    with pytest.raises(ValueError):
        run(args, http)
    assert http.post.call_count == 3  # Chỉ ba input sai, chưa gửi câu hỏi hợp lệ.
    assert not args.ledger.exists()


def test_pass_then_rerun_preserves_ledger_and_output(tmp_path):
    args, http, _ = setup(tmp_path)
    assert run(args, http) == 0
    ledger, output = args.ledger.read_bytes(), args.output.read_bytes()
    with pytest.raises(ValueError):
        run(args, http)
    assert args.ledger.read_bytes() == ledger and args.output.read_bytes() == output


def test_http_200_with_model_error_is_error(tmp_path):
    args, http, _ = setup(tmp_path)
    responses = [Mock(status_code=422) for _ in range(3)]
    failed = Mock(status_code=200)
    failed.json.return_value = {"status": "ERROR", "error": {"code": "PROVIDER_ERROR"}}
    http.post.side_effect = responses + [failed]
    assert run(args, http) == 2
    assert json.loads(args.output.read_text())["status"] == "ERROR"
    assert args.ledger.exists()


def test_timeout_keeps_reservation_and_checkpoint(tmp_path):
    args, http, _ = setup(tmp_path)
    http.post.side_effect = [Mock(status_code=422) for _ in range(3)] + [TimeoutError("fixture")]
    with pytest.raises(TimeoutError):
        run(args, http)
    assert json.loads(args.output.read_text())["status"] == "REQUEST_RESERVED"
    assert len(json.loads(args.ledger.read_text())["reservations"]) == 1
    assert not args.ledger.with_suffix(".json.lock").exists()


def test_unknown_citation_cannot_pass(tmp_path):
    args, http, _ = setup(tmp_path)
    response = Mock(status_code=200)
    report = json.loads(args.retrieval_report.read_text())["cases"][0]["result"]
    report["citations"] = [{"chunk_id": "fake:999:0:1"}]
    response.json.return_value = report
    http.post.side_effect = [Mock(status_code=422) for _ in range(3)] + [response]
    assert run(args, http) == 1
