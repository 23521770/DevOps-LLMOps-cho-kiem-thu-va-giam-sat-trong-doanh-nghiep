"""Thử guard nguồn giả bằng AWS fixture; không gọi cloud."""
import importlib.util
import json
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('smoke_secret', Path(__file__).resolve().parents[1] / 'scripts/smoke_secret_value.py')
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)
ARN = f'arn:aws:secretsmanager:{smoke.REGION}:{smoke.ACCOUNT}:secret:{smoke.NAME}-fixture'


class FakeAws:
    def __init__(self):
        self.account = smoke.ACCOUNT
        self.versions = []
        self.value = None
        self.calls = []

    def call(self, service, operation, *args):
        self.calls.append((service, operation, args))
        if (service, operation) == ('sts', 'get-caller-identity'):
            return {'Account': self.account}
        if operation == 'describe-secret':
            return {'ARN': ARN, 'Name': smoke.NAME}
        if operation == 'list-secret-version-ids':
            return {'Versions': self.versions}
        if operation == 'put-secret-value':
            version = args[args.index('--client-request-token') + 1]
            self.value = args[args.index('--secret-string') + 1]
            self.versions = [{'VersionId': version, 'VersionStages': ['AWSCURRENT']}]
            return {'ARN': ARN, 'VersionId': version}
        if operation == 'get-secret-value':
            return {'VersionId': args[args.index('--version-id') + 1], 'SecretString': self.value}
        raise AssertionError(operation)


class SmokeTests(unittest.TestCase):
    def test_plan_apply_verify_and_no_replay(self):
        aws = FakeAws()
        plan = smoke.plan(aws, 'a' * 64)
        self.assertFalse(plan['changed'])
        self.assertFalse(any(x[1] == 'put-secret-value' for x in aws.calls))
        applied = smoke.apply(aws, 'a' * 64, plan['plan_sha256'])
        self.assertEqual(json.loads(aws.value), {smoke.FIELD: smoke.FAKE})
        self.assertEqual(smoke.verify(aws, applied['version_id'], 'a' * 64)['status'], 'FAKE_VERSION_VERIFIED')
        with self.assertRaises(ValueError): smoke.apply(aws, 'a' * 64, plan['plan_sha256'])

    def test_wrong_account_changed_source_or_existing_version_blocks_write(self):
        for scenario in ('account', 'source', 'existing'):
            aws = FakeAws()
            plan = smoke.plan(aws, 'a' * 64)
            if scenario == 'account': aws.account = '000000000000'
            if scenario == 'existing': aws.versions = [{'VersionId': 'already-exists'}]
            with self.subTest(scenario=scenario), self.assertRaises(ValueError):
                smoke.apply(aws, 'b' * 64 if scenario == 'source' else 'a' * 64, plan['plan_sha256'])
            self.assertFalse(any(x[1] == 'put-secret-value' for x in aws.calls))

    def test_verify_rejects_wrong_current_and_value(self):
        aws = FakeAws()
        p = smoke.plan(aws, 'a' * 64)
        version = smoke.apply(aws, 'a' * 64, p['plan_sha256'])['version_id']
        aws.versions[0]['VersionStages'] = ['AWSPREVIOUS']
        with self.assertRaises(ValueError): smoke.verify(aws, version, 'a' * 64)
        aws.versions[0]['VersionStages'] = ['AWSCURRENT']
        aws.value = json.dumps({smoke.FIELD: 'different'})
        with self.assertRaises(ValueError): smoke.verify(aws, version, 'a' * 64)

    def test_verify_wrong_version_never_reads_value(self):
        aws = FakeAws()
        with self.assertRaises(ValueError): smoke.verify(aws, 'f' * 64, 'a' * 64)
        self.assertFalse(any(x[1] == 'get-secret-value' for x in aws.calls))


if __name__ == '__main__':
    unittest.main()
