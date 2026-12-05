#!/usr/bin/env python3
"""Plan RAG chỉ đọc: source main, artifact/OCI, CI role và tag ECR; không publish."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REGISTRY = load('rag_registry_plan', 'plan-frontend-ecr.py')
PROOF = load('rag_candidate_plan', 'verify-rag-candidate.py')
OCI = load('rag_oci_plan', 'prepare-frontend-oci.py')
require = REGISTRY.require


def source_proof(repo, candidate, main):
    require(REGISTRY.SHA.fullmatch(candidate or '') and REGISTRY.SHA.fullmatch(main or ''), 'Sai commit SHA.')
    require(repo.is_absolute() and repo.is_dir() and not repo.is_symlink(), 'Repo không hợp lệ.')
    _, root = REGISTRY.git(repo, 'rev-parse', '--show-toplevel')
    _, head = REGISTRY.git(repo, 'rev-parse', '--verify', 'HEAD^{commit}')
    _, ref = REGISTRY.git(repo, 'rev-parse', '--verify', 'refs/remotes/origin/main^{commit}')
    require(Path(root).resolve() == repo.resolve() and head == main and ref == main, 'Root/HEAD/origin/main khác main đã chọn.')
    _, status = REGISTRY.git(repo, 'status', '--porcelain', '--untracked-files=all')
    require(not status, 'Checkout phải sạch.')
    code, _ = REGISTRY.git(repo, 'merge-base', '--is-ancestor', candidate, main, allowed=(0, 1))
    require(code == 0, 'Candidate không thuộc lịch sử main.')
    current = PROOF.RAG.source_files(repo, main)
    # So Git diff cả ba input, kể cả file thêm/xóa và mode, không chỉ các file đang còn.
    inputs = (PROOF.RAG.PREFIX + '/rag_prototype/', PROOF.RAG.PREFIX + '/.dockerignore',
              PROOF.RAG.PREFIX + '/datasets_raw/bidding_knowledge_corpus.jsonl')
    code, _ = REGISTRY.git(repo, 'diff', '--exit-code', candidate, main, '--', *inputs, allowed=(0, 1))
    require(code == 0, 'Context RAG đã đổi sau build; cần candidate mới.')
    context = {name: {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
               for name, (data, _) in current.items()}
    require(context, 'Thiếu context RAG.')
    return {'candidate_commit': candidate, 'local_main_commit': main, 'context': context,
            'remote_main_freshness_verified': False}


def plan(session, repo, run_dir, oci_dir, candidate, main):
    source = source_proof(repo, candidate, main)
    artifact = PROOF.verify(run_dir, candidate)
    manifest = PROOF.ARCHIVE.read_json(run_dir / 'source-manifest.json')
    require(manifest['files'] == source['context'], 'Source manifest không khớp Git context đã review.')
    require(os.geteuid() != 0 and oci_dir.is_absolute() and oci_dir.is_dir() and not oci_dir.is_symlink()
            and oci_dir.stat().st_uid == os.geteuid() and oci_dir.stat().st_mode & 0o077 == 0,
            'OCI dir cần thuộc user thường, quyền riêng.')
    for name in ('image.oci.tar', 'proof.json'):
        path = oci_dir / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.geteuid()
                and path.stat().st_mode & 0o077 == 0, 'OCI file sai owner/quyền.')
    receipt = PROOF.ARCHIVE.read_json(oci_dir / 'proof.json')
    require(receipt.get('status') == 'RAG_OCI_PREPARED' and receipt.get('image_kind') == 'rag'
            and receipt.get('source_commit') == candidate and receipt.get('source_run_dir') == str(run_dir)
            and receipt.get('candidate_dir') == str(oci_dir), 'Sai loại/nguồn receipt OCI.')
    fields = {'source_archive_sha256': 'archive_sha256', 'source_config_digest': 'config_digest',
              'summary_sha256': 'summary_sha256', 'source_manifest_sha256': 'source_manifest_sha256',
              'report_sha256': 'report_sha256', 'db_metadata_sha256': 'db_metadata_sha256'}
    require(all(receipt.get(key) == artifact[value] for key, value in fields.items()), 'Receipt OCI khác artifact đã quét.')
    converted = OCI.check_oci(oci_dir / 'image.oci.tar', OCI.docker_config(run_dir / 'image.tar'), max_unpacked_layer=2 * 1024**3)
    require(all(receipt.get(key) == value for key, value in converted.items()), 'OCI đã đổi sau prepare.')
    require(source_proof(repo, candidate, main) == source, 'Source đã đổi trong lúc kiểm.')
    registry = REGISTRY.observe_registry(session, 'rag-' + candidate[:12])
    require(registry['existing_registry_digest'] in (None, converted['oci_manifest_digest']),
            'Tag đã thuộc digest khác; không ghi đè hoặc tự đổi tag.')
    return {'status': 'RAG_ECR_READ_ONLY_PLAN', **registry, 'source': source, 'artifact': artifact, 'oci': converted,
            'jenkins_job_success_verified': False, 'pushed': False, 'deployed': False, 'model_called': False,
            'quality_verified': False, 'runtime_smoke_verified': False, 'release_eligible': False,
            'next': 'Đối chiếu riêng main GitHub/job Jenkins; Plan này chưa là receipt Apply hoặc quality approval.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('repo', 'run-dir', 'oci-dir', 'candidate-commit', 'main-commit'):
        parser.add_argument('--' + flag, required=True)
    args = parser.parse_args()
    try:
        result = plan(REGISTRY.session_from_instance_role(), Path(args.repo), Path(args.run_dir), Path(args.oci_dir),
                      args.candidate_commit, args.main_commit)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        # SDK không được in credential/endpoint hoặc stderr của tool.
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'RAG_ECR_PLAN_ERROR', 'error': message}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
