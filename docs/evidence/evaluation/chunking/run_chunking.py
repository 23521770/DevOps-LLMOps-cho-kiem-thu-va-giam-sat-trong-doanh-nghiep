import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

import numpy as np

from rag_prototype.chunker import LegalChunker
from rag_prototype.embeddings import EmbeddingManager

parser = argparse.ArgumentParser()
parser.add_argument("--corpus", required=True)
parser.add_argument("--report", required=True)
parser.add_argument("--cache", required=True)
parser.add_argument("--out", required=True)
args = parser.parse_args()

out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)

# Tận dụng 5 câu hỏi và citation từ thực nghiệm Top-K cũ.
report = json.loads(Path(args.report).read_text())
cases = report["cases"]

assert len(cases) == 5
assert all(c["result"]["status"] == "ANSWERED" for c in cases)

doc_ids = {
    citation["doc_id"]
    for case in cases
    for citation in case["result"]["citations"]
}

docs = {}

with open(args.corpus, encoding="utf-8") as f:
    for line in f:
        doc = json.loads(line)
        if doc["id"] in doc_ids:
            docs[doc["id"]] = doc

assert set(docs) == doc_ids

# Kiểm tra citation cũ khớp chính xác văn bản corpus.
references = {}
selected = {}

for case in cases:
    result = case["result"]
    hits = {
        h["payload"]["chunk_id"]: h["payload"]
        for h in result["retrieved_contexts"]
    }

    refs = []

    for citation in result["citations"]:
        doc_id = citation["doc_id"]
        raw = docs[doc_id]["full_text"]
        evidence = hits[citation["chunk_id"]]["text_raw"]

        lo = citation["span"]["start"]
        hi = citation["span"]["end"]

        if raw[lo:hi] != evidence:
            lo = raw.find(evidence)
            assert lo >= 0, "Citation không khớp corpus"
            assert raw.find(evidence, lo + 1) == -1
            hi = lo + len(evidence)

        refs.append((doc_id, lo, hi))

        matches = list(LegalChunker.ARTICLE.finditer(raw))

        for i, match in enumerate(matches):
            end = (
                matches[i + 1].start()
                if i + 1 < len(matches)
                else len(raw)
            )

            if match.start() <= lo < end:
                # Lấy điều được trích dẫn và các điều lân cận.
                for j in range(
                    max(0, i - 2),
                    min(len(matches), i + 3)
                ):
                    start = matches[j].start()
                    stop = (
                        matches[j + 1].start()
                        if j + 1 < len(matches)
                        else len(raw)
                    )

                    selected[(doc_id, start, stop)] = True

                break

    assert refs
    references[case["id"]] = refs

assert selected

print("CASES:", len(cases), flush=True)
print("DOCUMENTS:", len(docs), flush=True)
print("SAMPLED_ARTICLES:", len(selected), flush=True)

# Dùng BKAI thật từ cache local, không gọi Claude.
embedding = EmbeddingManager(
    model_name="bkai-foundation-models/vietnamese-bi-encoder",
    revision="84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0",
    use_pyvi=True,
    use_mock=False,
    device="cpu",
    cache_path=args.cache,
    max_tokens=224,
    batch_size=8
)

questions = [c["result"]["question"] for c in cases]

start = time.perf_counter()

query_vectors = np.asarray(
    embedding.embed_documents(questions)
)

query_embedding_seconds = time.perf_counter() - start

summary = []
details = []

def coverage(ref, chunks):
    doc_id, lo, hi = ref
    intervals = []

    for c in chunks:
        if c["doc_id"] != doc_id:
            continue

        a = max(lo, c["start"])
        b = min(hi, c["end"])

        if a < b:
            intervals.append((a, b))

    covered = 0
    cursor = lo

    for a, b in sorted(intervals):
        covered += max(0, b - max(a, cursor))
        cursor = max(cursor, b)

    return covered / (hi - lo)

