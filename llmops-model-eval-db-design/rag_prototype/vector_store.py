"""Qdrant: UUID, kiểm tra collection và lọc snapshot của lần ingestion."""
import math
import uuid
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue, MatchAny


class QdrantVectorStore:
    def __init__(self, mode="memory", local_path=None, url="http://localhost:6333",
                 collection_name="bidding_prototype_v2", vector_dim=768, create_if_missing=True, api_key=None):
        self.collection_name = collection_name
        self.vector_dim = vector_dim
        self.snapshot_id = None
        if mode == "memory":
            self.client = QdrantClient(":memory:")
        elif mode == "local":
            self.client = QdrantClient(path=local_path)
        elif mode == "docker":
            self.client = QdrantClient(url=url, api_key=api_key or None, timeout=30)
        else:
            raise ValueError("Chế độ Qdrant không hợp lệ.")
        try:
            if not self.client.collection_exists(collection_name):
                if not create_if_missing:
                    raise ValueError("Collection của snapshot không tồn tại; không tự tạo index rỗng.")
                self.client.create_collection(collection_name,
                    vectors_config=VectorParams(size=vector_dim, distance=Distance.COSINE))
            params = self.client.get_collection(collection_name).config.params.vectors
            if not isinstance(params, VectorParams) or params.size != vector_dim or params.distance != Distance.COSINE:
                raise ValueError("Collection không tương thích dimension/Cosine. Chọn QDRANT_COLLECTION mới.")
        except Exception:
            self.client.close()
            raise

    def _snapshot_filter(self):
        if not self.snapshot_id:
            raise RuntimeError("Cần ingest dữ liệu trước khi truy vấn.")
        return Filter(must=[FieldCondition(key="snapshot_id", match=MatchValue(value=self.snapshot_id))])

    def upsert_chunks(self, chunks, vectors, activate=True):
        if not chunks or len(chunks) != len(vectors):
            raise ValueError("Chunks/vectors phải khác rỗng và cùng số lượng.")
        if len({c.chunk_id for c in chunks}) != len(chunks):
            raise ValueError("Phát hiện chunk_id trùng; dừng trước khi ghi Qdrant.")
        snapshots = {c.snapshot_id for c in chunks}
        if len(snapshots) != 1 or not next(iter(snapshots)):
            raise ValueError("Mỗi lần upsert phải có một snapshot hợp lệ.")
        points = []
        for chunk, vector in zip(chunks, vectors):
            if len(vector) != self.vector_dim or not all(math.isfinite(v) for v in vector):
                raise ValueError("Vector sai chiều hoặc chứa NaN/Infinity.")
            payload = {
                "chunk_id": chunk.chunk_id, "doc_id": chunk.doc_id,
                "snapshot_id": chunk.snapshot_id, "title": chunk.title,
                "so_ky_hieu": chunk.so_ky_hieu, "document_number": chunk.so_ky_hieu,
                "article_number": chunk.article_number, "article_title": chunk.article_title,
                "clause_number": chunk.clause_number, "section": chunk.section,
                "text": chunk.raw_text, "text_raw": chunk.raw_text,
                "span": {"start": chunk.span_start, "end": chunk.span_end},
                "source_metadata": chunk.source_metadata,
            }
            points.append(PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id)),
                                      vector=vector, payload=payload))
        # Chỉ activate snapshot khi tất cả batches ghi thành công.
        self.snapshot_id = None
        for start in range(0, len(points), 64):
            self.client.upsert(self.collection_name, points=points[start:start+64], wait=True)
        if activate:
            self.activate_snapshot(next(iter(snapshots)), len(chunks))

    def activate_snapshot(self, snapshot_id, expected_count, expected_doc_ids=None):
        self.snapshot_id = snapshot_id
        try:
            count = self.client.count(self.collection_name, count_filter=self._snapshot_filter(), exact=True).count
            if count != expected_count or not count:
                raise RuntimeError("Số points trong snapshot không khớp manifest.")
            if expected_doc_ids is not None:
                actual, seen = set(), 0
                offset = None
                while True:
                    points, offset = self.client.scroll(self.collection_name,
                        scroll_filter=self._snapshot_filter(), limit=256, offset=offset,
                        with_payload=["doc_id", "chunk_id"], with_vectors=False)
                    actual.update(p.payload["doc_id"] for p in points)
                    seen += len(points)
                    if offset is None:
                        break
                if actual != set(expected_doc_ids) or seen != expected_count:
                    raise RuntimeError("Doc IDs của snapshot không khớp manifest.")
        except Exception:
            self.snapshot_id = None
            raise

    def search(self, query_vector, top_k=4, document_numbers=None, article_numbers=None):
        scope = self._snapshot_filter()
        if document_numbers:
            scope.must.append(FieldCondition(key="document_number", match=MatchAny(any=document_numbers)))
        if article_numbers:
            scope.must.append(FieldCondition(key="article_number", match=MatchAny(any=article_numbers)))
        result = self.client.query_points(self.collection_name, query=query_vector,
                    query_filter=scope, limit=top_k, with_payload=True)
        return [{"score": float(hit.score), "payload": hit.payload} for hit in result.points]

    def close(self):
        self.client.close()

    def lookup_clause(self, doc_id, article_number, clause_number, limit=2):
        """Chỉ đọc tối đa 32 points cùng snapshot/doc/Điều/khoản, không quét corpus."""
        if not 1 <= limit <= 4:
            raise ValueError("Lookup khoản chỉ nhận limit 1–4")
        scope = self._snapshot_filter()
        for key, value in (("doc_id", doc_id), ("article_number", article_number),
                           ("clause_number", str(clause_number)), ("section", "main")):
            scope.must.append(FieldCondition(key=key, match=MatchValue(value=value)))
        points, offset = self.client.scroll(self.collection_name, scroll_filter=scope, limit=32,
                                            with_payload=True, with_vectors=False)
        points.sort(key=lambda point: point.payload["span"]["start"])
        return [{"score": 0.0, "score_kind": "metadata_lookup", "payload": point.payload,
                 "lookup_truncated": offset is not None or len(points) > limit} for point in points[:limit]]
