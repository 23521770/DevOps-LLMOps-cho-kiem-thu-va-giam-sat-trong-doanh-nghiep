"""Kiểm gate/report/CLI bằng fixtures, không có SDK hoặc request model."""
import copy
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'check-rag-quality.py'
SPEC = importlib.util.spec_from_file_location('rag_quality_check', SOURCE)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.policy = m.read(m.POLICY)
        self.baseline = m.baseline(self.policy, m.FIXTURES / 'baseline.json')

    def test_replay_has_real_report_means_and_three_exit_semantics(self):
        result = m.replay(self.policy)
        self.assertFalse(result['release_eligible'])
        self.assertFalse(result['model_called'])
        self.assertEqual([(v['decision'], v['exit_code']) for v in result['outcomes']], [('PASS', 0), ('FAIL', 1), ('ERROR', 2)])
        self.assertAlmostEqual(result['outcomes'][0]['candidate_means']['faithfulness'], .7133571428571429)
        self.assertIn('regression:faithfulness', result['outcomes'][1]['issues'])

    def test_trial_policy_values_are_the_user_approved_values(self):
        self.assertEqual(self.policy['metric_minimums'], {'faithfulness': .70, 'context_recall': .75})
        self.assertEqual((self.policy['max_refusals'], self.policy['maximum_regression']), (10, .05))
        self.assertFalse(self.policy['approved_for_production'])

    def test_invalid_identity_partial_mock_and_numeric_values_are_errors(self):
        cases = []
        for key, value in [('mock', True), ('mock', 0), ('config_sha256', 'a'*64),
                           ('dataset_manifest_sha256', 'b'*64), ('status', 'PARTIAL'),
                           ('evaluator_id', 'other'), ('selected_metrics', ['faithfulness'])]:
            report = copy.deepcopy(self.baseline)
            report[key] = value
            cases.append(report)
        for value in (float('nan'), float('inf'), True, '0.9', 1.1):
            report = copy.deepcopy(self.baseline)
            row = next(v for v in report['cases'] if v['status'] == 'SCORED')
            row['metrics']['faithfulness'] = value
            cases.append(report)
        report = copy.deepcopy(self.baseline)
        report['cases'].pop()
        cases.append(report)
        report = copy.deepcopy(self.baseline)
        report['selected_ids'][0] = report['selected_ids'][1]
        cases.append(report)
        for report in cases:
            with self.subTest(report=report.get('status')):
                self.assertEqual(m.verdict(self.baseline, report, self.policy)['decision'], 'ERROR')

    def test_refusal_limit_boundary_does_not_hide_in_average(self):
        for count, expected in ((10, 'PASS'), (11, 'FAIL')):
            report = copy.deepcopy(self.baseline)
            for index, row in enumerate(report['cases']):
                if index < count:
                    row.update(status='FAIL', reason='ANSWERABLE_REFUSED', metrics=None)
                else:
                    row.update(status='SCORED', metrics={metric: 1.0 for metric in m.gate.METRICS})
                    row.pop('reason', None)
            result = m.verdict(self.baseline, report, self.policy)
            self.assertEqual(result['decision'], expected)
            self.assertEqual(result['false_refusals'], count)
            if count == 11:
                self.assertEqual(result['issues'], ['false_refusals'])

    def test_refusal_is_zero_and_not_dropped_from_denominator(self):
        result = m.assess(self.baseline, self.baseline, self.policy)
        self.assertEqual(result['case_count'], 50)
        self.assertEqual(result['false_refusals'], 9)
        self.assertLess(result['candidate_means']['faithfulness'], .72)

    def test_float_boundary_does_not_count_as_more_than_maximum_drop(self):
        report = copy.deepcopy(self.baseline)
        before = m.gate.scores(report)
        for row in report['cases']:
            if row['status'] == 'SCORED':
                row['metrics']['answer_relevancy'] -= .05 * 50 / 41
        issues, _, _ = m.gate.evaluate(self.baseline, report, .05)
        self.assertNotIn('answer_relevancy', issues)
        self.assertTrue(before)

    def test_invalid_policy_values_or_baseline_are_error(self):
        for key, value in [('maximum_regression', True), ('maximum_regression', float('nan')),
                           ('case_count', 1), ('max_refusals', True), ('approved_for_production', True), ('schema_version', True)]:
            policy = copy.deepcopy(self.policy)
            policy[key] = value
            self.assertEqual(m.verdict(self.baseline, self.baseline, policy)['decision'], 'ERROR')
        policy = copy.deepcopy(self.policy)
        policy['metric_minimums']['faithfulness'] = .99
        self.assertEqual(m.verdict(self.baseline, self.baseline, policy)['decision'], 'ERROR')

    def test_cli_fail_and_error_and_output_are_not_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'replay.json'
            with redirect_stdout(io.StringIO()):
                self.assertEqual(m.main(['--action', 'replay', '--output', str(output)]), 0)
                self.assertEqual(m.main(['--action', 'replay', '--output', str(output)]), 2)
                self.assertEqual(m.main(['--action', 'assess', '--candidate', str(m.FIXTURES/'regression.json')]), 1)
                self.assertEqual(m.main(['--action', 'assess', '--candidate', str(Path(temporary)/'missing.json')]), 2)
            self.assertEqual(json.loads(output.read_text())['status'], 'RAG_GATE_REPLAY_PASS')
            tampered = Path(temporary) / 'baseline.json'
            tampered.write_bytes((m.FIXTURES/'baseline.json').read_bytes()+b' ')
            with self.assertRaises(ValueError):
                m.baseline(self.policy, tampered)

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'bad.json'
            path.write_text('{"mock":false,"mock":true}')
            with self.assertRaises(ValueError):
                m.read(path)


if __name__ == '__main__':
    unittest.main()
