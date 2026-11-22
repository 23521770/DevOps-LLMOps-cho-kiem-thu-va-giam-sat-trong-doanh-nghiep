"""Fixtures không gọi provider: giữ nguồn runtime, exit code thật và giới hạn budget."""
import copy
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from evaluation.budget import remaining, Budget, BudgetExceeded, IncompleteResponse
from evaluation.dataset import Dataset, ragas_input
from evaluation.io import digest, read
from evaluation.runner import collect, score
from evaluation.behavior import score_behavior
from evaluation.package_worker import package
from evaluation.provenance import source_identity
from evaluation.ledger_sync import sync
from evaluation.quality_gate import main as quality_gate


class QualityGateTests(unittest.TestCase):
    def test_rejects_missing_or_invalid_hash_on_either_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp) / "baseline.json"
            candidate = Path(tmp) / "candidate.json"
            args = ["--baseline", str(baseline), "--candidate", str(candidate), "--max-drop", "0.05"]
            report = {"dataset_manifest_sha256": "a" * 64, "config_sha256": "b" * 64}
            for key in report:
                for invalid in (None, "", "z" * 64):
                    invalid_report = dict(report)
                    if invalid is None:
                        invalid_report.pop(key)
                    else:
                        invalid_report[key] = invalid
                    for before, after in ((invalid_report, report), (report, invalid_report),
                                          (invalid_report, invalid_report)):
                        with self.subTest(key=key, invalid=invalid, before=before, after=after):
                            baseline.write_text(json.dumps(before), encoding="utf-8")
                            candidate.write_text(json.dumps(after), encoding="utf-8")
                            output = io.StringIO()
                            with redirect_stdout(output):
                                self.assertEqual(quality_gate(args), 2)
                            self.assertTrue(output.getvalue().startswith("ERROR"))
                            self.assertIn(key, output.getvalue())


def case():
    return {"id": "x", "question": "Hỏi?", "reference": "GOLD KHÔNG ĐƯỢC LÀM CONTEXT", "expected_status": "ANSWERED", "kind": "answerable"}


def result():
    return {"question": "Hỏi?", "status": "ANSWERED", "answer": "Đáp [doc:s:0:1]", "embedding_mode": "bkai",
            "snapshot_id": "s", "model_version": "m", "error": None,
            "retrieved_contexts": [{"payload": {"chunk_id": "doc:s:0:1", "text_raw": "Nguồn runtime"}}],
            "citations": [{"chunk_id": "doc:s:0:1"}]}


class FakeBudget:
    def summary(self):
        return {"mock": True}


class FakeRuntime:
    def __init__(self, value):
        self.value, self.queries, self.closed = value, [], False

    def query(self, question):
        self.queries.append(question)
        return self.value

    def close(self):
        self.closed = True


