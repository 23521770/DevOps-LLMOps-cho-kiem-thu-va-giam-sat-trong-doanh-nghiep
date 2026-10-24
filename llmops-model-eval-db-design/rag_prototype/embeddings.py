"""BKAI thật hoặc mock được chọn tường minh; không tự fallback khi lỗi."""
import hashlib
import math
import re
from functools import lru_cache


class EmbeddingManager:
    def __init__(self, model_name="bkai-foundation-models/vietnamese-bi-encoder",
                 use_pyvi=True, use_mock=False, vector_dim=768, revision=None,
                 device="cpu", cache_path=None, batch_size=8, max_tokens=224):
        self.model_name = model_name
        self.use_pyvi = use_pyvi
        self.use_mock = use_mock
        self.vector_dim = vector_dim
        self.revision = revision
        self.batch_size = batch_size
        self.max_tokens = max_tokens
        self._model = None
        self._tokenizer = None
        self._segmenter = None
        if use_pyvi:
            from pyvi import ViTokenizer
            self._segmenter = ViTokenizer.tokenize
        if not use_mock:
            # Fast-test không tải/import torch và transformers.
            from sentence_transformers import SentenceTransformer
            print(f"[BKAI] Tải model revision={revision}, device={device}...", flush=True)
            self._model = SentenceTransformer(model_name, revision=revision,
                                              device=device, cache_folder=cache_path)
            self._tokenizer = self._model.tokenizer
            if self._model.get_embedding_dimension() != vector_dim:
                raise ValueError("Chiều embedding không khớp Qdrant.")
            if max_tokens > self._model.max_seq_length:
                raise ValueError("Ngân sách chunk vượt giới hạn model.")
            print("[BKAI] Model thật đã sẵn sàng.", flush=True)

    @lru_cache(maxsize=4096)
    def preprocess(self, text):
        return self._segmenter(text) if self._segmenter else text

    @lru_cache(maxsize=4096)
    def count_processed_tokens(self, text, add_special_tokens=True):
        if self.use_mock:
            # Ước lượng cho smoke test, không dùng xác nhận trần BKAI.
            return len(re.findall(r"\S+", text)) + (2 if add_special_tokens else 0)
        return len(self._tokenizer.encode(text, add_special_tokens=add_special_tokens,
                                          truncation=False, verbose=False))

    def _generate_deterministic_vector(self, text):
        vec = [0.0] * self.vector_dim
        for tok in re.findall(r"\w+", text.lower()):
            # md5 chỉ để băm token vào vị trí vector mock, không dùng cho bảo mật.
            digest = hashlib.md5(tok.encode("utf-8"), usedforsecurity=False).digest()
            idx = int.from_bytes(digest[:4], "big") % self.vector_dim
            vec[idx] += 1.0
        norm = math.sqrt(sum(x*x for x in vec))
        if norm:
            return [x/norm for x in vec]
        vec[0] = 1.0
        return vec

    def embed_documents(self, texts, already_processed=False):
        processed = list(texts) if already_processed else [self.preprocess(t) for t in texts]
        if not processed:
            return []
        if any(self.count_processed_tokens(t) > self.max_tokens for t in processed):
            raise ValueError("Input embedding vượt ngân sách token; không truncate âm thầm.")
        if self.use_mock:
            return [self._generate_deterministic_vector(t) for t in processed]
        return self._model.encode(processed, batch_size=self.batch_size,
                                  show_progress_bar=True, normalize_embeddings=True).tolist()

    def embed_query(self, query):
        return self.embed_documents([query])[0]
