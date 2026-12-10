"""Plan/Apply/Verify chuyển RAG dev sang Bedrock qua Argo; không gọi model."""
import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as common
import manage_rag_api_gitops as gitops
import preview_rag_api as preview
import preview_rag_bedrock as bedrock
import rag_api_candidate as candidate
import rag_fake_secret as fake
import stage_kb_bundle as stage

ROOT = Path(__file__).resolve().parents[4]
THIS = 'infrastructure/kubernetes/ansible/scripts/manage_rag_bedrock_sync.py'
PREVIEW = 'infrastructure/kubernetes/ansible/scripts/preview_rag_bedrock.py'
EXTRA = (THIS, PREVIEW)


def prepare(root, kubectl, evidence, aws_cli, profile, ca):
    files = {}
    for name in (*gitops.FILES, *EXTRA):
        path = root / name
        common.require(path.is_file() and not path.is_symlink(), 'Thiếu source ' + name)
        files[name] = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    env = files[bedrock.ENV_FILE]
    target_line = 'LLM_PROVIDER=bedrock\nRAG_BEDROCK_LEDGER_PATH=' + bedrock.LEDGER + '\n'
    baseline_files = dict(files)
    if target_line in env:
        common.require(env.count(target_line) == 1, 'Provider target không duy nhất.')
        baseline_files[bedrock.ENV_FILE] = env.replace(target_line, 'LLM_PROVIDER=mock\n')
    else:
        common.require('LLM_PROVIDER=mock\n' in env, 'Config không phải mock hoặc target được duyệt.')
    desired_files = bedrock.candidate_files(baseline_files)
    baseline = preview.render(root, kubectl, {n: baseline_files[n] for n in preview.SOURCES})
    preview.validate(baseline, baseline_files)
    desired = preview.render(root, kubectl, {n: desired_files[n] for n in preview.SOURCES})
    diff = bedrock.compare(baseline, desired)
    git = common.git_reader(root)
    common.require(git('remote', 'get-url', 'origin').strip() in (common.REPO, common.HTTPS_REPO), 'Sai repo.')
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]), 'Không đọc được main.')
    revision = remote[0]
    if git('cat-file', '-e', revision + '^{commit}', allow_missing=True) is None:
        git('fetch', '--no-tags', 'origin', revision)
    published = all(git('show', revision + ':' + n, allow_missing=True) == desired_files[n] for n in desired_files)
    common.require(git('merge-base', candidate.PUBLICATION_MAIN, revision).strip() == candidate.PUBLICATION_MAIN,
                   'Main thiếu source publisher.')
    context = ('llmops-model-eval-db-design/rag_prototype', 'llmops-model-eval-db-design/.dockerignore',
               'llmops-model-eval-db-design/datasets_raw/bidding_knowledge_corpus.jsonl')
    common.require(not git('diff', '--name-status', candidate.PUBLICATION_MAIN, revision, '--', *context).strip(),
                   'Context RAG đã đổi; cần candidate CI mới.')
    scan = candidate.evidence(evidence, root, aws_cli, profile, ca)
    candidate.validate_scan(scan)
    candidate.validate_manifest(scan, json.loads(files['gitops/environments/dev/kb-manifest.json']))
    # Kiểm whitelist, nguồn Argo và toàn bộ hợp đồng mock bằng cùng validator với đường hiện hữu.
    base = {n: baseline_files[n] for n in gitops.FILES}
    hashes = {key: gitops.digest(base[gitops.SCRIPT + name]) for key, name in (
        ('helper', 'manage_rag_api_gitops.py'), ('common', 'manage_ebs_csi_bootstrap.py'),
        ('stage', 'stage_kb_bundle.py'), ('oci', 'rag_image_proof.py'), ('preview', 'preview_rag_api.py'),
        ('candidate', 'rag_api_candidate.py'), ('corpus', 'rag_corpus_compat.py'), ('fake', 'rag_fake_secret.py'))}
    validation_bundle = {'docs': [yaml.safe_load(base[n]) for n in gitops.BOOT], 'files': base,
                         'resources': baseline, 'revision': revision, 'published': False,
                         'missing': ['target-preview'], 'hashes': hashes,
                         'source_sha': common.checksum({'files': base, 'hashes': hashes}), 'scan': scan}
    gitops.validate(validation_bundle, hashes)
    return {'files': files, 'baseline': baseline, 'desired': desired, 'diff': diff, 'revision': revision,
            'published': published, 'source': common.checksum({'files': desired_files, 'resources': desired, 'scan': scan})}


