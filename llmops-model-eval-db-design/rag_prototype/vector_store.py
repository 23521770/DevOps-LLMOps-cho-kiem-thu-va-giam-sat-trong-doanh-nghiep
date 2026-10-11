"""Qdrant: UUID, kiểm tra collection và lọc snapshot của lần ingestion."""
import math
import uuid
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue


class QdrantVectorStore:
    def __init__(self, mode="memory", local_path=None, url="http://localhost:6333",
                 collection_name="bidding_prototype_v2", vector_dim=768):
        self.collection_name = collection_name
        self.vector_dim = vector_dim
        self.snapshot_id = None
        if mode == "memory":
            self.client = QdrantClient(":memory:")
        elif mode == "local":
            self.client = QdrantClient(path=local_path)
        elif mode == "docker":
            self.client = QdrantClient(url=url, timeout=30)
        else:
            raise ValueError("Chế độ Qdrant không hợp lệ.")
        try:
            if not self.client.collection_exists(collection_name):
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

    def upsert_chunks(self, chunks, vectors):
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
            }
            points.append(PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id)),
                                      vector=vector, payload=payload))
        # Chỉ activate snapshot khi tất cả batches ghi thành công.
        self.snapshot_id = None
        for start in range(0, len(points), 64):
            self.client.upsert(self.collection_name, points=points[start:start+64], wait=True)
        self.snapshot_id = next(iter(snapshots))
        count = self.client.count(self.collection_name, count_filter=self._snapshot_filter(), exact=True).count
        if count != len(chunks):
            self.snapshot_id = None
            raise RuntimeError("Số points trong snapshot không khớp số chunks đã nạp.")
        print(f"[Qdrant] Đã lưu và xác nhận {count} chunks, snapshot={self.snapshot_id}.")

    def search(self, query_vector, top_k=4):
        result = self.client.query_points(self.collection_name, query=query_vector,
                    query_filter=self._snapshot_filter(), limit=top_k, with_payload=True)
        return [{"score": float(hit.score), "payload": hit.payload} for hit in result.points]

    def close(self):
        self.client.close()
