"""Luồng prototype trên corpus thực, giới hạn ingestion theo cấu hình."""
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
from .snapshots import recipe, identifier, save_manifest, load_manifest

RETRIEVER_VERSION = "dense-explicit-source-v1"

class RAGPipeline:
    def __init__(self, cfg=None, telemetry=None):
        self.cfg = cfg or RAGConfig()
        self.cfg.validate()
        self.telemetry = telemetry
        self.snapshot_id = None
        self.ingestion_summary = None
        manifest = load_manifest(self.cfg.kb_manifest_path, self.cfg) if self.cfg.kb_manifest_path else None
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
        if manifest:
            self.collection_name = manifest["collection"]
        self.vector_store = QdrantVectorStore(mode=self.cfg.qdrant_mode,
            local_path=self.cfg.qdrant_local_path, url=self.cfg.qdrant_url,
            collection_name=self.collection_name, vector_dim=self.cfg.vector_dim,
            create_if_missing=not bool(manifest), api_key=self.cfg.qdrant_api_key)
        self.generator = LLMGenerator(provider=self.cfg.llm_provider,
            aws_region=self.cfg.aws_region, bedrock_model_id=self.cfg.bedrock_model_id,
            openai_model=self.cfg.openai_model, openai_api_key=self.cfg.openai_api_key,
            ollama_url=self.cfg.ollama_url, ollama_model=self.cfg.ollama_model,
            max_tokens=self.cfg.llm_max_tokens)
        if manifest:
            try:
                self.vector_store.activate_snapshot(manifest["snapshot_id"], manifest["chunks"], manifest["doc_ids"])
                self.snapshot_id = manifest["snapshot_id"]
                self.ingestion_summary = manifest
            except Exception:
                self.close()
                raise

    def build_snapshot(self, manifest_path, doc_limit=None, article_limit=None):
        """Build riêng; không ghi vào collection phục vụ của snapshot khác."""
        if self.cfg.qdrant_mode == "memory":
            raise ValueError("Snapshot bền vững cần Qdrant docker hoặc local.")
        if self.cfg.kb_manifest_path:
            raise ValueError("Không ingest từ serving config; bỏ KB_MANIFEST_PATH khi build.")
        path = Path(manifest_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_suffix(path.suffix + ".lock")
        # Một writer cho mỗi manifest; không tự xóa lock của process khác.
        try:
            handle = lock.open("x", encoding="utf-8")
        except FileExistsError as exc:
            raise ValueError("Manifest đang bị khóa. Kiểm process ingest trước khi xử lý lock cũ.") from exc
        try:
            with handle:
                handle.write("ingestion writer\n")
            d = self.cfg.sample_doc_limit if doc_limit is None else doc_limit
            a = self.cfg.sample_article_limit if article_limit is None else article_limit
            if d < 1 or a < 0:
                raise ValueError("Giới hạn văn bản >=1, Điều >=0.")
            spec = recipe(self.cfg, d, a)
            sid = identifier(spec)
            suffix = "mock" if self.cfg.use_mock_embedding else "bkai"
            collection = f"{self.cfg.collection_name}_{suffix}_{sid}"
            if path.exists():
                existing = json.loads(path.read_text(encoding="utf-8"))
                if existing.get("status") == "ready":
                    existing = load_manifest(path, self.cfg)
                    if existing["recipe"] != spec:
                        raise ValueError("Manifest ready dùng recipe khác; chọn đường dẫn manifest mới.")
                    self._switch_store(collection, create_if_missing=False)
                    self.vector_store.activate_snapshot(sid, existing["chunks"], existing["doc_ids"])
                    self.snapshot_id, self.ingestion_summary = sid, existing
                    return existing
            building = {"schema_version": 1, "status": "building", "recipe": spec,
                        "snapshot_id": sid, "collection": collection}
            save_manifest(path, building)
            self._switch_store(collection)
            try:
                self.ingest_sample(d, a)
                ready = {**self.ingestion_summary, **building, "status": "ready"}
                save_manifest(path, ready)
                self.ingestion_summary = ready
                return ready
            except Exception:
                self.snapshot_id = self.vector_store.snapshot_id = None
                raise
        finally:
            lock.unlink()

    def _switch_store(self, collection, create_if_missing=True):
        self.vector_store.close()
        self.collection_name = collection
        self.vector_store = QdrantVectorStore(mode=self.cfg.qdrant_mode,
            local_path=self.cfg.qdrant_local_path, url=self.cfg.qdrant_url,
            collection_name=collection, vector_dim=self.cfg.vector_dim,
            create_if_missing=create_if_missing, api_key=self.cfg.qdrant_api_key)

    def ingest_sample(self, doc_limit=None, article_limit=None, progress=True):
        if self.cfg.kb_manifest_path:
            raise ValueError("Serving snapshot chỉ đọc; dùng lệnh ingest với manifest mới.")
        d_limit = self.cfg.sample_doc_limit if doc_limit is None else doc_limit
        a_limit = self.cfg.sample_article_limit if article_limit is None else article_limit
        if d_limit < 1 or a_limit < 0:
            raise ValueError("Giới hạn văn bản >=1, Điều >=0.")
        self.snapshot_id = None
        self.vector_store.snapshot_id = None
        path = Path(self.cfg.corpus_path)
        spec = recipe(self.cfg, d_limit, a_limit)
        snapshot = identifier(spec)
        self.chunker.snapshot_id = snapshot
        docs = self.chunker.load_documents_from_corpus(str(path), d_limit)
        if not docs:
            raise ValueError("Corpus không có văn bản hợp lệ.")
        count, max_tokens, chunk_ids = 0, 0, set()
        by_doc = {}
        started = time.perf_counter()
        for doc in docs:
            if progress:
                print(f"[Ingest] {doc['so_ky_hieu']}: {doc['title']} (giới hạn {a_limit or 'toàn bộ'} Điều)", flush=True)
            chunks = self.chunker.split_document_by_articles(doc, a_limit)
            if not chunks:
                raise ValueError("Văn bản không sinh được chunk.")
            covered = bytearray(len(doc["full_text"])) if a_limit == 0 else None
            for c in chunks:
                if c.chunk_id in chunk_ids or c.raw_text != doc["full_text"][c.span_start:c.span_end]:
                    raise ValueError("Chunk ID trùng hoặc span không khớp text gốc.")
                chunk_ids.add(c.chunk_id)
                if covered is not None:
                    covered[c.span_start:c.span_end] = b'1' * (c.span_end-c.span_start)
                max_tokens = max(max_tokens, self.embedder.count_processed_tokens(c.processed_text))
            if covered is not None and any(not covered[i] and not char.isspace() for i, char in enumerate(doc["full_text"])):
                raise ValueError("Chunking làm mất nội dung không trắng của văn bản.")
            # GPU encode vẫn dùng embedding_batch_size; gom tối đa 64 points/lần ghi.
            batch = max(64, self.cfg.embedding_batch_size)
            for start in range(0, len(chunks), batch):
                part = chunks[start:start+batch]
                vectors = self.embedder.embed_documents([c.processed_text for c in part], already_processed=True)
                self.vector_store.upsert_chunks(part, vectors, activate=False)
                count += len(part)
            by_doc[doc["id"]] = len(chunks)
            if progress:
                print(f"[Ingest] hoàn tất {len(by_doc)}/{len(docs)} văn bản; {count} chunks", flush=True)
        self.vector_store.activate_snapshot(snapshot, count, [d["id"] for d in docs])
        self.snapshot_id = snapshot
        self.ingestion_summary = {**spec, "snapshot_id": snapshot, "documents": len(docs),
            "doc_ids": [d["id"] for d in docs], "document_numbers": [d["so_ky_hieu"] for d in docs],
            "chunks": count, "chunks_by_doc": by_doc, "collection": self.collection_name,
            "ingestion_seconds": round(time.perf_counter()-started, 2),
            "max_input_tokens": max_tokens,
            "token_count_mode": "estimated_mock" if self.cfg.use_mock_embedding else "bkai_tokenizer"}
        return count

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
        scope = self._explicit_scope(question)
        try:
            with self._span("rag.query_embedding"):
                vector = self.embedder.embed_query(question)
            with self._span("rag.qdrant_retrieval"):
                contexts = self._deduplicate(self.vector_store.search(vector, self.cfg.candidate_k,
                    scope["document_numbers"], scope["article_numbers"]), self.cfg.top_k)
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
        known_ids = {s["chunk_id"] for s in sources}
        if answer:
            # Chuẩn hóa wrapper khi ID đã có trong nguồn, không sửa/đoán ID lạ.
            answer = re.sub(r"\[chunk_id:\s*([^\[\]\n]+)\]",
                lambda m: f"[{m.group(1).strip()}]" if m.group(1).strip() in known_ids else m.group(0), answer)
        # Chỉ đánh dấu citation khi LLM thực sự nhắc tới ID đã cung cấp.
        citations = [s for s in sources if answer and f"[{s['chunk_id']}]" in answer]
        if result and result["status"] in {"ANSWERED", "INSUFFICIENT_EVIDENCE"}:
            mentioned_ids = set(re.findall(r"\[([^\[\]\n]+:[^\[\]\n]+)\]", answer))
            if (result["status"] == "ANSWERED" and not citations) or mentioned_ids-known_ids:
                error = {"code": "INVALID_CITATION", "message": "LLM thiếu citation ID hợp lệ hoặc nhắc nguồn không được cung cấp.", "stage": "generation"}
                result, answer, citations = None, None, []
        return {"request_id": request_id, "question": question, "answer": answer,
                "status": result["status"] if result else "ERROR", "error": error,
                "retrieved_contexts": contexts, "sources": sources, "citations": citations,
                "snapshot_id": self.snapshot_id, "prompt_version": PROMPT_VERSION,
                "embedding_mode": "mock" if self.cfg.use_mock_embedding else "bkai",
                "model_version": self._model_version(),
                "retriever_version": RETRIEVER_VERSION, "retrieval_scope": scope,
                "latency_ms": round((time.perf_counter()-started)*1000, 2),
                "token_usage": token_usage}

    def _explicit_scope(self, question):
        # Chỉ lọc khi câu hỏi nêu rõ số hiệu; không tự đoán luật/phiên bản hiện hành.
        text = re.sub(r"\s+", "", question).casefold()
        known = (self.ingestion_summary or {}).get("document_numbers", [])
        numbers = [n for n in known if re.sub(r"\s+", "", n).casefold() in text]
        # Số hiệu chưa có trong KB vẫn giới hạn truy vấn vào nguồn đó: trả thiếu căn cứ,
        # không thay bằng văn bản khác. Không lọc Điều riêng khi chưa xác định số hiệu.
        mentions = re.findall(r"\b\d+/\d{4}/[\wĐđ-]+", question)
        for mention in mentions:
            if not any(mention.casefold() == n.casefold() for n in numbers):
                numbers.append(mention)
        articles = [f"Điều {n.lower()}" for n in re.findall(r"(?i)\bđiều\s+(\d+[a-z]?)\b", question)] if numbers else []
        return {"document_numbers": list(dict.fromkeys(numbers)), "article_numbers": list(dict.fromkeys(articles))}

    def _span(self, name, attributes=None):
        if self.telemetry:
            return self.telemetry.span(name, attributes)
        return nullcontext()

    @staticmethod
    def _build_sources(contexts):
        source_keys = ("chunk_id", "doc_id", "snapshot_id", "title", "document_number", "article_number", "clause_number", "span", "source_metadata")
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
