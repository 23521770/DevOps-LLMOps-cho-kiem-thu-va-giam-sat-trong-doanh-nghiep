"""Điều phối Plan/Apply/Verify Terraform identity CSI; không tạo hoặc đọc access key."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[3]
BACKEND = {"bucket": "nt548-g5-tfstate-685623625363-ap2-5e893b42", "key": "nt548/ebs-csi/terraform.tfstate", "region": "ap-southeast-2", "encrypt": True, "use_lockfile": True, "allowed_account_ids": ["685623625363"]}
ADDRESSES = {"aws_iam_user.controller", "aws_iam_user_policy.controller"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_plan(plan):
    contract = json.loads((ROOT/'policy-contract.json').read_text(encoding='utf-8'))
    changes = []
    for item in plan.get("resource_changes", []):
        if item.get("mode", "managed") != "managed":
            continue
        address, actions = item["address"], item["change"]["actions"]
        require(address in ADDRESSES and actions in (["create"], ["no-op"]), "Plan ngoài phạm vi hoặc có update/delete/replace; dừng review.")
        if address == 'aws_iam_user_policy.controller':
            value = item['change'].get('after', {}).get('policy')
            require(isinstance(value, str), 'Policy chưa xác định trong Plan.')
            canonical = json.dumps(json.loads(value), sort_keys=True, separators=(',', ':')).encode()
            require(hashlib.sha256(canonical).hexdigest() == contract['canonical_sha256'], 'Policy Plan khác contract đã review.')
        if actions == ["create"]:
            changes.append(address)
    return sorted(changes)


def outside(path):
    require(path.is_absolute() and not path.is_symlink(), "Đường dẫn phải tuyệt đối, không symlink.")
    resolved = path.resolve()
    require(not str(resolved).startswith('/mnt/') and not resolved.is_relative_to(REPO), "Artifacts phải trên Linux ngoài Git.")
    return resolved


def save(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(value, out, sort_keys=True)


def snapshot():
    files = [ROOT/'main.tf', ROOT/'versions.tf', ROOT/'policy-contract.json', ROOT/'.terraform.lock.hcl', Path(__file__).resolve()]
    require(all(x.is_file() and not x.is_symlink() for x in files), "Thiếu source/lock file.")
    return {str(x.relative_to(ROOT)): sha(x) for x in files}


class Runner:
    def __init__(self, folder, terraform, profile, aws_cli):
        self.folder = outside(folder)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for key, value in os.environ.items():
            require(not (value and (key.startswith(('TF_CLI_ARGS', 'TF_LOG', 'TF_VAR_', 'AWS_ENDPOINT_URL'))
                    or key in ('TF_DATA_DIR', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN'))),
                    "Bỏ biến override/log/credential trực tiếp trước khi chạy; dùng profile.")
        require(os.environ.get('TF_WORKSPACE', 'default') == 'default', 'Chỉ hỗ trợ workspace default.')
        self.env = dict(os.environ, TF_DATA_DIR=str(self.folder/'terraform-data'), TF_INPUT='0', TF_IN_AUTOMATION='1', AWS_PROFILE=profile, AWS_DEFAULT_REGION='ap-southeast-2', AWS_EC2_METADATA_DISABLED='true')
        self.terraform = str(terraform)
        self.aws_cli = str(aws_cli)
        aws_env = self.env.copy()
        if self.aws_cli.lower().endswith('.exe'):
            for name in ('AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CA_BUNDLE'):
                if aws_env.get(name, '').startswith('/'):
                    aws_env[name] = subprocess.check_output(['wslpath', '-w', aws_env[name]], text=True).strip()
        aws_args = [self.aws_cli,'sts','get-caller-identity','--profile',profile,'--region','ap-southeast-2','--output','json']
        if aws_env.get('AWS_CA_BUNDLE'): aws_args += ['--ca-bundle',aws_env['AWS_CA_BUNDLE']]
        result = subprocess.run(aws_args, cwd=ROOT, env=aws_env, capture_output=True, text=True, timeout=45)
        require(result.returncode == 0, 'AWS STS thất bại; kiểm profile/CA, không tắt TLS.')
        account = json.loads(result.stdout)['Account']
        require(account == '685623625363', 'Sai account AWS; dừng trước init.')
        require(json.loads(self.call([self.terraform,'version','-json']))['terraform_version'] == '1.16.6', 'Cần Terraform 1.16.6.')

    def call(self, args, log=None):
        result = subprocess.run(args, cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=600)
        if log:
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd,'w') as out: out.write(result.stdout+'\n'+result.stderr)
        require(result.returncode == 0, 'CLI thất bại; xem artifact log, đối soát trước khi chạy lại.')
        return result.stdout

    def tf(self, *args, log=None):
        return self.call([self.terraform, '-chdir='+str(ROOT), *args], log)

    def init(self):
        path = self.folder/'backend.hcl.json'
        if path.exists():
            require(not path.is_symlink() and json.loads(path.read_text()) == BACKEND, 'Backend đổi; không tự reconfigure.')
        else:
            save(path, BACKEND)
        self.tf('init','-input=false','-no-color','-lockfile=readonly','-backend-config='+str(path))
        self.tf('validate','-no-color')


def plan(runner):
    folder = runner.folder/('plan-'+uuid.uuid4().hex)
    folder.mkdir(mode=0o700)
    path = folder/'ebs-csi.tfplan'
    runner.tf('plan','-input=false','-no-color','-lock-timeout=60s','-out='+str(path),log=folder/'plan.txt')
    changes = inspect_plan(json.loads(runner.tf('show','-json',str(path))))
    receipt = {'schema':'nt548-ebs-csi-identity-v1','created':time.time(),'backend':BACKEND,'source':snapshot(),'plan_sha256':sha(path),'changes':changes}
    save(folder/'receipt.json',receipt)
    return {'status':'PLAN_READY','plan_dir':str(folder),'changes':changes,'secret_values_managed':False}


def receipt_for(folder):
    folder = outside(folder)
    path = folder/'ebs-csi.tfplan'
    receipt = json.loads((folder/'receipt.json').read_text())
    require(receipt.get('schema') == 'nt548-ebs-csi-identity-v1' and receipt['backend'] == BACKEND, 'Receipt/backend sai.')
    require(0 <= time.time()-receipt['created'] < 7200 and receipt['source'] == snapshot(), 'Plan cũ hoặc source đã đổi.')
    require(path.is_file() and not path.is_symlink() and sha(path) == receipt['plan_sha256'], 'Saved plan đổi hoặc thiếu.')
    return receipt


def apply(runner, folder):
    receipt = receipt_for(folder)
    require(receipt['changes'], 'Plan không có thay đổi.')
    require(inspect_plan(json.loads(runner.tf('show','-json',str(folder/'ebs-csi.tfplan')))) == receipt['changes'], 'Actions không khớp receipt.')
    save(folder/'apply-started.json', {'plan_sha256':receipt['plan_sha256']})
    runner.tf('apply','-input=false','-no-color',str(folder/'ebs-csi.tfplan'),log=folder/'apply.txt')
    return {'status':'APPLY_FINISHED','next':'verify'}


def verify(runner, folder):
    receipt_for(folder)
    out = folder/('verify-'+uuid.uuid4().hex+'.tfplan')
    runner.tf('plan','-input=false','-no-color','-lock-timeout=60s','-out='+str(out),log=folder/(out.name+'.txt'))
    require(not inspect_plan(json.loads(runner.tf('show','-json',str(out)))), 'AWS/state còn drift.')
    return {'status':'AWS_NO_CHANGE','credential_creation_attempted':False}


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action',choices=('plan','apply','verify'),default='plan')
    parser.add_argument('--artifact-dir',type=Path,default=Path.home()/'.local/share/nt548/ebs-csi-identity')
    parser.add_argument('--plan-dir',type=Path)
    parser.add_argument('--terraform',type=Path,default=Path.home()/'.local/share/nt548/terraform/1.16.6/terraform')
    parser.add_argument('--aws-cli',type=Path,required=True)
    parser.add_argument('--aws-profile',default='nt548-new')
    args=parser.parse_args()
    require(args.action == 'plan' or args.plan_dir is not None,'Apply/Verify cần plan-dir đã review.')
    runner=Runner(args.artifact_dir,args.terraform,args.aws_profile,args.aws_cli)
    runner.init()
    result=plan(runner) if args.action=='plan' else apply(runner,outside(args.plan_dir)) if args.action=='apply' else verify(runner,outside(args.plan_dir))
    print(json.dumps(result,ensure_ascii=False))


if __name__ == '__main__':
    try: main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as error:
        print(json.dumps({'status':'ERROR','message':str(error)},ensure_ascii=False))
        raise SystemExit(1)