def fetch_resources(run, resources, *, missing_ok=False):
    result = []
    for obj in resources:
        group, kind, namespace, name = gitops.key(obj)
        args = ['-n', namespace, 'get', kind + ('.' + group if group else ''), name, '-o', 'json']
        if missing_ok: args.append('--ignore-not-found=true')
        raw = run(args)
        current = json.loads(raw) if raw.strip() else None
        if current:
            meta = current['metadata']
            common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') ==
                           f'{gitops.APP}:{group}/{kind}:{namespace}/{name}' and not meta.get('deletionTimestamp'),
                           'Object sai owner hoặc đang xóa.')
        else:
            common.require(missing_ok, 'Thiếu object ' + name)
        result.append(current)
    return result


def inspect(run, prepared, verify=False):
    kb = gitops.prerequisite(run)
    docs = [yaml.safe_load(prepared['files'][n]) for n in gitops.BOOT]
    common.require([common.identity(x) for x in docs] == ['AppProject/' + gitops.PROJECT, 'Application/' + gitops.APP],
                   'Sai bootstrap RAG.')
    current = [common.get_object(run, x) for x in docs]
    for obj in current:
        checked = copy.deepcopy(obj)
        if checked and verify and checked.get('kind') == 'Application': checked.pop('operation', None)
        common.owned(checked)
    common.require(all(c is not None and c['spec'] == w['spec'] for w, c in zip(docs, current)), 'Bootstrap drift.')
    app = current[1]
    common.require(app.get('status', {}).get('sync', {}).get('revision') == prepared['revision'] and
                   app.get('status', {}).get('health', {}).get('status') == 'Healthy' and
                   not any(x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning'
                           for x in app.get('status', {}).get('conditions', [])), 'Argo chưa compare đúng main hoặc có lỗi.')
    common.require(verify or not app.get('operation'), 'Application đang Sync.')
    secret = fake.prerequisite(run, metadata_only=True)
    budget = gitops.budget_state(run, mounted=True)
    mount = gitops.budget_mount_probe(run, budget['pod_name'])
    ledger = mount.get('ledger', {})
    common.require(ledger.get('budget_microusd') == 1_000_000 and ledger.get('max_calls') == 10,
                   'Policy ledger không đúng 1 USD/10 lượt.')
    if not verify:
        common.require(ledger.get('reserved_microusd') == ledger.get('calls_reserved') == 0, 'Đã có usage; đối soát trước.')
    resources = prepared['desired'] if verify else prepared['baseline']
    live = fetch_resources(run, resources)
    common.require(gitops.check_workloads(live, resources), 'Deployment hoặc Secret ref sai.')
    code = ("import json,os; print(json.dumps({'provider':os.getenv('LLM_PROVIDER'),"
            "'ledger_path':os.getenv('RAG_BEDROCK_LEDGER_PATH',''),"
            "'secret_present':bool(os.getenv('AWS_BEARER_TOKEN_BEDROCK'))}))")
    env = json.loads(run(['-n', 'rag-dev', 'exec', budget['pod_name'], '-c', 'rag-api', '--', 'python', '-c', code]))
    common.require(env == {'provider': 'bedrock' if verify else 'mock',
                           'ledger_path': bedrock.LEDGER if verify else '', 'secret_present': True},
                   'Container chưa nhận đúng provider/ledger/Secret.')
    other = prepared['diff']['old_configmap'] if verify else prepared['diff']['new_configmap']
    raw = run(['-n', 'rag-dev', 'get', 'configmap', other, '--ignore-not-found=true', '-o', 'json'])
    common.require(not raw.strip(), 'ConfigMap chuyển đổi đã tồn tại; đối soát trước.')
    if verify:
        common.require(app.get('status', {}).get('sync', {}).get('status') == 'Synced', 'RAG chưa Synced sau chuyển đổi.')
    return {'app': app, 'secret': secret, 'budget': budget, 'ledger': ledger, 'kb': kb,
            'objects': [{'uid': x['metadata']['uid'], 'version': x['metadata']['resourceVersion']} for x in live]}


def state_hash(state):
    stable = {k: v for k, v in state.items() if k != 'app'}
    stable['app_uid'] = state['app']['metadata']['uid']
    # Argo cập nhật resourceVersion định kỳ dù spec/sync không đổi; dùng CAS khi ghi.
    stable['app_spec'] = state['app']['spec']
    stable['app_sync'] = state['app']['status']['sync']
    return common.checksum(stable)


