#!/usr/bin/env python3
"""Đối chiếu build Jenkins đã kết thúc với metadata publish RAG; chỉ đọc."""
import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys

JOB = 'ci-root-tests'
REPOSITORY = '685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api'
COMMIT = re.compile(r'[a-f0-9]{40}\Z')
DIGEST = re.compile(r'sha256:[a-f0-9]{64}\Z')
SHA = re.compile(r'[a-f0-9]{64}\Z')
MAX_BYTES = 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_info(build_number, info):
    require(type(build_number) is int and 1 <= build_number <= 999999999, 'Số build không hợp lệ.')
    require(info.get('number') == build_number and info.get('building') is False
            and info.get('result') == 'SUCCESS', 'Jenkins chưa kết thúc SUCCESS.')
    actions = info.get('actions')
    require(isinstance(actions, list), 'Thiếu action Jenkins.')
    revisions = [a['lastBuiltRevision']['SHA1'] for a in actions
                 if isinstance(a, dict) and isinstance(a.get('lastBuiltRevision'), dict)
                 and 'SHA1' in a['lastBuiltRevision']]
    require(revisions and all(isinstance(x, str) and COMMIT.fullmatch(x) for x in revisions)
            and len(set(revisions)) == 1, 'Không xác định được commit Jenkins duy nhất.')
    commit = revisions[0]
    parameters = [p for a in actions if isinstance(a, dict)
                  for p in (a.get('parameters') or []) if isinstance(p, dict)]
    for name in ('BUILD_RAG_IMAGE', 'PUBLISH_RAG_IMAGE'):
        found = [p.get('value') for p in parameters if p.get('name') == name]
        require(len(found) == 1 and found[0] is True, 'Build không bật cả build và publish RAG.')
    expected_paths = {f'.ci-rag-review/build-{build_number}-{n}.json'
                      for n in ('image', 'oci', 'publish-plan', 'publish-verify')}
    artifacts = info.get('artifacts')
    require(isinstance(artifacts, list) and expected_paths <= {
        a.get('relativePath') for a in artifacts if isinstance(a, dict)}, 'Thiếu artifact Jenkins.')
    return commit


def validate(build_number, info, image, oci, plan, publication):
    commit = validate_info(build_number, info)
    require(image.get('status') == 'PASS' and image.get('scope') == 'rag_build_scan_only'
            and image.get('source_commit') == commit and image.get('high_critical') == 0
            and type(image.get('high_critical')) is int
            and image.get('os_family') == 'wolfi' and image.get('os_packages', 0) > 0
            and image.get('python_packages', 0) > 0, 'Metadata build/scan RAG không đạt.')
    require(oci.get('status') == 'RAG_OCI_PREPARED' and oci.get('image_kind') == 'rag'
            and oci.get('source_commit') == commit and type(oci.get('high_critical')) is int
            and oci.get('high_critical') == 0
            and oci.get('config_content_equal') is True
            and oci.get('source_archive_sha256') == image.get('archive_sha256')
            and oci.get('source_config_digest') == image.get('config_digest'),
            'OCI không khớp image đã quét.')
    for value in (image.get('archive_sha256'), image.get('config_digest'),
                  oci.get('oci_manifest_digest'), oci.get('oci_config_digest')):
        require(isinstance(value, str) and DIGEST.fullmatch(value), 'Sai định dạng digest.')
    digest = oci['oci_manifest_digest']
    tag = 'rag-' + commit[:12]
    require(plan.get('status') == 'RAG_PUBLISH_PLAN_READY' and plan.get('tag') == tag
            and plan.get('registry_digest') == digest and isinstance(plan.get('plan_sha256'), str)
            and SHA.fullmatch(plan['plan_sha256']), 'Plan publish khác candidate.')
    require(publication.get('status') == 'RAG_ECR_MANIFEST_VERIFIED'
            and publication.get('tag') == tag and publication.get('registry_digest') == digest
            and publication.get('image') == REPOSITORY + '@' + digest,
            'Verify publish khác Plan hoặc image.')
    require(all(publication.get(k) is False for k in
            ('deployed', 'model_called', 'quality_verified', 'runtime_smoke_verified', 'release_eligible')),
            'Kết quả publish chứa claim ngoài phạm vi.')
    return {'status': 'JENKINS_RAG_PUBLICATION_EVIDENCE_VERIFIED',
            'job': JOB, 'build': build_number, 'source_commit': commit,
            'image': REPOSITORY + '@' + digest, 'tag': tag,
            'publication_plan_sha256': plan['plan_sha256'],
            'oci_config_digest': oci['oci_config_digest'],
            'docker_config_digest': image['config_digest'],
            'jenkins_job_success_verified': True, 'ecr_current_verified': False,
            'scan_freshness_verified': False, 'gitops_compatibility_verified': False,
            'quality_verified': False, 'runtime_smoke_verified': False,
            'release_eligible': False, 'deployment_verified_in_this_check': False}


def load_password(path):
    require(path.is_absolute() and path.is_file() and not path.is_symlink(), 'File credential không hợp lệ.')
    st = path.stat()
    require(os.name == 'posix' and st.st_uid == os.geteuid() and st.st_mode & 0o077 == 0,
            'Credential phải thuộc user hiện tại, quyền riêng trên Linux.')
    raw = path.read_bytes().rstrip(b'\r\n')
    require(0 < len(raw) <= 4096 and b'\n' not in raw and b'\r' not in raw, 'Credential không hợp lệ.')
    return raw


def retrieve(port, ca_file, password, path):
    ctx = ssl.create_default_context(cafile=str(ca_file))
    conn = http.client.HTTPSConnection('localhost', port, timeout=15, context=ctx)
    try:
        auth = base64.b64encode(b'admin:' + password).decode('ascii')
        conn.request('GET', path, headers={'Authorization': 'Basic ' + auth, 'Accept': 'application/json'})
        response = conn.getresponse()
        require(response.status == 200, 'Jenkins không trả HTTP 200; kiểm tunnel, quyền và artifact.')
        raw = response.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES, 'Phản hồi Jenkins quá lớn.')
        return json.loads(raw)
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=int, required=True)
    parser.add_argument('--port', type=int, default=8444)
    parser.add_argument('--ca-file', type=Path, required=True)
    parser.add_argument('--password-file', type=Path, required=True)
    args = parser.parse_args()
    try:
        require(1 <= args.build <= 999999999 and 1 <= args.port <= 65535, 'Sai build hoặc port.')
        require(args.ca_file.is_absolute() and args.ca_file.is_file()
                and not args.ca_file.is_symlink(), 'CA Jenkins không hợp lệ.')
        password = load_password(args.password_file)
        root = f'/job/{JOB}/{args.build}'
        info = retrieve(args.port, args.ca_file, password, root +
                        '/api/json?tree=number,result,building,actions[lastBuiltRevision[SHA1],parameters[name,value]],artifacts[relativePath]')
        validate_info(args.build, info)
        data = [retrieve(args.port, args.ca_file, password,
                root + f'/artifact/.ci-rag-review/build-{args.build}-{name}.json')
                for name in ('image', 'oci', 'publish-plan', 'publish-verify')]
        print(json.dumps(validate(args.build, info, *data), ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'JENKINS_RAG_EVIDENCE_ERROR', 'error': message}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
