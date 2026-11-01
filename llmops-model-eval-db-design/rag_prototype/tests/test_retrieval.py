"""Hồi quy dẫn chiếu: giữ đúng nguồn/snapshot và không tăng context budget."""
from unittest.mock import Mock
from rag_prototype.retrieval import retrieve
from rag_prototype.vector_store import QdrantVectorStore
from rag_prototype.chunker import LegalChunk


def hit(clause, text=None, doc="d", article="Điều 6"):
    text = text or f"Nguồn khoản {clause}"
    start = int(clause)*100
    return {"score": 1/int(clause), "payload": {"chunk_id": f"{doc}:s:{clause}", "doc_id": doc,
        "article_number": article, "clause_number": clause, "section": "main", "text_raw": text,
        "span": {"start": start, "end": start+len(text)}}}


SCOPE = {"document_numbers": ["22/2023/QH15"], "article_numbers": ["Điều 6"]}


def test_question_clause_priority_and_reference_keep_top_k():
    store = Mock()
    store.search.return_value = [hit("5"), hit("2", "Theo điểm d khoản 1 Điều này"), hit("4"), hit("3"), hit("1", "Ngoại lệ")]
    result = retrieve("Khoản 2 Điều 6", [], store, SCOPE, 8, 4)
    assert [h["payload"]["clause_number"] for h in result][:2] == ["2", "1"]
    assert len(result) == 4
    assert len({h["payload"]["chunk_id"] for h in result}) == 4
    store.lookup_clause.assert_not_called()


def test_reference_missing_in_dense_candidates_uses_same_doc_article_once():
    store = Mock()
    store.search.return_value = [hit("2", "Điểm d khoản 1 Điều này"), hit("3")]
    store.lookup_clause.return_value = [hit("1", "Tham chiếu khoản 3 Điều này")]
    result = retrieve("Điều 6", [], store, SCOPE, 8, 3)
    store.lookup_clause.assert_called_once_with("d", "Điều 6", "1", limit=2)
    assert result[1]["retrieval_reason"] == "same_article_clause_reference"
    assert len(result) <= 3


def test_supplementary_and_external_article_reference_not_followed():
    store = Mock()
    supplementary = hit("2", "khoản 1 Điều này")
    supplementary["payload"]["section"] = "supplementary"
    store.search.return_value = [supplementary, hit("3", "khoản 1 Điều 9 Luật khác")]
    retrieve("Hỏi", [], store, SCOPE, 8, 4)
    store.lookup_clause.assert_not_called()


def test_metadata_lookup_filters_snapshot_doc_article_clause_section():
    store = QdrantVectorStore(vector_dim=2)
    try:
        chunks = []
        for i, (doc, article, clause, section) in enumerate([
            ("d", "Điều 6", "1", "main"), ("other", "Điều 6", "1", "main"),
            ("d", "Điều 9", "1", "main"), ("d", "Điều 6", "2", "main"),
            ("d", "Điều 6", "1", "supplementary")]):
            chunks.append(LegalChunk(f"s:{i}", doc, "TEST", "T", article, "T", "Nguồn", "Nguồn",
                                     clause_number=clause, span_start=i*10, span_end=i*10+5,
                                     snapshot_id="s", section=section))
        store.upsert_chunks(chunks, [[1., 0.]]*len(chunks))
        result = store.lookup_clause("d", "Điều 6", "1")
        assert [h["payload"]["chunk_id"] for h in result] == ["s:0"]
        store.snapshot_id = "other-snapshot"
        assert store.lookup_clause("d", "Điều 6", "1") == []
    finally:
        store.close()
