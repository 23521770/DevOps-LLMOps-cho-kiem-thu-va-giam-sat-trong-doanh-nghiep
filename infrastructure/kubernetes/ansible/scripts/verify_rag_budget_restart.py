"""Plan/xóa có điều kiện Pod RAG mock/Verify ledger giữ nguyên; không gọi Bedrock."""
import argparse
import json
from pathlib import Path
import re
import sys

import manage_ebs_csi_bootstrap as common
import manage_ebs_smoke as ebs
import manage_rag_budget_init as init

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = 'infrastructure/kubernetes/ansible/scripts/verify_rag_budget_restart.py'


def inspect(prepared, run):
    state = init.inspect(run, prepared)
    common.require(state['probe']['present'] == ['bedrock.sqlite'], 'Ledger thiếu hoặc có SQLite sidecar; dừng đối soát.')
    pod = state['budget']['pod_name']
    status = json.loads(run(['-n', 'rag-dev', 'exec', pod, '-c', 'rag-api', '--',
                             'python', '-m', 'rag_prototype.bedrock_budget', '--status', '--path', init.PATH]))
    common.require(status == {'status': 'BUDGET_LEDGER_STATUS', **prepared['policy'],
                              'reserved_microusd': 0, 'calls_reserved': 0}, 'Ledger không đúng policy hoặc đã có lượt dùng.')
    code = ("import hashlib,json,os,stat; p='/app/budget/bedrock.sqlite'; s=os.lstat(p); "
            "assert stat.S_ISREG(s.st_mode) and not os.path.islink(p); "
            "print(json.dumps({'sha256':hashlib.sha256(open(p,'rb').read()).hexdigest()}))")
    digest = json.loads(run(['-n', 'rag-dev', 'exec', pod, '-c', 'rag-api', '--', 'python', '-c', code]))['sha256']
    common.require(re.fullmatch(r'[a-f0-9]{64}', digest), 'Không xác minh được hash ledger.')
    return {'state': state, 'ledger': status, 'ledger_sha256': digest}


def operate(action, prepared, run, delete, plan=None):
    common.require(action in ('plan', 'apply', 'verify'), 'Sai action.')
    snapshot = inspect(prepared, run)
    source = common.checksum({'init': prepared['source_sha256'], 'restart': (ROOT / SCRIPT).read_text(encoding='utf-8').replace('\r\n', '\n')})
    baseline = snapshot['state']['budget']
    out = {'status': 'WOULD_RECREATE_RAG_POD', 'changed': False, 'bedrock_called': False,
           'source_sha256': source, 'state_sha256': common.checksum(snapshot),
           'source_published': prepared['bundle']['published'] and prepared['init_published'] and prepared['restart_published'],
           'pod_name': baseline['pod_name'], 'pod_uid': baseline['pod_uid'], 'claim_uid': baseline['claim_uid'],
           'pv_uid': baseline['pv_uid'], 'volume_id': baseline['volume_id'],
           'ledger_sha256': snapshot['ledger_sha256'], 'ledger': snapshot['ledger']}
    if action == 'plan':
        return out
    common.require(isinstance(plan, dict) and plan.get('status') == 'WOULD_RECREATE_RAG_POD'
                   and plan.get('source_published') is True and out['source_published'] is True
                   and plan.get('source_sha256') == source, 'Plan/source chưa được phát hành hoặc đã thay đổi.')
    if action == 'apply':
        common.require(plan.get('state_sha256') == out['state_sha256'], 'Cluster/ledger khác Plan; lập Plan lại.')
        # API server chỉ xóa nếu UID vẫn khớp; không xóa Deployment, PVC hay PV.
        try:
            delete('pods', out['pod_name'], out['pod_uid'], 'rag-dev')
        except Exception:
            return dict(out, status='POD_DELETE_UNCERTAIN', changed=True)
        return dict(out, status='POD_DELETE_REQUESTED', changed=True)
    common.require(out['pod_uid'] != plan['pod_uid'] and all(out[k] == plan[k] for k in
                   ('claim_uid', 'pv_uid', 'volume_id', 'ledger_sha256', 'ledger')),
                   'Pod chưa đổi hoặc ledger/PVC/PV khác Plan; dừng đối soát.')
    return dict(out, status='RAG_LEDGER_PERSISTENCE_VERIFIED', old_pod_uid=plan['pod_uid'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action', required=True, choices=('plan', 'apply', 'verify'))
    p.add_argument('--host', required=True); p.add_argument('--known-hosts', type=Path, required=True)
    p.add_argument('--kubectl', type=Path, required=True); p.add_argument('--evidence-dir', type=Path, required=True)
    p.add_argument('--aws-cli', type=Path, required=True); p.add_argument('--aws-profile', default='nt548-new')
    p.add_argument('--ca-bundle', type=Path, required=True); p.add_argument('--budget-usd', required=True)
    p.add_argument('--max-calls', type=int, required=True); p.add_argument('--plan', type=Path)
    args = p.parse_args()
    selected = init.policy(args.budget_usd, args.max_calls)
    prepared = init.prepare(ROOT, args.kubectl, args.evidence_dir, args.aws_cli, args.aws_profile, args.ca_bundle, selected)
    source = (ROOT / SCRIPT).read_text(encoding='utf-8').replace('\r\n', '\n')
    prepared['restart_published'] = common.git_reader(ROOT)('show', prepared['bundle']['revision'] + ':' + SCRIPT, allow_missing=True) == source
    if args.action != 'plan':
        common.require(args.plan is not None and args.plan.is_absolute() and args.plan.is_file()
                       and not args.plan.is_symlink() and not args.plan.resolve().is_relative_to(ROOT.resolve()),
                       'Cần file Plan đã review, đường dẫn tuyệt đối ngoài repo.')
    plan = json.loads(args.plan.read_text(encoding='utf-8')) if args.plan else None
    transport = ebs.Transport(args.host, args.known_hosts, str(args.aws_cli), args.aws_profile)
    result = operate(args.action, prepared, transport.kube, transport.delete_uid, plan)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(result['status'] == 'POD_DELETE_UNCERTAIN')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
