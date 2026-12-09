"""Fixture Plan/Apply/Verify restart; không kết nối cluster hoặc Bedrock."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import verify_rag_budget_restart as m


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.prepared = {'policy': {'budget_microusd': 1000000, 'max_calls': 10},
                         'source_sha256': 'source', 'bundle': {'published': True},
                         'init_published': True, 'restart_published': True}
        self.state = {'probe': {'present': ['bedrock.sqlite']},
                      'budget': {'pod_name': 'rag-api-test', 'pod_uid': 'old', 'claim_uid': 'claim',
                                 'pv_uid': 'pv', 'volume_id': 'vol-123'}}
        self.ledger = {'status': 'BUDGET_LEDGER_STATUS', **self.prepared['policy'],
                       'reserved_microusd': 0, 'calls_reserved': 0}
        self.digest = 'a' * 64
        self.deletes = []
        mock = patch.object(m.init, 'inspect', side_effect=lambda run, prepared: copy.deepcopy(self.state))
        mock.start(); self.addCleanup(mock.stop)

    def run_kube(self, args):
        return json.dumps(self.ledger if '--status' in args else {'sha256': self.digest})

    def delete(self, *args):
        self.deletes.append(args)

    def op(self, action, plan=None):
        return m.operate(action, self.prepared, self.run_kube, self.delete, plan)

    def test_pod_recreated_ledger_and_volume_are_preserved(self):
        plan = self.op('plan')
        self.assertFalse(plan['changed'])
        self.assertEqual(self.op('apply', plan)['status'], 'POD_DELETE_REQUESTED')
        self.assertEqual(self.deletes, [('pods', 'rag-api-test', 'old', 'rag-dev')])
        self.state['budget'].update(pod_uid='new', pod_name='rag-api-new')
        self.assertEqual(self.op('verify', plan)['status'], 'RAG_LEDGER_PERSISTENCE_VERIFIED')

    def test_stale_or_unpublished_plan_never_deletes(self):
        plan = self.op('plan'); self.state['budget']['pod_uid'] = 'different'
        with self.assertRaises(ValueError): self.op('apply', plan)
        self.state['budget']['pod_uid'] = 'old'; self.prepared['restart_published'] = False
        with self.assertRaises(ValueError): self.op('apply', plan)
        self.assertEqual(self.deletes, [])

    def test_changed_ledger_or_pvc_fails_verify(self):
        plan = self.op('plan'); self.state['budget']['pod_uid'] = 'new'
        self.digest = 'b' * 64
        with self.assertRaises(ValueError): self.op('verify', plan)
        self.digest = 'a' * 64; self.state['budget']['claim_uid'] = 'other'
        with self.assertRaises(ValueError): self.op('verify', plan)

    def test_used_or_ambiguous_ledger_blocks_plan(self):
        self.ledger['calls_reserved'] = 1
        with self.assertRaises(ValueError): self.op('plan')
        self.ledger['calls_reserved'] = 0; self.state['probe']['present'].append('bedrock.sqlite-wal')
        with self.assertRaises(ValueError): self.op('plan')

    def test_ambiguous_delete_result_is_not_reported_as_success(self):
        plan = self.op('plan')
        def uncertain(*args): raise OSError('connection lost')
        result = m.operate('apply', self.prepared, self.run_kube, uncertain, plan)
        self.assertEqual(result['status'], 'POD_DELETE_UNCERTAIN')


if __name__ == '__main__':
    unittest.main()
