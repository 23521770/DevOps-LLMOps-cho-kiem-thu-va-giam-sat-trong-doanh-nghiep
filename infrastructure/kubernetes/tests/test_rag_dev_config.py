"""Guard cấu hình công khai dev, không thay secret scanning."""
from pathlib import Path
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT/'gitops/environments/dev/.env.config'
ALLOWED = {'ENVIRONMENT', 'RELEASE_ID', 'LLM_PROVIDER', 'LLM_MAX_TOKENS', 'AWS_REGION',
           'BEDROCK_MODEL_ID', 'CORPUS_PATH', 'QDRANT_MODE', 'QDRANT_URL', 'QDRANT_COLLECTION', 'KB_MANIFEST_PATH',
           'EMBEDDING_CACHE_PATH', 'EMBEDDING_DEVICE', 'EMBEDDING_BATCH_SIZE',
           'EMBEDDING_REVISION', 'USE_MOCK_EMBEDDING', 'USE_PYVI', 'RAG_TRAFFIC_CLASS',
           'OTEL_SERVICE_NAME', 'OTEL_EXPORTER_OTLP_TRACES_ENDPOINT', 'OTEL_TRACES_SAMPLER_ARG',
           'RAG_LATENCY_TARGET_SECONDS', 'LLM_PRICING_USD_PER_1M_TOKENS_JSON'}


class RagDevConfigTests(unittest.TestCase):
    def test_only_public_keys_and_mock_provider(self):
        values = {}
        for raw in CONFIG.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            self.assertIn('=', line)
            name, value = line.split('=', 1)
            self.assertNotIn(name, values, 'Không khai báo trùng tên biến')
            self.assertIn(name, ALLOWED, f'Biến chưa được phân loại công khai: {name}')
            self.assertTrue(value, f'Giá trị rỗng: {name}')
            self.assertNotRegex(value, r'AKIA[A-Z0-9]{16}')
            values[name] = value
        self.assertEqual(set(values), ALLOWED)
        self.assertEqual(values['LLM_PROVIDER'], 'mock', 'Bedrock cần review/chi phí riêng')
        self.assertEqual(values['QDRANT_MODE'], 'docker')
        self.assertEqual(values['QDRANT_URL'], 'http://qdrant:6333')
        self.assertEqual(values['OTEL_TRACES_SAMPLER_ARG'], '0')
        for key in ('QDRANT_URL', 'OTEL_EXPORTER_OTLP_TRACES_ENDPOINT'):
            url = urlsplit(values[key])
            self.assertIsNone(url.username, f'Không đưa credential vào {key}')
            self.assertIsNone(url.password, f'Không đưa credential vào {key}')
            self.assertNotIn(url.hostname, ('localhost', '127.0.0.1', '::1'))


if __name__ == '__main__': unittest.main()
