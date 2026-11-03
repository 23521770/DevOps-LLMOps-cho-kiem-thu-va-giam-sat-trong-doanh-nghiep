"""Kiểm span/citation và việc giữ nguyên inputs của bản đối chiếu."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from review_runtime import main, prepare


class RuntimeReviewTests(unittest.TestCase):
    def setUp(self):
        self.corpus = [{"id": "doc", "title": "Nguồn", "full_text": "Điều 1. Mẫu\nNội dung."}]
        self.payload = {"doc_id": "doc", "chunk_id": "doc:s:0:20", "snapshot_id": "s",
                        "span": {"start": 0, "end": len(self.corpus[0]["full_text"])},
                        "article_number": "Điều 1", "text": self.corpus[0]["full_text"]}
        self.report = {"snapshot_id": "s", "cases": [{"id": "sample", "result": {
            "question": "Hỏi?", "status": "ANSWERED", "answer": "Nội dung [doc:s:0:20]",
            "snapshot_id": "s", "retrieved_contexts": [{"payload": self.payload}],
            "citations": [copy.deepcopy(self.payload)]}}]}

    def test_valid_and_separate_reference(self):
        original = copy.deepcopy(self.report)
        checks, markdown = prepare(self.report, self.corpus, ["doc:1"])
        self.assertEqual(checks[0]["errors"], [])
        self.assertIn("không phải contexts", markdown)
        self.assertEqual(self.report, original)
        self.assertEqual(checks[0]["human_review"], "PENDING")

    def test_bad_span_and_citation(self):
        self.payload["span"]["end"] = 999
        self.report["cases"][0]["result"]["citations"][0]["chunk_id"] = "missing"
        checks, _ = prepare(self.report, self.corpus, [])
        self.assertGreaterEqual(len(checks[0]["errors"]), 3)

    def test_cli_exit_and_preserve_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report, corpus = root / "report.json", root / "corpus.jsonl"
            report.write_text(json.dumps(self.report), encoding="utf-8")
            corpus.write_text(json.dumps(self.corpus[0]), encoding="utf-8")
            before = report.read_bytes(), corpus.read_bytes()
            argv = ["--report", str(report), "--corpus", str(corpus), "--output-dir", str(root / "out")]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(argv), 0)
                self.assertEqual(main(argv), 2)
                self.assertEqual((report.read_bytes(), corpus.read_bytes()), before)
                self.payload["text"] = "Sai nguồn"
                report.write_text(json.dumps(self.report), encoding="utf-8")
                self.assertEqual(main(argv[:-1] + [str(root / "fail")]), 1)
            self.assertTrue((root / "out/review.md").is_file())


if __name__ == "__main__":
    unittest.main()
