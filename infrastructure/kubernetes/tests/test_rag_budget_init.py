"""Kiểm khởi tạo ledger bằng fixture, không dùng AWS, Kubernetes hoặc Bedrock."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_rag_budget_init as m


def prepared(published=True):
    return {'bundle': {'published': published, 'revision': 'a' * 40}, 'init_published': published,
            'source_sha256': 'b' * 64, 'policy': {'budget_microusd': 1_000_000, 'max_calls': 10}}


def state(present=None):
    return {'budget': {'volume_id': 'vol-123456', 'pod_uid': 'pod-uid', 'pod_name': 'rag-api-test'},
            'probe': {'mounted': True, 'writable': True, 'provider': 'mock', 'present': present or []}}


class LedgerInitTests(unittest.TestCase):
    def test_policy_validation(self):
        self.assertEqual(m.policy('1', 10), {'budget_microusd': 1_000_000, 'max_calls': 10})
        for usd, count in [('0', 10), ('5.01', 10), ('1', 0), ('1', 101), ('NaN', 10)]:
            with self.subTest(usd=usd, count=count), self.assertRaises(ValueError): m.policy(usd, count)

    def test_plan_is_read_only_and_apply_uses_exact_policy_once(self):
        calls = []
        def run(args):
            calls.append(args)
            return 'BUDGET_LEDGER_INITIALIZED\n'
        with patch.object(m, 'inspect', return_value=state()):
            plan = m.operate('plan', prepared(), run)
            self.assertEqual(calls, [])
            out = m.operate('apply', prepared(), run, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(out['status'], 'RAG_LEDGER_INITIALIZED')
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][-4:], ['--budget-usd', '1', '--max-calls', '10'])
        self.assertNotIn('bedrock-runtime', ' '.join(calls[0]))

    def test_existing_or_sidecar_never_reinitialized(self):
        for files in [['bedrock.sqlite'], ['bedrock.sqlite-wal'], ['bedrock.sqlite-journal']]:
            calls = []
            with patch.object(m, 'inspect', return_value=state(files)):
                with self.assertRaisesRegex(ValueError, 'không tạo lại'):
                    m.operate('apply', prepared(), lambda args: calls.append(args))
            self.assertEqual(calls, [])

    def test_unpublished_or_stale_plan_never_changes(self):
        calls = []
        with patch.object(m, 'inspect', return_value=state()):
            plan = m.operate('plan', prepared(), lambda args: calls.append(args))
            with self.assertRaisesRegex(ValueError, 'chưa lên main'):
                m.operate('apply', prepared(False), lambda args: calls.append(args),
                          expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
            with self.assertRaisesRegex(ValueError, 'khác Plan'):
                m.operate('apply', prepared(), lambda args: calls.append(args),
                          expected_source=plan['source_sha256'], expected_state='c' * 64)
        self.assertEqual(calls, [])

    def test_uncertain_result_does_not_retry(self):
        calls = []
        def timeout(args):
            calls.append(args)
            raise ValueError('ambiguous')
        with patch.object(m, 'inspect', return_value=state()):
            plan = m.operate('plan', prepared(), timeout)
            out = m.operate('apply', prepared(), timeout, expected_source=plan['source_sha256'], expected_state=plan['cluster_state_sha256'])
        self.assertEqual(out['status'], 'LEDGER_INIT_UNCERTAIN')
        self.assertEqual(len(calls), 1)

    def test_verify_checks_exact_policy_and_no_spend(self):
        status = {'status': 'BUDGET_LEDGER_STATUS', 'budget_microusd': 1_000_000,
                  'reserved_microusd': 0, 'max_calls': 10, 'calls_reserved': 0}
        with patch.object(m, 'inspect', return_value=state(['bedrock.sqlite'])):
            out = m.operate('verify', prepared(), lambda args: json.dumps(status))
            self.assertEqual(out['status'], 'RAG_LEDGER_VERIFIED')
            status['calls_reserved'] = 1
            with self.assertRaisesRegex(ValueError, 'Policy/usage'): m.operate('verify', prepared(), lambda args: json.dumps(status))


if __name__ == '__main__': unittest.main()
