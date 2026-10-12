"""Audit exported QA evidence against the actual JSONL corpus (standard library only).

Run from any directory: python /path/to/Project/verify/verify_evidence.py
Input datasets are never changed. Text alignment is NOT semantic/legal verification.
"""

from __future__ import annotations

import argparse
from array import array
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import unicodedata

VERIFY_DIR = Path(__file__).resolve().parent
ROOT = VERIFY_DIR.parent
ARTICLE = re.compile(r"điều\s+(\d+[a-zđ]?)\s*[.:]\s*([^\r\n]*)", re.I)
DOC_ARTICLE = re.compile(r"^[^\S\r\n]*điều\s+(\d+[a-zđ]?)\s*[.:]\s*([^\r\n]*)", re.I | re.M)
DOC_NUMBER = re.compile(
    r"\b(?:\d+/(?:\d{4}/)?VBHN-[A-ZĐ]+|\d+/\d{4}/(?:QH\d+|NĐ-CP|TT-[A-ZĐ]+|QĐ-[A-ZĐ]+))\b",
    re.I,
)
REQUIRED_QA = ("question_id", "context_id", "question", "ground_truth", "extractive_ground_truth", "evidence_context")


def normalize(text: str) -> str:
    """Same normalization as the earlier 473-question containment audit."""
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def punctuation_normalize(text: str) -> str:
    return " ".join("".join(c if c.isalnum() or c.isspace() else " " for c in normalize(text)).split())


def digest(path: Path) -> dict:
    checksum = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            checksum.update(block)
    return {"path": str(path.resolve()), "bytes": path.stat().st_size, "sha256": checksum.hexdigest()}


def normalized_offsets(text: str):
    """Map normalized characters to original Python string offsets.

    Handles Vietnamese decomposed combining marks and collapsed whitespace.
    If an unusual Unicode sequence cannot be mapped faithfully, return None;
    never emit unverified offsets.
    """
    chars, starts, ends = [], array("I"), array("I")
    index = 0
    while index < len(text):
        end = index + 1
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        cluster = unicodedata.normalize("NFC", text[index:end]).lower()
        for char in cluster:
            if char.isspace():
                if chars and chars[-1] != " ":
                    chars.append(" ")
                    starts.append(index)
                    ends.append(end)
                elif chars:
                    ends[-1] = end
            else:
                chars.append(char)
                starts.append(index)
                ends.append(end)
        index = end
    if chars and chars[-1] == " ":
        chars.pop()
        starts.pop()
        ends.pop()
    if "".join(chars) != normalize(text):
        return None
    return starts, ends


class Document:
    def __init__(self, record: dict):
        self.record = record
        self.doc_id = str(record["id"])
        self.text = record["full_text"]
        self.normalized = normalize(self.text)
        self.punctuation_normalized = punctuation_normalize(self.text)
        self.text_sha256 = hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        self.offsets = None
        self.offsets_initialized = False
        self.articles = []
        for match in DOC_ARTICLE.finditer(self.text):
            self.articles.append({"number": match.group(1).lower(), "title": match.group(2).strip(),
                                  "heading": match.group().strip(), "start": match.start(),
                                  "heading_end": match.end()})
        self.article_starts = [a["start"] for a in self.articles]
        for index, article in enumerate(self.articles):
            article["end"] = self.articles[index + 1]["start"] if index + 1 < len(self.articles) else len(self.text)

    def metadata(self):
        return {"doc_id": self.doc_id, "document_number": self.record.get("so_ky_hieu"),
                "document_title": self.record.get("title"), "full_text_sha256": self.text_sha256,
                "effective_status_in_local_metadata": self.record.get("tinh_trang_hieu_luc")}

    def locate(self, raw_needle: str, normalized_needle: str, mode: str):
        position = self.normalized.find(normalized_needle)
        if not normalized_needle or position < 0:
            return None
        result = self.metadata() | {"match_mode": mode,
                  "normalized_span": {"start": position, "end": position + len(normalized_needle)},
                  "raw_span": None, "span_roundtrip_verified": False, "source_article": None}
        # Map the first normalized occurrence; a later exact occurrence could
        # belong to a different article and must not be mixed with this span.
        raw_start, raw_end = -1, -1
        if not self.offsets_initialized:
            self.offsets = normalized_offsets(self.text)
            self.offsets_initialized = True
        if self.offsets is not None:
            starts, ends = self.offsets
            raw_start = starts[position]
            raw_end = ends[position + len(normalized_needle) - 1]
        if raw_start >= 0:
            span = self.text[raw_start:raw_end]
            if normalize(span) != normalized_needle:
                raise ValueError(f"Internal span roundtrip mismatch in document {self.doc_id}")
            result["raw_span"] = {"start": raw_start, "end": raw_end,
                                  "unit": "Python Unicode character, end exclusive",
                                  "sha256": hashlib.sha256(span.encode("utf-8")).hexdigest()}
            result["span_roundtrip_verified"] = True
            result["source_excerpt"] = span[:240]
            article_index = bisect_right(self.article_starts, raw_start) - 1
            if article_index >= 0:
                article = self.articles[article_index]
                result["source_article"] = {key: article[key] for key in ("number", "title", "heading")}
        return result


