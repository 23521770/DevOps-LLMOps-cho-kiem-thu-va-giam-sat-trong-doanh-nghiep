"""Hợp đồng nạp Secret giả cho RAG dev; không tạo Secret hoặc gọi provider."""
import base64
import copy
import json
import re

import manage_ebs_csi_bootstrap as common

NAMESPACE = 'rag-dev'
SECRET = 'rag-provider-credentials'
FIELD = 'AWS_BEARER_TOKEN_BEDROCK'
OPT_IN = 'secret.reloader.stakater.com/reload'
MARKER = 'reloader.stakater.com/last-reloaded-from'
FAKES = {'baseline': 'nt548-eso-smoke-not-a-real-credential', 'rotated': 'nt548-eso-smoke-rotated-not-a-real-credential'}
ENV = {'name': FIELD, 'valueFrom': {'secretKeyRef': {'name': SECRET, 'key': FIELD}}}
BASE_ENV = [{'name': 'USER', 'value': 'rag-api'}, {'name': 'TORCHINDUCTOR_CACHE_DIR', 'value': '/cache/torchinductor'}]
IGNORE = [{'group': 'apps', 'kind': 'Deployment', 'name': 'rag-api', 'namespace': NAMESPACE,
           'jsonPointers': ['/spec/template/metadata/annotations/reloader.stakater.com~1last-reloaded-from']}]
RELOADER = 'nt548-reloader-dev'
IMAGE = 'ghcr.io/stakater/reloader@sha256:790c567fb89e65022f26da2591497c6ead74ba439ec1022a1d64e3bba45bca55'


def patch():
    return {'apiVersion': 'apps/v1', 'kind': 'Deployment', 'metadata': {'name': 'rag-api', 'annotations': {OPT_IN: SECRET}},
            'spec': {'template': {'spec': {'containers': [{'name': 'rag-api', 'env': copy.deepcopy(BASE_ENV + [ENV])}]}}}}


def apply_patch(deployment):
    result = copy.deepcopy(deployment)
    result['metadata'].setdefault('annotations', {})[OPT_IN] = SECRET
    result['spec']['template']['spec']['containers'][0]['env'].append(copy.deepcopy(ENV))
    return result


def connected(deployment):
    value = deployment['spec']['template']['spec']['containers'][0].get('env')
    annotations = deployment['metadata'].get('annotations', {})
    common.require(not any('reloader.stakater.com/' in key and key != OPT_IN for key in annotations), 'Deployment có opt-in Reloader ngoài Secret đã duyệt.')
    annotation = annotations.get(OPT_IN)
    if annotation is None and value == BASE_ENV:
        common.require(MARKER not in deployment['spec']['template'].get('metadata', {}).get('annotations', {}), 'RAG chưa nối Secret nhưng đã có marker reload.')
        return False
    common.require(annotation == SECRET and value == BASE_ENV + [ENV], 'Secret ref/opt-in RAG không đúng hoặc chuyển đổi dở dang.')
    return True


def strip_marker(spec):
    result = copy.deepcopy(spec)
    meta = result['template']['metadata']; annotations = meta.get('annotations', {})
    if MARKER in annotations:
        raw = annotations[MARKER]
        common.require(isinstance(raw, str) and 0 < len(raw) <= 2048, 'Marker Reloader sai kích thước.')
        value = json.loads(raw)
        common.require(set(value) == {'type', 'name', 'namespace', 'hash', 'containerRefs', 'observedAt'} and
            value['type'] == 'SECRET' and value['name'] == SECRET and value['namespace'] == NAMESPACE and
            value['containerRefs'] == ['rag-api'] and type(value['observedAt']) is int and value['observedAt'] > 0 and
            re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}', value['hash'] or ''), 'Marker Reloader không thuộc Secret/container dev.')
        # Không log marker/hash credential; chỉ bỏ duy nhất field đã được Argo ignore.
        annotations.pop(MARKER)
    if not annotations: meta.pop('annotations', None)
    return result


