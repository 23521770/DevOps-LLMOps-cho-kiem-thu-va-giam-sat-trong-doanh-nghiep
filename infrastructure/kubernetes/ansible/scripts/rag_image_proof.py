"""Đối chiếu image index, platform manifest và config bằng hash OCI."""
import hashlib
import json

INDEX = 'sha256:e938ea6d1d11168741c679ba067d24048bcd03ec95c933b55994704f7640f5d5'
CHILD = 'sha256:c79130d4752ce794b2efaefac02ddc4019ebb8efa2dc84dee543f698022689bb'
CONFIG = 'sha256:f356a197f8a9d4351958db3777dbcf134ab8181718a8be1013f34fc8136c4cc6'
REPOSITORY = '685623625363.dkr.ecr.ap-southeast-2.amazonaws.com/nt548-g5-rag-api'


def verify(proof):
    if not isinstance(proof, dict) or set(proof) != {'schema_version', 'index_manifest', 'child_manifest'} or type(proof['schema_version']) is not int or proof['schema_version'] != 1:
        raise ValueError('OCI proof sai schema.')
    raw_index, raw_child = proof['index_manifest'], proof['child_manifest']
    if not isinstance(raw_index, str) or not isinstance(raw_child, str):
        raise ValueError('OCI manifest không phải text.')
    for raw, expected in ((raw_index, INDEX), (raw_child, CHILD)):
        if 'sha256:' + hashlib.sha256(raw.encode('utf-8')).hexdigest() != expected:
            raise ValueError('Hash OCI manifest không khớp digest đã pin.')
    index, child = json.loads(raw_index), json.loads(raw_child)
    candidates = [x for x in index.get('manifests', []) if x.get('platform', {}).get('os') == 'linux' and x.get('platform', {}).get('architecture') == 'amd64']
    if len(candidates) != 1 or candidates[0].get('digest') != CHILD or child.get('config', {}).get('digest') != CONFIG:
        raise ValueError('OCI index, platform hoặc config không khớp.')
    return True
