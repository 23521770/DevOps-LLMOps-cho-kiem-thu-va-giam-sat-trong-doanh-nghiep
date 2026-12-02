#!/usr/bin/env python3
"""Kiểm role EC2 và quyền đọc/đăng nhập ECR từ agent; không push hay in credential."""
import json
import os
import sys

ACCOUNT = '685623625363'
REGION = 'ap-southeast-2'
REPOSITORY = 'nt548-g5-rag-api'
ROLE_PREFIX = f'arn:aws:sts::{ACCOUNT}:assumed-role/nt548-g5-ci-ecr-push/'
ENDPOINT = f'https://{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com'
REPOSITORY_URI = f'{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{REPOSITORY}'


def verify(session):
    credential = session.get_credentials()
    if credential is None or credential.method != 'iam-role':
        raise ValueError('Cần credential tạm từ EC2 instance profile.')
    identity = session.client('sts', region_name=REGION).get_caller_identity()
    if identity.get('Account') != ACCOUNT or not identity.get('Arn', '').startswith(ROLE_PREFIX):
        raise ValueError('Danh tính không đúng CI role Sydney.')
    ecr = session.client('ecr', region_name=REGION)
    repositories = ecr.describe_repositories(
        registryId=ACCOUNT, repositoryNames=[REPOSITORY]).get('repositories') or []
    if (len(repositories) != 1 or repositories[0].get('registryId') != ACCOUNT
            or repositories[0].get('repositoryName') != REPOSITORY
            or repositories[0].get('repositoryUri') != REPOSITORY_URI
            or repositories[0].get('imageTagMutability') != 'IMMUTABLE'):
        raise ValueError('Repository sai hoặc chưa immutable; dừng trước đăng nhập ECR.')
    images = ecr.describe_images(repositoryName=REPOSITORY, maxResults=1)
    authorization = ecr.get_authorization_token(registryIds=[ACCOUNT])
    records = authorization.get('authorizationData') or []
    if len(records) != 1 or records[0].get('proxyEndpoint') != ENDPOINT or not records[0].get('authorizationToken'):
        raise ValueError('Không nhận được đăng nhập ECR đúng registry.')
    return {'status': 'AGENT_ECR_READ_AUTH_OK', 'account': ACCOUNT, 'role': 'nt548-g5-ci-ecr-push',
            'repository': REPOSITORY, 'images_returned': len(images.get('imageDetails', [])),
            'repository_immutability_verified': True,
            'push_tested': False}


def main():
    # Chỉ nhận IMDS; tránh vô tình dùng profile/credentials/endpoint ngoài phạm vi.
    forbidden = ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN', 'AWS_PROFILE',
                 'AWS_WEB_IDENTITY_TOKEN_FILE', 'AWS_CONTAINER_CREDENTIALS_FULL_URI',
                 'AWS_CONTAINER_CREDENTIALS_RELATIVE_URI', 'AWS_EC2_METADATA_DISABLED')
    if any(os.environ.get(k) for k in forbidden) or any(
            value for key, value in os.environ.items() if key.startswith('AWS_ENDPOINT_URL')):
        raise ValueError('Bỏ AWS credential/profile/endpoint override trước khi kiểm role EC2.')
    os.environ['AWS_CONFIG_FILE'] = '/dev/null'
    os.environ['AWS_SHARED_CREDENTIALS_FILE'] = '/dev/null'
    import boto3
    print(json.dumps(verify(boto3.Session()), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Không in thông điệp SDK vì có thể chứa endpoint hoặc dữ liệu nhạy cảm.
        print(json.dumps({'status': 'AGENT_ECR_READ_AUTH_ERROR', 'error_type': type(error).__name__}), file=sys.stderr)
        sys.exit(1)
