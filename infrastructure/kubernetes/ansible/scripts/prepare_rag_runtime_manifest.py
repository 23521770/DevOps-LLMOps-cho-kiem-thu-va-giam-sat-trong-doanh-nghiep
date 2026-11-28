"""Tạo file manifest KB công khai cho GitOps sau khi restore đã Verify."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import inspect_kb_handoff as preflight
import stage_kb_bundle as stage

ROOT = Path(__file__).resolve().parents[4]
OUTPUT = ROOT / 'gitops/environments/dev/kb-manifest.json'


def prepare(archive, corpus, receipt_path, verify_log, output=OUTPUT):
    if output.resolve() != OUTPUT.resolve() or output.is_symlink():
        raise ValueError('Chỉ ghi manifest vào đúng overlay dev, không ghi symlink.')
    for path in (receipt_path, verify_log):
        if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.resolve().is_relative_to(ROOT):
            raise ValueError('Receipt và Verify log phải là file ngoài repo.')
    bundle = preflight.inspect(archive, stage.ARCHIVE_SHA, corpus)
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    result = json.loads(verify_log.read_text(encoding='utf-8').strip())
    state = receipt.get('state', {})
    if (bundle['snapshot_id'] != stage.SNAPSHOT or receipt.get('archive_sha256') != stage.ARCHIVE_SHA
            or state.get('namespace_uid') != stage.NAMESPACE_UID or state.get('image') != stage.IMAGE
            or not state.get('job_uid') or not state.get('pod_uid') or result.get('status') != 'KB_RESTORE_VERIFIED'
            or result.get('snapshot_id') != bundle['snapshot_id'] or result.get('documents') != bundle['documents']
            or result.get('chunks') != bundle['chunks']):
        raise ValueError('Bằng chứng restore không khớp bundle hoặc Job.')
    with zipfile.ZipFile(archive) as z:
        raw = z.read('kb-manifest.json')
    manifest = json.loads(raw)
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(canonical).hexdigest() != result.get('manifest_canonical_sha256') or result.get('manifest_canonical_sha256') != receipt.get('manifest_sha256'):
        raise ValueError('Manifest khác hash đã Verify.')
    if output.exists():
        if output.read_bytes() == raw: return {'status': 'MANIFEST_UNCHANGED', 'snapshot_id': bundle['snapshot_id']}
        raise ValueError('Overlay đã có manifest khác; không ghi đè.')
    with output.open('xb') as f:
        f.write(raw)
    return {'status': 'MANIFEST_PREPARED', 'snapshot_id': bundle['snapshot_id'],
            'documents': bundle['documents'], 'chunks': bundle['chunks'], 'secret_values_written': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive', required=True, type=Path)
    p.add_argument('--corpus', required=True, type=Path)
    p.add_argument('--receipt', required=True, type=Path)
    p.add_argument('--verify-log', required=True, type=Path)
    a = p.parse_args()
    try:
        print(json.dumps(prepare(a.archive, a.corpus, a.receipt, a.verify_log)))
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        p.exit(2, f'[ERROR] {exc}\n')


if __name__ == '__main__': main()
