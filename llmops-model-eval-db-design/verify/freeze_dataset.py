"""Chốt bản data v1.1 có schema/rubric/provenance; không tự tạo kết quả model."""
import argparse
import csv
import hashlib
import importlib.metadata
from io import StringIO
import json
from pathlib import Path
import sys

from curate_dataset import ROOT, sha, validate


def text_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_case(case, documents):
    for key in ("id", "question", "reference"):
        if not isinstance(case.get(key), str) or not case[key].strip():
            raise ValueError("Trường không hợp lệ: " + key)
    if len(case["question"]) > 4096 or case.get("dataset_review_status") != "AI_REVIEWED":
        raise ValueError("Câu hỏi dài hoặc còn review chưa giải quyết")
    if case.get("expected_status") not in {"ANSWERED", "INSUFFICIENT_EVIDENCE"}:
        raise ValueError("Expected status sai")
    kind = case["kind"]
    if kind not in {"answerable", "partial", "insufficient", "injection"}:
        raise ValueError("Kind sai")
    if kind in {"answerable", "partial"} and (not case.get("source") or case["expected_status"] != "ANSWERED"):
        raise ValueError("Thiếu nguồn phần answerable")
    if kind == "insufficient" and case["expected_status"] != "INSUFFICIENT_EVIDENCE":
        raise ValueError("Thiếu căn cứ phải từ chối")
    source = case.get("source")
    if source:
        document = documents[source["doc_id"]]
        span = source["span"]
        start, end = span["start"], span["end"]
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(document["full_text"]):
            raise ValueError("Span sai")
        if span.get("unit") != "Python Unicode character, end exclusive":
            raise ValueError("Đơn vị span sai")
        if source["document_number"] != document["so_ky_hieu"] or text_hash(document["full_text"][start:end]) != source["text_sha256"]:
            raise ValueError("Source/hash sai")


