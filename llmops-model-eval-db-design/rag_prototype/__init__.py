"""
Package RAG Prototype - Giai đoạn 2 (Đồ án NT548)
"""
from importlib import import_module

# Runner CI chỉ cần thư viện chuẩn + Docker; không tải dependencies RAG ở máy điều phối.
_EXPORTS = {"RAGConfig": "config", "config": "config", "LegalChunker": "chunker", "LegalChunk": "chunker",
            "EmbeddingManager": "embeddings", "QdrantVectorStore": "vector_store",
            "LLMGenerator": "generator", "RAGPipeline": "pipeline"}


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    value = getattr(import_module("." + _EXPORTS[name], __name__), name)
    globals()[name] = value
    return value

__all__ = [
    "RAGConfig",
    "config",
    "LegalChunker",
    "LegalChunk",
    "EmbeddingManager",
    "QdrantVectorStore",
    "LLMGenerator",
    "RAGPipeline",
]
