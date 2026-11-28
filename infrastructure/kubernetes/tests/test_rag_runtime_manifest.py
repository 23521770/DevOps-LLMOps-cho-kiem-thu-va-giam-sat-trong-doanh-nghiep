"""Manifest chỉ được xuất sau Verify khớp bundle; dữ liệu giả, không cloud."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import prepare_rag_runtime_manifest as m


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name); self.archive = self.d / 'bundle.zip'; self.corpus = self.d / 'corpus'
        self.receipt = self.d / 'receipt.json'; self.verify = self.d / 'verify.log'; self.out = self.d / 'kb.json'
        self.manifest = {'snapshot_id': m.stage.SNAPSHOT, 'documents': 1, 'chunks': 2}
        raw = json.dumps(self.manifest).encode()
        with zipfile.ZipFile(self.archive, 'w') as z: z.writestr('kb-manifest.json', raw)
        sha = hashlib.sha256(json.dumps(self.manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        self.rec = {'archive_sha256': m.stage.ARCHIVE_SHA, 'manifest_sha256': sha,
                    'state': {'namespace_uid': m.stage.NAMESPACE_UID, 'image': m.stage.IMAGE, 'job_uid': 'job', 'pod_uid': 'pod'}}
        self.result = {'status': 'KB_RESTORE_VERIFIED', 'snapshot_id': m.stage.SNAPSHOT, 'documents': 1, 'chunks': 2, 'manifest_canonical_sha256': sha}
        self.write()
        self.p1 = patch.object(m, 'OUTPUT', self.out); self.p1.start(); self.addCleanup(self.p1.stop)
        self.p2 = patch.object(m.preflight, 'inspect', return_value={'snapshot_id': m.stage.SNAPSHOT, 'documents': 1, 'chunks': 2}); self.p2.start(); self.addCleanup(self.p2.stop)

    def write(self):
        self.receipt.write_text(json.dumps(self.rec)); self.verify.write_text(json.dumps(self.result))

    def run_prepare(self): return m.prepare(self.archive, self.corpus, self.receipt, self.verify, self.out)

    def test_verified_then_idempotent(self):
        self.assertEqual(self.run_prepare()['status'], 'MANIFEST_PREPARED')
        self.assertEqual(self.run_prepare()['status'], 'MANIFEST_UNCHANGED')

    def test_unverified_does_not_write(self):
        self.result['status'] = 'FAILED'; self.write()
        with self.assertRaises(ValueError): self.run_prepare()
        self.assertFalse(self.out.exists())

    def test_mismatch_does_not_write(self):
        self.result['manifest_canonical_sha256'] = '0' * 64; self.write()
        with self.assertRaises(ValueError): self.run_prepare()
        self.assertFalse(self.out.exists())

    def test_existing_other_manifest_is_preserved(self):
        self.out.write_text('other')
        with self.assertRaises(ValueError): self.run_prepare()
        self.assertEqual(self.out.read_text(), 'other')

    def test_wrong_cluster_does_not_write(self):
        self.rec['state']['namespace_uid'] = 'wrong'; self.write()
        with self.assertRaises(ValueError): self.run_prepare()
        self.assertFalse(self.out.exists())


if __name__ == '__main__': unittest.main()