class EvaluationTests(unittest.TestCase):
    def test_sync_ledger_preserves_history_and_refuses_rewritten_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            old, new = Path(directory)/"old.json", Path(directory)/"new.json"
            ledger = {"schema_version": 1, "reservations": [{"upper_bound_usd": .2, "id": "old"}]}
            old.write_text(json.dumps(ledger))
            ledger["reservations"].append({"upper_bound_usd": .1, "id": "new"})
            new.write_text(json.dumps(ledger))
            self.assertAlmostEqual(sync(new, old, .2, .5)["remaining_reservation_usd"], .4)
            before = digest(old)
            ledger["reservations"][0]["id"] = "rewritten"
            new.write_text(json.dumps(ledger))
            with self.assertRaisesRegex(ValueError, "lịch sử"):
                sync(new, old, .2, .5)
            self.assertEqual(digest(old), before)

    def test_reservation_blocks_before_provider(self):
        class Client:
            def converse(self, **kwargs):
                raise AssertionError("Không được gọi provider khi hết budget")
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": [{"upper_bound_usd": .999}]}))
            before = digest(ledger)
            with self.assertRaises(BudgetExceeded):
                Budget(ledger, 0, 1).invoke(Client(), "model", "s", "p", 1024, "fixture")
            self.assertEqual(digest(ledger), before)

    def test_truncated_response_keeps_reservation_and_no_retry(self):
        class Client:
            calls = 0
            def converse(self, **kwargs):
                self.calls += 1
                return {"stopReason": "max_tokens", "usage": {"inputTokens": 4, "outputTokens": 2}}
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": []}))
            client, budget = Client(), Budget(ledger, 0, 1)
            with self.assertRaises(IncompleteResponse):
                budget.invoke(client, "model", "s", "p", 512, "fixture")
            self.assertEqual(client.calls, 1)
            self.assertEqual(len(read(ledger)["reservations"]), 1)
            self.assertNotIn("settled_usd", read(ledger)["reservations"][0])
            self.assertEqual(budget.summary()["calls"][0]["stop_reason"], "max_tokens")

    def test_complete_response_settles_only_with_usage_and_request_id(self):
        class Client:
            def converse(self, **kwargs):
                return {"stopReason": "end_turn", "usage": {"inputTokens": 100, "outputTokens": 20},
                        "ResponseMetadata": {"RequestId": "fixture-request"}}
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.json"
            ledger.write_text(json.dumps({"schema_version": 1, "reservations": []}))
            Budget(ledger, 0, 1).invoke(Client(), "model", "s", "p", 512, "fixture")
            entry = read(ledger)["reservations"][0]
            self.assertGreater(entry["upper_bound_usd"], entry["settled_usd"])
            self.assertAlmostEqual(entry["settled_usd"], .0004)
            self.assertAlmostEqual(remaining(ledger, 0, 1), .9996)

    def test_source_identity_blocks_other_checkout_before_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "worker/evaluation").mkdir(parents=True)
            (root / "worker/rag_prototype").mkdir()
            runtime = root / "worker/rag_prototype/__init__.py"
            runtime.write_text("pass")
            evaluator = root / "worker/evaluation/provenance.py"
            evaluator.write_text("pass")
            self.assertIn("rag_prototype/__init__.py", source_identity(runtime, evaluator))
            with self.assertRaisesRegex(ValueError, "nạp nhầm"):
                source_identity(root / "api/rag_prototype/__init__.py", evaluator)

    def test_worker_package_excludes_private_env_and_venv(self):
        import zipfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"rag_prototype/.venv").mkdir(parents=True)
            (root/"rag_prototype/.env").write_text("fixture-secret")
            (root/"rag_prototype/.venv/private.py").write_text("fixture")
            (root/"rag_prototype/generator.py").write_text("pass")
            output = root/"worker.zip"
            self.assertEqual(package(root, output), ["rag_prototype/generator.py"])
            with zipfile.ZipFile(output) as archive:
                self.assertNotIn(b"fixture-secret", archive.read("rag_prototype/generator.py"))
            with self.assertRaises(ValueError):
                package(root, output)

    def test_mapping_never_substitutes_gold_for_contexts(self):
        runtime = result()
        runtime["retrieved_contexts"][0]["payload"]["so_ky_hieu"] = "22/2023/QH15"
        mapped = ragas_input(case(), runtime)
        self.assertEqual(len(mapped["retrieved_contexts"]), 1)
        self.assertIn("Nguồn runtime", mapped["retrieved_contexts"][0])
        self.assertIn("so_ky_hieu: 22/2023/QH15", mapped["retrieved_contexts"][0])
        self.assertEqual(mapped["reference"], case()["reference"])
        wrong = result()
        wrong["question"] = "Câu cũ"
        with self.assertRaises(ValueError):
            ragas_input(case(), wrong)

    def test_collect_true_contract_and_fail_are_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            dataset = SimpleNamespace(cases=[case()])
            report = {"config": {"model_id": "m"}, "snapshot_id": "s"}
            runtime = FakeRuntime(result())
            self.assertEqual(collect(dataset, runtime, report, output, FakeBudget()), 0)
            self.assertEqual(runtime.queries, [case()["question"]])
            self.assertTrue(runtime.closed)
            wrong = result()
            wrong["status"], wrong["citations"] = "INSUFFICIENT_EVIDENCE", []
            self.assertEqual(collect(dataset, FakeRuntime(wrong), report, output, FakeBudget()), 1)
            self.assertEqual(read(output)["status"], "FAIL")

    def test_http_model_error_not_green(self):
        with tempfile.TemporaryDirectory() as directory:
            error = result()
            error["status"], error["error"] = "ERROR", {"code": "PROVIDER"}
            code = collect(SimpleNamespace(cases=[case()]), FakeRuntime(error), {"config": {"model_id": "m"}, "snapshot_id": "s"}, Path(directory)/"r.json", FakeBudget())
            self.assertEqual(code, 2)

    def test_old_mock_model_cannot_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            wrong = result()
            wrong["model_version"] = "mock"
            self.assertEqual(collect(SimpleNamespace(cases=[case()]), FakeRuntime(wrong), {"config": {"model_id": "m"}, "snapshot_id": "s"}, Path(directory)/"r.json", FakeBudget()), 1)

    def test_budget_anchor_does_not_reset_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            path.write_text(json.dumps({"schema_version": 1, "reservations": [{"upper_bound_usd": 1.59663}]}))
            self.assertAlmostEqual(remaining(path, .930908, 1), .334278)
            with self.assertRaises(ValueError):
                remaining(path, 2, 1)
            with self.assertRaises(ValueError):
                remaining(path, .930908, 50)
            self.assertAlmostEqual(remaining(path, .930908, 4.069092), 3.40337)
            self.assertAlmostEqual(remaining(path, .930908, 9.059092), 8.39337)
            with self.assertRaises(ValueError):
                remaining(path, .930908, 49.079092)

    def test_dataset_blocks_holdout_and_tamper(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"manifest.json").write_text(json.dumps({"status": "DATA_READY_FOR_EVALUATION_AI_REVIEWED"}))
            with self.assertRaisesRegex(ValueError, "Holdout"):
                Dataset(root, "holdout")
            (root/"dev.jsonl").write_text("changed")
            manifest = {"status": "DATA_READY_FOR_EVALUATION_AI_REVIEWED", "artifacts_sha256": {"dev.jsonl": "wrong"}}
            (root/"manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "hash"):
                Dataset(root)

    def test_score_partial_error_checkpoint_kept(self):
        class Scorer:
            async def score(self, case, result, checkpoint):
                checkpoint({"faithfulness": .5})
                raise RuntimeError("budget blocked")
        dataset = SimpleNamespace(cases=[case()], manifest_hash="data")
        collected = {"dataset_manifest_sha256": "data", "status": "COMPLETE", "mock": False,
                     "config": {"model_id": "m"}, "snapshot_id": "s", "cases": [{"id": "x", "result": result()}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/"score.json"
            self.assertEqual(score(dataset, collected, Scorer(), None, {}, output, FakeBudget()), 2)
            saved = read(output)
            self.assertEqual(saved["cases"][0]["metrics"], {"faithfulness": .5})
            self.assertEqual(saved["status"], "ERROR")

    def test_score_low_value_is_not_release_gate_pass(self):
        class Scorer:
            async def score(self, case, result, checkpoint):
                return {"faithfulness": .01}
        dataset = SimpleNamespace(cases=[case()], manifest_hash="data")
        collected = {"dataset_manifest_sha256": "data", "status": "COMPLETE", "mock": False,
                     "config": {"model_id": "m"}, "snapshot_id": "s", "cases": [{"id": "x", "result": result()}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/"score.json"
            self.assertEqual(score(dataset, collected, Scorer(), None, {}, output, FakeBudget()), 1)
            self.assertEqual(read(output)["status"], "PARTIAL")
            self.assertEqual(read(output)["quality_gate"], "NOT_CONFIGURED")

    def test_behavior_judge_false_is_fail(self):
        class Judge:
            def text(self, prompt):
                payload = json.loads(prompt)
                assert payload["expected_status"] == "ANSWERED"
                assert "doc:s:0:1" in payload["retrieved_contexts"][0]
                return '{"criteria":{"decline":false},"reason":"Sai hành vi"}'
        behavior_case = dict(case(), kind="insufficient")
        self.assertEqual(score_behavior(behavior_case, result(), {"rules": ["decline"]}, Judge())["status"], "FAIL")

    def test_full_metric_completion_is_not_quality_gate(self):
        names = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
        class Scorer:
            async def score(self, case, result, checkpoint):
                return dict.fromkeys(names, .01)
        collected = {"dataset_manifest_sha256": "data", "status": "COMPLETE", "mock": False,
                     "config": {"model_id": "m"}, "snapshot_id": "s", "cases": [{"id": "x", "result": result()}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "score.json"
            report = {"selected_metrics": names}
            dataset = SimpleNamespace(cases=[case()], manifest_hash="data")
            self.assertEqual(score(dataset, collected, Scorer(), None, report, output, FakeBudget()), 0)
            self.assertEqual(read(output)["quality_gate"], "NOT_CONFIGURED")
            collected["mock"] = True
            with self.assertRaisesRegex(ValueError, "thật"):
                score(dataset, collected, Scorer(), None, report, output, FakeBudget())

    def test_refusal_does_not_drop_answerable_case(self):
        wrong = result()
        wrong["status"] = "INSUFFICIENT_EVIDENCE"
        dataset = SimpleNamespace(cases=[case()], manifest_hash="data")
        collected = {"dataset_manifest_sha256": "data", "status": "COMPLETE", "mock": False,
                     "config": {"model_id": "m"}, "snapshot_id": "s", "cases": [{"id": "x", "result": wrong}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/"score.json"
            self.assertEqual(score(dataset, collected, None, None, {}, output, FakeBudget()), 1)
            self.assertIsNone(read(output)["cases"][0]["metrics"])

    def test_behavior_wrong_status_never_calls_judge(self):
        class Judge:
            def text(self, _):
                raise AssertionError("Không được gọi judge")
        behavior_case = dict(case(), kind="insufficient", expected_status="INSUFFICIENT_EVIDENCE")
        self.assertFalse(score_behavior(behavior_case, result(), {"rules": ["decline"]}, Judge())["rubric_pass"])


if __name__ == "__main__":
    unittest.main()
