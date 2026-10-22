"""Luồng prototype trên corpus thực, giới hạn ingestion theo cấu hình."""
import hashlib
import json
import re
import time
import uuid
from contextlib import nullcontext
from pathlib import Path
from .config import RAGConfig
from .chunker import LegalChunker
from .embeddings import EmbeddingManager
from .vector_store import QdrantVectorStore
from .generator import LLMGenerator, PROMPT_VERSION, ProviderError


class RAGPipeline:
    def __init__(self, cfg=None, telemetry=None):
        self.cfg = cfg or RAGConfig()
        self.cfg.validate()
        self.telemetry = telemetry
        self.snapshot_id = None
        self.ingestion_summary = None
        self.embedder = EmbeddingManager(
            model_name=self.cfg.embedding_model_name, use_pyvi=self.cfg.use_pyvi,
            use_mock=self.cfg.use_mock_embedding, vector_dim=self.cfg.vector_dim,
            revision=self.cfg.embedding_revision, device=self.cfg.embedding_device,
            cache_path=self.cfg.embedding_cache_path, batch_size=self.cfg.embedding_batch_size,
            max_tokens=self.cfg.chunk_max_tokens)
        self.chunker = LegalChunker(max_tokens=self.cfg.chunk_max_tokens,
            overlap_tokens=self.cfg.chunk_overlap_tokens, preprocess=self.embedder.preprocess,
            token_counter=self.embedder.count_processed_tokens)
        suffix = "mock" if self.cfg.use_mock_embedding else "bkai"
        self.collection_name = f"{self.cfg.collection_name}_{suffix}"
        self.vector_store = QdrantVectorStore(mode=self.cfg.qdrant_mode,
            local_path=self.cfg.qdrant_local_path, url=self.cfg.qdrant_url,
            collection_name=self.collection_name, vector_dim=self.cfg.vector_dim)
        self.generator = LLMGenerator(provider=self.cfg.llm_provider,
            aws_region=self.cfg.aws_region, bedrock_model_id=self.cfg.bedrock_model_id,
            openai_model=self.cfg.openai_model, openai_api_key=self.cfg.openai_api_key,
            ollama_url=self.cfg.ollama_url, ollama_model=self.cfg.ollama_model,
            max_tokens=self.cfg.llm_max_tokens)

    def ingest_sample(self, doc_limit=None, article_limit=None, progress=True):
        d_limit = self.cfg.sample_doc_limit if doc_limit is None else doc_limit
        a_limit = self.cfg.sample_article_limit if article_limit is None else article_limit
        if d_limit < 1 or a_limit < 0:
            raise ValueError("Giới hạn văn bản >=1, Điều >=0.")
        self.snapshot_id = None
        self.vector_store.snapshot_id = None
        path = Path(self.cfg.corpus_path)
        corpus_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        spec = {"corpus_hash": corpus_hash, "doc_limit": d_limit, "article_limit": a_limit,
                "chunker_version": "legal-spans-v3", "max_tokens": self.cfg.chunk_max_tokens,
                "overlap_tokens": self.cfg.chunk_overlap_tokens, "pyvi": self.cfg.use_pyvi,
                "embedding": "mock-v2" if self.cfg.use_mock_embedding else self.cfg.embedding_model_name,
                "revision": None if self.cfg.use_mock_embedding else self.cfg.embedding_revision}
        snapshot = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:20]
        self.chunker.snapshot_id = snapshot
        docs = self.chunker.load_documents_from_corpus(str(path), d_limit)
        if not docs:
            raise ValueError("Corpus không có văn bản hợp lệ.")
        chunks = []
        for doc in docs:
            if progress:
                print(f"[Ingest] {doc['so_ky_hieu']}: {doc['title']} (giới hạn {a_limit or 'toàn bộ'} Điều)", flush=True)
            chunks.extend(self.chunker.split_document_by_articles(doc, a_limit))
        vectors = self.embedder.embed_documents([c.processed_text for c in chunks], already_processed=True)
        self.vector_store.upsert_chunks(chunks, vectors)
        self.snapshot_id = snapshot
        self.ingestion_summary = {**spec, "snapshot_id": snapshot, "documents": len(docs),
            "doc_ids": [d["id"] for d in docs], "document_numbers": [d["so_ky_hieu"] for d in docs],
            "chunks": len(chunks), "collection": self.collection_name, "embedding_dim": self.cfg.vector_dim,
            "max_input_tokens": max(self.embedder.count_processed_tokens(c.processed_text) for c in chunks),
            "token_count_mode": "estimated_mock" if self.cfg.use_mock_embedding else "bkai_tokenizer"}
        return len(chunks)

    @staticmethod
    def _deduplicate(hits, top_k):
        kept = []
        for hit in hits:
            p = hit["payload"]
            duplicate = False
            for earlier in kept:
                q = earlier["payload"]
                if p["doc_id"] != q["doc_id"]:
                    continue
                a, b = p["span"], q["span"]
                intersection = max(0, min(a["end"], b["end"])-max(a["start"], b["start"]))
                minimum = min(a["end"]-a["start"], b["end"]-b["start"])
                if p["text_raw"] == q["text_raw"] or (minimum and intersection/minimum >= 0.8):
                    duplicate = True
                    break
            if not duplicate:
                hit["rank"] = len(kept)+1
                kept.append(hit)
            if len(kept) >= top_k:
                break
        return kept

    def query(self, question):
        if self.telemetry:
            return self.telemetry.run_query(self, question)
        self._validate_query(question)
        return self._query(question)

    def _validate_query(self, question):
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Câu hỏi không được rỗng.")
        if not self.snapshot_id:
            raise RuntimeError("Cần ingest_sample trước khi query.")

    def _query(self, question):
        started = time.perf_counter()
        contexts, result, error = [], None, None
        request_id = str(uuid.uuid4())
        try:
            with self._span("rag.query_embedding"):
                vector = self.embedder.embed_query(question)
            with self._span("rag.qdrant_retrieval"):
                contexts = self._deduplicate(self.vector_store.search(vector, self.cfg.candidate_k), self.cfg.top_k)
            with self._span("rag.context_construction"):
                sources = self._build_sources(contexts)
            with self._span("rag.llm_generation", {
                    "llm.provider": self.cfg.llm_provider,
                    "llm.model": self._model_version()}):
                result = self.generator.generate_result(question, contexts)
        except ProviderError as exc:
            error = {"code": exc.code, "message": str(exc), "stage": "generation"}
        except Exception as exc:
            error = {"code": type(exc).__name__, "message": "Truy vấn thất bại; kiểm tra Qdrant và ngân sách token câu hỏi.", "stage": "retrieval"}
        if not result:
            sources = self._build_sources(contexts)
        answer = result["answer"] if result else None
        token_usage = result["token_usage"] if result else None
        # Chỉ đánh dấu citation khi LLM thực sự nhắc tới ID đã cung cấp.
        citations = [s for s in sources if answer and f"[{s['chunk_id']}]" in answer]
        if result and result["status"] == "ANSWERED":
            known_ids = {s["chunk_id"] for s in sources}
            mentioned_ids = set(re.findall(r"\[([^\[\]\n]+:[^\[\]\n]+)\]", answer))
            if not citations or mentioned_ids-known_ids:
                error = {"code": "INVALID_CITATION", "message": "LLM thiếu citation ID hợp lệ hoặc nhắc nguồn không được cung cấp.", "stage": "generation"}
                result, answer, citations = None, None, []
        return {"request_id": request_id, "question": question, "answer": answer,
                "status": result["status"] if result else "ERROR", "error": error,
                "retrieved_contexts": contexts, "sources": sources, "citations": citations,
                "snapshot_id": self.snapshot_id, "prompt_version": PROMPT_VERSION,
                "embedding_mode": "mock" if self.cfg.use_mock_embedding else "bkai",
                "model_version": self._model_version(),
                "latency_ms": round((time.perf_counter()-started)*1000, 2),
                "token_usage": token_usage}

    def _span(self, name, attributes=None):
        if self.telemetry:
            return self.telemetry.span(name, attributes)
        return nullcontext()

    @staticmethod
    def _build_sources(contexts):
        source_keys = ("chunk_id", "doc_id", "snapshot_id", "title", "document_number", "article_number", "clause_number", "span")
        return [{key: hit["payload"].get(key) for key in source_keys} for hit in contexts]

    def _model_version(self):
        if self.cfg.llm_provider == "bedrock":
            return self.cfg.bedrock_model_id
        if self.cfg.llm_provider == "openai":
            return self.cfg.openai_model
        if self.cfg.llm_provider == "ollama":
            return self.cfg.ollama_model
        return "mock"

    def close(self):
        self.vector_store.close()