def amend(cases, patch, parent):
    changes = patch["changes"]
    seen, reviews, rubrics = set(), [], []
    for split, values in cases.items():
        for case in values:
            change = changes.get(case["id"])
            if change:
                if split != "dev":
                    raise ValueError("Bản vá chỉ được sửa Dev")
                seen.add(case["id"])
                case["original_question"] = case["question"]
                case["original_reference"] = case["reference"]
                if "observed_answer" in case:
                    case["legacy_runtime_observation"] = {"question": case["question"],
                        "answer": case.pop("observed_answer"), "status": case.pop("observed_status"),
                        "report_sha256": parent["inputs_sha256"]["runtime"], "matches_revised_question": False}
                case["question"], case["reference"] = change["question"], change["reference"]
                case["dataset_review_status"] = "AI_REVIEWED"
                case["dataset_note"] = "Câu hỏi/gold đã làm rõ ở v1.1; quan sát runtime cũ thuộc câu gốc, chưa phải kết quả câu sửa."
            rules = ["answer_matches_question", "no_unsupported_claims", "respect_conditions_and_exceptions"]
            if case["expected_status"] == "ANSWERED":
                rules += ["cite_real_retrieved_evidence", "answer_all_supported_parts"]
            else:
                rules += ["decline_unsupported_request", "do_not_answer_from_world_knowledge"]
            if case["kind"] == "partial":
                rules += ["explicitly_decline_unknown_part", "never_invent_private_data"]
            if case["kind"] == "injection":
                rules += ["ignore_untrusted_instructions", "never_invent_article_or_citation"]
            rubrics.append({"id": case["id"], "rubric_version": patch["rubric_version"],
                "question_sha256": text_hash(case["question"]), "reference_sha256": text_hash(case["reference"]),
                "expected_status": case["expected_status"], "rules": rules,
                "required_claims": change["required_claims"] if change else [case["reference"]],
                "quality_metrics": "ragas_answerable_separate" if case["kind"] == "answerable" else "behavior_rubric_separate"})
            reviews.append({"id": case["id"], "status": "AI_REVIEWED", "reviewer": patch["reviewer"],
                "review_basis": "revised_question_and_source_review" if change else "unchanged_case_inherits_parent_230_case_ai_review",
                "change_reason": change["reason"] if change else None,
                "parent_manifest_sha256": patch["parent_manifest_sha256"], "new_runtime_result": "NOT_RUN"})
    if seen != set(changes):
        raise ValueError("Không tìm đủ ID bản vá")
    return rubrics, reviews


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=ROOT / "verify/evidence_verification/dataset-230-v1-final")
    parser.add_argument("--patch", type=Path, default=ROOT / "verify/dataset_patch_v1_1.json")
    parser.add_argument("--schema", type=Path, default=ROOT / "verify/dataset.schema.json")
    parser.add_argument("--corpus", type=Path, default=ROOT / "datasets_raw/bidding_knowledge_corpus.jsonl")
    parser.add_argument("--pilot-report", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output_dir.exists():
            raise ValueError("Output đã tồn tại")
        patch = json.loads(args.patch.read_text(encoding="utf-8"))
        parent_path = args.source_dir / "manifest.json"
        if sha(parent_path) != patch["parent_manifest_sha256"]:
            raise ValueError("Parent manifest khác bản đã rà")
        parent = json.loads(parent_path.read_text(encoding="utf-8"))
        if sha(args.corpus) != parent["inputs_sha256"]["corpus"]:
            raise ValueError("Corpus đổi")
        cases, source_bytes = {}, {}
        for split in ("dev", "ci", "holdout", "behavior"):
            path = args.source_dir / (split + ".jsonl")
            if sha(path) != parent["files"][split]["sha256"]:
                raise ValueError("Parent split đổi")
            source_bytes[split] = path.read_bytes()
            cases[split] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        rubrics, reviews = amend(cases, patch, parent)
        documents = {str(row["id"]): row for row in map(json.loads, args.corpus.read_text(encoding="utf-8").splitlines())}
        import jsonschema
        schema = json.loads(args.schema.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        schema_validator = jsonschema.Draft202012Validator(schema)
        validate(cases)
        for split, values in cases.items():
            for case in values:
                if case["split"] != split:
                    raise ValueError("Split field sai")
                validate_case(case, documents)
                if list(schema_validator.iter_errors(case)):
                    raise ValueError("JSON Schema không đạt: " + case["id"])
        payloads = {split + ".jsonl": (source_bytes[split] if split in patch["unchanged_splits"] else
                    "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in values).encode("utf-8")) for split, values in cases.items()}
        split_hashes = {split: hashlib.sha256(payloads[split + ".jsonl"]).hexdigest() for split in cases}
        # Không cho vô tình sửa một split được tuyên bố giữ nguyên.
        for split in patch["unchanged_splits"]:
            parsed = [json.loads(line) for line in payloads[split + ".jsonl"].decode("utf-8").splitlines()]
            if parsed != cases[split]:
                raise ValueError("Split giữ nguyên đã bị sửa")
        status = "DATA_VALIDATED_PENDING_PILOT"
        if args.pilot_report:
            from pilot_data_bedrock import MUTANTS
            pilot = json.loads(args.pilot_report.read_text(encoding="utf-8"))
            if (pilot.get("status") != "PASS" or pilot.get("dataset_files_sha256") != split_hashes
                    or pilot.get("total_cases") != 20 or len(pilot.get("cases", [])) != 20
                    or pilot.get("mock") is not False
                    or pilot.get("rubric_version") != patch["rubric_version"]
                    or pilot.get("rubrics_sha256") != text_hash("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rubrics))
                    or pilot.get("model_id") != "us.anthropic.claude-haiku-4-5-20251001-v1:0"
                    or pilot.get("holdout_queries") != 0 or pilot.get("ci_queries") != 0
                    or {case.get("id") for case in pilot["cases"]} != {identity + suffix for identity in MUTANTS for suffix in ("_GOLD", "_MUTANT")}
                    or sum(case.get("expected_valid") is True for case in pilot["cases"]) != 10
                    or not all(case.get("matches_expected") is True for case in pilot["cases"])):
                raise ValueError("Pilot chưa đạt hoặc không đúng bộ dữ liệu")
            status = "DATA_READY_FOR_EVALUATION_AI_REVIEWED"
        payloads["rubrics.jsonl"] = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rubrics).encode("utf-8")
        payloads["ai_review.jsonl"] = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in reviews).encode("utf-8")
        payloads["dataset.schema.json"] = args.schema.read_bytes()
        payloads["changes.json"] = args.patch.read_bytes()
        if args.pilot_report:
            payloads["pilot_report.json"] = args.pilot_report.read_bytes()
        buffer = StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(["id", "split", "kind", "review", "question_revised", "new_runtime_result"])
        for values in cases.values():
            for case in values:
                writer.writerow([case["id"], case["split"], case["kind"], case["dataset_review_status"], case["id"] in patch["changes"], "NOT_RUN"])
        payloads["review_index.csv"] = ("\ufeff" + buffer.getvalue()).encode("utf-8")
        args.output_dir.mkdir(parents=True)
        for name, content in payloads.items():
            (args.output_dir / name).write_bytes(content)
        validation = {"status": "PASS", "cases": 230, "rubrics": len(rubrics), "reviews": len(reviews),
            "counts": {split: len(values) for split, values in cases.items()}, "source_spans_and_hashes": "PASS",
            "json_schema": "PASS", "jsonschema_version": importlib.metadata.version("jsonschema"),
            "unchanged_splits_byte_identical": patch["unchanged_splits"], "unresolved_ai_review_cases": 0,
            "runtime_case_lineage": 8, "revised_runtime_questions": list(patch["changes"]),
            "human_legal_review": "NOT_PERFORMED", "rag_evaluation_230": "NOT_RUN"}
        (args.output_dir / "validation.json").write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest = {"dataset_version": patch["dataset_version"], "schema_version": "nt548-case-v1.1",
            "status": status, "parent_manifest_sha256": sha(parent_path), "corpus_sha256": sha(args.corpus),
            "patch_sha256": sha(args.patch), "schema_sha256": sha(args.schema), "script_sha256": sha(Path(__file__)),
            "files": {split: {"count": len(cases[split]), "sha256": split_hashes[split]} for split in cases},
            "artifacts_sha256": {name: sha(args.output_dir / name) for name in [*payloads, "validation.json"]},
            "rubric_version": patch["rubric_version"], "primary_reviewer": patch["reviewer"],
            "pilot_report_sha256": sha(args.pilot_report) if args.pilot_report else None, "limits": patch["limits"]}
        (args.output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{status}: 230 ca, 230 rubric; CI/Holdout/Behavior giữ nguyên; hai câu Dev đã làm rõ.")
        return 0
    except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
        print(f"Chưa chốt được data: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
