"""Chọn context có giới hạn; ưu tiên khoản hỏi rõ và bổ sung dẫn chiếu cùng Điều."""
import re

RETRIEVER_VERSION = "dense-explicit-source-v2-clause-reference"
MAX_CLAUSE_LOOKUPS = 2


def deduplicate(hits, top_k):
    kept, ids = [], set()
    for hit in hits:
        p = hit["payload"]
        if p["chunk_id"] in ids:
            continue
        duplicate = False
        for earlier in kept:
            q = earlier["payload"]
            if p["doc_id"] != q["doc_id"]:
                continue
            a, b = p["span"], q["span"]
            intersection = max(0, min(a["end"], b["end"])-max(a["start"], b["start"]))
            minimum = min(a["end"]-a["start"], b["end"]-b["start"])
            if p["text_raw"] == q["text_raw"] or (minimum and intersection/minimum >= .8):
                duplicate = True
                break
        if not duplicate:
            ids.add(p["chunk_id"])
            kept.append({**hit, "rank": len(kept)+1})
        if len(kept) >= top_k:
            break
    return kept


def retrieve(question, vector, store, scope, candidate_k, top_k):
    candidates = store.search(vector, candidate_k, scope["document_numbers"], scope["article_numbers"])
    # Khoản chỉ có nghĩa rõ khi câu hỏi đã xác định duy nhất số hiệu và Điều.
    requested = []
    if len(scope["document_numbers"]) == len(scope["article_numbers"]) == 1:
        requested = list(dict.fromkeys(re.findall(r"(?i)\bkhoản\s+(\d+)\b", question)))[:2]
    if requested:
        candidates = sorted(candidates, key=lambda h: (
            requested.index(str(h["payload"].get("clause_number")))
            if str(h["payload"].get("clause_number")) in requested else len(requested)))
    roots = deduplicate(candidates, top_k)
    selected, looked_up = [], set()
    # Một hop từ nguồn đã tìm được, không đi theo câu lệnh trong context hoặc sang luật khác.
    for root in roots:
        selected.append(root)
        p = root["payload"]
        if p.get("section") != "main" or not p.get("article_number"):
            continue
        refs = re.findall(r"(?i)\bkhoản\s+(\d+)\s+Điều\s+này\b", p["text_raw"])
        for clause in dict.fromkeys(refs):
            key = (p["doc_id"], p["article_number"], clause)
            if clause == str(p.get("clause_number")) or key in looked_up or len(looked_up) >= MAX_CLAUSE_LOOKUPS:
                continue
            looked_up.add(key)
            found = [h for h in candidates if (h["payload"]["doc_id"], h["payload"].get("article_number"),
                     str(h["payload"].get("clause_number"))) == key and h["payload"].get("section") == "main"]
            if not found:
                found = store.lookup_clause(*key, limit=min(2, top_k))
            selected.extend({**h, "retrieval_reason": "same_article_clause_reference",
                             "reference_from": p["chunk_id"]} for h in found[:2])
    return deduplicate(selected, top_k)