def prerequisite(run, *, metadata_only=False):
    def get(kind, name, namespace=NAMESPACE):
        return json.loads(run(['-n', namespace, 'get', kind, name, '-o', 'json']))
    def healthy(obj):
        return any(x.get('type') == 'Ready' and x.get('status') == 'True' for x in obj.get('status', {}).get('conditions', []))
    tracking = get('configmap', 'argocd-cm', 'argocd').get('data', {}).get('application.resourceTrackingMethod')
    common.require(tracking in (None, 'annotation', 'annotation+label'), 'Tracking mode Argo không hỗ trợ Secret kế thừa annotation an toàn.')
    external = get('externalsecret.external-secrets.io', SECRET)
    store = get('secretstore.external-secrets.io', 'rag-aws-secrets-manager')
    for obj, kind, name in ((external, 'ExternalSecret', SECRET), (store, 'SecretStore', 'rag-aws-secrets-manager')):
        meta = obj['metadata']
        common.require(meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == f'platform-rag-dev-secrets:external-secrets.io/{kind}:{NAMESPACE}/{name}' and
            not meta.get('deletionTimestamp') and not meta.get('ownerReferences') and healthy(obj), 'ESO binding sai owner hoặc chưa Ready.')
    expected = {'refreshInterval': '5m', 'secretStoreRef': {'kind': 'SecretStore', 'name': 'rag-aws-secrets-manager'},
                'target': {'name': SECRET, 'creationPolicy': 'Owner', 'deletionPolicy': 'Retain'},
                'data': [{'secretKey': FIELD, 'remoteRef': {'key': 'nt548/rag/dev/provider', 'property': FIELD}}]}
    # ESO/API có thể điền default remoteRef; không chấp nhận đổi đường/key nguồn.
    spec = copy.deepcopy(external['spec'])
    for row in spec.get('data', []):
        for key, value in {'conversionStrategy': 'Default', 'decodingStrategy': 'None', 'metadataPolicy': 'None'}.items():
            if key in row.get('remoteRef', {}):
                common.require(row['remoteRef'][key] == value, 'ESO remoteRef có biến đổi chưa review.'); row['remoteRef'].pop(key)
    for key, value in {'refreshPolicy': 'Periodic'}.items():
        if key in spec:
            common.require(spec[key] == value, 'ESO refresh policy khác dự kiến.'); spec.pop(key)
    common.require(spec == expected, 'ESO source/target khác hợp đồng fake dev.')
    aws = store['spec'].get('provider', {}).get('aws', {})
    common.require(aws.get('service') == 'SecretsManager' and aws.get('region') == 'ap-southeast-2' and
        aws.get('auth') == {'secretRef': {'accessKeyIDSecretRef': {'name': 'eso-aws-dev-reader', 'key': 'access-key-id'}, 'secretAccessKeySecretRef': {'name': 'eso-aws-dev-reader', 'key': 'secret-access-key'}}}, 'Store sai region/identity.')
    if metadata_only:
        # Chỉ trả metadata/type/tên key: không đưa data Secret vào stdout hay tiến trình điều phối.
        meta = json.loads(run(['-n', NAMESPACE, 'get', 'secret', SECRET, '-o', 'jsonpath={.metadata}']))
        secret_type = run(['-n', NAMESPACE, 'get', 'secret', SECRET, '-o', 'jsonpath={.type}']).strip()
        immutable = run(['-n', NAMESPACE, 'get', 'secret', SECRET, '-o', 'jsonpath={.immutable}']).strip()
        # Ghép delimiter để source nhúng Ansible không bị Jinja hiểu thành biểu thức.
        left, right = '{' * 2, '}' * 2
        template = 'go-template=' + left + 'range $k,$v := .data' + right + left + '$k' + right + left + '"\\n"' + right + left + 'end' + right
        names = run(['-n', NAMESPACE, 'get', 'secret', SECRET, '-o', template]).splitlines()
        common.require(immutable in ('', 'false') and names == [FIELD], 'Secret immutable hoặc key ngoài allowlist.')
    else:
        secret = get('secret', SECRET); meta = secret['metadata']
        secret_type = secret.get('type')
    parents = meta.get('ownerReferences', [])
    # ESO sao chép annotation của ExternalSecret; token này không trỏ tới identity Secret.
    inherited_tracking = f'platform-rag-dev-secrets:external-secrets.io/ExternalSecret:{NAMESPACE}/{SECRET}'
    common.require(meta.get('namespace') == NAMESPACE and secret_type == 'Opaque' and (metadata_only or not secret.get('immutable')) and
        not meta.get('deletionTimestamp') and len(parents) == 1 and parents[0].get('apiVersion') == 'external-secrets.io/v1' and
        parents[0].get('kind') == 'ExternalSecret' and parents[0].get('name') == SECRET and parents[0].get('uid') == external['metadata']['uid'] and
        parents[0].get('controller') is True and meta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') in (None, inherited_tracking), 'Secret không thuộc ESO dev; không takeover.')
    # Đọc và so sánh kín trong tiến trình; không trả data hoặc giá trị vào bundle/log.
    generation = None
    if not metadata_only:
        data = secret.get('data', {}); common.require(set(data) == {FIELD}, 'Secret có key ngoài allowlist.')
        value = base64.b64decode(data[FIELD], validate=True)
        generation = next((name for name, fake in FAKES.items() if value == fake.encode()), None)
        common.require(generation is not None, 'Secret không phải fixture giả đã biết; dừng trước khi nạp vào RAG.')
    deployment = get('deployment.apps', RELOADER); dmeta = deployment['metadata']; pod = deployment['spec']['template']['spec']
    common.require(dmeta.get('annotations', {}).get('argocd.argoproj.io/tracking-id') == f'platform-reloader-dev:apps/Deployment:{NAMESPACE}/{RELOADER}' and
        deployment.get('status', {}).get('observedGeneration', 0) >= dmeta['generation'] and
        deployment.get('status', {}).get('readyReplicas') == deployment.get('status', {}).get('updatedReplicas') == 1 and
        pod.get('serviceAccountName') == RELOADER and len(pod.get('containers', [])) == 1 and pod['containers'][0].get('image') == IMAGE and
        pod['containers'][0].get('args') == ['--log-format=json', '--log-level=info', '--resources-to-ignore=configmaps', '--ignored-workload-types=jobs,cronjobs', '--reload-strategy=annotations'], 'Reloader chưa Ready hoặc sai source/image/flags.')
    result = {'secret_uid': meta['uid'], 'secret_version': meta['resourceVersion'], 'external_secret_uid': external['metadata']['uid'],
              'reloader_uid': dmeta['uid'], 'secret_data_compared_in_memory': not metadata_only, 'secret_value_logged': False}
    if metadata_only:
        result['credential_value_verified'] = False
    else:
        result['fixture_generation'] = generation
    return result