def load_documents(path: Path):
    documents, seen = [], set()
    with path.open(encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                raise ValueError(f"Corpus: blank JSONL row {line_number}")
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Corpus: invalid JSON at row {line_number}: {error}") from error
            if not isinstance(record, dict) or any(
                not isinstance(record.get(k), str) or not record[k].strip()
                for k in ("id", "title", "full_text")
            ):
                raise ValueError(f"Corpus: missing id/title/full_text at row {line_number}")
            if not isinstance(record["full_text"], str) or not record["full_text"].strip():
                raise ValueError(f"Corpus: invalid full_text at row {line_number}")
            doc_id = str(record["id"])
            if doc_id in seen:
                raise ValueError(f"Corpus: duplicate document ID {doc_id}")
            seen.add(doc_id)
            documents.append(Document(record))
    if not documents:
        raise ValueError("Corpus is empty")
    return documents


def load_array(path: Path):
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, list) or not value or not all(isinstance(row, dict) for row in value):
        raise ValueError(f"Expected a nonempty JSON array of objects: {path}")
    return value


class Auditor:
    def __init__(self, documents):
        self.documents = documents
        self.by_id = {doc.doc_id: doc for doc in documents}
        self.evidence_cache = {}
        self.answer_cache = {}
        self.title_index = defaultdict(list)
        for doc in documents:
            for article in doc.articles:
                self.title_index[normalize(article["title"])].append((doc, article))

    def evidence_matches(self, evidence):
        if evidence in self.evidence_cache:
            return self.evidence_cache[evidence]
        heading = ARTICLE.search(evidence)
        prefix = evidence[:heading.start()] if heading else ""
        body = evidence[heading.start():] if heading else evidence
        full_normalized, body_normalized = normalize(evidence), normalize(body)
        flags = {"raw_full": [], "normalized_full": [], "normalized_without_prefix": []}
        matches = []
        if body_normalized:
            for doc in self.documents:
                if evidence and evidence in doc.text:
                    flags["raw_full"].append(doc.doc_id)
                full_found = bool(full_normalized and full_normalized in doc.normalized)
                body_found = body_normalized in doc.normalized
                if full_found:
                    flags["normalized_full"].append(doc.doc_id)
                if body_found:
                    flags["normalized_without_prefix"].append(doc.doc_id)
                if full_found or body_found:
                    raw_needle = evidence if full_found else body
                    needle = full_normalized if full_found else body_normalized
                    mode = "RAW_FULL" if doc.doc_id in flags["raw_full"] else (
                        "NORMALIZED_FULL" if full_found else "NORMALIZED_WITHOUT_SOURCE_PREFIX")
                    matches.append(doc.locate(raw_needle, needle, mode))
        candidates = []
        expected_article = {"number": heading.group(1).lower(), "title": heading.group(2).strip()} if heading else None
        referenced_numbers = sorted({normalize(m.group()) for m in DOC_NUMBER.finditer(prefix)})
        prefix_normalized = normalize(prefix)
        declared_type = "nghị định" if "nghị định" in prefix_normalized else (
            "văn bản hợp nhất" if "văn bản hợp nhất" in prefix_normalized else (
                "luật" if "luật" in prefix_normalized else None))
        # "Nghị định hướng dẫn Luật ... 22/2023/QH15" names a referenced
        # law, not the decree's own number. Do not turn that into a false
        # mismatch against 24/2024/NĐ-CP.
        declared_numbers = [number for number in referenced_numbers if (
            declared_type is None or
            (declared_type == "nghị định" and number.endswith("/nđ-cp")) or
            (declared_type == "luật" and re.search(r"/qh\d+$", number)) or
            (declared_type == "văn bản hợp nhất" and "/vbhn-" in number))]
        if expected_article and expected_article["title"]:
            for doc, article in self.title_index.get(normalize(expected_article["title"]), []):
                if declared_numbers and normalize(doc.record.get("so_ky_hieu") or "") not in declared_numbers:
                    continue
                if declared_type and declared_type not in normalize(doc.record.get("title") or ""):
                    continue
                if article["number"] != expected_article["number"]:
                    candidates.append(doc.metadata() | {"article_number": article["number"],
                        "heading": article["heading"], "raw_article_start": article["start"],
                        "raw_article_end": article["end"],
                        "reason": "SAME_HEADING_DIFFERENT_ARTICLE_NUMBER_NOT_SEMANTIC_PROOF"})
        result = {"flags": flags, "matches": matches, "expected_article": expected_article,
                  "declared_document_numbers": declared_numbers, "declared_document_type": declared_type,
                  "referenced_document_numbers_in_prefix": referenced_numbers,
                  "article_conflict_candidates": candidates}
        self.evidence_cache[evidence] = result
        return result

    def answer_matches(self, answer):
        if answer not in self.answer_cache:
            n, p = normalize(answer), punctuation_normalize(answer)
            self.answer_cache[answer] = {
                "normalized_docs": [doc.doc_id for doc in self.documents if n and n in doc.normalized],
                "punctuation_normalized_docs": [doc.doc_id for doc in self.documents if p and p in doc.punctuation_normalized]}
        return self.answer_cache[answer]

    def check(self, row, context_lookup, duplicate_ids):
        invalid = [f"MISSING_OR_INVALID_{field.upper()}" for field in REQUIRED_QA
                   if not isinstance(row.get(field), str) or not row[field].strip()]
        qid, cid = row.get("question_id"), row.get("context_id")
        if isinstance(qid, str) and qid in duplicate_ids:
            invalid.append("DUPLICATE_QUESTION_ID")
        if context_lookup is not None and isinstance(cid, str) and cid not in context_lookup:
            invalid.append("CONTEXT_ID_NOT_FOUND")
        elif context_lookup is not None and isinstance(cid, str) and row.get("evidence_context") != context_lookup[cid]:
            invalid.append("CONTEXT_JOIN_TEXT_MISMATCH")
        result = {"question_id": qid, "context_id": cid, "question": row.get("question"),
                  "status": "INVALID_DATA", "reasons": invalid, "warnings": [],
                  "manual_semantic_review_required": True, "semantic_verification": "NOT_PERFORMED"}
        if invalid:
            return result
        evidence, answer = row["evidence_context"], row["extractive_ground_truth"]
        found = self.evidence_matches(evidence)
        answer_found = self.answer_matches(answer)
        answer_n, answer_p = normalize(answer), punctuation_normalize(answer)
        answer_in_evidence = bool(answer_n and answer_n in normalize(evidence))
        answer_in_evidence_p = bool(answer_p and answer_p in punctuation_normalize(evidence))
        heading = ARTICLE.search(evidence)
        evidence_body = evidence[heading.start():] if heading else evidence
        answer_in_evidence_body = bool(answer_n and answer_n in normalize(evidence_body))
        accepted_matches = []
        matches = []
        for original in found["matches"]:
            match = dict(original)
            doc = self.by_id[match["doc_id"]]
            expected = found["expected_article"]
            actual = match["source_article"]
            source_checks = []
            declared = found["declared_document_numbers"]
            if declared and normalize(doc.record.get("so_ky_hieu") or "") not in declared:
                source_checks.append("EXPLICIT_DOCUMENT_NUMBER_MISMATCH")
            doc_type = found["declared_document_type"]
            if doc_type and doc_type not in normalize(doc.record.get("title") or ""):
                source_checks.append("DOCUMENT_TYPE_MISMATCH")
            if expected and actual and expected["number"] != actual["number"]:
                source_checks.append("MATCH_LOCATED_UNDER_DIFFERENT_ARTICLE")
            if expected and actual is None:
                source_checks.append("ARTICLE_LOCATION_NOT_CONFIRMED")
            if not match["span_roundtrip_verified"]:
                source_checks.append("RAW_SPAN_NOT_CONFIRMED")
            if answer_in_evidence:
                span = match["raw_span"]
                span_answer_ok = bool(span and answer_n in normalize(doc.text[span["start"]:span["end"]]))
            else:
                span_answer_ok = False
            if not span_answer_ok:
                source_checks.append("EXTRACTIVE_ANSWER_NOT_IN_MATCHED_SOURCE_SPAN")
            match["source_check_issues"] = source_checks
            match["extractive_answer_in_matched_source_span"] = span_answer_ok
            if not source_checks and span_answer_ok:
                accepted_matches.append(match)
            matches.append(match)
        if not found["declared_document_numbers"]:
            result["warnings"].append("EVIDENCE_HAS_NO_EXPLICIT_DOCUMENT_NUMBER_VERSION_NEEDS_REVIEW")
        if len(accepted_matches) > 1:
            result["warnings"].append("MULTIPLE_SOURCE_DOCUMENTS_MATCH_VERSION_NEEDS_REVIEW")
        if found["expected_article"] is None:
            result["warnings"].append("EVIDENCE_HAS_NO_ARTICLE_HEADING")
        result.update({"evidence_match_flags": found["flags"], "expected_article": found["expected_article"],
            "declared_document_numbers": found["declared_document_numbers"], "source_matches": matches,
            "referenced_document_numbers_in_prefix": found["referenced_document_numbers_in_prefix"],
            "accepted_text_source_ids": [match["doc_id"] for match in accepted_matches],
            "article_conflict_candidates": found["article_conflict_candidates"],
            "extractive_answer_in_evidence_normalized": answer_in_evidence,
            "extractive_answer_in_evidence_body_normalized": answer_in_evidence_body,
            "extractive_answer_in_evidence_punctuation_normalized": answer_in_evidence_p,
            "extractive_answer_corpus_matches": answer_found,
            "ground_truth_semantic_check": "NOT_PERFORMED"})
        if accepted_matches and answer_in_evidence:
            result["status"] = "TEXT_ALIGNED"
        elif matches:
            result["status"] = "EVIDENCE_MATCH_WITH_CONFLICT"
            result["reasons"] = sorted({issue for match in matches for issue in match["source_check_issues"]})
            if not answer_in_evidence:
                result["reasons"].append("EXTRACTIVE_ANSWER_NOT_IN_EVIDENCE_NORMALIZED")
            elif not answer_in_evidence_body:
                result["reasons"].append("EXTRACTIVE_ANSWER_ONLY_IN_REMOVED_SOURCE_PREFIX")
        elif found["article_conflict_candidates"]:
            result["status"] = "NEEDS_REVIEW_ARTICLE_CONFLICT"
            result["reasons"] = ["FULL_EVIDENCE_NOT_FOUND", "SAME_TITLE_FOUND_UNDER_DIFFERENT_ARTICLE_NUMBER"]
        else:
            result["status"] = "EVIDENCE_NOT_FOUND"
            result["reasons"] = ["FULL_EVIDENCE_NOT_FOUND"]
        return result


