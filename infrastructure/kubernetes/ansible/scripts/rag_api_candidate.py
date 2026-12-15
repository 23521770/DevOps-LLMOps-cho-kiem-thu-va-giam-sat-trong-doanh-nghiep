"""Ràng buộc RAG dev với candidate CI và publication đã review; không cấp phép production."""
from datetime import datetime, timezone
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess

import manage_ebs_csi_bootstrap as common
import rag_corpus_compat as corpus

ACCOUNT = '685623625363'
REGION = 'ap-southeast-2'
REPOSITORY = 'nt548-g5-rag-api'
REVISION = '21c16ae2fa374b53edaf7812edc37e44fa796f6d'
PUBLICATION_MAIN = '21c16ae2fa374b53edaf7812edc37e44fa796f6d'
PUBLICATION_PLAN_SHA = '5f8464a6d9f79c788c23f14e913e2d3028a915188ec3848689902edc21130e4b'
DIGEST = 'sha256:b3d94ffc87d7e3b0c8caa07615499e339387e8fd6a76ec4a682b853aee88a3aa'
CONFIG = 'sha256:c9b75b8dcce844eb4abb6fa3f6854f3a2c18d1a0757aba414fbf16505d23af8c'
DOCKER_CONFIG = 'sha256:dcb658ea8fc027eb9d77f601558671442104ebf3dc808868ab613c3a11e56868'
IMAGE = f'{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{REPOSITORY}@{DIGEST}'
PREVIOUS_IMAGE = IMAGE.split('@')[0] + '@sha256:e938ea6d1d11168741c679ba067d24048bcd03ec95c933b55994704f7640f5d5'
BUDGET_BASELINE_IMAGE = IMAGE.split('@')[0] + '@sha256:78218c02698b7a701e29a6638ebdc3a8229a0fe3f012e521148d2a0eee3c7b00'
BUDGET_BASELINE_RELEASE_ID = 'candidate-6f16bede4ad1'
RECENT_BASELINE_IMAGE = IMAGE.split('@')[0] + '@sha256:f9feadcc24322c150dd87a53546c54392d98a50aec26a01f28117bdc79189e83'
RECENT_BASELINE_RELEASE_ID = 'candidate-67d561136b5b'
RELEASE_ID = 'candidate-' + REVISION[:12]
PREVIOUS_RELEASE_ID = 'candidate-9f7143694ff1'
# Baseline đã quan sát trong cluster; phải cập nhật khi review một release mới.
ACTIVE_BASELINE_CONFIG = 'rag-config-5h77fgmhk2'
ACTIVE_BASELINE_RELEASE_ID = 'candidate-21c16ae2fa37'
ACTIVE_BASELINE_IMAGE = IMAGE.split('@')[0] + '@sha256:b3d94ffc87d7e3b0c8caa07615499e339387e8fd6a76ec4a682b853aee88a3aa'


@dataclass(frozen=True)
class CandidateIdentity:
    """Danh tính tường minh của một candidate, không tự chứng minh nguồn tin."""
    revision: str
    publication_main: str
    plan_sha: str
    digest: str
    oci_config: str
    docker_config: str

    def __post_init__(self):
        for value in (self.revision, self.publication_main):
            common.require(isinstance(value, str) and re.fullmatch(r'[a-f0-9]{40}', value), 'Sai commit candidate.')
        common.require(isinstance(self.plan_sha, str) and re.fullmatch(r'[a-f0-9]{64}', self.plan_sha),
                       'Sai Plan SHA candidate.')
        for value in (self.digest, self.oci_config, self.docker_config):
            common.require(isinstance(value, str) and re.fullmatch(r'sha256:[a-f0-9]{64}', value),
                           'Sai digest candidate.')


def current_candidate():
    # Tạo tại thời điểm gọi để các kiểm thử hiện tại vẫn patch được pin.
    return CandidateIdentity(REVISION, PUBLICATION_MAIN, PUBLICATION_PLAN_SHA, DIGEST, CONFIG, DOCKER_CONFIG)


def sha(raw):
    return 'sha256:' + hashlib.sha256(raw.encode()).hexdigest()


