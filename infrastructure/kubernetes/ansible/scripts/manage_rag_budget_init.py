"""Plan/khởi tạo/Verify một ledger RAG dev; không gọi Bedrock hoặc thay Secret."""
import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as common
import manage_rag_api_gitops as gitops
import rag_api_candidate as candidate
import rag_fake_secret as fake
import stage_kb_bundle as stage

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = 'infrastructure/kubernetes/ansible/scripts/manage_rag_budget_init.py'
PATH = '/app/budget/bedrock.sqlite'


def policy(budget, calls):
    amount = Decimal(budget) * 1_000_000
    common.require(amount.is_finite() and amount == amount.to_integral_value() and 0 < amount <= 5_000_000
                   and type(calls) is int and 1 <= calls <= 100, 'Policy ngoài giới hạn ledger.')
    return {'budget_microusd': int(amount), 'max_calls': calls}


def prepare(root, kubectl, evidence, aws_cli, profile, ca, selected):
    files = {SCRIPT: (root / SCRIPT).read_text(encoding='utf-8').replace('\r\n', '\n')}
    common.require((root / SCRIPT).is_file() and not (root / SCRIPT).is_symlink(), 'Sai helper ledger.')
    git = common.git_reader(root)
    remote = git('ls-remote', 'origin', 'refs/heads/main').split()
    common.require(len(remote) == 2 and re.fullmatch(r'[a-f0-9]{40}', remote[0]), 'Không đọc được main.')
    revision = remote[0]
    if git('cat-file', '-e', revision + '^{commit}', allow_missing=True) is None:
        git('fetch', '--no-tags', 'origin', revision)
    published = git('show', revision + ':' + SCRIPT, allow_missing=True) == files[SCRIPT]
    hashes = {}
    for key, name in [('helper', 'manage_rag_api_gitops.py'), ('common', 'manage_ebs_csi_bootstrap.py'),
                      ('stage', 'stage_kb_bundle.py'), ('oci', 'rag_image_proof.py'), ('preview', 'preview_rag_api.py'),
                      ('candidate', 'rag_api_candidate.py'), ('corpus', 'rag_corpus_compat.py'), ('fake', 'rag_fake_secret.py')]:
        hashes[key] = gitops.digest((root / 'infrastructure/kubernetes/ansible/scripts' / name).read_text(encoding='utf-8'))
    bundle = gitops.prepare(root, hashes, 'sync', kubectl, evidence, aws_cli, profile, ca)
    common.require(bundle['revision'] == revision, 'Main thay đổi khi chuẩn bị; chạy Plan lại.')
    return {'bundle': bundle, 'hashes': hashes, 'policy': selected, 'init_published': published,
            'source_sha256': common.checksum({'rag_source': bundle['source_sha'], 'init_source': files[SCRIPT], 'policy': selected})}


def inspect(run, prepared):
    bundle, hashes = prepared['bundle'], prepared['hashes']
    docs = gitops.validate(bundle, hashes)
    gitops.validate_scan(bundle['scan'])
    candidate.validate_manifest(bundle['scan'], json.loads(bundle['files']['gitops/environments/dev/kb-manifest.json']))
    kb = gitops.prerequisite(run)
    states = [common.get_object(run, obj) for obj in docs]
    for item in states:
        common.owned(item)
    common.require(all(c is not None and c['spec'] == w['spec'] for w, c in zip(docs, states)), 'Bootstrap RAG khác source.')
    app = states[1]
    common.require(app['status']['sync']['revision'] == bundle['revision'] and app['status']['sync']['status'] == 'Synced'
                   and app['status']['health']['status'] == 'Healthy', 'Argo RAG chưa Synced/Healthy đúng main.')
    budget = gitops.budget_state(run, mounted=True)
    secret = fake.prerequisite(run, metadata_only=True)
    objects = []
    for item in bundle['resources']:
        group, kind, namespace, name = gitops.key(item)
        raw = run(['-n', namespace, 'get', kind + ('.' + group if group else ''), name, '-o', 'json'])
        current = json.loads(raw)
        meta = current['metadata']
        common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == f'rag-api-dev:{group}/{kind}:rag-dev/{name}'
                       and not meta.get('deletionTimestamp'), 'Workload sai owner hoặc đang xóa.')
        objects.append(current)
    common.require(gitops.check_workloads(objects, bundle['resources']), 'RAG chưa nối Secret đúng ref.')
    code = ("import json,os; p='/app/budget'; names=['bedrock.sqlite','bedrock.sqlite-journal','bedrock.sqlite-wal','bedrock.sqlite-shm']; "
            "print(json.dumps({'mounted':os.path.ismount(p),'writable':os.access(p,os.W_OK|os.X_OK),"
            "'present':[n for n in names if os.path.lexists(p+'/'+n)],'provider':os.getenv('LLM_PROVIDER')}))")
    probe = json.loads(run(['-n', 'rag-dev', 'exec', budget['pod_name'], '-c', 'rag-api', '--', 'python', '-c', code]))
    common.require(probe.get('mounted') is True and probe.get('writable') is True and probe.get('provider') == 'mock'
                   and isinstance(probe.get('present'), list), 'Pod chưa mount/ghi được hoặc không dùng mock.')
    state = {'budget': budget, 'kb': kb, 'secret': secret, 'probe': probe,
             'objects': [{'uid': x['metadata']['uid'], 'version': x['metadata']['resourceVersion']} for x in objects]}
    return state


