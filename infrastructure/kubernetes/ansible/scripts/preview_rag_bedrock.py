"""Xem trước chuyển ConfigMap RAG mock sang Bedrock; không thay cluster hay gọi model."""
import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml
import manage_ebs_csi_bootstrap as common
import manage_rag_budget_init as init
import preview_rag_api as preview
import stage_kb_bundle as stage

ROOT = Path(__file__).resolve().parents[4]
ENV_FILE = 'gitops/environments/dev/.env.config'
LEDGER = '/app/budget/bedrock.sqlite'


def candidate_files(files):
    """Chỉ thay provider và thêm đường dẫn ledger trong bản render tạm."""
    result = dict(files)
    source = result[ENV_FILE]
    common.require(source.count('LLM_PROVIDER=mock\n') == 1 and 'RAG_BEDROCK_LEDGER_PATH=' not in source,
                   'Config nguồn không phải mock baseline; dừng đối soát.')
    result[ENV_FILE] = source.replace('LLM_PROVIDER=mock\n', 'LLM_PROVIDER=bedrock\nRAG_BEDROCK_LEDGER_PATH=' + LEDGER + '\n')
    return result


def compare(baseline, proposed):
    """Chặn mọi thay đổi ngoài ConfigMap và tham chiếu tên của Deployment."""
    def find(objects, kind, prefix=None):
        found = [x for x in objects if x['kind'] == kind and
                 (prefix is None or x['metadata']['name'].startswith(prefix))]
        common.require(len(found) == 1, 'Render thiếu hoặc trùng object ' + kind)
        return found[0]
    common.require(len(baseline) == len(proposed) == 4, 'Sai số object khi render.')
    before = copy.deepcopy(baseline)
    old_cm = find(before, 'ConfigMap', 'rag-config-')
    new_cm = find(proposed, 'ConfigMap', 'rag-config-')
    old_name, new_name = old_cm['metadata']['name'], new_cm['metadata']['name']
    common.require(re.fullmatch(r'rag-config-[a-z0-9]{10}', old_name) and
                   re.fullmatch(r'rag-config-[a-z0-9]{10}', new_name) and old_name != new_name,
                   'Tên ConfigMap không hợp lệ hoặc không thay đổi.')
    common.require(old_cm['data'] == preview.expected_config(), 'ConfigMap cũ khác mock baseline.')
    old_cm['metadata']['name'] = new_name
    old_cm['data']['LLM_PROVIDER'] = 'bedrock'
    old_cm['data']['RAG_BEDROCK_LEDGER_PATH'] = LEDGER
    deploy = find(before, 'Deployment')
    refs = deploy['spec']['template']['spec']['containers'][0]['envFrom']
    common.require(refs == [{'configMapRef': {'name': old_name}}], 'Deployment sai ConfigMap gốc.')
    refs[0]['configMapRef']['name'] = new_name
    key = lambda x: (x['kind'], x['metadata']['name'])
    common.require(sorted(before, key=key) == sorted(proposed, key=key),
                   'Render thay đổi object khác phạm vi đã đề xuất.')
    return {'old_configmap': old_name, 'new_configmap': new_name,
            'changed_keys': ['LLM_PROVIDER', 'RAG_BEDROCK_LEDGER_PATH']}


def plan(prepared, kubectl, run):
    checked = init.operate('verify', prepared, run)
    files = {name: prepared['bundle']['files'][name] for name in preview.SOURCES}
    baseline = preview.render(ROOT, kubectl, files)
    preview.validate(baseline, files)
    target = preview.render(ROOT, kubectl, candidate_files(files))
    diff = compare(baseline, target)
    return {'status': 'RAG_BEDROCK_CONFIG_PREVIEW', 'changed': False, 'bedrock_called': False,
            'revision': checked['revision'], 'baseline_published': checked['source_published'],
            'ledger': checked['ledger'], 'volume_id': checked['volume_id'], 'configmap_change': diff,
            'region': 'us-east-1', 'model': 'us.anthropic.claude-haiku-4-5-20251001-v1:0',
            'source_sha256': common.checksum({'baseline': prepared['source_sha256'], 'target': diff}),
            'apply_implemented': False, 'live_provider': 'mock'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', required=True); p.add_argument('--known-hosts', type=Path, required=True)
    p.add_argument('--kubectl', type=Path, required=True); p.add_argument('--evidence-dir', type=Path, required=True)
    p.add_argument('--aws-cli', type=Path, required=True); p.add_argument('--aws-profile', default='nt548-new')
    p.add_argument('--ca-bundle', type=Path, required=True)
    args = p.parse_args()
    prepared = init.prepare(ROOT, args.kubectl, args.evidence_dir, args.aws_cli, args.aws_profile,
                            args.ca_bundle, init.policy('1', 10))
    result = plan(prepared, args.kubectl, stage.Transport(args.host, args.known_hosts).run)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, StopIteration, yaml.YAMLError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'changed': False}, ensure_ascii=False))
        sys.exit(1)