def refresh_application(run, state):
    """Lấy resourceVersion mới sau kiểm tra dài; không chấp nhận thay đổi nội dung."""
    previous = state['app']
    current = json.loads(run(['-n', 'argocd', 'get', 'application', gitops.APP, '-o', 'json']))
    common.owned(current)
    meta, old = current['metadata'], previous['metadata']
    common.require(meta.get('uid') == old.get('uid') and meta.get('resourceVersion') and
                   not meta.get('deletionTimestamp') and current.get('spec') == previous.get('spec') and
                   current.get('status', {}).get('sync', {}) == previous.get('status', {}).get('sync', {}) and
                   current.get('status', {}).get('health', {}).get('status') == 'Healthy' and
                   not any(x.get('type', '').endswith('Error') or x.get('type') == 'RepeatedResourceWarning'
                           for x in current.get('status', {}).get('conditions', [])),
                   'Application đổi nội dung/owner/sync hoặc chưa Healthy; lập Plan lại.')
    return current


def operate(action, prepared, run, expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    if action != 'plan': common.require(prepared['published'], 'Target chưa khớp main.')
    state = inspect(run, prepared, verify=(action == 'verify'))
    if action != 'verify': state['app'] = refresh_application(run, state)
    state_sha = state_hash(state)
    result = {'status': 'WOULD_SWITCH_RAG_TO_BEDROCK', 'changed': False, 'published': prepared['published'],
              'revision': prepared['revision'], 'source_sha256': prepared['source'], 'state_sha256': state_sha,
              'configmap_change': prepared['diff'], 'ledger': state['ledger'], 'bedrock_called': False,
              'restart_required': True, 'prune_old_configmap': True}
    if action == 'verify': return dict(result, status='RAG_BEDROCK_CONFIG_VERIFIED')
    common.require(state['app']['status']['sync']['status'] in ('Synced', 'OutOfSync'), 'Argo chưa có diff hợp lệ.')
    new, old = prepared['diff']['new_configmap'], prepared['diff']['old_configmap']
    resources = [{'group': '', 'kind': 'ConfigMap', 'namespace': 'rag-dev', 'name': new},
                 {'group': 'apps', 'kind': 'Deployment', 'namespace': 'rag-dev', 'name': 'rag-api'},
                 {'group': '', 'kind': 'ConfigMap', 'namespace': 'rag-dev', 'name': old}]
    operation = {'initiatedBy': {'username': 'nt548-operator', 'automated': False},
                 'sync': {'prune': True, 'resources': resources,
                          'syncOptions': state['app']['spec']['syncPolicy']['syncOptions'] + ['PruneLast=true'],
                          'syncStrategy': {'apply': {}}, 'revision': prepared['revision']}}
    patch = [{'op': 'test', 'path': '/metadata/resourceVersion', 'value': state['app']['metadata']['resourceVersion']},
             {'op': 'add', 'path': '/operation', 'value': operation}]
    args = ['-n', 'argocd', 'patch', 'application', gitops.APP, '--type=json', '-p', json.dumps(patch), '-o', 'name']
    run(args + ['--dry-run=server'])
    if action == 'plan': return result
    common.require(expected_source == prepared['source'] and expected_state == state_sha, 'Source/state khác Plan.')
    common.require(fake.prerequisite(run, metadata_only=True) == state['secret'] and
                   gitops.budget_state(run, mounted=True) == state['budget'] and
                   gitops.budget_mount_probe(run, state['budget']['pod_name']).get('ledger') == state['ledger'],
                   'Secret/PVC/ledger đổi sau Plan.')
    latest = inspect(run, prepared)
    latest['app'] = refresh_application(run, latest)
    common.require(state_hash(latest) == state_sha,
                   'Deployment/ConfigMap/Argo hoặc prerequisite đổi trước Sync.')
    patch[0]['value'] = latest['app']['metadata']['resourceVersion']
    args[args.index('-p') + 1] = json.dumps(patch)
    try: run(args)
    except (ValueError, OSError, subprocess.SubprocessError): return dict(result, status='SYNC_REQUEST_UNCERTAIN', changed=True)
    return dict(result, status='RAG_BEDROCK_SYNC_REQUESTED', changed=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action', required=True, choices=('plan', 'apply', 'verify'))
    p.add_argument('--host', required=True); p.add_argument('--known-hosts', type=Path, required=True)
    p.add_argument('--kubectl', type=Path, required=True); p.add_argument('--evidence-dir', type=Path, required=True)
    p.add_argument('--aws-cli', type=Path, required=True); p.add_argument('--aws-profile', default='nt548-new')
    p.add_argument('--ca-bundle', type=Path, required=True)
    p.add_argument('--expected-source-sha', default=''); p.add_argument('--expected-state-sha', default='')
    a = p.parse_args()
    prepared = prepare(ROOT, a.kubectl, a.evidence_dir, a.aws_cli, a.aws_profile, a.ca_bundle)
    result = operate(a.action, prepared, stage.Transport(a.host, a.known_hosts).run,
                     a.expected_source_sha, a.expected_state_sha)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(result['status'] == 'SYNC_REQUEST_UNCERTAIN')


if __name__ == '__main__':
    try: sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
