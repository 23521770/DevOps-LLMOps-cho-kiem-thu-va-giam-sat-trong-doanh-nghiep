#!/usr/bin/env python3
"""Thử gate của Phú trên report lịch sử; không gọi model hoặc cho phép promotion."""
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'llmops-model-eval-db-design'))
from evaluation import quality_gate as gate

FIXTURES = ROOT / 'ci/fixtures/rag-quality'
POLICY = ROOT / 'ci/policies/rag-trial.v1.json'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Trùng key JSON.')
        result[key] = value
    return result


def read(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024**2, 'Input không phải JSON nhỏ, thường.')
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)


def number(value):
    require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1, 'Ngưỡng phải là số hữu hạn trong [0,1].')
    return value


def check_policy(policy):
    require(type(policy['schema_version']) is int and policy['schema_version'] == 1 and policy['approval'] == 'user-approved-trial'
            and policy['approved_for_production'] is False, 'Chỉ nhận policy thử được duyệt.')
    require(type(policy['case_count']) is int and policy['case_count'] == 50, 'Cần bộ CI 50 ca.')
    require(type(policy['max_refusals']) is int and 0 <= policy['max_refusals'] <= 50, 'Ngưỡng từ chối sai không hợp lệ.')
    require(set(policy['metric_minimums']) == {'faithfulness', 'context_recall'}, 'Sai bộ metric tối thiểu đã chốt.')
    for value in policy['metric_minimums'].values():
        number(value)
    number(policy['maximum_regression'])
    for key in ('dataset_manifest_sha256', 'config_sha256', 'case_ids_sha256', 'baseline_sha256'):
        require(isinstance(policy[key], str) and re.fullmatch('[a-f0-9]{64}', policy[key]), 'Policy thiếu SHA-256.')


def validate(report, policy):
    require(report['schema_version'] == 'nt548-evaluation-v1' and report['mock'] is False, 'Sai schema hoặc report mock.')
    require(report['evaluator_id'] == policy['evaluator_id'], 'Sai evaluator.')
    require(report['dataset_manifest_sha256'] == policy['dataset_manifest_sha256']
            and report['config_sha256'] == policy['config_sha256'], 'Sai dataset/config đã ghim.')
    require(isinstance(report['selected_metrics'], list) and len(report['selected_metrics']) == 4
            and set(report['selected_metrics']) == set(gate.METRICS), 'Cần đủ bốn metric, không subset.')
    ids = report['selected_ids']
    require(isinstance(ids, list) and all(isinstance(value, str) and value for value in ids), 'Sai case ID.')
    actual = hashlib.sha256(json.dumps(ids, separators=(',', ':')).encode()).hexdigest()
    require(actual == policy['case_ids_sha256'], 'Danh sách ID khác bộ CI đã ghim.')
    gate.scores(report, allow_subset=False)


def assess(baseline, candidate, policy):
    check_policy(policy)
    validate(baseline, policy)
    validate(candidate, policy)
    regressions, before, after = gate.evaluate(baseline, candidate, policy['maximum_regression'], allow_subset=False)
    refused = lambda report: sum(row['status'] == 'FAIL' and row.get('reason') == 'ANSWERABLE_REFUSED' for row in report['cases'])
    baseline_refused, candidate_refused = refused(baseline), refused(candidate)
    require(baseline_refused <= policy['max_refusals'] and all(before[key] >= minimum for key, minimum in policy['metric_minimums'].items()), 'Baseline không đạt policy thử; cần review.')
    issues = ['regression:' + key for key in regressions]
    issues.extend('minimum:' + key for key, minimum in policy['metric_minimums'].items() if after[key] < minimum)
    if candidate_refused > policy['max_refusals']:
        issues.append('false_refusals')
    return {'decision': 'FAIL' if issues else 'PASS', 'exit_code': int(bool(issues)),
            'issues': issues, 'policy_id': policy['policy_id'], 'case_count': len(candidate['cases']),
            'baseline_means': before, 'candidate_means': after, 'false_refusals': candidate_refused,
            'scope': 'historical_report_review', 'release_eligible': False, 'model_called': False,
            'candidate_image_binding_verified': False}


def verdict(baseline, candidate, policy):
    try:
        return assess(baseline, candidate, policy)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return {'decision': 'ERROR', 'exit_code': 2, 'error': str(error) if isinstance(error, ValueError) else type(error).__name__,
                'scope': 'historical_report_review', 'release_eligible': False, 'model_called': False}


def baseline(policy, path):
    raw = Path(path).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == policy['baseline_sha256'], 'Byte baseline khác policy đã ghim.')
    return read(path)


def replay(policy):
    reference = baseline(policy, FIXTURES / 'baseline.json')
    incomplete = copy.deepcopy(reference)
    incomplete['cases'].pop()
    scenarios = [('baseline', reference, 'PASS', 0),
                 ('regression', read(FIXTURES / 'regression.json'), 'FAIL', 1),
                 ('incomplete', incomplete, 'ERROR', 2)]
    outcomes = []
    for name, report, decision, code in scenarios:
        result = verdict(reference, report, policy)
        require(result['decision'] == decision and result['exit_code'] == code, 'Replay trả sai quyết định: ' + name)
        outcomes.append(dict(result, scenario=name))
    return {'status': 'RAG_GATE_REPLAY_PASS', 'scope': 'gate_contract_replay', 'policy_id': policy['policy_id'],
            'release_eligible': False, 'model_called': False, 'outcomes': outcomes}


def save(path, result):
    path = Path(path)
    require(path.suffix == '.json' and not path.exists() and not path.is_symlink(), 'Chọn output JSON mới, không ghi đè.')
    require(not path.parent.is_symlink(), 'Output parent không được là symlink.')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write('\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('assess', 'replay'), required=True)
    parser.add_argument('--policy', type=Path, default=POLICY)
    parser.add_argument('--baseline', type=Path, default=FIXTURES / 'baseline.json')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    previous = os.umask(0o077)
    try:
        policy = read(args.policy)
        if args.action == 'replay':
            require(args.candidate is None and args.baseline == FIXTURES / 'baseline.json', 'Replay chỉ dùng fixture đã ghim; dùng assess để đọc report khác.')
            result, code = replay(policy), 0
        else:
            require(args.candidate is not None, 'Assess cần --candidate.')
            result = verdict(baseline(policy, args.baseline), read(args.candidate), policy)
            code = result['exit_code']
        if args.output:
            save(args.output, result)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        result, code = {'decision': 'ERROR', 'exit_code': 2, 'error': str(error) if isinstance(error, ValueError) else type(error).__name__, 'release_eligible': False, 'model_called': False}, 2
    finally:
        os.umask(previous)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
