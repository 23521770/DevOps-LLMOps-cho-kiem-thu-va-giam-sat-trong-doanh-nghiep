"""Contract thuần cho bài thử PVC/EBS; không gọi Kubernetes hoặc AWS."""
import hashlib
import json
import re

REGION = 'ap-southeast-2'
ACCOUNT = '685623625363'
WORKERS = {'worker-1': 'i-0f630ba5acc68e7eb', 'worker-2': 'i-05be7af33f95cede7'}
WORKER_IPS = {'worker-1': '10.50.0.142', 'worker-2': '10.50.0.15'}
CLASS = 'nt548-ebs-gp3-retain'
PREFIX = 'nt548-ebs-smoke-'
PROBE_IMAGE = 'docker.io/library/busybox:1.37.0@sha256:bdf57e528e45e4433820e045b29b4597825a1c9e38353532d90a01445013f82e'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def validate_run_id(run_id):
    require(isinstance(run_id, str) and re.fullmatch(r'[a-f0-9]{12}', run_id) is not None, 'Run ID phải là 12 chữ hex thường.')
    return PREFIX + run_id


def manifests(run_id):
    """Mô tả namespace/PVC/Pod thử; không gửi tài nguyên đến API."""
    namespace = validate_run_id(run_id)
    labels = {'nt548.dev/ebs-smoke-id': run_id}
    ns = {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': namespace, 'labels': labels}}
    pvc = {'apiVersion': 'v1', 'kind': 'PersistentVolumeClaim',
           'metadata': {'name': 'data', 'namespace': namespace, 'labels': labels},
           'spec': {'storageClassName': CLASS, 'accessModes': ['ReadWriteOnce'], 'resources': {'requests': {'storage': '1Gi'}}}}
    pod = {'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'probe', 'namespace': namespace, 'labels': labels},
           'spec': {'automountServiceAccountToken': False, 'restartPolicy': 'Never', 'nodeSelector': {'kubernetes.io/hostname': 'worker-1'},
                    'securityContext': {'runAsUser': 1000, 'runAsGroup': 1000, 'fsGroup': 1000, 'seccompProfile': {'type': 'RuntimeDefault'}},
                    'containers': [{'name': 'probe', 'image': PROBE_IMAGE, 'command': ['sh', '-c', 'sleep 3600'],
                                    'resources': {'requests': {'cpu': '10m', 'memory': '16Mi'}, 'limits': {'cpu': '100m', 'memory': '64Mi'}},
                                    'securityContext': {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}},
                                    'volumeMounts': [{'name': 'data', 'mountPath': '/data'}]}],
                    'volumes': [{'name': 'data', 'persistentVolumeClaim': {'claimName': 'data'}}]}}
    return [ns, pvc, pod]


def validate_prerequisites(nodes, storage, csi_app, ec2_workers, account):
    require(account == ACCOUNT, 'Sai account AWS.')
    require({x['metadata']['name'] for x in nodes} == {'control-plane', *WORKERS}, 'Sai topology node.')
    require(all(any(c.get('type') == 'Ready' and c.get('status') == 'True' for c in x.get('status', {}).get('conditions', [])) for x in nodes), 'Node chưa Ready.')
    require(set(ec2_workers) == set(WORKERS), 'Thiếu EC2 worker.')
    for node in nodes:
        name = node['metadata']['name']
        if name in WORKERS:
            ids = [x.get('address') for x in node.get('status', {}).get('addresses', []) if x.get('type') == 'InternalIP']
            instance = ec2_workers[name]
            require(ids == [WORKER_IPS[name]] and instance.get('InstanceId') == WORKERS[name] and instance.get('PrivateIpAddress') == WORKER_IPS[name] and instance.get('Placement', {}).get('AvailabilityZone') == 'ap-southeast-2a' and instance.get('State', {}).get('Name') == 'running', 'Worker/EC2/private IP/AZ không khớp.')
            provider = node.get('spec', {}).get('providerID')
            require(not provider or provider == f'aws:///ap-southeast-2a/{WORKERS[name]}', 'Worker/providerID không khớp EC2 dự kiến.')
    require(isinstance(storage, dict), 'Chưa có StorageClass EBS CSI; cần Sync và Verify CSI trước.')
    require(isinstance(csi_app, dict), 'Chưa có Argo Application CSI.')
    require(storage['metadata']['name'] == CLASS and storage.get('provisioner') == 'ebs.csi.aws.com' and storage.get('reclaimPolicy') == 'Retain' and storage.get('volumeBindingMode') == 'WaitForFirstConsumer' and storage.get('parameters', {}).get('type') == 'gp3' and storage.get('parameters', {}).get('encrypted') == 'true', 'StorageClass không khớp.')
    status = csi_app.get('status', {})
    require(csi_app['metadata']['name'] == 'platform-ebs-csi' and not csi_app.get('operation') and status.get('sync', {}).get('status') == 'Synced' and status.get('health', {}).get('status') == 'Healthy', 'Argo CSI chưa Synced/Healthy.')


