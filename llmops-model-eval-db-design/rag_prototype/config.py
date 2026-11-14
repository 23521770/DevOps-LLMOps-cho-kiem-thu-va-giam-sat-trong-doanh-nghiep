"""Cấu hình prototype. CLI > môi trường > rag_prototype/.env > mặc định."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
load_dotenv(BASE_DIR / ".env", override=False, encoding="utf-8")
BKAI_REVISION = "84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0"
BEDROCK_MODEL = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


def env(name, default):
    return field(default_factory=lambda: os.getenv(name, default))


def env_int(name, default):
    return field(default_factory=lambda: int(os.getenv(name, str(default))))


def env_bool(name, default):
    def read():
        value = os.getenv(name, str(default)).lower()
        if value not in {"true", "false"}:
            raise ValueError(f"{name} phải là true hoặc false.")
        return value == "true"
    return field(default_factory=read)


@dataclass
class RAGConfig:
    corpus_path: str = env("CORPUS_PATH", str(PROJECT_DIR / "datasets_raw/bidding_knowledge_corpus.jsonl"))
    sample_doc_limit: int = env_int("SAMPLE_DOC_LIMIT", 1)
    sample_article_limit: int = env_int("SAMPLE_ARTICLE_LIMIT", 10)
    qdrant_mode: str = env("QDRANT_MODE", "memory")
    qdrant_local_path: str = env("QDRANT_LOCAL_PATH", str(BASE_DIR / "qdrant_storage"))
    qdrant_url: str = env("QDRANT_URL", "http://127.0.0.1:6333")
    qdrant_api_key: str = field(default_factory=lambda: os.getenv("QDRANT_API_KEY", ""), repr=False)
    collection_name: str = env("QDRANT_COLLECTION", "bidding_prototype_v2")
    vector_dim: int = 768
    embedding_model_name: str = "bkai-foundation-models/vietnamese-bi-encoder"
    embedding_revision: str = env("EMBEDDING_REVISION", BKAI_REVISION)
    embedding_device: str = env("EMBEDDING_DEVICE", "cpu")
    embedding_cache_path: str = env("EMBEDDING_CACHE_PATH", str(PROJECT_DIR / ".hf-cache"))
    embedding_batch_size: int = env_int("EMBEDDING_BATCH_SIZE", 8)
    kb_manifest_path: str = env("KB_MANIFEST_PATH", "")
    use_pyvi: bool = env_bool("USE_PYVI", True)
    use_mock_embedding: bool = env_bool("USE_MOCK_EMBEDDING", False)
    chunk_max_tokens: int = 224
    chunk_overlap_tokens: int = 32
    candidate_k: int = env_int("CANDIDATE_K", 8)
    top_k: int = env_int("TOP_K", 4)
    llm_provider: str = env("LLM_PROVIDER", "mock")
    aws_region: str = env("AWS_REGION", "us-east-1")
    bedrock_model_id: str = env("BEDROCK_MODEL_ID", BEDROCK_MODEL)
    llm_max_tokens: int = env_int("LLM_MAX_TOKENS", 1024)
    openai_api_key: str = env("OPENAI_API_KEY", "")
    openai_model: str = env("OPENAI_MODEL", "gpt-4o-mini")
    ollama_url: str = env("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = env("OLLAMA_MODEL", "qwen2.5:7b")

    def __post_init__(self):
        for name in ("corpus_path", "qdrant_local_path", "embedding_cache_path"):
            path = Path(getattr(self, name))
            setattr(self, name, str(path if path.is_absolute() else BASE_DIR / path))
        if self.kb_manifest_path:
            path = Path(self.kb_manifest_path)
            self.kb_manifest_path = str(path if path.is_absolute() else BASE_DIR / path)

    def validate(self):
        if self.qdrant_mode not in {"memory", "local", "docker"}:
            raise ValueError("QDRANT_MODE phải là memory, local hoặc docker.")
        if self.llm_provider not in {"mock", "bedrock", "openai", "ollama"}:
            raise ValueError("LLM_PROVIDER không hợp lệ.")
        if self.sample_doc_limit < 1 or self.sample_article_limit < 0:
            raise ValueError("Giới hạn văn bản phải >=1, giới hạn Điều >=0 (0 = toàn bộ).")
        if not 0 <= self.chunk_overlap_tokens < self.chunk_max_tokens <= 224:
            raise ValueError("Chunk phải <=224 tokens và overlap nhỏ hơn chunk.")
        if not 1 <= self.top_k <= self.candidate_k or self.embedding_batch_size < 1:
            raise ValueError("Cần candidate_k >= top_k >=1 và batch size >=1.")
        if self.llm_max_tokens < 1:
            raise ValueError("LLM_MAX_TOKENS phải >=1.")


config = RAGConfig()
