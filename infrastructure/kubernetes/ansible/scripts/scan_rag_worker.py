"""Quét image RAG đã cache trên worker-1 bằng Trivy; không đổi Kubernetes/AWS."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from manage_ebs_smoke import Transport, require

ROOT = Path(__file__).resolve().parents[4]
ACCOUNT = '685623625363'
REGION = 'ap-southeast-2'
INSTANCE = 'i-0f630ba5acc68e7eb'
REPO = 'nt548-g5-rag-api'
REGISTRY = ACCOUNT + '.dkr.ecr.' + REGION + '.amazonaws.com/' + REPO
INDEX = 'sha256:e938ea6d1d11168741c679ba067d24048bcd03ec95c933b55994704f7640f5d5'
CHILD = 'sha256:c79130d4752ce794b2efaefac02ddc4019ebb8efa2dc84dee543f698022689bb'
CONFIG = 'sha256:f356a197f8a9d4351958db3777dbcf134ab8181718a8be1013f34fc8136c4cc6'
TRIVY_SHA = '6a972c69606c7b3ea4c6bdcc6fc9332ea9ad38381624310c1e85cc77345909f3'


def hash_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''): digest.update(block)
    return digest.hexdigest()


def manifest(response, expected):
    images = response.get('images', [])
    require(len(images) == 1 and images[0].get('imageId', {}).get('imageDigest') == expected, 'ECR không trả đúng manifest.')
    raw = images[0]['imageManifest']
    require('sha256:' + hashlib.sha256(raw.encode('utf-8')).hexdigest() == expected, 'Hash manifest ECR không khớp.')
    return json.loads(raw)


def image_binding(index, child):
    candidates = [x for x in index.get('manifests', []) if x.get('platform', {}).get('os') == 'linux' and x.get('platform', {}).get('architecture') == 'amd64']
    require(len(candidates) == 1 and candidates[0].get('digest') == CHILD and child.get('config', {}).get('digest') == CONFIG, 'Index/child/config image không khớp.')


def report_check(report):
    require(report.get('SchemaVersion') == 2 and report.get('ArtifactType') == 'container_image', 'Report sai schema.')
    metadata = report.get('Metadata', {})
    require(metadata.get('ImageID') == CONFIG and metadata.get('ImageConfig', {}).get('os') == 'linux' and metadata.get('ImageConfig', {}).get('architecture') == 'amd64', 'Report không khớp config image linux/amd64.')
    results = report.get('Results')
    require(isinstance(results, list) and {('os-pkgs', 'wolfi'), ('lang-pkgs', 'python-pkg')}.issubset({(x.get('Class'), x.get('Type')) for x in results}), 'Report thiếu Wolfi hoặc Python.')
    counts = {'HIGH': 0, 'CRITICAL': 0}
    for item in results:
        for vulnerability in item.get('Vulnerabilities') or []:
            severity = vulnerability.get('Severity')
            if severity in counts: counts[severity] += 1
    return counts


def remote(ops, argv, source=None, target=None, timeout=90):
    command = ops.ssh + [shlex.join(argv)]
    with (source.open('rb') if source else open(os.devnull, 'rb')) as stdin:
        if target:
            with target.open('xb') as stdout:
                result = subprocess.run(command, stdin=stdin, stdout=stdout, stderr=subprocess.PIPE, timeout=timeout)
        else:
            result = subprocess.run(command, stdin=stdin, capture_output=True, timeout=timeout)
    require(result.returncode == 0, 'SSH/Trivy lỗi hoặc kết quả không chắc chắn; không tự retry. ' + (result.stderr or b'')[-800:].decode('utf-8', 'replace'))
    return '' if target else result.stdout.decode('utf-8').strip()


def preflight(ops, binary):
    require(binary.is_file() and not binary.is_symlink() and hash_file(binary) == TRIVY_SHA, 'Binary Trivy không khớp release 0.76.2.')
    require(ops.aws(['sts', 'get-caller-identity']).get('Account') == ACCOUNT, 'Sai account AWS.')
    response = ops.aws(['ec2', 'describe-instances', '--instance-ids', INSTANCE])
    instances = [x for r in response.get('Reservations', []) for x in r.get('Instances', [])]
    require(len(instances) == 1 and instances[0].get('PublicIpAddress') == ops.host and instances[0].get('State', {}).get('Name') == 'running', 'Sai IP hoặc worker-1 không chạy.')
    tags = {x['Key']: x['Value'] for x in instances[0].get('Tags', [])}
    require(tags.get('Project') == 'nt548-llmops' and tags.get('Node') == 'worker-1', 'Tag worker sai.')
    args = ['ecr', 'batch-get-image', '--repository-name', REPO, '--accepted-media-types', 'application/vnd.oci.image.index.v1+json', 'application/vnd.oci.image.manifest.v1+json', '--image-ids']
    index_response = ops.aws(args + ['imageDigest=' + INDEX])
    child_response = ops.aws(args + ['imageDigest=' + CHILD])
    index = manifest(index_response, INDEX)
    child = manifest(child_response, CHILD)
    image_binding(index, child)
    probe = "import json,os; m={x.split(':')[0]:int(x.split()[1]) for x in open('/proc/meminfo') if x.startswith('MemAvailable:')}; s=os.statvfs('/var/tmp'); print(json.dumps({'available_kib':m['MemAvailable'],'disk_bytes':s.f_bavail*s.f_frsize}))"
    stats = json.loads(remote(ops, ['/usr/bin/python3', '-c', probe]))
    require(stats['available_kib'] >= 4 * 1024 * 1024 and stats['disk_bytes'] >= 4 * 1024**3, 'Worker thiếu RAM/disk để quét.')
    images = remote(ops, ['sudo', '-n', 'ctr', '-n', 'k8s.io', 'images', 'list', '-q']).splitlines()
    require(REGISTRY + '@' + CHILD in images, 'Worker chưa cache đúng image digest.')
    info = {'account': ACCOUNT, 'instance': INSTANCE, 'index': INDEX, 'child': CHILD, 'config': CONFIG, 'resources': stats}
    proof = {'schema_version': 1, 'index_manifest': index_response['images'][0]['imageManifest'], 'child_manifest': child_response['images'][0]['imageManifest']}
    return info, proof


def run_scan(ops, binary, output, info):
    require(output.is_absolute() and not output.exists() and not output.is_symlink() and not output.resolve().is_relative_to(ROOT.resolve()), 'Output phải mới, tuyệt đối và ngoài repo.')
    output.mkdir(mode=0o700, parents=False)
    remote_dir = remote(ops, ['sudo', '-n', 'mktemp', '-d', '/var/tmp/nt548-rag-scan.XXXXXXXX'])
    require(re.fullmatch(r'/var/tmp/nt548-rag-scan\.[A-Za-z0-9]{8}', remote_dir), 'Thư mục quét không hợp lệ.')
    (output / 'receipt.json').write_text(json.dumps(dict(info, remote_dir=remote_dir, status='PREPARED'), indent=2), encoding='utf-8')
    receiver = "import sys; f=open(sys.argv[1],'xb'); s=sys.stdin.buffer\nwhile b:=s.read(1048576): f.write(b)\nf.close()"
    remote(ops, ['sudo', '-n', 'python3', '-c', receiver, remote_dir + '/trivy'], source=binary, timeout=600)
    remote(ops, ['sudo', '-n', 'chmod', '700', remote_dir + '/trivy'])
    got = remote(ops, ['sudo', '-n', 'sha256sum', remote_dir + '/trivy']).split()[0]
    require(got == TRIVY_SHA, 'Checksum binary sau truyền không khớp.')
    remote(ops, ['sudo', '-n', 'mkdir', remote_dir + '/cache', remote_dir + '/tmp'])
    print(json.dumps({'status': 'SCANNING', 'worker': INSTANCE, 'remote_dir': remote_dir}), flush=True)
    cmd = ['sudo', '-n', 'systemd-run', '--quiet', '--scope', '--property=MemoryMax=3G', '--property=CPUQuota=100%',
           'env', 'CONTAINERD_NAMESPACE=k8s.io', 'CONTAINERD_ADDRESS=/run/containerd/containerd.sock', 'TMPDIR=' + remote_dir + '/tmp',
           remote_dir + '/trivy', '--timeout', '20m', '--cache-dir', remote_dir + '/cache', 'image', '--image-src', 'containerd',
           '--scanners', 'vuln', '--severity', 'HIGH,CRITICAL', '--format', 'json', '--output', remote_dir + '/report.json', REGISTRY + '@' + CHILD]
    remote(ops, cmd, timeout=1350)
    report_path = output / 'trivy-report.json'
    remote(ops, ['sudo', '-n', 'cat', remote_dir + '/report.json'], target=report_path, timeout=120)
    metadata_path = output / 'trivy-db-metadata.json'
    remote(ops, ['sudo', '-n', 'cat', remote_dir + '/cache/db/metadata.json'], target=metadata_path)
    report = json.loads(report_path.read_text(encoding='utf-8'))
    counts = report_check(report)
    db = json.loads(metadata_path.read_text(encoding='utf-8'))
    updated = datetime.fromisoformat(db['UpdatedAt'].replace('Z', '+00:00'))
    age = (datetime.now(timezone.utc) - updated).total_seconds()
    require(0 <= age < 72 * 3600, 'DB lỗ hổng quá 72 giờ.')
    summary = dict(info, status='PASS' if not any(counts.values()) else 'FINDINGS', counts=counts,
                   report_sha256=hash_file(report_path), db_updated_at=db['UpdatedAt'], remote_dir=remote_dir,
                   original_report_image_id=report['Metadata']['ImageID'], gate_compatible=False,
                   note='Report gốc dùng config digest; gate hiện yêu cầu index digest, chưa tự sửa report.')
    (output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 1 if any(counts.values()) else 0


def cleanup(ops, output):
    require(output.is_absolute() and output.is_dir() and not output.is_symlink() and not output.resolve().is_relative_to(ROOT.resolve()), 'Output phải là thư mục ngoài repo.')
    summary_path, report_path = output / 'summary.json', output / 'trivy-report.json'
    require(all(x.is_file() and not x.is_symlink() for x in (summary_path, report_path)), 'Thiếu report/summary đã lưu.')
    summary = json.loads(summary_path.read_text(encoding='utf-8'))
    directory = summary.get('remote_dir', '')
    require(summary.get('account') == ACCOUNT and summary.get('instance') == INSTANCE and summary.get('index') == INDEX and summary.get('child') == CHILD and summary.get('status') in ('PASS', 'FINDINGS'), 'Sai receipt đợt scan.')
    require(re.fullmatch(r'/var/tmp/nt548-rag-scan\.[A-Za-z0-9]{8}', directory) and hash_file(report_path) == summary.get('report_sha256'), 'Sai đường dẫn cache hoặc hash report.')
    cleanup_receipt = output / 'cleanup.json'
    require(not cleanup_receipt.exists() and not cleanup_receipt.is_symlink(), 'Đã có receipt cleanup; dừng đối soát.')
    code = """import hashlib,os,pathlib,re,shutil,stat,sys
