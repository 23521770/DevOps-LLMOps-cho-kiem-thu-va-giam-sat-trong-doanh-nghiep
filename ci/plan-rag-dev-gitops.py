#!/usr/bin/env python3
"""Plan diff GitOps RAG dev từ Jenkins/ECR/KB đã kiểm; không ghi Git hoặc cluster."""
import argparse
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'infrastructure/kubernetes/ansible/scripts'))
import manage_ebs_csi_bootstrap as common
import preview_rag_api as preview

spec = importlib.util.spec_from_file_location('promotion_evidence', ROOT / 'ci/verify-rag-promotion-evidence.py')
proof = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proof)

KUSTOM = 'gitops/environments/dev/kustomization.yaml'
CONFIG = 'gitops/environments/dev/.env.config'
CANDIDATE = 'infrastructure/kubernetes/ansible/scripts/rag_api_candidate.py'
FILES = (KUSTOM, CONFIG, CANDIDATE)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replace_once(text, pattern, value):
    changed, count = re.subn(pattern, lambda m: m.group(1) + value + m.group(2), text, flags=re.MULTILINE)
    require(count == 1, 'Source GitOps không khớp hợp đồng; dừng để review.')
    return changed


def assignment(text, name, pattern):
    matches = re.findall(r'^' + name + r" = '(" + pattern + r")'$", text, re.MULTILINE)
    require(len(matches) == 1, 'Thiếu hoặc trùng pin candidate: ' + name)
    return matches[0]


def propose(files, evidence, jenkins, baseline_name):
    require(set(files) == set(FILES) and all(isinstance(v, str) for v in files.values()), 'Thiếu source GitOps.')
    require(evidence.get('status') == 'RAG_PROMOTION_EVIDENCE_READ_ONLY_VERIFIED'
            and all(evidence.get(x) is True for x in ('jenkins_success_verified', 'ecr_verified',
                                                       'scan_freshness_verified', 'kb_manifest_compatible')),
            'Bằng chứng candidate chưa đạt.')
    require(evidence.get('source_commit') == jenkins.get('source_commit')
            and evidence.get('image') == jenkins.get('image')
            and evidence.get('publication_plan_sha256') == jenkins.get('publication_plan_sha256'),
            'Evidence khác metadata Jenkins.')
    revision, plan_sha = evidence['source_commit'], evidence['publication_plan_sha256']
    image = evidence['image']
    prefix = proof.jenkins.REPOSITORY + '@'
    require(isinstance(revision, str) and re.fullmatch(r'[a-f0-9]{40}', revision)
            and isinstance(image, str) and image.startswith(prefix)
            and re.fullmatch(r'sha256:[a-f0-9]{64}', image[len(prefix):])
            and isinstance(plan_sha, str) and re.fullmatch(r'[a-f0-9]{64}', plan_sha)
            and isinstance(baseline_name, str) and re.fullmatch(r'rag-config-[a-z0-9]{10}', baseline_name),
            'Sai danh tính candidate/baseline.')
    digest = image[len(prefix):]
    proof.candidate.CandidateIdentity(revision, revision, plan_sha, digest,
        jenkins.get('oci_config_digest'), jenkins.get('docker_config_digest'))
    old = files[CANDIDATE]
    old_revision = assignment(old, 'REVISION', '[a-f0-9]{40}')
    old_digest = assignment(old, 'DIGEST', 'sha256:[a-f0-9]{64}')
    old_release = 'candidate-' + old_revision[:12]
    require(re.findall(r"^RELEASE_ID = 'candidate-' \+ REVISION\[:12\]$", old, re.MULTILINE)
            == ["RELEASE_ID = 'candidate-' + REVISION[:12]"], 'Pin release hiện tại sai.')
    require(re.findall(r'^RELEASE_ID=(.+)$', files[CONFIG], re.MULTILINE) == [old_release]
            and re.findall(r'^    digest: (sha256:[a-f0-9]{64})$', files[KUSTOM], re.MULTILINE) == [old_digest],
            'Image/config GitOps khác pin hiện tại.')
    if revision == old_revision and digest == old_digest:
        return dict(files), {'status': 'RAG_DEV_GITOPS_ALREADY_CURRENT', 'changed': False}
    require(revision != old_revision and digest != old_digest, 'Commit hoặc digest trùng một phần; dừng đối soát.')
    updated = dict(files)
    updated[KUSTOM] = replace_once(updated[KUSTOM], r'^(    digest: )sha256:[a-f0-9]{64}()$', digest)
    updated[CONFIG] = replace_once(updated[CONFIG], r'^(RELEASE_ID=)candidate-[a-f0-9]{12}()$', 'candidate-' + revision[:12])
    values = {'REVISION': revision, 'PUBLICATION_MAIN': revision, 'PUBLICATION_PLAN_SHA': plan_sha,
              'DIGEST': digest, 'CONFIG': jenkins.get('oci_config_digest'),
              'DOCKER_CONFIG': jenkins.get('docker_config_digest'), 'ACTIVE_BASELINE_CONFIG': baseline_name,
              'ACTIVE_BASELINE_RELEASE_ID': old_release}
    for name, value in values.items():
        require(isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9:_-]+', value), 'Sai giá trị pin: ' + name)
        updated[CANDIDATE] = replace_once(updated[CANDIDATE],
            r"^(" + name + r" = ')[^'\r\n]+('$)", value)
    updated[CANDIDATE] = replace_once(updated[CANDIDATE],
        r"^(ACTIVE_BASELINE_IMAGE = IMAGE\.split\('@'\)\[0\] \+ '@)sha256:[a-f0-9]{64}('$)", old_digest)
    return updated, {'status': 'RAG_DEV_GITOPS_CHANGE_PLANNED', 'changed': True,
                     'candidate': revision, 'image': image, 'baseline_image': prefix + old_digest,
                     'baseline_configmap': baseline_name, 'release_id': 'candidate-' + revision[:12]}


