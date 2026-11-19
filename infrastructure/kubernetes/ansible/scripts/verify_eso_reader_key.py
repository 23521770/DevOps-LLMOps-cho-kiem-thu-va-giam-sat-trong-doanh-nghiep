"""Kiểm danh tính và quyền DescribeSecret bằng credential reader, không đọc Secret value."""
import argparse
import json
import os
from pathlib import Path
import subprocess

ACCOUNT='685623625363'
ARN=f'arn:aws:iam::{ACCOUNT}:user/nt548/nt548-g5-eso-rag-dev-reader'


def verify(path, cli, base_env):
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(Path.home().resolve()):
        raise ValueError('File cần nằm trong Linux home, là file thường không symlink.')
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o777 != 0o600:
        raise ValueError('File cần owner hiện tại và mode 0600.')
    data=json.loads(path.read_text())
    if set(data)!={'access-key-id','secret-access-key'} or not all(isinstance(x,str) and x for x in data.values()):
        raise ValueError('Sai cấu trúc credential reader.')
    env={k:v for k,v in base_env.items() if not k.startswith(('AWS_','TF_'))}
    env.update(AWS_ACCESS_KEY_ID=data['access-key-id'],AWS_SECRET_ACCESS_KEY=data['secret-access-key'],AWS_DEFAULT_REGION='ap-southeast-2',AWS_EC2_METADATA_DISABLED='true')
    if base_env.get('AWS_CA_BUNDLE'):
        ca=base_env['AWS_CA_BUNDLE']
        if cli.lower().endswith('.exe') and ca.startswith('/'):
            ca=subprocess.check_output(['wslpath','-w',ca],text=True).strip()
        env['AWS_CA_BUNDLE']=ca
    if cli.lower().endswith('.exe'):
        # WSL chỉ truyền các biến được liệt kê tới process Windows.
        env['WSLENV']='AWS_ACCESS_KEY_ID:AWS_SECRET_ACCESS_KEY:AWS_DEFAULT_REGION:AWS_EC2_METADATA_DISABLED:AWS_CA_BUNDLE'
    def call(args):
        command=[cli,*args,'--region','ap-southeast-2','--output','json','--no-cli-pager']
        if env.get('AWS_CA_BUNDLE'): command += ['--ca-bundle',env['AWS_CA_BUNDLE']]
        result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=45)
        if result.returncode: raise ValueError('AWS từ chối hoặc lỗi kết nối; không in credential hoặc response.')
        return json.loads(result.stdout)
    identity=call(['sts','get-caller-identity'])
    if identity['Account']!=ACCOUNT or identity['Arn']!=ARN: raise ValueError('Credential không phải reader dev đã duyệt.')
    secret=call(['secretsmanager','describe-secret','--secret-id','nt548/rag/dev/provider'])
    if not secret['ARN'].startswith(f'arn:aws:secretsmanager:ap-southeast-2:{ACCOUNT}:secret:nt548/rag/dev/provider-'):
        raise ValueError('Secret metadata không thuộc account/region dev.')
    return {'status':'READER_IDENTITY_AND_DESCRIBE_OK','get_secret_value_verified':False,'provider_value_read':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--file',type=Path,required=True);p.add_argument('--aws-cli',required=True)
    args=p.parse_args(); print(json.dumps(verify(args.file,args.aws_cli,os.environ)))


if __name__=='__main__':
    try: main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as error:
        print(json.dumps({'status':'ERROR','message':str(error)},ensure_ascii=False));raise SystemExit(1)