def operate(action, prepared, run, expected_source='', expected_state=''):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    selected = prepared['policy']
    common.require(type(selected.get('budget_microusd')) is int and 0 < selected['budget_microusd'] <= 5_000_000
                   and type(selected.get('max_calls')) is int and 1 <= selected['max_calls'] <= 100, 'Policy không hợp lệ.')
    state = inspect(run, prepared)
    state_sha = common.checksum(state)
    result = {'status': 'WOULD_INITIALIZE_RAG_LEDGER', 'changed': False, 'source_sha256': prepared['source_sha256'],
              'cluster_state_sha256': state_sha, 'revision': prepared['bundle']['revision'], 'policy': selected,
              'source_published': prepared['bundle']['published'] and prepared['init_published'],
              'volume_id': state['budget']['volume_id'], 'pod_uid': state['budget']['pod_uid'], 'bedrock_called': False}
    present = state['probe']['present']
    if action == 'verify':
        common.require(present == ['bedrock.sqlite'], 'Ledger thiếu hoặc có file tạm; dừng đối soát.')
        status = json.loads(run(['-n', 'rag-dev', 'exec', state['budget']['pod_name'], '-c', 'rag-api', '--',
                                 'python', '-m', 'rag_prototype.bedrock_budget', '--status', '--path', PATH]))
        common.require(status == {'status': 'BUDGET_LEDGER_STATUS', 'budget_microusd': selected['budget_microusd'],
                       'reserved_microusd': 0, 'max_calls': selected['max_calls'], 'calls_reserved': 0}, 'Policy/usage ledger không đúng; đối soát.')
        return dict(result, status='RAG_LEDGER_VERIFIED', ledger=status)
    common.require(not present, 'Đã có ledger hoặc file tạm; không tạo lại hay reset.')
    if action == 'plan':
        return result
    common.require(result['source_published'], 'Source chưa lên main; không khởi tạo.')
    common.require(expected_source == result['source_sha256'] and expected_state == state_sha, 'Source/state khác Plan.')
    # os.O_EXCL ở CLI từ chối ghi đè, kể cả khi file xuất hiện sau preflight.
    usd = format(Decimal(selected['budget_microusd']) / Decimal(1_000_000), 'f')
    try:
        output = run(['-n', 'rag-dev', 'exec', state['budget']['pod_name'], '-c', 'rag-api', '--',
                      'python', '-m', 'rag_prototype.bedrock_budget', '--initialize', '--path', PATH,
                      '--budget-usd', usd, '--max-calls', str(selected['max_calls'])])
        common.require(output.strip() == 'BUDGET_LEDGER_INITIALIZED', 'Kết quả khởi tạo chưa rõ.')
    except (ValueError, OSError, subprocess.SubprocessError):
        return dict(result, status='LEDGER_INIT_UNCERTAIN', changed=True)
    return dict(result, status='RAG_LEDGER_INITIALIZED', changed=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action', choices=('plan', 'apply', 'verify'), required=True)
    p.add_argument('--host', required=True); p.add_argument('--known-hosts', type=Path, required=True)
    p.add_argument('--kubectl', type=Path, required=True); p.add_argument('--evidence-dir', type=Path, required=True)
    p.add_argument('--aws-cli', type=Path, required=True); p.add_argument('--aws-profile', default='nt548-new')
    p.add_argument('--ca-bundle', type=Path, required=True); p.add_argument('--budget-usd', required=True)
    p.add_argument('--max-calls', type=int, required=True); p.add_argument('--expected-source-sha', default='')
    p.add_argument('--expected-state-sha', default='')
    args = p.parse_args()
    selected = policy(args.budget_usd, args.max_calls)
    bundle = prepare(ROOT, args.kubectl, args.evidence_dir, args.aws_cli, args.aws_profile, args.ca_bundle, selected)
    out = operate(args.action, bundle, stage.Transport(args.host, args.known_hosts).run,
                  expected_source=args.expected_source_sha, expected_state=args.expected_state_sha)
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))
    return int(out['status'] == 'LEDGER_INIT_UNCERTAIN')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, InvalidOperation, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