def source_proof(root, revision):
    git = common.git_reader(root)
    require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repository origin.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0])
            and remote[1] == 'refs/heads/main', 'Không đọc được remote main.')
    main = remote[0]
    require(git('rev-parse', 'HEAD').strip() == main
            and not git('status', '--porcelain', '--untracked-files=all').strip(), 'Checkout phải sạch và đúng remote main.')
    require(git('merge-base', revision, main).strip() == revision, 'Candidate không thuộc lịch sử main.')
    paths = ('llmops-model-eval-db-design/rag_prototype', 'llmops-model-eval-db-design/.dockerignore',
             'llmops-model-eval-db-design/datasets_raw/bidding_knowledge_corpus.jsonl')
    require(not git('diff', '--name-status', revision, main, '--', *paths).strip(),
            'Context RAG đã đổi sau candidate; cần build mới.')
    return main



def build_plan(args):
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,64}', args.aws_profile) is not None, 'Sai AWS profile.')
    for path in (args.aws_cli, args.aws_ca, args.kubectl):
        require(path.is_absolute() and path.is_file() and not path.is_symlink(), 'Thiếu CLI hoặc CA.')
    os.environ['GIT_TERMINAL_PROMPT'] = '0'
    jenkins = proof.jenkins_evidence(args.build, args.port, args.jenkins_ca, args.password_file)
    evidence = proof.verify(jenkins, args.evidence_dir, args.aws_cli, args.aws_profile, args.aws_ca)
    main = source_proof(ROOT, jenkins['source_commit'])
    sources = preview.sources(ROOT)
    objects = preview.render(ROOT, args.kubectl, sources)
    current = preview.validate(objects, sources)
    baseline = current['configmap']
    files = {name: (ROOT / name).read_text(encoding='utf-8').replace('\r\n', '\n') for name in FILES}
    updates, result = propose(files, evidence, jenkins, baseline)
    diff = ''.join(''.join(difflib.unified_diff(files[name].splitlines(True), updates[name].splitlines(True),
                   fromfile='a/' + name, tofile='b/' + name)) for name in FILES)
    require(source_proof(ROOT, jenkins['source_commit']) == main, 'Main/source đổi trong lúc lập Plan.')
    result.update(schema_version=1, build=args.build, main_commit=main,
                  publication_plan_sha256=jenkins['publication_plan_sha256'],
                  changes={name: {'before_sha256': hashlib.sha256(files[name].encode()).hexdigest(),
                                  'after_sha256': hashlib.sha256(updates[name].encode()).hexdigest()}
                           for name in FILES if files[name] != updates[name]},
                  diff_sha256=hashlib.sha256(diff.encode()).hexdigest(),
                  git_changed=False, pr_created=False, deployed=False, bedrock_called=False)
    return result, diff, files, updates


def plan_sha(plan):
    raw = json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def parser_for_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=int, required=True)
    parser.add_argument('--port', type=int, default=8444)
    for name in ('jenkins-ca', 'password-file', 'evidence-dir', 'aws-cli', 'aws-ca', 'kubectl'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--aws-profile', default='nt548-new')
    return parser


def main():
    args = parser_for_cli().parse_args()
    try:
        result, diff, _, _ = build_plan(args)
        print(json.dumps({'plan': result, 'plan_sha256': plan_sha(result), 'diff': diff},
                         ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'RAG_DEV_GITOPS_PLAN_ERROR', 'error': message}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
