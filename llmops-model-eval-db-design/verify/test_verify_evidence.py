"""False-positive and reproducibility checks for verify_evidence.py."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from verify_evidence import Auditor, Document, main, normalize, normalized_offsets


def doc(text, number="24/2024/NĐ-CP", doc_id="decree"):
    return Document({"id": doc_id, "title": "Nghị định hướng dẫn lựa chọn nhà thầu",
                     "so_ky_hieu": number, "full_text": text})


def qa(evidence, answer="15 ngày", qid="Q1"):
    return {"question_id": qid, "context_id": "C1", "question": "Thời hạn là bao nhiêu ngày?",
            "ground_truth": "Thời hạn là 15 ngày.", "extractive_ground_truth": answer,
            "evidence_context": evidence}


class EvidenceChecks(unittest.TestCase):
    def check_row(self, documents, row):
        return Auditor(documents).check(row, {"C1": row["evidence_context"]}, set())

    def test_nfc_whitespace_offsets_roundtrip(self):
        raw = "  Điều  5.\n\tThời hạn 15 ngày.  "
        normalized = normalize(raw)
        offsets = normalized_offsets(raw)
        self.assertIsNotNone(offsets)
        starts, ends = offsets
        start = normalized.index("thời hạn")
        span = raw[starts[start]:ends[-1]]
        self.assertEqual(normalize(span), "thời hạn 15 ngày.")

    def test_full_evidence_and_answer_same_source_span(self):
        evidence = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        result = self.check_row([doc(evidence)], qa(evidence))
        self.assertEqual(result["status"], "TEXT_ALIGNED")
        self.assertTrue(result["source_matches"][0]["span_roundtrip_verified"])
        self.assertEqual(result["semantic_verification"], "NOT_PERFORMED")

    def test_prefix_removal_does_not_hide_wrong_document_number(self):
        body = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        evidence = "Nghị định 25/2024/NĐ-CP " + body
        result = self.check_row([doc(body)], qa(evidence))
        self.assertTrue(result["evidence_match_flags"]["normalized_without_prefix"])
        self.assertEqual(result["status"], "EVIDENCE_MATCH_WITH_CONFLICT")
        self.assertIn("EXPLICIT_DOCUMENT_NUMBER_MISMATCH", result["reasons"])

    def test_referenced_law_number_is_not_decree_number(self):
        body = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        evidence = "Nghị định hướng dẫn Luật Đấu thầu số 22/2023/QH15 " + body
        result = self.check_row([doc(body)], qa(evidence))
        self.assertEqual(result["status"], "TEXT_ALIGNED")
        self.assertEqual(result["declared_document_numbers"], [])
        self.assertEqual(result["referenced_document_numbers_in_prefix"], ["22/2023/qh15"])

    def test_consolidated_document_number_without_year_is_checked(self):
        body = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        source = Document({"id": "vbhn", "title": "Văn bản hợp nhất Luật Đấu thầu",
                           "so_ky_hieu": "74/VBHN-VPQH", "full_text": body})
        for number, expected in (("74", "TEXT_ALIGNED"), ("99", "EVIDENCE_MATCH_WITH_CONFLICT")):
            with self.subTest(number=number):
                result = self.check_row([source], qa(f"Văn bản hợp nhất số {number}/VBHN-VPQH " + body))
                self.assertEqual(result["declared_document_numbers"], [f"{number}/vbhn-vpqh"])
                self.assertEqual(result["status"], expected)
                if number == "99":
                    self.assertIn("EXPLICIT_DOCUMENT_NUMBER_MISMATCH", result["reasons"])

    def test_invalid_id_types_are_reported_without_crashing(self):
        evidence = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        for field in ("question_id", "context_id"):
            for value in ([], {}, 1, None):
                with self.subTest(field=field, value=value):
                    row = qa(evidence)
                    row[field] = value
                    result = self.check_row([doc(evidence)], row)
                    self.assertEqual(result["status"], "INVALID_DATA")
                    self.assertIn(f"MISSING_OR_INVALID_{field.upper()}", result["reasons"])

    def test_answer_found_elsewhere_is_not_answer_in_evidence(self):
        evidence = "Điều 5. Thời hạn\nThời hạn là 10 ngày."
        source = evidence + "\nĐiều 6. Quy định khác\nThời hạn là 15 ngày."
        result = self.check_row([doc(source)], qa(evidence))
        self.assertTrue(result["extractive_answer_corpus_matches"]["normalized_docs"])
        self.assertFalse(result["extractive_answer_in_evidence_normalized"])
        self.assertEqual(result["status"], "EVIDENCE_MATCH_WITH_CONFLICT")

    def test_answer_only_in_removed_prefix_requires_review(self):
        body = "Điều 1. Phạm vi điều chỉnh\nLuật này quy định về hoạt động đấu thầu."
        evidence = "Luật Đấu thầu số 22/2023/QH15 " + body
        source = Document({"id": "law", "title": "Luật Đấu thầu số 22/2023/QH15",
                           "so_ky_hieu": "22/2023/QH15", "full_text": body})
        result = self.check_row([source], qa(evidence, answer="22/2023/QH15"))
        self.assertTrue(result["extractive_answer_in_evidence_normalized"])
        self.assertFalse(result["extractive_answer_in_evidence_body_normalized"])
        self.assertEqual(result["status"], "EVIDENCE_MATCH_WITH_CONFLICT")
        self.assertIn("EXTRACTIVE_ANSWER_ONLY_IN_REMOVED_SOURCE_PREFIX", result["reasons"])


    def test_article_134_132_conflict_is_not_autocorrected(self):
        evidence = "Nghị định 24/2024/NĐ-CP Điều 134. Quản lý nhà thầu\nThời hạn là 15 ngày."
        source = "Điều 132. Quản lý nhà thầu\nThời hạn là 15 ngày và phải trung thực.\nĐiều 134. Hiệu lực thi hành\nCó hiệu lực."
        result = self.check_row([doc(source)], qa(evidence))
        self.assertEqual(result["status"], "NEEDS_REVIEW_ARTICLE_CONFLICT")
        self.assertEqual(result["article_conflict_candidates"][0]["article_number"], "132")
        self.assertEqual(result["accepted_text_source_ids"], [])

    def test_empty_evidence_never_matches_every_document(self):
        result = self.check_row([doc("Điều 5. Thời hạn\n15 ngày")], qa(""))
        self.assertEqual(result["status"], "INVALID_DATA")

    def test_missing_answer_is_invalid(self):
        evidence = "Điều 5. Thời hạn\n15 ngày"
        result = self.check_row([doc(evidence)], qa(evidence, answer=""))
        self.assertEqual(result["status"], "INVALID_DATA")

    def test_context_join_and_duplicate_ids_are_rejected(self):
        evidence = "Điều 5. Thời hạn\n15 ngày"
        result = Auditor([doc(evidence)]).check(qa(evidence), {"C1": "khác"}, {"Q1"})
        self.assertEqual(result["status"], "INVALID_DATA")
        self.assertIn("CONTEXT_JOIN_TEXT_MISMATCH", result["reasons"])
        self.assertIn("DUPLICATE_QUESTION_ID", result["reasons"])

    def test_punctuation_match_is_diagnostic_not_strict_pass(self):
        evidence = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        result = self.check_row([doc(evidence)], qa(evidence, answer="15 ngày,"))
        self.assertTrue(result["extractive_answer_in_evidence_punctuation_normalized"])
        self.assertEqual(result["status"], "EVIDENCE_MATCH_WITH_CONFLICT")

    def test_multiple_versions_are_reported(self):
        evidence = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        result = self.check_row([doc(evidence), doc(evidence, "25/2024/NĐ-CP", "other")], qa(evidence))
        self.assertEqual(result["status"], "TEXT_ALIGNED")
        self.assertIn("MULTIPLE_SOURCE_DOCUMENTS_MATCH_VERSION_NEEDS_REVIEW", result["warnings"])

    def test_article_references_in_body_are_not_article_headings(self):
        source = "Điều 5. Thời hạn\nTheo Điều 6. của quy định, thời hạn là 15 ngày."
        result = self.check_row([doc(source)], qa(source))
        self.assertEqual(result["source_matches"][0]["source_article"]["number"], "5")

    def test_first_normalized_span_not_later_exact_occurrence(self):
        source = "Điều 5. THỜI HẠN\nTHỜI HẠN LÀ 15 NGÀY.\nĐiều 6. Khác\nĐiều 5. Thời hạn\nThời hạn là 15 ngày."
        evidence = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
        result = self.check_row([doc(source)], qa(evidence))
        span = result["source_matches"][0]["raw_span"]
        self.assertEqual(span["start"], 0)
        self.assertEqual(normalize(source[span["start"]:span["end"]]), normalize(evidence))

    def test_cli_outputs_counts_and_preserves_input_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            evidence = "Điều 5. Thời hạn\nThời hạn là 15 ngày."
            corpus = root / "corpus.jsonl"
            corpus.write_text(json.dumps({"id": "doc", "title": "Nghị định", "so_ky_hieu": "24/2024/NĐ-CP", "full_text": evidence}, ensure_ascii=False) + "\n", encoding="utf-8")
            testset = root / "qa.json"
            malformed = qa(evidence)
            malformed.update(question_id=[], context_id={})
            testset.write_text(json.dumps([qa(evidence), malformed], ensure_ascii=False), encoding="utf-8")
            contexts = root / "contexts.json"
            contexts.write_text(json.dumps([{"context_id": "C1", "context_text": evidence}], ensure_ascii=False), encoding="utf-8")
            paths = [corpus, testset, contexts]
            before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
            args = ["--corpus", str(corpus), "--testset", str(testset), "--contexts", str(contexts),
                    "--output-dir", str(root / "out"), "--expected-matches", "2"]
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(args)
            self.assertEqual(code, 1)
            summary = json.loads((root / "out/summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["containment_counts"]["evidence_normalized_without_source_prefix"], 1)
            self.assertEqual(summary["semantic_verified_count"], 0)
            self.assertEqual(summary["status_counts"]["INVALID_DATA"], 1)
            self.assertEqual(summary["text_aligned_candidate_count"], 1)
            self.assertEqual(before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths])
            self.assertTrue((root / "out/qa_results.csv").read_bytes().startswith(b"\xef\xbb\xbf"))


if __name__ == "__main__":
    unittest.main()
