"""Bảo vệ paid API bằng ledger giả; không gọi Bedrock."""
from concurrent.futures import ThreadPoolExecutor
import asyncio
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rag_prototype.bedrock_budget import BedrockBudget, BudgetError, attach_guard, initialize
from rag_prototype.generator import ProviderError


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'ledger.sqlite'

    def init(self, budget=1_000_000, calls=2):
        initialize(self.path, budget, calls)
        return BedrockBudget(self.path)

    def test_missing_and_corrupt_ledger_fail_closed(self):
        with self.assertRaises(BudgetError):
            BedrockBudget(self.path)
        self.assertFalse(self.path.exists())
        self.path.write_text('bad', encoding='utf-8')
        with self.assertRaises(BudgetError):
            BedrockBudget(self.path)

    def test_symlink_and_unapproved_policy_are_rejected(self):
        with self.assertRaises(BudgetError):
            initialize(self.path, 5_000_001, 1)
        self.assertFalse(self.path.exists())
        self.init()
        link = self.path.parent / 'link.sqlite'
        try:
            link.symlink_to(self.path)
        except (OSError, NotImplementedError):
            self.skipTest('Filesystem không hỗ trợ symlink.')
        with self.assertRaises(BudgetError):
            BedrockBudget(link)

    def test_initialization_does_not_overwrite_existing_ledger(self):
        guard = self.init()
        guard.reserve('s', 'q', 10)
        with self.assertRaises(BudgetError):
            initialize(self.path, 1_000_000, 2)
        guard.reserve('s', 'q', 10)
        with self.assertRaises(BudgetError):
            guard.reserve('s', 'q', 10)

    def test_reservation_persists_and_budget_blocks(self):
        guard = self.init(budget=20_000, calls=4)
        amount = guard.reserve('s', 'q', 10)
        self.assertEqual(amount, 16_488)
        status = BedrockBudget(self.path).status()
        self.assertEqual((status['calls_reserved'], status['reserved_microusd']), (1, amount))
        with self.assertRaises(BudgetError):
            BedrockBudget(self.path).reserve('s', 'q', 10)

    def test_concurrent_requests_cannot_exceed_call_count(self):
        guard = self.init(calls=2)
        def attempt(_):
            try:
                guard.reserve('system', 'question', 50)
                return True
            except BudgetError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(16)))
        self.assertEqual(sum(results), 2)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM reservations').fetchone()[0], 2)

    def test_invalid_prompt_and_missing_env_are_blocked(self):
        guard = self.init()
        with self.assertRaises(BudgetError):
            guard.reserve('', 'a' * 100_000, 100)
        with self.assertRaises(BudgetError):
            guard.reserve('', 'x', 1025)
        with patch.dict('os.environ', {}, clear=True), self.assertRaises(BudgetError):
            BedrockBudget.from_environment()

    def test_provider_failure_keeps_reservation_and_blocks_retry(self):
        guard = self.init(calls=1)
        class Generator:
            max_tokens = 1024
            calls = 0
            def _generate_bedrock(self, prompt):
                self.calls += 1
                raise TimeoutError('uncertain')
        generator = Generator()
        attach_guard(generator, guard)
        with self.assertRaises(TimeoutError):
            generator._generate_bedrock('prompt')
        with self.assertRaises(ProviderError) as raised:
            generator._generate_bedrock('prompt')
        self.assertEqual(raised.exception.code, 'BUDGET_BLOCKED')
        self.assertEqual(generator.calls, 1)

    def test_ledger_does_not_store_prompt_or_token(self):
        guard = self.init()
        guard.reserve('secret-system-fixture', 'private-question-fixture', 50)
        content = self.path.read_bytes()
        self.assertNotIn(b'secret-system-fixture', content)
        self.assertNotIn(b'private-question-fixture', content)

    def test_paid_api_fails_before_pipeline_if_ledger_missing(self):
        from rag_prototype import service
        app = SimpleNamespace(state=SimpleNamespace())
        telemetry = SimpleNamespace(shutdown=lambda: None)
        async def start():
            async with service.lifespan(app):
                self.fail('paid API must not start')
        with patch.object(service, 'Telemetry', return_value=telemetry), \
             patch.object(service, 'RAGConfig', return_value=SimpleNamespace(llm_provider='bedrock', bedrock_model_id=service.BEDROCK_MODEL, aws_region='us-east-1', llm_max_tokens=1024)), \
             patch.object(service, 'RAGPipeline') as pipeline, \
             patch.dict('os.environ', {}, clear=True):
            with self.assertRaises(BudgetError):
                asyncio.run(start())
            pipeline.assert_not_called()
        self.assertFalse(app.state.ready)

    def test_paid_api_attaches_guard_before_serving(self):
        from rag_prototype import service
        self.init(calls=1)
        generator = SimpleNamespace(max_tokens=10, _generate_bedrock=lambda _: ('ok', {}))
        pipeline = SimpleNamespace(generator=generator, close=lambda: None)
        config = SimpleNamespace(llm_provider='bedrock', kb_manifest_path='/test/manifest',
                                 bedrock_model_id=service.BEDROCK_MODEL, aws_region='us-east-1', llm_max_tokens=1024)
        telemetry = SimpleNamespace(service_name='rag', environment='test', release_id='test', shutdown=lambda: None)
        app = SimpleNamespace(state=SimpleNamespace())
        async def start():
            async with service.lifespan(app):
                self.assertTrue(app.state.ready)
                self.assertEqual(generator._generate_bedrock('question')[0], 'ok')
                with self.assertRaises(ProviderError):
                    generator._generate_bedrock('second')
        with patch.object(service, 'Telemetry', return_value=telemetry), \
             patch.object(service, 'RAGConfig', return_value=config), \
             patch.object(service, 'RAGPipeline', return_value=pipeline), \
             patch.dict('os.environ', {'RAG_BEDROCK_LEDGER_PATH': str(self.path)}):
            asyncio.run(start())
        self.assertFalse(app.state.ready)

    def test_paid_api_au_attaches_guard_before_serving(self):
        from rag_prototype import service
        self.init(calls=1)
        generator = SimpleNamespace(max_tokens=10, _generate_bedrock=lambda _: ('ok', {}))
        pipeline = SimpleNamespace(generator=generator, close=lambda: None)
        config = SimpleNamespace(llm_provider='bedrock', kb_manifest_path='/test/manifest',
                                 bedrock_model_id='au.anthropic.claude-haiku-4-5-20251001-v1:0', aws_region='ap-southeast-2', llm_max_tokens=1024)
        telemetry = SimpleNamespace(service_name='rag', environment='test', release_id='test', shutdown=lambda: None)
        app = SimpleNamespace(state=SimpleNamespace())
        async def start():
            async with service.lifespan(app):
                self.assertTrue(app.state.ready)
                self.assertEqual(generator._generate_bedrock('question')[0], 'ok')
                with self.assertRaises(ProviderError):
                    generator._generate_bedrock('second')
        with patch.object(service, 'Telemetry', return_value=telemetry), \
             patch.object(service, 'RAGConfig', return_value=config), \
             patch.object(service, 'RAGPipeline', return_value=pipeline), \
             patch.dict('os.environ', {'RAG_BEDROCK_LEDGER_PATH': str(self.path)}):
            asyncio.run(start())
        self.assertFalse(app.state.ready)

    def test_paid_api_rejects_unpriced_model_or_region(self):
        from rag_prototype import service
        app = SimpleNamespace(state=SimpleNamespace())
        telemetry = SimpleNamespace(shutdown=lambda: None)
        async def start():
            async with service.lifespan(app):
                self.fail('unsupported model/region must not start')
        for field, value in [('bedrock_model_id', 'other-model'), ('aws_region', 'ap-southeast-2'), ('llm_max_tokens', 1025)]:
            config = dict(llm_provider='bedrock', bedrock_model_id=service.BEDROCK_MODEL, aws_region='us-east-1', llm_max_tokens=1024)
            config[field] = value
            with self.subTest(field=field), patch.object(service, 'Telemetry', return_value=telemetry), \
                 patch.object(service, 'RAGConfig', return_value=SimpleNamespace(**config)), \
                 patch.object(service, 'RAGPipeline') as pipeline:
                with self.assertRaises(BudgetError):
                    asyncio.run(start())
                pipeline.assert_not_called()

    def test_sdk_client_does_not_retry_provider(self):
        from rag_prototype.generator import LLMGenerator
        class FakeConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
        client = Mock()
        client.converse.return_value = {'stopReason': 'end_turn', 'output': {'message': {'content': [{'text': 'ok'}]}}, 'usage': {}}
        boto = SimpleNamespace(client=Mock(return_value=client))
        with patch.dict('sys.modules', {'boto3': boto, 'botocore': SimpleNamespace(),
                                       'botocore.config': SimpleNamespace(Config=FakeConfig)}):
            LLMGenerator(provider='bedrock')._generate_bedrock('prompt')
        settings = boto.client.call_args.kwargs['config'].kwargs
        self.assertEqual(settings['retries']['total_max_attempts'], 1)

    def test_storage_failure_blocks_provider_call(self):
        guard = self.init(calls=1)
        generator = SimpleNamespace(max_tokens=10, _generate_bedrock=Mock(return_value=('ok', {})))
        original = generator._generate_bedrock
        attach_guard(generator, guard)
        with patch('rag_prototype.bedrock_budget.sqlite3.connect', side_effect=sqlite3.OperationalError('disk')):
            with self.assertRaises(ProviderError) as raised:
                generator._generate_bedrock('question')
        self.assertEqual(raised.exception.code, 'BUDGET_BLOCKED')
        original.assert_not_called()

    def test_operator_cli_initializes_and_reads_without_reset(self):
        command = [sys.executable, '-m', 'rag_prototype.bedrock_budget']
        initialized = subprocess.run(command + ['--initialize', '--path', str(self.path), '--budget-usd', '1',
                                     '--max-calls', '2'], capture_output=True, text=True, check=False)
        self.assertEqual(initialized.returncode, 0)
        status = subprocess.run(command + ['--status', '--path', str(self.path)], capture_output=True, text=True, check=False)
        self.assertEqual(status.returncode, 0)
        self.assertEqual(json.loads(status.stdout)['budget_microusd'], 1_000_000)
        repeated = subprocess.run(command + ['--initialize', '--path', str(self.path), '--budget-usd', '1',
                                  '--max-calls', '2'], capture_output=True, text=True, check=False)
        self.assertEqual(repeated.returncode, 2)


if __name__ == '__main__':
    unittest.main()
