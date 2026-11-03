"""Kiểm dữ liệu sửa, lineage cũ, schema/nguồn và đường lỗi ngân sách pilot."""
import contextlib
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from unittest.mock import patch

from freeze_dataset import amend, text_hash, validate_case
from pilot_data_bedrock import SYSTEM, bedrock_client, parse_response, resume_cases, run_jobs


class FreezeTests(unittest.TestCase):
    def test_region_and_single_attempt_are_explicit(self):
        client, config = Mock(), Mock()
        with patch.dict("sys.modules", {"boto3": SimpleNamespace(client=client), "botocore.config": SimpleNamespace(Config=config)}):
            bedrock_client("us-east-1")
        self.assertEqual(client.call_args.kwargs["region_name"], "us-east-1")
        self.assertEqual(config.call_args.kwargs["retries"], {"total_max_attempts": 1})
        with self.assertRaises(ValueError):
            bedrock_client("")

    def test_revised_question_cannot_reuse_old_observation(self):
        original = {"id": "RUNTIME_scope", "question": "Câu cũ", "reference": "Gold cũ", "kind": "answerable",
                    "expected_status": "ANSWERED", "observed_answer": "Answer cũ", "observed_status": "INSUFFICIENT_EVIDENCE"}
        patch = {"changes": {"RUNTIME_scope": {"question": "Câu mới", "reference": "Gold mới", "required_claims": ["ý mới"], "reason": "Làm rõ"}},
                 "rubric_version": "v1.1", "reviewer": {}, "parent_manifest_sha256": "parent"}
        data = {"dev": [copy.deepcopy(original)]}
        rubrics, _ = amend(data, patch, {"inputs_sha256": {"runtime": "old-run"}})
        case = data["dev"][0]
        self.assertNotIn("observed_answer", case)
        self.assertEqual(case["legacy_runtime_observation"]["question"], "Câu cũ")
        self.assertFalse(case["legacy_runtime_observation"]["matches_revised_question"])
        self.assertEqual(rubrics[0]["question_sha256"], text_hash("Câu mới"))
        with self.assertRaisesRegex(ValueError, "Dev"):
            amend({"holdout": [original]}, patch, {"inputs_sha256": {"runtime": "x"}})

    def test_bad_span_hash_empty_question_blocked(self):
        docs = {"d": {"so_ky_hieu": "LAW", "full_text": "Nguồn"}}
        case = {"id": "x", "question": "Hỏi", "reference": "Nguồn", "dataset_review_status": "AI_REVIEWED", "kind": "answerable", "expected_status": "ANSWERED",
                "source": {"doc_id": "d", "document_number": "LAW", "span": {"start": 0, "end": 5, "unit": "Python Unicode character, end exclusive"}, "text_sha256": text_hash("Nguồn")}}
        validate_case(case, docs)
        case["source"]["text_sha256"] = "wrong"
        with self.assertRaises(ValueError):
            validate_case(case, docs)
        case["question"] = " "
        with self.assertRaises(ValueError):
            validate_case(case, docs)

    def test_judge_schema_and_truncation_not_pass(self):
        response = {"stopReason": "end_turn", "output": {"message": {"content": [{"text": '{"valid":true,"question_ambiguous":false,"reasons":["đủ"]}'}]}}}
        self.assertTrue(parse_response(response)["valid"])
        original_text = response["output"]["message"]["content"][0]["text"]
        response["output"]["message"]["content"][0]["text"] = "```json\n" + original_text + "\n```"
        self.assertTrue(parse_response(response)["normalized_single_code_fence"])
        response["stopReason"] = "max_tokens"
        with self.assertRaises(ValueError):
            parse_response(response)
        response["stopReason"] = "end_turn"
        response["output"]["message"]["content"][0]["text"] = '{"valid":"true","question_ambiguous":false,"reasons":["x"]}'
        with self.assertRaises(ValueError):
            parse_response(response)

    def test_new_budget_preserves_history_and_timeout_reservation(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger, output = Path(directory) / "ledger.json", Path(directory) / "report.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": [{"upper_bound_usd": 0.930908}]}))
            jobs = [{"id": "gold", "dataset_case_id": "x", "expected_valid": True, "prompt": "fixture", "reservation_usd": 0.05}]
            def reserve(path, bound, budget, metadata):
                self.assertAlmostEqual(budget, 1.930908)
                data = json.loads(path.read_text())
                data["reservations"].append({"upper_bound_usd": bound, **metadata})
                path.write_text(json.dumps(data))
            save = lambda path, data: path.write_text(json.dumps(data))
            client = Mock()
            client.converse.side_effect = TimeoutError("fixture")
            with self.assertRaises(TimeoutError):
                run_jobs(jobs, {}, output, ledger, 1, client, reserve, lambda _: contextlib.nullcontext(), save)
            self.assertEqual(len(json.loads(ledger.read_text())["reservations"]), 2)
            self.assertEqual(json.loads(output.read_text())["cases"][0]["status"], "RESERVED")

    def test_overspend_plan_never_calls_model(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger, output = Path(directory) / "ledger.json", Path(directory) / "report.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": []}))
            client, reserve = Mock(), Mock()
            with self.assertRaises(ValueError):
                run_jobs([{"id": "over", "reservation_usd": 1.01}], {}, output, ledger, 1, client, reserve,
                         lambda _: contextlib.nullcontext(), Mock())
            client.converse.assert_not_called()
            reserve.assert_not_called()

    def test_retry_keeps_original_task_budget_anchor(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": [{"upper_bound_usd": 1.2}]}))
            client = Mock()
            with self.assertRaises(ValueError):
                run_jobs([{"id": "over", "reservation_usd": 0.8}], {}, Path(directory) / "out.json", ledger, 1,
                         client, Mock(), lambda _: contextlib.nullcontext(), Mock(), budget_start_total=0.93)
            client.converse.assert_not_called()

    def test_resume_reuses_response_and_rejects_changed_prompt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jobs = [{"id": "x_GOLD", "expected_valid": True, "prompt": "same", "reservation_usd": 0.02}]
            response = {"stopReason": "end_turn", "output": {"message": {"content": [{"text": '{"valid":true,"question_ambiguous":false,"reasons":["đủ"]}'}]}}}
            case = {"id": "x_GOLD", "status": "PASS", "expected_valid": True, "matches_expected": True,
                    "stop_reason": "end_turn", "response_text": response["output"]["message"]["content"][0]["text"], "judge": parse_response(response)}
            (root / "plan.json").write_text(json.dumps({"jobs": jobs, "system_prompt": SYSTEM}))
            (root / "report.json").write_text(json.dumps({"model_id": "us.anthropic.claude-haiku-4-5-20251001-v1:0", "dataset_files_sha256": {}, "rubrics_sha256": "r", "cases": [case]}))
            cached, _ = resume_cases(root, jobs, {}, "r")
            self.assertEqual(len(cached), 1)
            ledger = root / "ledger.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": [{"upper_bound_usd": 0.95}]}))
            client, reserve = Mock(), Mock()
            save = lambda path, data: path.write_text(json.dumps(data))
            self.assertEqual(run_jobs(jobs, {}, root / "final.json", ledger, 1, client, reserve,
                                     lambda _: contextlib.nullcontext(), save, 0.93, cached), 0)
            client.converse.assert_not_called()
            reserve.assert_not_called()
            jobs[0]["prompt"] = "changed"
            with self.assertRaises(ValueError):
                resume_cases(root, jobs, {}, "r")


if __name__ == "__main__":
    unittest.main()
