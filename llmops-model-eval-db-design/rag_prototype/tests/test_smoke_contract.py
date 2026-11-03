"""Smoke đủ nguồn, fixture version và fail trước khi gửi query tới model có phí."""
import json
import subprocess
import sys
from unittest.mock import Mock, patch
from rag_prototype.smoke_contract import load_fixture, result_issues
from rag_prototype.smoke_http_mock import run
from rag_prototype.generator import PROMPT_VERSION
from rag_prototype.retrieval import RETRIEVER_VERSION


def test_fixture_has_revised_questions_and_no_gold():
    fixture = load_fixture()
    assert len(fixture["cases"]) == 8
    by_id = {c["id"]: c for c in fixture["cases"]}
    assert "Điều 1" in by_id["scope"]["question"]
    assert "điểm d khoản 1" in by_id["independence"]["question"]
    assert all("reference" not in c for c in fixture["cases"])


def test_answered_missing_required_clause_cannot_pass():
    case = next(c for c in load_fixture()["cases"] if c["id"] == "independence")
    result = {"question": case["question"], "status": "ANSWERED", "snapshot_id": "s", "model_version": "m",
              "embedding_mode": "bkai", "answer": "Đáp [d:s:2]", "citations": [{"chunk_id": "d:s:2"}],
              "retrieved_contexts": [{"payload": {"chunk_id": "d:s:2", "document_number": "22/2023/QH15",
                                       "article_number": "Điều 6", "clause_number": "2"}}]}
    assert any("Thiếu context" in issue for issue in result_issues(result, case, "s", "m"))


def test_wrong_snapshot_fail_without_query_and_paid_server_is_blocked():
    with patch("requests.Session") as factory:
        http = factory.return_value.__enter__.return_value
        identity = {"model_version": "mock", "snapshot_id": "real", "prompt_version": PROMPT_VERSION,
                    "retriever_version": RETRIEVER_VERSION}
        http.get.return_value.json.return_value = identity
        assert run("http://127.0.0.1:8000", load_fixture(), expected_snapshot="wrong")["status"] == "FAIL"
        http.post.assert_not_called()
        identity["model_version"] = "bedrock"
        import pytest
        with pytest.raises(ValueError, match="mock"):
            run("http://127.0.0.1:8000", load_fixture())
        http.post.assert_not_called()


def test_cli_existing_output_is_error_and_preserved(tmp_path):
    output = tmp_path/"out.json"
    output.write_text('{"preserve":true}')
    result = subprocess.run([sys.executable, "-m", "rag_prototype.smoke_runtime", "--manifest", str(tmp_path/"missing.json"),
                             "--output", str(output)], capture_output=True, text=True)
    assert result.returncode == 2
    assert json.loads(output.read_text()) == {"preserve": True}
