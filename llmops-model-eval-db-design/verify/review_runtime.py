"""Chuẩn bị bản đối chiếu runtime offline; không chấm ngữ nghĩa hoặc gọi model."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from verify_evidence import Document

ROOT = Path(__file__).resolve().parent.parent


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(report, corpus, references):
    cases = report["cases"]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Cần cases không rỗng và ID duy nhất")
    documents = {}
    for row in corpus:
        document = Document(row)
        if document.doc_id in documents:
            raise ValueError("Corpus trùng ID")
        documents[document.doc_id] = document
    lines = ["# Đối chiếu runtime GĐ3", "",
             "Bản chuẩn bị offline, chưa phải kết quả AI hoặc con người duyệt.",
             "Chỉ đối chiếu snapshot nghiên cứu; không xác minh pháp luật hiện hành.", ""]
    checks = []
    for case in cases:
        result = case["result"]
        lines += [f"## {case['id']} — {result['status']}", "",
                  "Câu hỏi: " + result["question"], "", "Câu trả lời:",
                  result.get("answer") or "(không có)", ""]
        contexts = result["retrieved_contexts"]
        payloads = {hit["payload"]["chunk_id"]: hit["payload"] for hit in contexts}
        errors = []
        for chunk_id, payload in payloads.items():
            document = documents.get(str(payload["doc_id"]))
            span = payload["span"]
            start, end = span["start"], span["end"]
            raw = payload.get("text_raw", payload["text"])
            if (document is None or type(start) is not int or type(end) is not int
                    or not 0 <= start < end <= len(document.text)
                    or document.text[start:end] != raw):
                errors.append(f"Span/text không khớp corpus: {chunk_id}")
            if payload["snapshot_id"] != result["snapshot_id"]:
                errors.append(f"Khác snapshot: {chunk_id}")
            lines += [f"### Context {chunk_id}", "", raw, ""]
        cited_ids = {citation["chunk_id"] for citation in result["citations"]}
        answer_ids = set(re.findall(r"\[([^\[\]\n]+:[^\[\]\n]+)\]", result.get("answer") or ""))
        if cited_ids != answer_ids:
            errors.append("Citation trong answer khác danh sách citations")
        for citation in result["citations"]:
            payload = payloads.get(citation["chunk_id"])
            if payload is None or any(citation.get(key) != payload.get(key) for key in
                                      ("doc_id", "snapshot_id", "span", "article_number")):
                errors.append(f"Citation không khớp context: {citation['chunk_id']}")
        if report.get("snapshot_id") != result["snapshot_id"]:
            errors.append("Snapshot case khác report")
        checks.append({"id": case["id"], "errors": errors,
                       "semantic_review": "NOT_PERFORMED", "human_review": "PENDING"})
        lines += ["Kiểm cấu trúc: " + ("; ".join(errors) if errors else "không phát hiện sai span/citation/snapshot"),
                  "", "AI review: PENDING. Human review: PENDING.", ""]
    lines += ["# Nguồn đọc thêm để kiểm phần retrieval bỏ sót", "",
              "Đây là nguồn đối chiếu, không phải contexts đã được đưa cho generator.", ""]
    for reference in references:
        doc_id, number = reference.rsplit(":", 1)
        document = documents[doc_id]
        article = next(a for a in document.articles if a["number"] == number.lower())
        lines += [f"## {doc_id} — {document.record['title']} — Điều {number}", "",
                  document.text[article["start"]:article["end"]], ""]
    return checks, "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=ROOT / "artifacts/stage3-generation.json")
    parser.add_argument("--corpus", type=Path, default=ROOT / "datasets_raw/bidding_knowledge_corpus.jsonl")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "verify/evidence_verification/runtime-review")
    parser.add_argument("--reference", action="append", default=[], metavar="DOC_ID:ARTICLE")
    args = parser.parse_args(argv)
    try:
        # Hash trước/sau để không gắn bản đối chiếu với inputs đổi giữa lúc chạy.
        identity = {"report_sha256": checksum(args.report), "corpus_sha256": checksum(args.corpus)}
        report = json.loads(args.report.read_text(encoding="utf-8-sig"))
        corpus = [json.loads(line) for line in args.corpus.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        checks, markdown = prepare(report, corpus, args.reference)
        if identity != {"report_sha256": checksum(args.report), "corpus_sha256": checksum(args.corpus)}:
            raise ValueError("Inputs đổi trong lúc chạy")
        if args.output_dir.exists():
            raise ValueError("Output đã tồn tại; chọn thư mục mới để giữ nhận xét cũ")
        if any(path.resolve().is_relative_to(args.output_dir.resolve()) for path in (args.report, args.corpus)):
            raise ValueError("Không đặt inputs trong output")
        args.output_dir.mkdir(parents=True)
        (args.output_dir / "checks.json").write_text(json.dumps({"schema_version": 1,
            **identity, "snapshot_id": report["snapshot_id"], "cases": checks}, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.output_dir / "review.md").write_text(markdown, encoding="utf-8")
        print(f"Đã tạo {len(checks)} ca tại {args.output_dir}; ngữ nghĩa chưa được duyệt.")
        return 1 if any(case["errors"] for case in checks) else 0
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
        print(f"Không tạo được bản đối chiếu ({type(error).__name__}); kiểm inputs/output/reference.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
