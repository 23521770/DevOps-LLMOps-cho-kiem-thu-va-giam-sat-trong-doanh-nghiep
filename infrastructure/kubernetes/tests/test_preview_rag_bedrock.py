"""Fixture kiểm diff Bedrock; không gọi AWS hoặc model."""
import copy
import unittest

from test_preview_rag_api import fixture
import preview_rag_bedrock as m


def target(baseline):
    desired = copy.deepcopy(baseline)
    cm = desired[0]
    cm['metadata']['name'] = 'rag-config-abcdefghij'
    cm['data']['LLM_PROVIDER'] = 'bedrock'
    cm['data']['RAG_BEDROCK_LEDGER_PATH'] = m.LEDGER
    desired[3]['spec']['template']['spec']['containers'][0]['envFrom'][0]['configMapRef']['name'] = cm['metadata']['name']
    return desired


class BedrockPreviewTests(unittest.TestCase):
    def test_config_preview_changes_only_provider_and_ledger_path(self):
        baseline, files = fixture()
        diff = m.compare(baseline, target(baseline))
        self.assertEqual(diff['changed_keys'], ['LLM_PROVIDER', 'RAG_BEDROCK_LEDGER_PATH'])
        updated = m.candidate_files(files)
        self.assertIn('LLM_PROVIDER=bedrock\nRAG_BEDROCK_LEDGER_PATH=' + m.LEDGER, updated[m.ENV_FILE])
        self.assertIn('LLM_PROVIDER=mock', files[m.ENV_FILE])

    def test_rejects_extra_change_secret_or_missing_ledger(self):
        baseline, _ = fixture()
        for mutate in ('image', 'secret', 'missing_ledger', 'service'):
            desired = target(baseline)
            if mutate == 'image': desired[3]['spec']['template']['spec']['containers'][0]['image'] = 'unexpected'
            if mutate == 'secret': desired[0]['data']['AWS_BEARER_TOKEN_BEDROCK'] = 'fixture'
            if mutate == 'missing_ledger': desired[0]['data'].pop('RAG_BEDROCK_LEDGER_PATH')
            if mutate == 'service': desired[2]['spec']['type'] = 'NodePort'
            with self.subTest(mutate=mutate), self.assertRaises(ValueError): m.compare(baseline, desired)

    def test_rejects_wrong_baseline_and_multiple_provider_keys(self):
        baseline, files = fixture()
        files[m.ENV_FILE] += 'LLM_PROVIDER=mock\n'
        with self.assertRaises(ValueError): m.candidate_files(files)
        baseline[0]['data']['LLM_MAX_TOKENS'] = '9999'
        with self.assertRaises(ValueError): m.compare(baseline, target(baseline))


if __name__ == '__main__':
    unittest.main()