def cleanup_snapshot(run_id, namespace, pvc, pv, volume, account):
    """Chỉ tạo metadata cho Plan cleanup; không xóa hay in thông tin bí mật."""
    expected = validate_run_id(run_id)
    require(account == ACCOUNT, 'Sai account.')
    for obj, kind in ((namespace, 'Namespace'), (pvc, 'PVC')):
        meta = obj.get('metadata', {})
        require(meta.get('labels', {}).get('nt548.dev/ebs-smoke-id') == run_id and bool(meta.get('uid')) and bool(meta.get('resourceVersion')) and not meta.get('deletionTimestamp'), kind + ' sai owner hoặc đang xóa.')
    require(namespace['metadata']['name'] == expected and pvc['metadata']['namespace'] == expected and pvc['metadata']['name'] == 'data', 'Sai namespace/PVC.')
    require(pvc.get('spec', {}).get('storageClassName') == CLASS and pvc.get('status', {}).get('phase') == 'Bound', 'PVC không Bound/StorageClass sai.')
    meta, spec = pv.get('metadata', {}), pv.get('spec', {})
    claim = spec.get('claimRef', {})
    require(meta.get('name') == pvc['spec'].get('volumeName') and bool(meta.get('uid')) and bool(meta.get('resourceVersion')), 'PVC/PV không khớp.')
    require(claim.get('uid') == pvc['metadata']['uid'] and claim.get('name') == 'data' and claim.get('namespace') == expected, 'ClaimRef PV không khớp UID.')
    require(spec.get('storageClassName') == CLASS and spec.get('persistentVolumeReclaimPolicy') == 'Retain' and spec.get('csi', {}).get('driver') == 'ebs.csi.aws.com', 'PV không phải EBS CSI Retain.')
    vol_id = spec.get('csi', {}).get('volumeHandle')
    require(isinstance(vol_id, str) and re.fullmatch(r'vol-[0-9a-f]{8,17}', vol_id) is not None and volume.get('VolumeId') == vol_id, 'Volume ID không khớp PV.')
    raw_tags = volume.get('Tags', [])
    tags = {x['Key']: x['Value'] for x in raw_tags}
    require(len(tags) == len(raw_tags), 'EBS có tag trùng key.')
    require(tags.get('ebs.csi.aws.com/cluster') == 'true' and tags.get('Project') == 'nt548-llmops' and tags.get('CSIVolumeName') == meta['name'], 'EBS thiếu tag cụm hoặc tên PV không khớp.')
    require(volume.get('Size') == 1 and volume.get('VolumeType') == 'gp3' and volume.get('Encrypted') is True and volume.get('AvailabilityZone') == 'ap-southeast-2a', 'Đặc điểm EBS khác ổ thử 1 GiB.')
    require(all(x.get('InstanceId') in WORKERS.values() for x in volume.get('Attachments', [])), 'Volume đang gắn máy ngoài worker.')
    return {'run_id': run_id, 'namespace': expected, 'namespace_uid': namespace['metadata']['uid'],
            'namespace_resource_version': namespace['metadata']['resourceVersion'], 'pvc_uid': pvc['metadata']['uid'],
            'pvc_resource_version': pvc['metadata']['resourceVersion'], 'pv_name': meta['name'], 'pv_uid': meta['uid'],
            'pv_resource_version': meta['resourceVersion'], 'volume_id': vol_id, 'region': REGION,
            'attachments': sorted(x.get('InstanceId') for x in volume.get('Attachments', []))}


def validate_cleanup_execution(reviewed, current, volume):
    """Kiểm snapshot khi Pod đã dừng, PVC còn Bound và volume đã detach."""
    require(reviewed == current, 'Snapshot cleanup đổi sau Plan; đối soát và Plan lại.')
    require(not current.get('attachments') and volume.get('State') == 'available' and not volume.get('Attachments'), 'Volume chưa detach và available.')
    return current['volume_id']
