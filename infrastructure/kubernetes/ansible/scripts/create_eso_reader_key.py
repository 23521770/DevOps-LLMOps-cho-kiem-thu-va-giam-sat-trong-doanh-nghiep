"""Tạo một key IAM reader vào file WSL riêng; không tự thu hồi key cũ."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ACCOUNT = '685623625363'
USER = 'nt548-g5-eso-rag-dev-reader'
ARN = f'arn:aws:iam::{ACCOUNT}:user/nt548/{USER}'


def require(ok, message):
    if not ok: raise ValueError(message)


def aws(cli, args, env):
    command=[cli, *args, '--profile',env['AWS_PROFILE'], '--region','ap-southeast-2', '--output', 'json', '--no-cli-pager']
    if env.get('AWS_CA_BUNDLE'): command += ['--ca-bundle',env['AWS_CA_BUNDLE']]
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=45)
    require(result.returncode == 0, 'AWS CLI lỗi; không in output có thể chứa credential. Đối soát IAM trước khi thử lại.')
    return json.loads(result.stdout)


def create(path, cli, profile, base_env):
    require(path.is_absolute() and not path.is_symlink(), 'File đích cần đường dẫn tuyệt đối, không symlink.')
    parent = path.parent.resolve()
    home = Path.home().resolve()
    require(parent.is_relative_to(home) and not str(parent).startswith('/mnt/'), 'File phải trong Linux home ngoài /mnt.')
    require(parent.is_dir() and not path.exists(), 'Cần thư mục có sẵn và file mới, không ghi đè.')
    require((parent.stat().st_mode & 0o077) == 0 and parent.stat().st_uid == os.getuid(), 'Thư mục cần owner hiện tại, quyền 0700.')
    require(not any((p/'.git').exists() for p in (parent, *parent.parents)), 'Không ghi credential trong Git checkout.')
    env = {k:v for k,v in base_env.items() if not k.startswith(('AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_ENDPOINT_URL'))}
    env.update(AWS_PROFILE=profile, AWS_DEFAULT_REGION='ap-southeast-2', AWS_EC2_METADATA_DISABLED='true')
    if cli.lower().endswith('.exe'):
        for name in ('AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CA_BUNDLE'):
            if env.get(name, '').startswith('/'):
                env[name]=subprocess.check_output(['wslpath','-w',env[name]],text=True).strip()
    require(aws(cli,['sts','get-caller-identity'],env)['Account']==ACCOUNT, 'Sai account.')
    user=aws(cli,['iam','get-user','--user-name',USER],env)['User']
    require(user['Arn']==ARN, 'Sai ARN reader.')
    managed=aws(cli,['iam','list-attached-user-policies','--user-name',USER],env)
    groups=aws(cli,['iam','list-groups-for-user','--user-name',USER],env)
    inline=aws(cli,['iam','list-user-policies','--user-name',USER],env)
    require(not any(x.get('IsTruncated') for x in (managed,groups,inline)), 'IAM trả danh sách chưa đầy đủ.')
    require(not managed['AttachedPolicies'] and not groups['Groups'] and inline['PolicyNames']==['read-only-rag-dev-provider'], 'Quyền reader không đúng baseline; dừng trước tạo key.')
    policy=aws(cli,['iam','get-user-policy','--user-name',USER,'--policy-name','read-only-rag-dev-provider'],env)['PolicyDocument']
    if isinstance(policy,str):
        from urllib.parse import unquote
        policy=json.loads(unquote(policy))
    secret=aws(cli,['secretsmanager','describe-secret','--secret-id','nt548/rag/dev/provider','--region','ap-southeast-2'],env)
    expected={'Version':'2012-10-17','Statement':[{'Effect':'Allow','Action':['secretsmanager:DescribeSecret','secretsmanager:GetSecretValue'],'Resource':secret['ARN']}]}
    require(secret['ARN'].startswith(f'arn:aws:secretsmanager:ap-southeast-2:{ACCOUNT}:secret:nt548/rag/dev/provider-') and policy == expected, 'Policy/ARN không đúng một Secret dev; dừng.')
    keys=aws(cli,['iam','list-access-keys','--user-name',USER],env)
    require(not keys.get('IsTruncated') and len(keys['AccessKeyMetadata']) < 2, 'Không còn slot IAM key; không tự xóa key cũ.')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        # Nếu request timeout, giữ file và dừng để đối soát IAM, không tự retry.
        with os.fdopen(fd,'w') as out:
            key=aws(cli,['iam','create-access-key','--user-name',USER],env)['AccessKey']
            require(key['UserName']==USER and re.fullmatch(r'AKIA[A-Z0-9]{16}',key['AccessKeyId']) is not None and key['SecretAccessKey'], 'AWS trả metadata key bất thường; đối soát IAM.')
            json.dump({'access-key-id':key['AccessKeyId'],'secret-access-key':key['SecretAccessKey']},out)
            out.flush(); os.fsync(out.fileno())
    except Exception:
        raise ValueError('Tạo key chưa rõ kết quả; giữ file và đối soát IAM, không tự retry hoặc thu hồi key cũ.')
    return {'status':'KEY_FILE_CREATED','path':str(path),'old_key_revoked':False,'aws_permissions_verified':False}


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--file',type=Path,required=True)
    p.add_argument('--aws-cli',required=True)
    p.add_argument('--aws-profile',default='nt548-new')
    args=p.parse_args()
    require(sys.stdin.isatty(), 'Chạy tương tác trong terminal WSL của người vận hành.')
    print(json.dumps(create(args.file,args.aws_cli,args.aws_profile,os.environ),ensure_ascii=False))


if __name__=='__main__':
    try: main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as error:
        print(json.dumps({'status':'ERROR','message':str(error)},ensure_ascii=False))
        raise SystemExit(1)
