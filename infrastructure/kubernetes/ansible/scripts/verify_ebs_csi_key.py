#!/usr/bin/env python3
"""Kiểm identity CSI và quyền EC2 bằng DryRun; không in hoặc tạo credential."""
import argparse
import json
import os
from pathlib import Path
import subprocess

ACCOUNT = '685623625363'
ARN = f'arn:aws:iam::{ACCOUNT}:user/nt548/nt548-g5-ebs-csi-controller'


def verify(path, cli, base_env):
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(Path.home().resolve()):
        raise ValueError('File cần là file thường trong Linux home.')
    if any((p/'.git').exists() for p in (path.parent, *path.parent.parents)):
        raise ValueError('Không đọc credential trong Git checkout.')
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o777 != 0o600:
        raise ValueError('File cần owner hiện tại và mode 0600.')
    data = json.loads(path.read_text(encoding='utf-8'))
    if set(data) != {'access-key-id', 'secret-access-key'} or not all(isinstance(x, str) and x for x in data.values()):
        raise ValueError('Sai cấu trúc file credential CSI.')
    env = {k: v for k, v in base_env.items() if not k.startswith(('AWS_', 'TF_'))}
    env.update(AWS_ACCESS_KEY_ID=data['access-key-id'], AWS_SECRET_ACCESS_KEY=data['secret-access-key'],
               AWS_DEFAULT_REGION='ap-southeast-2', AWS_EC2_METADATA_DISABLED='true')
    if base_env.get('AWS_CA_BUNDLE'):
        ca = base_env['AWS_CA_BUNDLE']
        if cli.lower().endswith('.exe') and ca.startswith('/'):
            ca = subprocess.check_output(['wslpath', '-w', ca], text=True).strip()
        env['AWS_CA_BUNDLE'] = ca
    if cli.lower().endswith('.exe'):
        env['WSLENV'] = 'AWS_ACCESS_KEY_ID:AWS_SECRET_ACCESS_KEY:AWS_DEFAULT_REGION:AWS_EC2_METADATA_DISABLED:AWS_CA_BUNDLE'

    def call(args):
        command = [cli, *args, '--region', 'ap-southeast-2', '--output', 'json', '--no-cli-pager']
        if env.get('AWS_CA_BUNDLE'):
            command += ['--ca-bundle', env['AWS_CA_BUNDLE']]
        return subprocess.run(command, env=env, capture_output=True, text=True, timeout=45)

    identity = call(['sts', 'get-caller-identity'])
    if identity.returncode or json.loads(identity.stdout).get('Account') != ACCOUNT or json.loads(identity.stdout).get('Arn') != ARN:
        raise ValueError('Credential không phải identity CSI đã duyệt.')
    tags = 'ResourceType=volume,Tags=[{Key=ebs.csi.aws.com/cluster,Value=true},{Key=Project,Value=nt548-llmops}]'
    common = ['ec2', 'create-volume', '--availability-zone', 'ap-southeast-2a', '--size', '1',
              '--volume-type', 'gp3', '--encrypted', '--dry-run']
    allowed = call(common + ['--tag-specifications', tags])
    if allowed.returncode == 0 or 'DryRunOperation' not in allowed.stderr:
        raise ValueError('DryRun tạo volume có tag không được phép; kiểm IAM/SCP.')
    denied = call(common + ['--tag-specifications', 'ResourceType=volume,Tags=[{Key=ebs.csi.aws.com/cluster,Value=true}]'])
    if denied.returncode == 0 or 'UnauthorizedOperation' not in denied.stderr:
        raise ValueError('DryRun thiếu tag Project chưa bị từ chối như mong đợi.')
    return {'status': 'CSI_IDENTITY_AND_DRYRUN_OK', 'volume_created': False, 'attach_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', required=True, type=Path)
    parser.add_argument('--aws-cli', required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.file, args.aws_cli, os.environ)))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error)}, ensure_ascii=False))
        raise SystemExit(1)