p=sys.argv[1]; expected=sys.argv[2]; s=os.lstat(p)
if not re.fullmatch(r'/var/tmp/nt548-rag-scan\\.[A-Za-z0-9]{8}',p) or os.path.realpath(p)!=p or not stat.S_ISDIR(s.st_mode) or s.st_uid!=0: raise ValueError('unsafe directory')
if set(os.listdir(p))!={'trivy','tmp','cache','report.json'}: raise ValueError('unexpected files')
for name in os.listdir(p):
 x=os.lstat(os.path.join(p,name))
 if x.st_uid!=0 or stat.S_ISLNK(x.st_mode): raise ValueError('unexpected owner or symlink')
h=hashlib.sha256()
with open(os.path.join(p,'report.json'),'rb') as f:
 for block in iter(lambda:f.read(1048576),b''): h.update(block)
if h.hexdigest()!=expected: raise ValueError('report mismatch')
for entry in pathlib.Path('/proc').iterdir():
 if not entry.name.isdigit(): continue
 try:
  if os.readlink(str(entry/'exe'))==p+'/trivy': raise ValueError('scan still running')
 except (FileNotFoundError,PermissionError,ProcessLookupError): pass
shutil.rmtree(p)
print('TEMP_SCAN_CACHE_REMOVED')
"""
    result = remote(ops, ['sudo', '-n', 'python3', '-c', code, directory, summary['report_sha256']], timeout=180)
    require(result == 'TEMP_SCAN_CACHE_REMOVED', 'Kết quả cleanup không chắc chắn; đối soát trước khi chạy lại.')
    with cleanup_receipt.open('x', encoding='utf-8') as f:
        json.dump({'status': result, 'remote_dir': directory, 'report_sha256': summary['report_sha256']}, f)
    print(json.dumps({'status': result, 'remote_dir': directory}), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action', choices=['plan', 'scan', 'proof', 'cleanup'], required=True)
    p.add_argument('--host', required=True); p.add_argument('--known-hosts', type=Path, required=True)
    p.add_argument('--aws-cli', required=True); p.add_argument('--aws-profile', default='nt548-new')
    p.add_argument('--trivy', type=Path, required=True); p.add_argument('--output-dir', type=Path)
    p.add_argument('--proof-output', type=Path)
    a = p.parse_args()
    try:
        ops = Transport(a.host, a.known_hosts, a.aws_cli, a.aws_profile)
        info, proof = preflight(ops, a.trivy)
        if a.action == 'plan':
            print(json.dumps(dict(info, status='SCAN_PLAN', cluster_changed=False)))
            return 0
        if a.action == 'proof':
            path = a.proof_output
            require(path is not None and path.is_absolute() and not path.is_symlink() and not path.resolve().is_relative_to(ROOT.resolve()) and path.parent.is_dir(), 'Proof phải là file mới ngoài repo.')
            with path.open('x', encoding='utf-8') as f: json.dump(proof, f)
            print(json.dumps({'status': 'OCI_PROOF_CREATED', 'path': str(path)}))
            return 0
        require(a.output_dir is not None, 'Cần output-dir mới ngoài repo.')
        if a.action == 'cleanup':
            cleanup(ops, a.output_dir)
            return 0
        return run_scan(ops, a.trivy, a.output_dir, info)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'ERROR', 'message': str(exc), 'automatic_retry': False}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    sys.exit(main())