# Chỉ thay đổi max_tokens.
# Overlap, dữ liệu, embedding và Top-K đều giữ nguyên.
for size in [128, 192, 224]:

    print(f"\n===== CHUNK_SIZE={size} =====", flush=True)

    embedding.preprocess.cache_clear()
    embedding.count_processed_tokens.cache_clear()

    chunker = LegalChunker(
        max_tokens=size,
        overlap_tokens=32,
        preprocess=embedding.preprocess,
        token_counter=embedding.count_processed_tokens,
        snapshot_id=f"offline-{size}"
    )

    chunks = []

    start = time.perf_counter()

    for doc_id, lo, hi in sorted(selected):

        sample = dict(docs[doc_id])
        sample["full_text"] = sample["full_text"][lo:hi]

        for c in chunker.split_document_by_articles(sample):

            assert c.raw_text == docs[doc_id]["full_text"][
                lo + c.span_start:lo + c.span_end
            ]

            chunks.append({
                "doc_id": doc_id,
                "start": lo + c.span_start,
                "end": lo + c.span_end,
                "text": c.processed_text,
                "tokens": embedding.count_processed_tokens(
                    c.processed_text
                )
            })

    chunking_seconds = time.perf_counter() - start

    assert chunks
    assert max(c["tokens"] for c in chunks) <= size

    start = time.perf_counter()

    vectors = np.asarray(
        embedding.embed_documents(
            [c["text"] for c in chunks],
            already_processed=True
        )
    )

    indexing_seconds = time.perf_counter() - start

    hit_rates = []
    coverages = []
    full_coverages = []
    context_tokens = []
    search_times = []

    # Dense retrieval offline trong RAM, không ghi vào Qdrant.
    for i, case in enumerate(cases):

        start = time.perf_counter()

        scores = vectors @ query_vectors[i]

        indices = np.argsort(
            -scores,
            kind="stable"
        )[:4]

        retrieved = [chunks[j] for j in indices]

        search_ms = (time.perf_counter() - start) * 1000

        refs = references[case["id"]]

        cov = float(np.mean([
            coverage(ref, retrieved)
            for ref in refs
        ]))

        hit = int(cov > 0)
        full = int(cov >= 1.0)

        tokens = sum(c["tokens"] for c in retrieved)

        hit_rates.append(hit)
        coverages.append(cov)
        full_coverages.append(full)
        context_tokens.append(tokens)
        search_times.append(search_ms)

        details.append({
            "case_id": case["id"],
            "chunk_size": size,
            "citation_hit_at_4": hit,
            "citation_coverage_at_4": cov,
            "full_citation_coverage_at_4": full,
            "context_bkai_tokens": tokens,
            "search_ms": search_ms
        })

    row = {
        "max_tokens": size,
        "overlap": 32,
        "top_k": 4,
        "chunks": len(chunks),
        "mean_chunk_tokens": float(np.mean([
            c["tokens"] for c in chunks
        ])),
        "p95_chunk_tokens": float(np.percentile([
            c["tokens"] for c in chunks
        ], 95)),
        "chunking_seconds": chunking_seconds,
        "indexing_seconds": indexing_seconds,
        "citation_hit_at_4": float(np.mean(hit_rates)),
        "citation_coverage_at_4": float(np.mean(coverages)),
        "full_citation_coverage_at_4": float(np.mean(full_coverages)),
        "mean_context_bkai_tokens": float(np.mean(context_tokens)),
        "mean_search_ms": float(np.mean(search_times)),
        "paid_llm_calls": 0
    }

    summary.append(row)

    print(json.dumps(row, indent=2), flush=True)

with open(out / "chunking-summary.csv", "w") as f:
    writer = csv.DictWriter(f, fieldnames=summary[0].keys())
    writer.writeheader()
    writer.writerows(summary)

with open(out / "chunking-details.csv", "w") as f:
    writer = csv.DictWriter(f, fieldnames=details[0].keys())
    writer.writeheader()
    writer.writerows(details)

metadata = {
    "scope": "offline_chunking_retrieval_trial",
    "case_ids": [c["id"] for c in cases],
    "documents": sorted(docs),
    "sampled_articles": len(selected),
    "corpus_sha256": hashlib.sha256(
        Path(args.corpus).read_bytes()
    ).hexdigest(),
    "source_report_sha256": hashlib.sha256(
        Path(args.report).read_bytes()
    ).hexdigest(),
    "chunker_sha256": hashlib.sha256(
        Path("rag_prototype/chunker.py").read_bytes()
    ).hexdigest(),
    "embedding": "BKAI Vietnamese Bi-Encoder",
    "embedding_revision": "84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0",
    "query_embedding_seconds": query_embedding_seconds,
    "paid_llm_calls": 0,
    "qdrant_modified": False,
    "release_eligible": False,
    "limitations": [
        "Five historical cases on a small article sample",
        "Historical citations are proxy references, not human gold labels",
        "Dense retrieval in RAM, not full production retriever",
        "BKAI context tokens are a proxy, not Claude billing tokens",
        "Not a RAGAS evaluation or end-to-end generation benchmark"
    ],
    "results": summary
}

(out / "chunking-report.json").write_text(
    json.dumps(metadata, ensure_ascii=False, indent=2)
)

print("\nCHUNKING_OFFLINE_COMPLETE", flush=True)
print("PAID_LLM_CALLS=0", flush=True)
print("QDRANT_MODIFIED=False", flush=True)
