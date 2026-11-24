import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

MODULE = Path(__file__).resolve().parents[1] / 'qdrant-candidate' / 'inspect_bundle.py'
spec = importlib.util.spec_from_file_location('inspect_bundle', MODULE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BundleInspectionTests(unittest.TestCase):
    def make_bundle(self, folder, bad_inner=False, extra=False):
        manifest = json.dumps({'status': 'ready', 'snapshot_id': 'test', 'collection': 'test',
                               'documents': 1, 'chunks': 1}).encode()
        snapshot = b'synthetic snapshot'
        files = {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                 for name, data in [('kb-manifest.json', manifest), ('collection.snapshot', snapshot)]}
        if bad_inner:
            files['collection.snapshot']['sha256'] = '0' * 64
        descriptor = {'schema_version': 1, 'status': 'ready', 'single_node_collection': True,
                      'qdrant_version': '1.19.2', 'snapshot_id': 'test', 'collection': 'test', 'files': files}
        path = folder / 'bundle.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('bundle.json', json.dumps(descriptor))
            archive.writestr('kb-manifest.json', manifest)
            archive.writestr('collection.snapshot', snapshot)
            if extra:
                archive.writestr('../unwanted', b'no')
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def test_valid_archive_and_untrusted_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            path, sha = self.make_bundle(Path(folder))
            result = module.inspect(path, sha)
            self.assertEqual(result['status'], 'ARCHIVE_OK')
            self.assertFalse(result['restore_verified'])
            with self.assertRaises(ValueError):
                module.inspect(path, '0' * 64)

    def test_rejects_tampered_content_and_extra_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path, sha = self.make_bundle(Path(folder), bad_inner=True)
            with self.assertRaises(ValueError):
                module.inspect(path, sha)
            path, sha = self.make_bundle(Path(folder), extra=True)
            with self.assertRaises(ValueError):
                module.inspect(path, sha)


if __name__ == '__main__':
    unittest.main()
