#!/usr/bin/env python3
"""Engine Plan/Apply/Verify OCI lên ECR; CLI này giữ mặc định frontend, không deploy."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE_ROOT = HERE.parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PLAN = load('publish_frontend_plan', 'plan-frontend-ecr.py')
OCI = load('publish_frontend_oci', 'prepare-frontend-oci.py')
require = PLAN.require
STATES = ('ready', 'applying', 'needs_reconcile', 'verified')


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def digest(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def private(path, directory=False):
    require(path.is_absolute() and not path.is_symlink(), 'Cần đường dẫn tuyệt đối, không symlink.')
    stat = path.stat()
    require((path.is_dir() if directory else path.is_file()) and stat.st_uid == os.geteuid()
            and stat.st_mode & 0o077 == 0, 'File/thư mục cần thuộc user chạy và có quyền riêng.')


def observe(session, inputs):
    require(os.geteuid() != 0, 'Chạy bằng user Jenkins, không chạy root.')
    repo = Path(inputs['repo'])
    require(repo.resolve() == SOURCE_ROOT, 'Phải chạy script từ chính checkout được review.')
    run_dir, oci_dir = Path(inputs['run_dir']), Path(inputs['oci_dir'])
    private(oci_dir, directory=True)
    private(oci_dir / 'image.oci.tar')
    kind = inputs.get('image_kind', 'frontend')
    require(kind in ('frontend', 'rag'), 'Loại image không hỗ trợ.')
    if kind == 'rag':
        rag = load('publish_rag_plan', 'plan-rag-ecr.py')
        current = rag.plan(session, repo, run_dir, oci_dir, inputs['candidate'], inputs['main'])
        require(current.get('status') == 'RAG_ECR_READ_ONLY_PLAN', 'Thiếu Plan RAG đã kiểm artifact/OCI.')
        converted = current['oci']
    else:
        current = PLAN.plan(session, repo, run_dir, inputs['candidate'], inputs['main'])
        source_config = OCI.docker_config(run_dir / 'image.tar')
        converted = OCI.check_oci(oci_dir / 'image.oci.tar', source_config)
    tool = OCI.check_tool()
    existing = current['existing_registry_digest']
    require(existing in (None, converted['oci_manifest_digest']),
            'Tag đã thuộc digest khác; không ghi đè, xóa hoặc tự đổi tag.')
    artifact = {key: value for key, value in current['artifact'].items() if key != 'verified_at'}
    binding = {'source': current['source'], 'artifact': artifact, 'oci': converted,
               'repository': current['repository'], 'tag': current['tag'], 'skopeo_version': '1.13.3'}
    if kind == 'rag':
        require(binding['repository'] == PLAN.URI and binding['tag'] == 'rag-' + inputs['candidate'][:12],
                'Đích RAG khác repository/tag đã chọn.')
        binding['image_kind'] = 'rag'
    return binding, existing, tool


def write_receipt(path, data, create=False):
    private(path.parent, directory=True)
    require(not path.resolve().is_relative_to(SOURCE_ROOT), 'Receipt phải nằm ngoài Git checkout.')
    raw = canonical(data) + b'\n'
    if create:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as output:
            output.write(raw)
        return
    private(path)
    fd, temporary = tempfile.mkstemp(prefix='.frontend-receipt-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(raw)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def prepare(session, inputs, path, *, image_kind='frontend'):
    require(image_kind in ('frontend', 'rag') and inputs.get('image_kind', 'frontend') == image_kind,
            'CLI và loại image trong inputs không khớp.')
    binding, existing, _ = observe(session, inputs)
    require(binding.get('image_kind', 'frontend') == image_kind, 'Loại image trong binding không khớp CLI.')
    plan = {'schema_version': 1, 'inputs': inputs, 'binding': binding,
            'existing_registry_digest': existing, 'planned_at': datetime.now(timezone.utc).isoformat()}
    receipt = {'plan': plan, 'plan_sha256': digest(plan), 'state': 'ready'}
    write_receipt(path, receipt, create=True)
    return {'status': image_kind.upper() + '_PUBLISH_PLAN_READY', 'plan_sha256': receipt['plan_sha256'],
            'tag': binding['tag'], 'registry_digest': binding['oci']['oci_manifest_digest'],
            'already_present': existing is not None, 'pushed': False,
            'remote_main_freshness_verified': False, 'jenkins_job_success_verified': False}


def read_receipt(path, expected):
    private(path)
    require(path.stat().st_size <= 1024 * 1024, 'Receipt quá lớn.')
    receipt = OCI.unique_json(path.read_bytes())
    require(re.fullmatch(r'[a-f0-9]{64}', expected or '') and receipt.get('plan_sha256') == expected
            and digest(receipt['plan']) == expected and receipt['plan'].get('schema_version') == 1
            and receipt.get('state') in STATES, 'Plan/hash/trạng thái receipt không khớp.')
    return receipt


def registry_proof(session, binding):
    ecr = session.client('ecr', region_name=PLAN.REGION)
    expected = binding['oci']['oci_manifest_digest']
    detail = ecr.describe_images(registryId=PLAN.ACCOUNT, repositoryName=PLAN.REPOSITORY,
                                 imageIds=[{'imageTag': binding['tag']}]).get('imageDetails') or []
    require(len(detail) == 1 and detail[0].get('imageDigest') == expected,
            'Tag registry chưa trỏ đến đúng manifest; cần đối soát.')
    result = ecr.batch_get_image(registryId=PLAN.ACCOUNT, repositoryName=PLAN.REPOSITORY,
                                imageIds=[{'imageDigest': expected}], acceptedMediaTypes=[OCI.OCI_MANIFEST])
    images = result.get('images') or []
    require(not result.get('failures') and isinstance(images, list) and images,
            'Không đọc được đúng manifest registry.')
    # ECR có thể trả một bản ghi cho mỗi tag của cùng digest; kiểm toàn bộ.
    first_manifest = images[0].get('imageManifest')
    for image in images:
        manifest = image.get('imageManifest')
        require(image.get('registryId') == PLAN.ACCOUNT and image.get('repositoryName') == PLAN.REPOSITORY
                and image.get('imageId', {}).get('imageDigest') == expected
                and image.get('imageManifestMediaType') == OCI.OCI_MANIFEST
                and isinstance(manifest, str) and len(manifest) <= 1024 * 1024
                and manifest == first_manifest
                and 'sha256:' + hashlib.sha256(manifest.encode()).hexdigest() == expected,
                'Manifest registry khác OCI đã kiểm; không coi là Verify đạt.')
    return expected


def copy_once(session, tool, image, binding, parent):
    kind = binding.get('image_kind', 'frontend')
    require(kind in ('frontend', 'rag') and binding.get('repository') == PLAN.URI
            and re.fullmatch(kind + r'-[a-f0-9]{12}', binding.get('tag', '')),
            'Sai loại image/repository/tag trước đăng nhập ECR.')
    ecr = session.client('ecr', region_name=PLAN.REGION)
    records = ecr.get_authorization_token(registryIds=[PLAN.ACCOUNT]).get('authorizationData') or []
    registry = PLAN.URI.split('/')[0]
    require(len(records) == 1 and records[0].get('proxyEndpoint') == 'https://' + registry,
            'Sai endpoint đăng nhập ECR.')
    token = records[0].get('authorizationToken')
    require(isinstance(token, str) and len(token) <= 64 * 1024, 'Token ECR không hợp lệ.')
    try:
        valid = base64.b64decode(token, validate=True).startswith(b'AWS:')
    except ValueError:
        valid = False
    require(valid, 'Token ECR sai định dạng.')
    # Token chỉ ghi trong thư mục 0700 ngoài Git, không đưa vào argv/stdout.
    with tempfile.TemporaryDirectory(prefix='.' + kind + '-ecr-auth-', dir=parent) as directory:
        auth = Path(directory) / 'auth.json'
        fd = os.open(auth, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as output:
            output.write(canonical({'auths': {registry: {'auth': token}}}))
        args = [str(tool), 'copy', '--quiet', '--preserve-digests', '--authfile', str(auth),
                'oci-archive:' + str(image) + ':' + kind, 'docker://' + PLAN.URI + ':' + binding['tag']]
        result = subprocess.run(args, env=OCI.safe_env(), capture_output=True, timeout=600, check=False)
        require(result.returncode == 0, 'Copy chưa xác nhận thành công; chạy Verify, không tự lặp push.')


def execute(session, path, expected, action, *, image_kind='frontend'):
    receipt = read_receipt(path, expected)
    plan = receipt['plan']
    require(action in ('apply', 'verify') and image_kind in ('frontend', 'rag')
            and plan['inputs'].get('image_kind', 'frontend') == image_kind,
            'CLI/action và loại image của receipt không khớp.')
    binding, existing, tool = observe(session, plan['inputs'])
    require(binding.get('image_kind', 'frontend') == image_kind, 'Loại image trong binding không khớp receipt.')
    require(binding == plan['binding'], 'Source/artifact/report/OCI đã đổi; cần Plan mới.')
    if action == 'apply' and receipt['state'] == 'ready' and existing is None:
        planned = datetime.fromisoformat(plan['planned_at']).astimezone(timezone.utc)
        age = (datetime.now(timezone.utc) - planned).total_seconds()
        require(0 <= age <= 7200, 'Plan ngoài hạn hai giờ; cần Plan mới.')
        receipt['state'] = 'applying'
        write_receipt(path, receipt)
        try:
            copy_once(session, tool, Path(plan['inputs']['oci_dir']) / 'image.oci.tar', binding, path.parent)
        except Exception:
            receipt['state'] = 'needs_reconcile'
            write_receipt(path, receipt)
            raise
    # Rerun sau lỗi chỉ đọc registry. Không lặp copy khi kết quả lần trước chưa rõ.
    try:
        current, _, _ = observe(session, plan['inputs'])
        require(current == binding, 'Nguồn đã đổi trong lúc publish; cần đối soát.')
        registry_digest = registry_proof(session, binding)
    except Exception:
        if receipt['state'] != 'ready':
            receipt['state'] = 'needs_reconcile'
            write_receipt(path, receipt)
        raise
    receipt['state'] = 'verified'
    receipt['verified_at'] = datetime.now(timezone.utc).isoformat()
    write_receipt(path, receipt)
    result = {'status': image_kind.upper() + '_ECR_MANIFEST_VERIFIED', 'registry_digest': registry_digest,
            'image': PLAN.URI + '@' + registry_digest, 'tag': binding['tag'],
            'jenkins_job_success_verified': False, 'deployed': False}
    if image_kind == 'rag':
        result.update(quality_verified=False, runtime_smoke_verified=False, release_eligible=False, model_called=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--plan-sha')
    for flag in ('repo', 'run-dir', 'oci-dir', 'candidate-commit', 'main-commit'):
        parser.add_argument('--' + flag)
    args = parser.parse_args()
    old = os.umask(0o077)
    try:
        session = PLAN.session_from_instance_role()
        if args.action == 'plan':
            require(all((args.repo, args.run_dir, args.oci_dir, args.candidate_commit, args.main_commit)),
                    'Plan cần repo, run-dir, oci-dir và hai commit SHA.')
            inputs = {'repo': args.repo, 'run_dir': args.run_dir, 'oci_dir': args.oci_dir,
                      'candidate': args.candidate_commit, 'main': args.main_commit}
            result = prepare(session, inputs, Path(args.receipt))
        else:
            result = execute(session, Path(args.receipt), args.plan_sha, args.action)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        # Không in stderr của Skopeo hoặc chuỗi lỗi SDK có thể chứa credential.
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'FRONTEND_PUBLISH_ERROR', 'error': message}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        os.umask(old)


if __name__ == '__main__':
    sys.exit(main())