def fresh(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    common.require(stamp.tzinfo is not None and 0 <= (datetime.now(timezone.utc) - stamp).total_seconds() < 72 * 3600,
                   'Scan/DB thiếu thời gian hoặc quá 72 giờ.')
    return stamp


def check_ecr(aws_cli, profile, ca_bundle, target=None):
    target = current_candidate() if target is None else target
    ca = str(ca_bundle)
    if str(aws_cli).lower().endswith('.exe') and ca.startswith('/mnt/'):
        ca = subprocess.check_output(['wslpath', '-w', ca], text=True, timeout=10).strip()
    cli = [str(aws_cli), '--profile', profile, '--region', REGION, '--ca-bundle', ca, '--output', 'json']
    def call(*args):
        result = subprocess.run(cli + list(args), capture_output=True, text=True, timeout=60)
        common.require(result.returncode == 0, 'Không đọc được AWS/ECR; kiểm profile và CA, không tắt TLS.')
        return json.loads(result.stdout)
    common.require(call('sts', 'get-caller-identity').get('Account') == ACCOUNT, 'Sai AWS account.')
    details = call('ecr', 'describe-images', '--registry-id', ACCOUNT, '--repository-name', REPOSITORY,
                   '--image-ids', 'imageTag=rag-' + target.revision[:12]).get('imageDetails', [])
    common.require(len(details) == 1 and details[0].get('imageDigest') == target.digest and
        details[0].get('registryId') == ACCOUNT and details[0].get('repositoryName') == REPOSITORY,
        'Tag RAG không trỏ tới digest đã review.')
    result = call('ecr', 'batch-get-image', '--registry-id', ACCOUNT, '--repository-name', REPOSITORY,
                  '--image-ids', 'imageDigest=' + target.digest, '--accepted-media-types', 'application/vnd.oci.image.manifest.v1+json')
    images = result.get('images') or []
    common.require(not result.get('failures') and isinstance(images, list) and images, 'Không đọc được manifest ECR.')
    for image in images:
        raw = image.get('imageManifest')
        common.require(isinstance(raw, str) and len(raw.encode()) <= 1024 * 1024 and sha(raw) == target.digest and
            image.get('registryId') == ACCOUNT and image.get('repositoryName') == REPOSITORY and
            image.get('imageId', {}).get('imageDigest') == target.digest and
            image.get('imageManifestMediaType') == 'application/vnd.oci.image.manifest.v1+json', 'Manifest ECR khác digest/owner.')
        manifest = json.loads(raw)
        common.require(manifest.get('schemaVersion') == 2 and manifest.get('mediaType') == 'application/vnd.oci.image.manifest.v1+json'
            and manifest.get('config', {}).get('digest') == target.oci_config, 'Manifest ECR khác config OCI của candidate.')
    return {'account': ACCOUNT, 'region': REGION, 'repository': REPOSITORY, 'digest': target.digest, 'config_digest': target.oci_config}


def validate_scan(scan, target=None):
    target = current_candidate() if target is None else target
    original_keys = {'publication', 'report', 'db', 'ecr'}
    common.require(isinstance(scan, dict) and set(scan) in (original_keys, original_keys | {'rescan'}),
                   'Thiếu publication/report/DB/ECR RAG hoặc schema sai.')
    receipt = scan['publication']; plan = receipt['plan']
    canonical = json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    common.require(receipt.get('state') == 'verified' and receipt.get('plan_sha256') == target.plan_sha and
        hashlib.sha256(canonical.encode()).hexdigest() == target.plan_sha and plan.get('schema_version') == 1,
        'Publication RAG chưa verified hoặc khác Plan đã duyệt.')
    inputs, binding = plan['inputs'], plan['binding']; artifact, oci = binding['artifact'], binding['oci']
    common.require(inputs.get('image_kind') == binding.get('image_kind') == 'rag' and
        inputs.get('candidate') == binding['source'].get('candidate_commit') == artifact.get('source_commit') == target.revision and
        inputs.get('main') == target.publication_main and binding.get('repository') == IMAGE.split('@')[0] and
        binding.get('tag') == 'rag-' + target.revision[:12] and oci.get('oci_manifest_digest') == target.digest and
        oci.get('oci_config_digest') == target.oci_config and artifact.get('config_digest') == target.docker_config and
        artifact.get('high_critical') == 0, 'Publication sai loại image/candidate/config/digest.')
    common.require(scan['ecr'] == {'account': ACCOUNT, 'region': REGION, 'repository': REPOSITORY,
        'digest': target.digest, 'config_digest': target.oci_config}, 'Thiếu Verify ECR hiện tại.')
    evidence = artifact
    if 'rescan' in scan:
        evidence = scan['rescan']
        common.require(isinstance(evidence, dict) and set(evidence) == {
            'schema_version', 'publication_plan_sha256', 'archive_sha256', 'registry_digest',
            'config_digest', 'report_sha256', 'db_metadata_sha256', 'db_sha256',
        } and evidence['schema_version'] == 1 and evidence['publication_plan_sha256'] == target.plan_sha
            and re.fullmatch('sha256:[a-f0-9]{64}', evidence['archive_sha256'])
            and evidence['archive_sha256'] == artifact['archive_sha256'] and evidence['registry_digest'] == target.digest
            and evidence['config_digest'] == target.docker_config and re.fullmatch('sha256:[a-f0-9]{64}', evidence['db_sha256']),
            'Bằng chứng quét lại sai publication, archive, DB hoặc image.')
    for name, field in (('report', 'report_sha256'), ('db', 'db_metadata_sha256')):
        raw = scan[name]
        common.require(isinstance(raw, str) and 0 < len(raw.encode()) <= 8 * 1024 * 1024 and sha(raw) == evidence[field],
                       'Byte report/DB khác bằng chứng RAG.')
    report, db = json.loads(scan['report']), json.loads(scan['db'])
    updated_at = db['VulnerabilityDB']['UpdatedAt']; created, updated = fresh(report['CreatedAt']), fresh(updated_at)
    common.require(db.get('Version') == '0.76.2' and report.get('SchemaVersion') == 2 and updated <= created and
        report.get('ArtifactType') == 'container_image' and report.get('Metadata', {}).get('ImageID') == target.docker_config,
        'Scan khác image/DB/version.')
    if 'rescan' in scan:
        old_scan = datetime.fromisoformat(artifact['scanned_at'].replace('Z', '+00:00'))
        old_db = datetime.fromisoformat(artifact['db_updated_at'].replace('Z', '+00:00'))
        common.require(created > old_scan and updated >= old_db, 'Bằng chứng quét lại cũ hơn hoặc trùng lần publish.')
    else:
        common.require(report['CreatedAt'] == artifact['scanned_at'] and updated_at == artifact['db_updated_at'],
                       'Timestamp khác publication RAG.')
    results = report.get('Results')
    common.require(report.get('Metadata', {}).get('OS', {}).get('Family') == 'wolfi' and isinstance(results, list), 'Thiếu scan Wolfi.')
    os_count = sum(len(x.get('Packages') or []) for x in results if x.get('Class') == 'os-pkgs' and x.get('Type') == 'wolfi')
    py_count = sum(len(x.get('Packages') or []) for x in results if x.get('Class') == 'lang-pkgs' and x.get('Type') == 'python-pkg')
    common.require(os_count > 0 and py_count > 0 and os_count == artifact['os_packages'] and py_count == artifact['python_packages'],
                   'Thiếu inventory Wolfi/Python hoặc khác artifact.')
    common.require(not any(v.get('Severity') in ('HIGH', 'CRITICAL') for x in results for v in (x.get('Vulnerabilities') or [])),
                   'Image có HIGH/CRITICAL.')


def evidence(directory, root, aws_cli, profile, ca_bundle, target=None):
    common.require(directory.is_absolute() and directory.is_dir() and not directory.is_symlink() and
                   not directory.resolve().is_relative_to(root.resolve()), 'Evidence cần ở ngoài Git.')
    def read(name):
        path = directory / name
        common.require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 8 * 1024 * 1024,
                       'Thiếu evidence an toàn: ' + name)
        return path.read_bytes().decode('utf-8')
    rescan_names = ('rescan.json', 'rescan-report.json', 'rescan-db-metadata.json')
    present = [(directory / name).exists() or (directory / name).is_symlink() for name in rescan_names]
    common.require(not any(present) or all(present), 'Bộ bằng chứng quét lại thiếu file; dừng thay vì dùng scan cũ.')
    report, db = rescan_names[1:] if all(present) else ('trivy-report.json', 'trivy-db-metadata.json')
    scan = {'publication': json.loads(read('publication.json')), 'report': read(report),
            'db': read(db), 'ecr': check_ecr(aws_cli, profile, ca_bundle) if target is None else check_ecr(aws_cli, profile, ca_bundle, target)}
    if all(present):
        scan['rescan'] = json.loads(read(rescan_names[0]))
    validate_scan(scan) if target is None else validate_scan(scan, target)
    return scan


def validate_manifest(scan, manifest):
    """Chặn lỗi tương thích thật trước rollout, kể cả scan bảo mật đã PASS."""
    context = scan['publication']['plan']['binding']['source'].get('context', {})
    common.require(context.get('datasets_raw/bidding_knowledge_corpus.jsonl', {}).get('sha256') == corpus.SOURCE_SHA and
        manifest['recipe'].get('corpus_hash') == corpus.KB_SHA, 'Corpus image/KB ngoài phép chuyển xuống dòng đã review.')
    report = json.loads(scan['report'])
    packages = [p for r in report['Results'] if r.get('Class') == 'lang-pkgs' and r.get('Type') == 'python-pkg' for p in (r.get('Packages') or [])]
    for name, version in manifest['recipe']['packages'].items():
        found = [p.get('Version', '').split('+')[0] for p in packages if p.get('Name', '').lower().replace('_', '-') == name.lower().replace('_', '-')]
        common.require(found == [version], 'Dependency image khác KB: ' + name)