def write_outputs(output_dir, rows, results, summary, input_paths):
    output_dir.mkdir(parents=True, exist_ok=True)
    names = ("summary.json", "qa_results.jsonl", "qa_results.csv", "matched_candidates.json", "needs_review.json")
    targets = [output_dir / name for name in names]
    if any(target.resolve() in input_paths for target in targets):
        raise ValueError("An output path would overwrite an input dataset")
    (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output_dir / "qa_results.jsonl").open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
    # UTF-8 BOM makes Vietnamese readable when opening the CSV in Excel on Windows.
    with (output_dir / "qa_results.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        columns = ("question_id", "context_id", "status", "expected_article", "source_documents",
                   "source_articles", "answer_in_evidence", "answer_in_matched_source_span", "reasons", "warnings", "question")
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for result in results:
            writer.writerow({"question_id": result["question_id"], "context_id": result["context_id"],
                "status": result["status"], "expected_article": (result.get("expected_article") or {}).get("number", ""),
                "source_documents": "; ".join(str(m["document_number"] or m["doc_id"]) for m in result.get("source_matches", [])),
                "source_articles": "; ".join((m["source_article"] or {}).get("number", "?") for m in result.get("source_matches", [])),
                "answer_in_evidence": result.get("extractive_answer_in_evidence_normalized"),
                "answer_in_matched_source_span": any(m["extractive_answer_in_matched_source_span"] for m in result.get("source_matches", [])),
                "reasons": "; ".join(result["reasons"]), "warnings": "; ".join(result["warnings"]),
                "question": result["question"]})
    candidates, review = [], []
    for row, result in zip(rows, results):
        if result["status"] == "TEXT_ALIGNED":
            candidates.append(row | {"alignment_audit": {"status": "TEXT_ALIGNED",
                "accepted_text_source_ids": result["accepted_text_source_ids"],
                "source_spans": [m for m in result["source_matches"] if m["doc_id"] in result["accepted_text_source_ids"]],
                "warnings": result["warnings"], "manual_semantic_review_required": True,
                "semantic_verification": "NOT_PERFORMED"}})
        else:
            review.append(row | {"alignment_audit": result})
    (output_dir / "matched_candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "needs_review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")


def run(args):
    started = time.monotonic()
    input_files = {"corpus": digest(args.corpus), "testset": digest(args.testset)}
    rows = load_array(args.testset)
    context_lookup = None
    if not args.skip_context_join:
        input_files["contexts"] = digest(args.contexts)
        contexts = load_array(args.contexts)
        context_lookup = {}
        for context in contexts:
            cid, text = context.get("context_id"), context.get("context_text")
            if not isinstance(cid, str) or not cid or not isinstance(text, str) or not text.strip():
                raise ValueError("Context list contains an invalid ID/text")
            if cid in context_lookup:
                raise ValueError(f"Duplicate context ID: {cid}")
            context_lookup[cid] = text
    print("Đang đọc corpus và lập bảng Điều/Khoản...", flush=True)
    documents = load_documents(args.corpus)
    auditor = Auditor(documents)
    duplicate_ids = {qid for qid, count in Counter(
        row["question_id"] for row in rows if isinstance(row.get("question_id"), str)
    ).items() if count > 1}
    print(f"Kiểm tra {len(rows)} QA với {len(documents)} văn bản...", flush=True)
    results = []
    for index, row in enumerate(rows, 1):
        results.append(auditor.check(row, context_lookup, duplicate_ids))
        if index % 100 == 0 or index == len(rows):
            print(f"  Đã kiểm tra {index}/{len(rows)} QA ({time.monotonic() - started:.1f}s)", flush=True)
    statuses = dict(Counter(result["status"] for result in results))
    counts = {
        "full_evidence_exact": sum(bool(r.get("evidence_match_flags", {}).get("raw_full")) for r in results),
        "full_evidence_normalized": sum(bool(r.get("evidence_match_flags", {}).get("normalized_full")) for r in results),
        "evidence_normalized_without_source_prefix": sum(bool(r.get("evidence_match_flags", {}).get("normalized_without_prefix")) for r in results),
        "extractive_answer_any_corpus_doc_normalized": sum(bool(r.get("extractive_answer_corpus_matches", {}).get("normalized_docs")) for r in results),
        "extractive_answer_any_corpus_doc_punctuation_normalized": sum(bool(r.get("extractive_answer_corpus_matches", {}).get("punctuation_normalized_docs")) for r in results),
        "extractive_answer_in_evidence_normalized": sum(r.get("extractive_answer_in_evidence_normalized", False) for r in results),
    }
    actual = counts["evidence_normalized_without_source_prefix"]
    comparison = None if args.expected_matches is None else {
        "expected": args.expected_matches, "actual": actual, "matches_expected": actual == args.expected_matches}
    group_counts = {"unique_normalized_questions": len({normalize(row.get("question", "")) for row in rows if isinstance(row.get("question"), str)}),
                    "unique_normalized_evidence_texts": len({normalize(row.get("evidence_context", "")) for row in rows if isinstance(row.get("evidence_context"), str)})}
    summary = {"schema_version": "1.0", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "script_sha256": digest(Path(__file__))["sha256"], "input_files": input_files,
        "total_questions": len(rows), "total_documents": len(documents), "status_counts": statuses,
        "containment_counts": counts, "expected_match_comparison": comparison,
        "group_counts": group_counts, "text_aligned_candidate_count": statuses.get("TEXT_ALIGNED", 0),
        "requires_content_alignment_review_count": len(rows) - statuses.get("TEXT_ALIGNED", 0),
        "semantic_verified_count": 0, "semantic_verification": "NOT_PERFORMED",
        "normalization": "Unicode NFC, lowercase, collapse whitespace; punctuation ignored only for diagnostic answer counts",
        "limits": ["TEXT_ALIGNED proves textual containment and local span checks, not semantic correctness of the question or abstractive answer.",
                   "Absent evidence does not establish that the legal answer is wrong.",
                   "Same title under another article is a review candidate, not proof that changing the article number fixes the evidence.",
                   "Missing explicit document/version information and multiple matches still require source review.",
                   "Local legal-status metadata is reported as-is; current law is not verified.",
                   "Containment counts overlap; exclusive statuses partition all QA rows."],
        "elapsed_seconds": round(time.monotonic() - started, 2)}
    for entry in input_files.values():
        if digest(Path(entry["path"]))["sha256"] != entry["sha256"]:
            raise ValueError("An input file changed during the audit; please rerun")
    write_outputs(args.output_dir, rows, results, summary, {Path(entry["path"]).resolve() for entry in input_files.values()})
    print("\nKẾT QUẢ KIỂM TRA", flush=True)
    print(f"Tổng: {len(rows)} QA / {len(documents)} văn bản")
    print(f"Evidence khớp nguyên văn: {counts['full_evidence_exact']}")
    print(f"Evidence khớp sau chuẩn hóa: {counts['full_evidence_normalized']}")
    print(f"Evidence khớp sau chuẩn hóa + bỏ tiền tố nguồn: {actual}")
    print(f"Khớp evidence, đáp án trích xuất và span nguồn (TEXT_ALIGNED): {statuses.get('TEXT_ALIGNED', 0)}")
    for status, count in sorted(statuses.items()):
        print(f"  {status}: {count}")
    if comparison:
        print(f"So với số {args.expected_matches}: {'KHỚP THỐNG KÊ' if comparison['matches_expected'] else 'KHÔNG KHỚP THỐNG KÊ'}")
    print("Chưa chấm tính đúng của câu hỏi/đáp án diễn giải; không có mẫu nào tự được gắn nhãn semantic_verified.")
    print(f"Kết quả: {args.output_dir.resolve()}")
    if comparison and not comparison["matches_expected"]:
        return 1
    if args.fail_on_unmatched and statuses.get("TEXT_ALIGNED", 0) != len(rows):
        return 1
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Kiểm tra evidence QA với corpus JSONL, không sửa dữ liệu đầu vào.")
    parser.add_argument("--corpus", type=Path, default=ROOT / "datasets_raw/bidding_knowledge_corpus.jsonl")
    parser.add_argument("--testset", type=Path, default=ROOT / "datasets_raw/vietnamese_legal_testset.json")
    parser.add_argument("--contexts", type=Path, default=ROOT / "datasets_raw/vibid_lqa_contexts.json")
    parser.add_argument("--output-dir", type=Path, default=VERIFY_DIR / "evidence_verification")
    parser.add_argument("--skip-context-join", action="store_true", help="Không đối chiếu context_id với file contexts riêng.")
    parser.add_argument("--expected-matches", type=int, help="Kiểm tra lại số QA khớp evidence sau chuẩn hóa và bỏ tiền tố, ví dụ 473.")
    parser.add_argument("--fail-on-unmatched", action="store_true", help="Exit 1 nếu có QA chưa TEXT_ALIGNED (không phải gate semantic).")
    args = parser.parse_args(argv)
    if args.expected_matches is not None and args.expected_matches < 0:
        parser.error("--expected-matches must be nonnegative")
    try:
        return run(args)
    except (OSError, ValueError, TypeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
