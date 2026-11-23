"""Guard cấu hình công khai dev, không thay secret scanning."""
from pathlib import Path
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT/'gitops/environments/dev/.env.config'
ALLOWED = {'ENVIRONMENT', 'LLM_PROVIDER', 'QDRANT_MODE', 'QDRANT_URL', 'KB_MANIFEST_PATH',
           'EMBEDDING_CACHE_PATH', 'EMBEDDING_DEVICE', 'EMBEDDING_BATCH_SIZE',
           'USE_MOCK_EMBEDDING', 'USE_PYVI', 'RAG_TRAFFIC_CLASS'}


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
        url = urlsplit(values['QDRANT_URL'])
        self.assertIsNone(url.username, 'Không đưa credential vào QDRANT_URL')
        self.assertIsNone(url.password, 'Không đưa credential vào QDRANT_URL')


if __name__ == '__main__': unittest.main()
