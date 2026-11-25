#!/usr/bin/env python3
"""Mô phỏng policy trong saved plan; không tạo IAM user, key hay volume."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import manage_ebs_csi as manager


def entry(key, value):
    return {'ContextKeyName': key, 'ContextKeyValues': [value], 'ContextKeyType': 'string'}


def cases():
    base = 'arn:aws:ec2:ap-southeast-2:685623625363:'
    volume = base + 'volume/vol-0123456789abcdef0'
    worker = base + 'instance/i-0f630ba5acc68e7eb'
    worker2 = base + 'instance/i-05be7af33f95cede7'
    control = base + 'instance/i-068941e62fc6dab19'
    request = [entry('aws:RequestTag/Project', 'nt548-llmops'), entry('aws:RequestTag/ebs.csi.aws.com/cluster', 'true')]
    owned = [entry('ec2:ResourceTag/Project', 'nt548-llmops'), entry('ec2:ResourceTag/ebs.csi.aws.com/cluster', 'true')]
    return [
        ('create_tagged', 'ec2:CreateVolume', volume, request, True),
        ('create_without_project', 'ec2:CreateVolume', volume, request[1:], False),
        ('tag_during_create', 'ec2:CreateTags', volume, request + [entry('ec2:CreateAction', 'CreateVolume')], True),
        ('tag_existing_volume', 'ec2:CreateTags', volume, request, False),
        ('attach_owned_volume', 'ec2:AttachVolume', volume, owned, True),
        ('attach_untagged_volume', 'ec2:AttachVolume', volume, [], False),
        ('attach_worker_1', 'ec2:AttachVolume', worker, [], True),
        ('attach_worker_2', 'ec2:AttachVolume', worker2, [], True),
        ('attach_control_plane', 'ec2:AttachVolume', control, [], False),
        ('delete_owned', 'ec2:DeleteVolume', volume, owned, True),
        ('delete_untagged', 'ec2:DeleteVolume', volume, [], False),
        ('create_iam_key', 'iam:CreateAccessKey', '*', [], False),
    ]


def check_decision(name, decision, expected):
    manager.require(decision in ('allowed', 'implicitDeny', 'explicitDeny'), 'Kết quả IAM không hợp lệ')
    manager.require((decision == 'allowed') == expected, f'Mô phỏng {name} không đạt: {decision}')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan-dir', required=True, type=Path)
    parser.add_argument('--artifact-dir', type=Path, default=Path.home()/'.local/share/nt548/ebs-csi-identity')
    parser.add_argument('--terraform', type=Path, default=Path.home()/'.local/share/nt548/terraform/1.16.6/terraform')
    parser.add_argument('--aws-cli', required=True, type=Path)
    parser.add_argument('--aws-profile', default='nt548-new')
    args = parser.parse_args()
    folder = manager.outside(args.plan_dir)
    receipt = manager.receipt_for(folder)
    runner = manager.Runner(args.artifact_dir, args.terraform, args.aws_profile, args.aws_cli)
    runner.init()
    plan = json.loads(runner.tf('show', '-json', str(folder/'ebs-csi.tfplan')))
    manager.require(manager.inspect_plan(plan) == receipt['changes'], 'Plan không khớp receipt')
    policy = next(x['change']['after']['policy'] for x in plan['resource_changes']
                  if x['address'] == 'aws_iam_user_policy.controller')
    json.loads(policy)
    aws_env = runner.env.copy()
    is_windows = str(args.aws_cli).lower().endswith('.exe')
    if is_windows:
        for key in ('AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CA_BUNDLE'):
            if aws_env.get(key, '').startswith('/'):
                aws_env[key] = subprocess.check_output(['wslpath', '-w', aws_env[key]], text=True).strip()
    with tempfile.TemporaryDirectory(prefix='simulate-', dir=runner.folder) as tmp:
        request_path = Path(tmp)/'request.json'
        for name, action, resource, context, expected in cases():
            request = {'PolicyInputList': [policy], 'ActionNames': [action], 'ResourceArns': [resource]}
            if context:
                request['ContextEntries'] = context
            request_path.write_text(json.dumps(request), encoding='utf-8')
            file_arg = subprocess.check_output(['wslpath', '-w', str(request_path)], text=True).strip() if is_windows else str(request_path)
            cmd = [str(args.aws_cli), 'iam', 'simulate-custom-policy', '--profile', args.aws_profile,
                   '--region', 'ap-southeast-2', '--cli-input-json', 'file://' + file_arg, '--output', 'json']
            if aws_env.get('AWS_CA_BUNDLE'):
                cmd += ['--ca-bundle', aws_env['AWS_CA_BUNDLE']]
            result = subprocess.run(cmd, env=aws_env, capture_output=True, text=True, timeout=45)
            manager.require(result.returncode == 0, f'Không gọi được IAM simulator cho {name}')
            decision = json.loads(result.stdout)['EvaluationResults'][0]['EvalDecision']
            check_decision(name, decision, expected)
            print(json.dumps({'case': name, 'decision': decision, 'status': 'PASS'}), flush=True)
    print(json.dumps({'status': 'POLICY_SIMULATION_PASS', 'cases': len(cases()), 'actual_identity_verified': False}))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, StopIteration, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error)}, ensure_ascii=False))
        raise SystemExit(1)
