"""Kiểm lỗi LF/CRLF thật; giữ checksum và manifest, không tải model hoặc gọi cloud."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'infrastructure/kubernetes/ansible/scripts'))
import rag_corpus_compat as m


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='nt548-corpus-fixture-'); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.source=self.root/'input.jsonl'; self.manifest=self.root/'kb.json'; self.output=self.root/'corpus.jsonl'

    def run_program(self, source, expected, count=2):
        self.source.write_bytes(source)
        self.manifest.write_text(json.dumps({'schema_version':1,'status':'ready','documents':count,'recipe':{'corpus_hash':hashlib.sha256(expected).hexdigest()}}))
        return subprocess.run([sys.executable,'-c',m.PROGRAM,str(self.source),str(self.manifest),str(self.output)],text=True,capture_output=True,timeout=30)

    def test_lf_to_crlf_preserves_exact_bytes_and_is_idempotent(self):
        lf=b'{"id":1}\n{"id":2}\n'; crlf=lf.replace(b'\n',b'\r\n')
        result=self.run_program(lf,crlf); self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(self.output.read_bytes(),crlf); self.assertEqual(json.loads(result.stdout)['representation'],'CRLF')
        self.assertEqual(self.run_program(lf,crlf).returncode,0)
        self.assertEqual(list(self.root.glob('.corpus-*')),[])

    def test_original_or_crlf_to_lf_is_selected_by_hash_only(self):
        lf=b'{"id":1}\n{"id":2}\n'; crlf=lf.replace(b'\n',b'\r\n')
        self.assertEqual(self.run_program(crlf,lf).returncode,0);self.assertEqual(self.output.read_bytes(),lf)
        self.output.unlink()
        self.assertEqual(self.run_program(crlf,crlf).returncode,0);self.assertEqual(self.output.read_bytes(),crlf)

    def test_changed_content_or_existing_foreign_output_is_not_overwritten(self):
        good=b'{"id":1}\n{"id":2}\n'
        result=self.run_program(good.replace(b'2',b'3'),good)
        self.assertNotEqual(result.returncode,0);self.assertFalse(self.output.exists())
        before=self.manifest.read_bytes()
        self.output.write_bytes(b'foreign')
        result=self.run_program(good,good)
        self.assertNotEqual(result.returncode,0);self.assertEqual(self.output.read_bytes(),b'foreign');self.assertEqual(self.manifest.read_bytes(),before)

    def test_invalid_json_or_document_count_fails_before_output(self):
        for raw,count in ((b'not-json\n',1),(b'{"id":1}\n',2)):
            result=self.run_program(raw,raw,count)
            self.assertNotEqual(result.returncode,0);self.assertFalse(self.output.exists())

    def test_real_git_lf_corpus_matches_existing_kb_crlf_hash(self):
        lf=(ROOT/'llmops-model-eval-db-design/datasets_raw/bidding_knowledge_corpus.jsonl').read_bytes().replace(b'\r\n',b'\n')
        self.assertEqual(hashlib.sha256(lf).hexdigest(),m.SOURCE_SHA)
        expected=lf.replace(b'\n',b'\r\n');self.assertEqual(hashlib.sha256(expected).hexdigest(),m.KB_SHA)
        self.source.write_bytes(lf)
        original=(ROOT/'gitops/environments/dev/kb-manifest.json').read_bytes(); self.manifest.write_bytes(original)
        result=subprocess.run([sys.executable,'-c',m.PROGRAM,str(self.source),str(self.manifest),str(self.output)],text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(self.output.read_bytes(),expected)
        self.assertEqual(json.loads(result.stdout)['documents'],405);self.assertEqual(self.manifest.read_bytes(),original)


if __name__=='__main__':unittest.main()
