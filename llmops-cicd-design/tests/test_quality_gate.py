import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ci.quality_gate import METRICS, evaluate


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        self.dataset = b'{"id":"case-001"}\n{"id":"case-002"}\n'
        self.commit = "a" * 40
        self.report = {
            "status": "completed",
            "commit_sha": self.commit,
            "dataset_sha256": hashlib.sha256(self.dataset).hexdigest(),
            "judge_id": "test-judge-v1",
            "configuration_id": "synthetic-config-for-unit-tests",
            "cases": [
                {
                    "id": identifier,
                    "status": "ok",
                    **{key: 0.9 for key in METRICS},
                    "latency_ms": 1000,
                    "cost_usd": 0.01,
                }
                for identifier in ("case-001", "case-002")
            ],
        }
        self.baseline = copy.deepcopy(self.report)
        self.policy = {
            "minimum_cases": 2,
            "metric_minimums": {key: 0.8 for key in METRICS},
            "maximum_regression": 0.03,
            "maximum_p95_latency_ms": 5000,
            "maximum_total_cost_usd": 1,
        }

    def gate(self):
        return evaluate(self.report, self.baseline, self.policy, self.dataset, self.commit)

    def test_complete_matching_evidence_passes(self):
        self.assertTrue(self.gate()["passed"])

    def test_threshold_failure_cannot_be_hidden_by_summary(self):
        self.report["summary"] = {"faithfulness": 1}
        self.report["cases"][0]["faithfulness"] = 0
        self.assertFalse(self.gate()["passed"])

    def test_regression_fails_even_above_absolute_minimum(self):
        for case in self.report["cases"]:
            case["faithfulness"] = 0.85
        self.assertFalse(self.gate()["passed"])

    def test_exact_regression_boundary_passes(self):
        for case in self.report["cases"]:
            case["faithfulness"] = 0.87
        self.assertTrue(self.gate()["passed"])

    def test_latency_and_cost_fail(self):
        self.report["cases"][0]["latency_ms"] = 6000
        self.report["cases"][0]["cost_usd"] = 2
        result = self.gate()
        self.assertFalse(result["passed"])
        self.assertEqual(len(result["issues"]), 2)

    def test_null_nan_boolean_and_out_of_range_metrics_fail(self):
        for value in (None, float("nan"), float("inf"), True, -0.1, 1.1):
            with self.subTest(value=value):
                self.report["cases"][0]["faithfulness"] = value
                with self.assertRaises(ValueError):
                    self.gate()

    def test_partial_and_failed_case_reports_fail(self):
        self.report["status"] = "partial"
        with self.assertRaises(ValueError):
            self.gate()
        self.report["status"] = "completed"
        self.report["cases"][0]["status"] = "error"
        with self.assertRaises(ValueError):
            self.gate()

    def test_wrong_release_commit_fails(self):
        self.report["commit_sha"] = "b" * 40
        with self.assertRaises(ValueError):
            self.gate()

    def test_changed_dataset_or_judge_fails(self):
        self.baseline["dataset_sha256"] = "b" * 64
        with self.assertRaises(ValueError):
            self.gate()
        self.baseline["dataset_sha256"] = self.report["dataset_sha256"]
        self.baseline["judge_id"] = "different-judge"
        with self.assertRaises(ValueError):
            self.gate()

    def test_duplicate_or_cherry_picked_case_ids_fail(self):
        self.report["cases"][1]["id"] = "case-001"
        with self.assertRaises(ValueError):
            self.gate()
        self.report["cases"][1]["id"] = "case-003"
        with self.assertRaises(ValueError):
            self.gate()

    def test_missing_metrics_and_insufficient_cases_fail(self):
        del self.report["cases"][0]["context_recall"]
        with self.assertRaises(ValueError):
            self.gate()
        self.report["cases"] = []
        with self.assertRaises(ValueError):
            self.gate()

    def test_report_and_baseline_cannot_jointly_omit_dataset_cases(self):
        self.dataset += b'{"id":"case-003"}\n'
        digest = hashlib.sha256(self.dataset).hexdigest()
        self.report["dataset_sha256"] = self.baseline["dataset_sha256"] = digest
        with self.assertRaises(ValueError):
            self.gate()

    def test_dataset_duplicate_or_missing_id_fails(self):
        for dataset in (b'{"id":"case-001"}\n{"id":"case-001"}\n', b"{}\n"):
            with self.subTest(dataset=dataset):
                self.dataset = dataset
                digest = hashlib.sha256(dataset).hexdigest()
                self.report["dataset_sha256"] = self.baseline["dataset_sha256"] = digest
                with self.assertRaises(ValueError):
                    self.gate()

    def run_cli(self, invalid_json=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, value in (
                ("report", self.report),
                ("baseline", self.baseline),
                ("policy", self.policy),
            ):
                (root / name).write_text(json.dumps(value), encoding="utf-8")
            (root / "dataset").write_bytes(self.dataset)
            if invalid_json:
                (root / "report").write_text("not JSON", encoding="utf-8")
            command = [
                sys.executable,
                str(Path(__file__).parents[1] / "ci" / "quality_gate.py"),
            ]
            for name in ("report", "baseline", "policy", "dataset"):
                command.extend([f"--{name}", str(root / name)])
            command.extend(["--expected-commit", self.commit])
            result = subprocess.run(command, capture_output=True, text=True, check=False)
            return result.returncode, json.loads(result.stdout)

    def test_cli_returns_zero_for_pass(self):
        code, report = self.run_cli()
        self.assertEqual(code, 0)
        self.assertTrue(report["passed"])

    def test_cli_returns_one_for_failed_gate(self):
        self.report["cases"][0]["cost_usd"] = 2
        code, report = self.run_cli()
        self.assertEqual(code, 1)
        self.assertFalse(report["passed"])

    def test_cli_returns_two_for_invalid_evidence(self):
        code, report = self.run_cli(invalid_json=True)
        self.assertEqual(code, 2)
        self.assertFalse(report["passed"])


if __name__ == "__main__":
    unittest.main()
