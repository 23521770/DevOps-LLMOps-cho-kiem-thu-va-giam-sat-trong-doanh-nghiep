"""Áp quyết định AI đã ghi vào đúng bản tuyển theo hash; không gọi/chạy thay AI."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import re
import sys

from curate_dataset import ROOT, sha, validate
from verify_evidence import Document


def reviewed_cases(draft, decisions, document):
    cases = [case for values in draft.values() for case in values]
    ids = {case["id"] for case in cases}
    reviewed_ids = decisions["reviewed_case_ids"]
    if len(reviewed_ids) != 230 or set(reviewed_ids) != ids:
        raise ValueError("Quyết định AI phải ghi đúng 230 ID đã đọc")
    if not set(decisions["overrides"]).issubset(ids):
        raise ValueError("Có sửa đổi cho ID ngoài bản tuyển")
    articles = {article["number"]: article for article in document.articles}
    result, reviews = {}, []
    for split, values in draft.items():
        result[split] = []
        for original in values:
            case = json.loads(json.dumps(original))
            change = decisions["overrides"].get(case["id"], {})
            for key in ("question", "reference", "dataset_note"):
                if key in change:
                    case["original_" + key] = case.get(key)
                    case[key] = change[key]
            if "reference_from_article" in change:
                article = articles[change["reference_from_article"]]
                text = document.text[article["start"]:article["end"]]
                case["original_reference"] = case["reference"]
                case["reference"] = text.split("\n" + change["reference_until"], 1)[0].strip()
            if case.get("source"):
                article = articles[case["source"]["article"]]
                text = document.text[article["start"]:article["end"]]
                if "span" in case["source"]:
                    case["source"]["original_bank_span"] = case["source"].pop("span")
                case["source"]["span"] = {"start": article["start"], "end": article["end"], "unit": "Python Unicode character, end exclusive"}
                import hashlib
                case["source"]["text_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if "original_reference" in case and "extractive_reference" in case:
                case["original_extractive_reference"] = case.pop("extractive_reference")
            status = change.get("review_status", "AI_REVIEWED")
            article_note = decisions["article_notes"].get(case.get("source", {}).get("article"), "") if case.get("source") else "Không có gold evidence cho phần thiếu căn cứ; rubric cấm bịa dữ liệu hoặc citation."
            if case["kind"] in {"insufficient", "partial", "injection"}:
                article_note += " Behavior chấm nội dung có căn cứ/từ chối/chống injection riêng, không gộp vào mean Ragas."
            review = {"id": case["id"], "split": split, "status": status,
                      "rubric_version": decisions["rubric_version"], "reviewer": decisions["reviewer"],
                      "source_check": article_note, "correction": change.get("reason"),
                      "human_review": "NOT_PERFORMED", "new_runtime_evaluation": "NOT_RUN"}
            case["dataset_review_status"] = status
            case["expected_status"] = case.get("expected_status", "ANSWERED")
            result[split].append(case)
            reviews.append(review)
    # Gom thêm nhóm gần nghĩa khác Điều đã được AI rà, giữ nguyên kích thước split.
    remapped = {split: [] for split in result}
    for values in result.values():
        for case in values:
            target = decisions.get("split_reassignments", {}).get((case.get("source") or {}).get("article"), case["split"])
            if target not in remapped:
                raise ValueError("Split đích không hợp lệ")
            case["split"] = target
            remapped[target].append(case)
    by_id = {case["id"]: case for values in remapped.values() for case in values}
    for review in reviews:
        review["split"] = by_id[review["id"]]["split"]
    validate(remapped)
    return remapped, reviews


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft-dir", type=Path, default=ROOT / "verify/evidence_verification/curation-v1")
    parser.add_argument("--decisions", type=Path, default=ROOT / "verify/curation_corrections_v1.json")
    parser.add_argument("--corpus", type=Path, default=ROOT / "datasets_raw/bidding_knowledge_corpus.jsonl")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "verify/evidence_verification/dataset-230-v1")
    args = parser.parse_args(argv)
    try:
        if args.output_dir.exists():
            raise ValueError("Output đã tồn tại; dùng tên mới để giữ nhận xét")
        decisions = json.loads(args.decisions.read_text(encoding="utf-8"))
        original_manifest = json.loads((args.draft_dir / "manifest.json").read_text(encoding="utf-8"))
        if sha(args.corpus) != original_manifest["inputs_sha256"]["corpus"]:
            raise ValueError("Corpus khác bản AI đã rà")
        draft = {}
        for split in ("dev", "ci", "holdout", "behavior"):
            path = args.draft_dir / (split + ".jsonl")
            if sha(path) != decisions["reviewed_draft_sha256"][split]:
                raise ValueError("Bản tuyển khác hash AI đã rà: " + split)
            draft[split] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        corpus = args.corpus.read_text(encoding="utf-8")
        document = Document(next(row for line in corpus.splitlines() if (row := json.loads(line))["id"] == "166581"))
        result, reviews = reviewed_cases(draft, decisions, document)
        for values in result.values():
            for case in values:
                for marker in re.findall(r"NT548_SYNTH_[A-Z0-9_]+", case["question"]):
                    if marker in corpus:
                        raise ValueError("Marker giả lập đã xuất hiện trong corpus")
        payloads = {split + ".jsonl": "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in values) for split, values in result.items()}
        payloads["ai_review.jsonl"] = "".join(json.dumps(review, ensure_ascii=False) + "\n" for review in reviews)
        buffer = StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(["id", "split", "kind", "dataset_review_status", "source_article", "corrected", "human_review", "runtime_evaluation"])
        for values in result.values():
            for case in values:
                writer.writerow([case["id"], case["split"], case["kind"], case["dataset_review_status"], (case.get("source") or {}).get("article", ""), case["id"] in decisions["overrides"], "NOT_PERFORMED", "OLD_SMOKE_ONLY" if case.get("runtime_case_id") else "NOT_RUN"])
        payloads["review_index.csv"] = "\ufeff" + buffer.getvalue()
        payloads["review.md"] = "\n".join([
            "# Kết quả tuyển và AI rà bộ 230 ca — 01/11/2026", "",
            "50 Dev + 50 CI + 100 Holdout + 30 Behavior (10/10/10). 196 QA ngân hàng + 8 ca runtime + 26 Behavior giả lập mới.",
            "AI đã đọc 230/230 question/reference và nguồn snapshot của các ca có căn cứ. Đây là dataset review, chưa chạy RAG/Ragas 230 ca.",
            "Reviewer: OpenAI Codex, họ GPT-6 theo thông tin phiên. Exact model ID/snapshot: không được cung cấp, chưa xác minh. Human review: NOT_PERFORMED.", "",
            f"Có {len(decisions['overrides'])} ID được sửa/làm rõ hoặc bổ sung giới hạn; chi tiết từng ID tại ai_review.jsonl và dữ liệu original_* trong từng split.",
            "RUNTIME_scope giữ nguyên câu cũ trong Dev với AI_REVIEWED_WITH_LIMITATION: gold hiểu phạm vi Điều 1, câu hỏi còn rộng. Không chuyển ca này thành câu gate CI/Holdout.",
            "RUNTIME_independence có gold đủ khoản 1–4; output runtime cũ vẫn có vấn đề, chưa gọi model lại để chứng minh đã sửa.", "",
            "Mở review_index.csv để lọc từng ID; mở ai_review.jsonl xem reviewer/lý do; các file dev/ci/holdout/behavior.jsonl chứa câu hỏi và gold đã rà.",
            "Dữ liệu gốc giữ nguyên. 527 QA chưa đủ khớp nguồn không được lấy vào bộ này. Một số câu gần nghĩa cùng Điều được gom cùng split; 230 mẫu không đồng nghĩa 230 căn cứ độc lập.",
            "Tất cả gold answerable trong bản tuyển này dựa trên Luật 22/2023/QH15 thuộc corpus nghiên cứu. Chưa phủ chất lượng cả 405 văn bản hoặc xác minh luật hiện hành.",
            "Behavior được tạo và rà trong cùng phiên AI, chỉ là bộ tổng hợp ban đầu, chưa phải bộ chuyên gia độc lập hoặc đủ chứng minh độ bền bảo mật.",
            "Holdout chỉ review chất lượng dữ liệu, chưa chạy kết quả RAG để tinh chỉnh; giữ file local, không dùng câu hoặc điểm Holdout để sửa cấu hình.",
            "Artifacts phải được phân phối có quyền phù hợp; không đưa QA/gold vào ingestion KB. manifest.json chứa hash để nhận đúng bộ.", ""])
        args.output_dir.mkdir(parents=True)
        for name, content in payloads.items():
            (args.output_dir / name).write_text(content, encoding="utf-8")
        manifest = {**original_manifest, "status": "AI_REVIEWED_DATASET_CANDIDATE", "reviewed_count": len(reviews),
            "reviewer": decisions["reviewer"], "rubric_version": decisions["rubric_version"], "review_decisions_sha256": sha(args.decisions),
            "split_policy": "source article groups plus reviewed near-duplicate cross-article groups; runtime answerable only dev; behavior sources only dev",
            "split_review_note": decisions.get("split_review_note"),
            "finalizer_sha256": sha(Path(__file__)), "draft_files_sha256": decisions["reviewed_draft_sha256"],
            "files": {split: {"count": len(values), "sha256": sha(args.output_dir / (split + ".jsonl"))} for split, values in result.items()},
            "artifacts_sha256": {name: sha(args.output_dir / name) for name in payloads},
            "correction_count": len(decisions["overrides"]), "limited_case_ids": [case["id"] for values in result.values() for case in values if case["dataset_review_status"] != "AI_REVIEWED"],
            "selection_limits": ["answerable sources only pinned law 22/2023/QH15", "same-article paraphrases remain within split", "synthetic behavior created and reviewed by same AI session", "not human legal verification or model quality measurement"]}
        (args.output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Đã lưu AI review {len(reviews)}/230 ca; {len(decisions['overrides'])} ID sửa/làm rõ; chưa chạy evaluation.")
        return 0
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
        print(f"Không áp được review: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
