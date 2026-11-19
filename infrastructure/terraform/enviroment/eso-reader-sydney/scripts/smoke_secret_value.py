"""Plan/Apply/Verify giá trị thử cố định cho ESO; không nhận credential Bedrock."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ACCOUNT = '685623625363'
REGION = 'ap-southeast-2'
NAME = 'nt548/rag/dev/provider'
FIELD = 'AWS_BEARER_TOKEN_BEDROCK'
FAKE = 'nt548-eso-smoke-not-a-real-credential'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class Aws:
    def __init__(self, cli, profile):
        self.cli, self.profile = cli, profile
        self.env = dict(os.environ, AWS_EC2_METADATA_DISABLED='true')
        require(not any(v for k, v in self.env.items() if k.startswith('AWS_ENDPOINT_URL')), 'Bỏ AWS endpoint override trước khi chạy.')
        if cli.lower().endswith('.exe'):
            for key in ('AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CA_BUNDLE'):
                if self.env.get(key, '').startswith('/'):
                    self.env[key] = subprocess.check_output(['wslpath', '-w', self.env[key]], text=True).strip()
            self.env['WSLENV'] = 'AWS_CONFIG_FILE:AWS_SHARED_CREDENTIALS_FILE:AWS_CA_BUNDLE:AWS_EC2_METADATA_DISABLED'

    def call(self, *args):
        cmd = [self.cli, *args, '--profile', self.profile, '--region', REGION, '--output', 'json', '--no-cli-pager']
        if self.env.get('AWS_CA_BUNDLE'):
            cmd += ['--ca-bundle', self.env['AWS_CA_BUNDLE']]
        result = subprocess.run(cmd, env=self.env, capture_output=True, text=True, timeout=60)
        require(result.returncode == 0, 'AWS lỗi hoặc kết quả không chắc chắn; đối soát versions trước khi thử lại. Không tự retry.')
        return json.loads(result.stdout)


def inspect(aws):
    identity = aws.call('sts', 'get-caller-identity')
    require(identity.get('Account') == ACCOUNT, 'Sai account AWS; dừng.')
    secret = aws.call('secretsmanager', 'describe-secret', '--secret-id', NAME)
    arn = secret.get('ARN', '')
    require(arn.startswith(f'arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:{NAME}-') and secret.get('Name') == NAME and not secret.get('DeletedDate'), 'Sai Secret hoặc Secret đang chờ xóa.')
    versions = aws.call('secretsmanager', 'list-secret-version-ids', '--secret-id', arn, '--include-deprecated').get('Versions', [])
    return arn, versions


def receipt_for(arn, source_sha):
    return digest({'account': ACCOUNT, 'region': REGION, 'arn': arn, 'versions': [], 'field': FIELD, 'fake': FAKE, 'script': source_sha})


def plan(aws, source_sha):
    arn, versions = inspect(aws)
    require(not versions, 'Secret đã có phiên bản; không ghi đè. Cần đối soát riêng.')
    receipt = receipt_for(arn, source_sha)
    return {'status': 'WOULD_CREATE_FAKE_VERSION', 'changed': False, 'secret': NAME, 'field': FIELD, 'value_kind': 'fixed_noncredential', 'plan_sha256': receipt}


def apply(aws, source_sha, expected):
    reviewed = plan(aws, source_sha)
    require(expected == reviewed['plan_sha256'], 'Plan không khớp source hoặc trạng thái; Plan lại.')
    # Giá trị duy nhất là chuỗi giả cố định; không nhận file hay key thật qua argv.
    value = json.dumps({FIELD: FAKE}, separators=(',', ':'))
    result = aws.call('secretsmanager', 'put-secret-value', '--secret-id', NAME, '--client-request-token', expected, '--secret-string', value)
    require(result.get('VersionId') == expected and result.get('ARN', '').startswith(f'arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:{NAME}-'), 'Kết quả không chắc chắn; đối soát AWS trước khi tiếp tục.')
    return {'status': 'FAKE_VERSION_CREATED', 'version_id': expected, 'bedrock_called': False}


def verify(aws, version, source_sha):
    require(len(version) == 64 and all(c in '0123456789abcdef' for c in version), 'Version ID phải là SHA từ Apply.')
    arn, versions = inspect(aws)
    require(version == receipt_for(arn, source_sha), 'Version không khớp đúng script thử; không đọc giá trị.')
    require(any(x.get('VersionId') == version and 'AWSCURRENT' in x.get('VersionStages', []) for x in versions), 'Version thử không phải AWSCURRENT; dừng đối soát.')
    result = aws.call('secretsmanager', 'get-secret-value', '--secret-id', arn, '--version-id', version)
    require(result.get('VersionId') == version and json.loads(result.get('SecretString', '{}')) == {FIELD: FAKE}, 'Giá trị không khớp mẫu thử; không in nội dung.')
    return {'status': 'FAKE_VERSION_VERIFIED', 'version_id': version, 'real_credential_read': False, 'bedrock_called': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', required=True, choices=['plan', 'apply', 'verify'])
    parser.add_argument('--aws-cli', required=True)
    parser.add_argument('--aws-profile', default='nt548-new')
    parser.add_argument('--plan-sha', default='')
    parser.add_argument('--version-id', default='')
    args = parser.parse_args()
    source_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    aws = Aws(args.aws_cli, args.aws_profile)
    result = plan(aws, source_sha) if args.action == 'plan' else apply(aws, source_sha, args.plan_sha) if args.action == 'apply' else verify(aws, args.version_id, source_sha)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        print(json.dumps({'status': 'ERROR', 'message': 'Không hoàn tất; kiểm account, kết nối và phiên bản Secret trước khi tiếp tục. Nếu Apply đã gửi, không tự retry.'}, ensure_ascii=False))
        raise SystemExit(1)
