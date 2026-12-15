#!/usr/bin/env python3
"""Đối chiếu Jenkins, ECR, scan và KB cho candidate RAG dev; chỉ đọc."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import rag_api_candidate as candidate

spec = importlib.util.spec_from_file_location('jenkins_rag_evidence', ROOT / 'ci/verify-jenkins-rag-publication.py')
jenkins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jenkins)


def jenkins_evidence(build, port, ca, password_file):
    jenkins.require(1 <= build <= 999999999 and 1 <= port <= 65535, 'Sai build hoặc port.')
    jenkins.require(ca.is_absolute() and ca.is_file() and not ca.is_symlink(), 'CA Jenkins không hợp lệ.')
    password = jenkins.load_password(password_file)
    prefix = f'/job/{jenkins.JOB}/{build}'
    info = jenkins.retrieve(port, ca, password, prefix +
        '/api/json?tree=number,result,building,actions[lastBuiltRevision[SHA1],parameters[name,value]],artifacts[relativePath]')
    jenkins.validate_info(build, info)
    artifacts = [jenkins.retrieve(port, ca, password,
                 prefix + f'/artifact/.ci-rag-review/build-{build}-{name}.json')
                 for name in ('image', 'oci', 'publish-plan', 'publish-verify')]
    return jenkins.validate(build, info, *artifacts)


def verify(jenkins_result, directory, aws_cli, aws_profile, aws_ca):
    jenkins.require(jenkins_result.get('status') == 'JENKINS_RAG_PUBLICATION_EVIDENCE_VERIFIED'
                    and jenkins_result.get('jenkins_job_success_verified') is True,
                    'Thiếu kết quả Jenkins độc lập.')
    commit = jenkins_result['source_commit']
    image = jenkins_result['image']
    prefix = jenkins.REPOSITORY + '@'
    jenkins.require(isinstance(image, str) and image.startswith(prefix), 'Sai repository image.')
    target = candidate.CandidateIdentity(commit, commit, jenkins_result['publication_plan_sha256'],
                 image[len(prefix):], jenkins_result['oci_config_digest'], jenkins_result['docker_config_digest'])
    scan = candidate.evidence(directory, ROOT, aws_cli, aws_profile, aws_ca, target)
    manifest = json.loads((ROOT / 'gitops/environments/dev/kb-manifest.json').read_text(encoding='utf-8'))
    candidate.validate_manifest(scan, manifest)
    report = json.loads(scan['report'])
    db = json.loads(scan['db'])
    return {'status': 'RAG_PROMOTION_EVIDENCE_READ_ONLY_VERIFIED', 'build': jenkins_result['build'],
            'source_commit': target.revision, 'image': image, 'publication_plan_sha256': target.plan_sha,
            'jenkins_success_verified': True, 'ecr_verified': True, 'scan_freshness_verified': True,
            'high_critical': 0, 'kb_manifest_compatible': True,
            'scan_at': report['CreatedAt'], 'db_updated_at': db['VulnerabilityDB']['UpdatedAt'],
            'kb_manifest_source': 'local_checkout', 'remote_main_freshness_verified': False,
            'cluster_verified': False, 'quality_verified': False, 'runtime_smoke_verified': False,
            'release_eligible': False, 'deployed_in_this_step': False, 'bedrock_called': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=int, required=True)
    parser.add_argument('--port', type=int, default=8444)
    for flag in ('jenkins-ca', 'password-file', 'evidence-dir', 'aws-cli', 'aws-ca'):
        parser.add_argument('--' + flag, type=Path, required=True)
    parser.add_argument('--aws-profile', default='nt548-new')
    args = parser.parse_args()
    try:
        jenkins.require(re.fullmatch(r'[A-Za-z0-9_-]{1,64}', args.aws_profile) is not None, 'Sai tên AWS profile.')
        for path in (args.aws_cli, args.aws_ca):
            jenkins.require(path.is_absolute() and path.is_file() and not path.is_symlink(), 'AWS CLI hoặc CA không hợp lệ.')
        result = jenkins_evidence(args.build, args.port, args.jenkins_ca, args.password_file)
        print(json.dumps(verify(result, args.evidence_dir, args.aws_cli, args.aws_profile, args.aws_ca),
                         ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'RAG_PROMOTION_EVIDENCE_ERROR', 'error': message},
                         ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
