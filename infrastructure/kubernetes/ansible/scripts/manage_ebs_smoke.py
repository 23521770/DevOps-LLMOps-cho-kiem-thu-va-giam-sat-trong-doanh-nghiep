#!/usr/bin/env python3
"""Điều phối một bài thử PVC 1 GiB; Plan/Apply và cleanup tách riêng."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import uuid

import ebs_smoke_contract as contract

ROOT = Path(__file__).resolve().parents[4]
CONTROL = 'i-068941e62fc6dab19'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(data, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())


class Transport:
    def __init__(self, host, known_hosts, aws_cli, profile):
        self.host = str(ipaddress.IPv4Address(host))
        require(known_hosts.is_absolute() and known_hosts.is_file() and not known_hosts.is_symlink(), 'Cần file known_hosts đã xác minh.')
        require(profile == 'nt548-new', 'Chỉ dùng profile Sydney đã duyệt.')
        require(os.environ.get('SSH_AUTH_SOCK') and Path(os.environ['SSH_AUTH_SOCK']).exists(), 'Cần SSH agent đã nạp key.')
        require(not any(os.environ.get(x) for x in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN')) and not any(v for k, v in os.environ.items() if k.startswith('AWS_ENDPOINT_URL')), 'Bỏ credential/endpoint override.')
        self.ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=15', '-o', f'UserKnownHostsFile={known_hosts}', 'ubuntu@' + self.host]
        self.aws_cli, self.profile = aws_cli, profile

    def call(self, args, payload=None, env=None, timeout=90):
        result = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                                text=True, capture_output=True, env=env, timeout=timeout)
        require(result.returncode == 0, 'Lệnh thất bại hoặc kết quả chưa chắc chắn: ' + Path(args[0]).name + '; đối soát trước khi chạy lại.')
        return result.stdout.strip()

    def kube(self, args, payload=None, timeout=90):
        remote = ['sudo', '-n', '/usr/bin/kubectl', '--kubeconfig=/etc/kubernetes/admin.conf', '--request-timeout=30s', *args]
        return self.call(self.ssh + [shlex.join(remote)], payload=payload, timeout=timeout)

    def aws(self, args):
        env = dict(os.environ, AWS_EC2_METADATA_DISABLED='true')
        if self.aws_cli.lower().endswith('.exe'):
            for key in ('AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CA_BUNDLE'):
                if env.get(key, '').startswith('/'):
                    env[key] = self.call(['wslpath', '-w', env[key]])
            env['WSLENV'] = 'AWS_CONFIG_FILE:AWS_SHARED_CREDENTIALS_FILE:AWS_CA_BUNDLE:AWS_EC2_METADATA_DISABLED'
        cmd = [self.aws_cli, *args, '--profile', self.profile, '--region', contract.REGION, '--output', 'json', '--no-cli-pager']
        if env.get('AWS_CA_BUNDLE'):
            cmd += ['--ca-bundle', env['AWS_CA_BUNDLE']]
        output = self.call(cmd, env=env)
        return json.loads(output) if output else {}

    def get(self, kind, name, namespace=None, optional=False):
        args = (['-n', namespace] if namespace else []) + ['get', kind, name, '-o', 'json']
        if optional: args.append('--ignore-not-found=true')
        value = self.kube(args)
        return json.loads(value) if value else None

    def create(self, obj):
        return json.loads(self.kube(['create', '-f', '-', '-o', 'json'], obj))

    def delete_uid(self, resource, name, uid, namespace=None):
        require(uid and isinstance(uid, str), 'Thiếu UID để xóa có điều kiện.')
        path = '/api/v1/' + (f'namespaces/{namespace}/' if namespace else '') + resource + '/' + name
        options = {'apiVersion': 'v1', 'kind': 'DeleteOptions', 'preconditions': {'uid': uid}}
        self.kube(['delete', '--raw', path, '-f', '-'], options)

    def wait(self, args, timeout=360):
        self.kube(['wait', *args, '--timeout=' + str(timeout) + 's'], timeout=timeout + 45)


def identity(ops):
    account = ops.aws(['sts', 'get-caller-identity']).get('Account')
    require(account == contract.ACCOUNT, 'Sai account AWS.')
    ids = [CONTROL, *contract.WORKERS.values()]
    response = ops.aws(['ec2', 'describe-instances', '--instance-ids', *ids])
    items = [x for reservation in response.get('Reservations', []) for x in reservation.get('Instances', [])]
    require(len(items) == 3 and {x['InstanceId'] for x in items} == set(ids), 'Sai danh sách EC2.')
    control = next(x for x in items if x['InstanceId'] == CONTROL)
    require(control.get('PublicIpAddress') == ops.host and control.get('PrivateIpAddress') == '10.50.0.98' and control.get('State', {}).get('Name') == 'running', 'SSH host không khớp control plane hiện tại.')
    workers = {name: next(x for x in items if x['InstanceId'] == instance) for name, instance in contract.WORKERS.items()}
    nodes = json.loads(ops.kube(['get', 'nodes', '-o', 'json']))['items']
    storage = ops.get('storageclass', contract.CLASS, optional=True)
    app = ops.get('application.argoproj.io', 'platform-ebs-csi', 'argocd', optional=True)
    contract.validate_prerequisites(nodes, storage, app, workers, account)
    return {'account': account, 'node_uids': {n['metadata']['name']: n['metadata']['uid'] for n in nodes},
            'storage_uid': storage['metadata']['uid'], 'storage_version': storage['metadata']['resourceVersion'],
            'app_uid': app['metadata']['uid'], 'app_revision': app.get('status', {}).get('sync', {}).get('revisions')}


def plan(ops, run_id, folder):
    namespace = contract.validate_run_id(run_id)
    state = identity(ops)
    require(ops.get('namespace', namespace, optional=True) is None, 'Namespace thử đã tồn tại.')
    document = {'schema': 1, 'run_id': run_id, 'created': time.time(), 'state': state,
                'source_sha': contract.digest({'runner': Path(__file__).read_text(encoding='utf-8'), 'contract': Path(contract.__file__).read_text(encoding='utf-8')}),
                'objects': contract.manifests(run_id)}
    write_new(folder / 'create-plan.json', document)
    return {'status': 'CREATE_PLAN_READY', 'run_id': run_id, 'namespace': namespace, 'size_gib': 1,
            'plan_sha256': hashlib.sha256((folder / 'create-plan.json').read_bytes()).hexdigest(),
            'worker': 'worker-1', 'reclaim': 'Retain', 'volume_created': False}


def checked_plan(folder, filename, run_id, expected_sha):
    raw = (folder / filename).read_bytes()
    require(expected_sha and hashlib.sha256(raw).hexdigest() == expected_sha, 'Plan không khớp SHA đã review.')
    value = json.loads(raw)
    require(value.get('schema') == 1 and value.get('run_id') == run_id and 0 <= time.time() - value['created'] < 7200, 'Plan sai hoặc quá 2 giờ.')
    return value


def create_test(ops, run_id, folder, expected_sha):
    plan_data = checked_plan(folder, 'create-plan.json', run_id, expected_sha)
    source_sha = contract.digest({'runner': Path(__file__).read_text(encoding='utf-8'), 'contract': Path(contract.__file__).read_text(encoding='utf-8')})
    require(plan_data['source_sha'] == source_sha and plan_data['objects'] == contract.manifests(run_id) and plan_data['state'] == identity(ops), 'Source/state đổi sau Plan.')
    namespace = contract.validate_run_id(run_id)
    require(ops.get('namespace', namespace, optional=True) is None, 'Namespace đã xuất hiện; Plan lại.')
    write_new(folder / 'create-started.json', {'run_id': run_id, 'created': time.time()})
    ns, pvc, pod = plan_data['objects']
    created_ns = ops.create(ns)
    write_new(folder / 'namespace.json', {'uid': created_ns['metadata']['uid']})
    created_pvc = ops.create(pvc)
    write_new(folder / 'pvc.json', {'uid': created_pvc['metadata']['uid']})
    created_pod = ops.create(pod)
    write_new(folder / 'pod-first.json', {'uid': created_pod['metadata']['uid']})
    ops.wait(['-n', namespace, '--for=condition=Ready', 'pod/probe'], 360)
    current = ops.get('pod', 'probe', namespace)
    require(current['metadata']['uid'] == created_pod['metadata']['uid'] and current['spec']['nodeName'] == 'worker-1', 'Pod hoặc node đổi.')
    ops.kube(['-n', namespace, 'exec', 'probe', '--', 'sh', '-c', 'printf %s "$1" > /data/nt548-smoke && sync', '--', run_id])
    ops.delete_uid('pods', 'probe', created_pod['metadata']['uid'], namespace)
    ops.wait(['-n', namespace, '--for=delete', 'pod/probe'], 180)
    second = ops.create(pod)
    write_new(folder / 'pod-second.json', {'uid': second['metadata']['uid']})
    ops.wait(['-n', namespace, '--for=condition=Ready', 'pod/probe'], 360)
    actual = ops.kube(['-n', namespace, 'exec', 'probe', '--', 'cat', '/data/nt548-smoke'])
    require(actual == run_id, 'Dữ liệu đọc sau thay Pod không khớp.')
    current = ops.get('pod', 'probe', namespace)
    require(current['metadata']['uid'] == second['metadata']['uid'] and current['spec']['nodeName'] == 'worker-1', 'Pod verify hoặc node đổi.')
    snapshot, _ = read_cleanup_snapshot(ops, run_id)
    require(snapshot['namespace_uid'] == created_ns['metadata']['uid'] and snapshot['pvc_uid'] == created_pvc['metadata']['uid'], 'PVC/namespace đổi giữa bài thử.')
    write_new(folder / 'test-result.json', {'status': 'PERSISTENCE_OK', 'snapshot': snapshot, 'second_pod_uid': second['metadata']['uid']})
    return {'status': 'PERSISTENCE_OK', 'run_id': run_id, 'volume_id': snapshot['volume_id'], 'cleanup_required': True}


def read_cleanup_snapshot(ops, run_id):
    namespace = contract.validate_run_id(run_id)
    identity(ops)
    ns = ops.get('namespace', namespace)
    pvc = ops.get('pvc', 'data', namespace)
    pv = ops.get('pv', pvc['spec']['volumeName'])
    volume_id = pv['spec']['csi']['volumeHandle']
    require(isinstance(volume_id, str) and volume_id.startswith('vol-'), 'Volume handle không hợp lệ.')
    volumes = ops.aws(['ec2', 'describe-volumes', '--volume-ids', volume_id]).get('Volumes', [])
    require(len(volumes) == 1, 'Không xác định duy nhất EBS volume.')
    snapshot = contract.cleanup_snapshot(run_id, ns, pvc, pv, volumes[0], contract.ACCOUNT)
    return snapshot, volumes[0]


def cleanup_plan(ops, run_id, folder):
    result = json.loads((folder / 'test-result.json').read_text())
    require(result.get('status') == 'PERSISTENCE_OK', 'Chưa có kết quả test đầy đủ; đối soát thủ công.')
    snapshot, _ = read_cleanup_snapshot(ops, run_id)
    for field in ('namespace_uid', 'pvc_uid', 'pv_uid', 'pv_name', 'volume_id'):
        require(snapshot[field] == result['snapshot'][field], 'Danh tính test resource đã đổi: ' + field)
    namespace = snapshot['namespace']
    pods = json.loads(ops.kube(['-n', namespace, 'get', 'pods', '-o', 'json']))['items']
    require(len(pods) == 1 and pods[0]['metadata']['name'] == 'probe' and pods[0]['metadata']['uid'] == result['second_pod_uid'], 'Pod namespace khác bài thử; không dọn.')
    pvcs = json.loads(ops.kube(['-n', namespace, 'get', 'pvc', '-o', 'json']))['items']
    require(len(pvcs) == 1 and pvcs[0]['metadata']['uid'] == snapshot['pvc_uid'], 'PVC namespace khác bài thử; không dọn.')
    data = {'schema': 1, 'created': time.time(), 'run_id': run_id, 'snapshot': snapshot,
            'pod_uid': result['second_pod_uid'], 'pod_version': pods[0]['metadata']['resourceVersion'],
            'source_sha': contract.digest({'runner': Path(__file__).read_text(encoding='utf-8'), 'contract': Path(contract.__file__).read_text(encoding='utf-8')})}
    write_new(folder / 'cleanup-plan.json', data)
    return {'status': 'CLEANUP_PLAN_READY', 'run_id': run_id, 'volume_id': snapshot['volume_id'],
            'plan_sha256': hashlib.sha256((folder / 'cleanup-plan.json').read_bytes()).hexdigest(),
            'deletes': ['test pod', 'test PVC', 'its PV', 'its EBS volume'], 'namespace_retained': True}


def cleanup(ops, run_id, folder, expected_sha):
    plan_data = checked_plan(folder, 'cleanup-plan.json', run_id, expected_sha)
    require(plan_data['source_sha'] == contract.digest({'runner': Path(__file__).read_text(encoding='utf-8'), 'contract': Path(contract.__file__).read_text(encoding='utf-8')}), 'Source đổi sau cleanup Plan.')
    snapshot, _ = read_cleanup_snapshot(ops, run_id)
    require(snapshot == plan_data['snapshot'], 'PVC/PV/EBS đổi sau cleanup Plan.')
    namespace = snapshot['namespace']
    pods = json.loads(ops.kube(['-n', namespace, 'get', 'pods', '-o', 'json']))['items']
    require(len(pods) == 1 and pods[0]['metadata']['uid'] == plan_data['pod_uid'] and pods[0]['metadata']['resourceVersion'] == plan_data['pod_version'], 'Pod đổi sau cleanup Plan.')
    pvcs = json.loads(ops.kube(['-n', namespace, 'get', 'pvc', '-o', 'json']))['items']
    require(len(pvcs) == 1 and pvcs[0]['metadata']['uid'] == snapshot['pvc_uid'], 'Có PVC ngoài bài thử.')
    write_new(folder / 'cleanup-started.json', {'run_id': run_id, 'volume_id': snapshot['volume_id']})
    ops.delete_uid('pods', 'probe', plan_data['pod_uid'], namespace)
    ops.wait(['-n', namespace, '--for=delete', 'pod/probe'], 180)
    deadline = time.monotonic() + 360
    while True:
        current, volume = read_cleanup_snapshot(ops, run_id)
        require(all(current[k] == snapshot[k] for k in ('namespace_uid', 'pvc_uid', 'pv_uid', 'pv_name', 'volume_id')), 'Danh tính đổi trong lúc detach.')
        if not volume.get('Attachments') and volume.get('State') == 'available': break
        require(time.monotonic() < deadline, 'EBS chưa detach; dừng, không xóa.')
        time.sleep(5)
    pods = json.loads(ops.kube(['-n', namespace, 'get', 'pods', '-o', 'json']))['items']
    require(not pods, 'Có Pod mới trong namespace; dừng trước khi xóa PVC.')
    ops.delete_uid('persistentvolumeclaims', 'data', snapshot['pvc_uid'], namespace)
    ops.wait(['-n', namespace, '--for=delete', 'pvc/data'], 180)
    pv = ops.get('pv', snapshot['pv_name'])
    require(pv['metadata']['uid'] == snapshot['pv_uid'] and pv['spec']['claimRef']['uid'] == snapshot['pvc_uid'] and pv['spec']['csi']['volumeHandle'] == snapshot['volume_id'] and pv['spec']['persistentVolumeReclaimPolicy'] == 'Retain', 'PV đổi trước khi xóa.')
    ops.delete_uid('persistentvolumes', snapshot['pv_name'], snapshot['pv_uid'])
    ops.wait(['--for=delete', 'pv/' + snapshot['pv_name']], 180)
    volumes = ops.aws(['ec2', 'describe-volumes', '--volume-ids', snapshot['volume_id']]).get('Volumes', [])
    require(len(volumes) == 1 and volumes[0].get('VolumeId') == snapshot['volume_id'] and volumes[0].get('State') == 'available' and not volumes[0].get('Attachments'), 'EBS không available trước khi xóa.')
    # Kiểm lại tag và thuộc tính với cùng PVC/PV đã đọc trước các mutation.
    ns = ops.get('namespace', namespace)
    old_pvc = {'metadata': {'namespace': namespace, 'name': 'data', 'uid': snapshot['pvc_uid'], 'resourceVersion': snapshot['pvc_resource_version'], 'labels': {'nt548.dev/ebs-smoke-id': run_id}}, 'spec': {'volumeName': snapshot['pv_name'], 'storageClassName': contract.CLASS}, 'status': {'phase': 'Bound'}}
    current = contract.cleanup_snapshot(run_id, ns, old_pvc, pv, volumes[0], contract.ACCOUNT)
    require(current['volume_id'] == snapshot['volume_id'] and current['pv_uid'] == snapshot['pv_uid'], 'EBS/PV không khớp receipt.')
    ops.aws(['ec2', 'delete-volume', '--volume-id', snapshot['volume_id']])
    write_new(folder / 'cleanup-result.json', {'status': 'DELETE_REQUESTED', 'volume_id': snapshot['volume_id'], 'namespace_retained': True})
    return {'status': 'DELETE_REQUESTED', 'volume_id': snapshot['volume_id'], 'namespace_retained': True, 'aws_deletion_verified': False}


def cleanup_verify(ops, run_id, folder):
    receipt = json.loads((folder / 'cleanup-result.json').read_text(encoding='utf-8'))
    plan_data = json.loads((folder / 'cleanup-plan.json').read_text(encoding='utf-8'))
    snapshot = plan_data['snapshot']
    require(receipt.get('status') == 'DELETE_REQUESTED' and receipt.get('volume_id') == snapshot['volume_id'] and plan_data.get('run_id') == run_id, 'Receipt cleanup không khớp.')
    require(ops.aws(['sts', 'get-caller-identity']).get('Account') == contract.ACCOUNT, 'Sai account AWS.')
    identity(ops)
    namespace = contract.validate_run_id(run_id)
    require(ops.get('pod', 'probe', namespace, optional=True) is None and ops.get('pvc', 'data', namespace, optional=True) is None and ops.get('pv', snapshot['pv_name'], optional=True) is None, 'Pod/PVC/PV vẫn còn.')
    volumes = ops.aws(['ec2', 'describe-volumes', '--filters', 'Name=volume-id,Values=' + snapshot['volume_id']]).get('Volumes', [])
    require(not volumes, 'EBS vẫn còn hoặc chưa hoàn tất xóa.')
    write_new(folder / 'cleanup-verified.json', {'status': 'CLEANUP_VERIFIED', 'volume_id': snapshot['volume_id']})
    return {'status': 'CLEANUP_VERIFIED', 'volume_id': snapshot['volume_id'], 'namespace_retained': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', required=True, choices=('plan', 'apply', 'cleanup-plan', 'cleanup', 'cleanup-verify'))
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--artifact-dir', required=True, type=Path)
    parser.add_argument('--control-ip', required=True)
    parser.add_argument('--known-hosts', required=True, type=Path)
    parser.add_argument('--aws-cli', required=True)
    parser.add_argument('--aws-profile', default='nt548-new')
    parser.add_argument('--expected-plan-sha')
    args = parser.parse_args()
    try:
        os.umask(0o077)
        folder = args.artifact_dir
        require(folder.is_absolute() and not folder.is_symlink() and folder.resolve().is_relative_to(Path.home().resolve()) and not folder.resolve().is_relative_to(ROOT.resolve()), 'Artifact phải trong Linux home ngoài Git.')
        require(folder.name == contract.validate_run_id(args.run_id), 'Tên artifact dir phải khớp run ID.')
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(folder.stat().st_uid == os.getuid() and folder.stat().st_mode & 0o777 == 0o700, 'Artifact dir phải thuộc user và mode 0700.')
        ops = Transport(args.control_ip, args.known_hosts, args.aws_cli, args.aws_profile)
        fn = {'plan': plan, 'apply': create_test, 'cleanup-plan': cleanup_plan, 'cleanup': cleanup, 'cleanup-verify': cleanup_verify}[args.action]
        result = fn(ops, args.run_id, folder, args.expected_plan_sha) if args.action in ('apply', 'cleanup') else fn(ops, args.run_id, folder)
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'ERROR', 'message': str(error), 'retry_without_reconciliation': False}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
