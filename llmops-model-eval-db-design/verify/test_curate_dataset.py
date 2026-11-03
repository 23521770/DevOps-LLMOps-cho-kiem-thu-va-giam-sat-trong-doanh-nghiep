"""Kiểm rò split, thiếu ca, áp review nhầm phiên bản và bảo toàn input."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from curate_dataset import RUNTIME_BEHAVIOR, RUNTIME_DEV, sha, validate
from finalize_dataset_review import main, reviewed_cases
from verify_evidence import Document


def fixture():
    data = {split: [] for split in ("dev", "ci", "holdout", "behavior")}
    def case(identity, split, kind, article=None, runtime=None):
        return {"id": identity, "question": "Câu hỏi " + identity, "reference": "Đáp án gốc",
                "extractive_reference": "gốc", "split": split, "kind": kind,
                "source": {"doc_id": "166581", "article": article} if article else None,
                **({"runtime_case_id": runtime} if runtime else {})}
    for key in RUNTIME_DEV:
        data["dev"].append(case("RUNTIME_" + key, "dev", "answerable", "1", key))
    for split, count, article in (("dev", 46, "1"), ("ci", 50, "2"), ("holdout", 100, "3")):
        data[split] += [case(f"{split}_{index}", split, "answerable", article) for index in range(count)]
    for key, category in RUNTIME_BEHAVIOR.items():
        data["behavior"].append(case("RUNTIME_" + key, "behavior", category, "1" if category == "partial" else None, key))
    for category, count in (("insufficient", 8), ("partial", 9), ("injection", 9)):
        data["behavior"] += [case(f"{category}_{index}", "behavior", category, "1" if category != "insufficient" else None) for index in range(count)]
    return data


class CurationTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()
        self.document = Document({"id": "166581", "title": "Nguồn", "full_text": "Điều 1. Một\nNguồn một.\nĐiều 2. Hai\nNguồn hai.\nĐiều 3. Ba\nNguồn ba."})
        self.decisions = {"reviewed_case_ids": [case["id"] for values in self.data.values() for case in values],
                          "overrides": {}, "article_notes": {}, "rubric_version": "fixture", "reviewer": {"model_family": "FIXTURE"}}

    def test_exact_counts_runtime_and_behavior(self):
        validate(self.data)
        self.data["behavior"][0]["kind"] = "injection"
        with self.assertRaisesRegex(ValueError, "Behavior"):
            validate(self.data)

    def test_source_leak_and_duplicate_question_blocked(self):
        self.data["holdout"][0]["source"]["article"] = "1"
        with self.assertRaisesRegex(ValueError, "rò"):
            validate(self.data)
        self.data = fixture()
        self.data["ci"][0]["question"] = self.data["dev"][0]["question"]
        with self.assertRaisesRegex(ValueError, "Trùng"):
            validate(self.data)

    def test_no_human_label_and_originals_preserved(self):
        original = copy.deepcopy(self.data)
        self.decisions["overrides"]["dev_0"] = {"reference": "Đáp án đã sửa", "reason": "Đối chiếu nguồn"}
        result, reviews = reviewed_cases(self.data, self.decisions, self.document)
        changed = next(case for case in result["dev"] if case["id"] == "dev_0")
        self.assertEqual(changed["original_reference"], "Đáp án gốc")
        self.assertEqual(changed["reference"], "Đáp án đã sửa")
        self.assertTrue(all(review["human_review"] == "NOT_PERFORMED" for review in reviews))
        self.assertEqual(self.data, original)
        span = changed["source"]["span"]
        self.assertEqual(self.document.text[span["start"]:span["end"]], "Điều 1. Một\nNguồn một.\n")

    def test_missing_review_id_cannot_be_marked_reviewed(self):
        self.decisions["reviewed_case_ids"].pop()
        with self.assertRaisesRegex(ValueError, "230 ID"):
            reviewed_cases(self.data, self.decisions, self.document)

    def test_bad_reassignment_cannot_change_split_counts(self):
        self.decisions["split_reassignments"] = {"1": "holdout"}
        with self.assertRaisesRegex(ValueError, "số lượng"):
            reviewed_cases(self.data, self.decisions, self.document)

    def test_cli_hash_mismatch_and_rerun_do_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft, output = root / "draft", root / "output"
            draft.mkdir()
            corpus = root / "corpus.jsonl"
            corpus.write_text(json.dumps(self.document.record), encoding="utf-8")
            (draft / "manifest.json").write_text(json.dumps({"inputs_sha256": {"corpus": sha(corpus)}}), encoding="utf-8")
            (draft / "dev.jsonl").write_text("changed", encoding="utf-8")
            self.decisions["reviewed_draft_sha256"] = {"dev": "0" * 64}
            decisions = root / "decisions.json"
            decisions.write_text(json.dumps(self.decisions), encoding="utf-8")
            argv = ["--draft-dir", str(draft), "--decisions", str(decisions), "--corpus", str(corpus), "--output-dir", str(output)]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(argv), 2)
                self.assertFalse(output.exists())
                output.mkdir()
                marker = output / "keep.txt"
                marker.write_text("Giữ nhận xét", encoding="utf-8")
                self.assertEqual(main(argv), 2)
                self.assertEqual(marker.read_text(encoding="utf-8"), "Giữ nhận xét")


if __name__ == "__main__":
    unittest.main()
