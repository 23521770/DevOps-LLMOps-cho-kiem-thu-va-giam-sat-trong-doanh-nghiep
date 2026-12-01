"""Fixture xác minh provenance role/ECR; không gọi AWS thật."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock

path = Path(__file__).resolve().parents[1] / 'scripts' / 'verify-ecr-identity.py'
spec = importlib.util.spec_from_file_location('verify_ecr_identity', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.sts = Mock()
        self.sts.get_caller_identity.return_value = {
            'Account': module.ACCOUNT, 'Arn': module.ROLE_PREFIX + 'fixture-instance'}
        self.ecr = Mock()
        self.ecr.describe_images.return_value = {'imageDetails': [{}]}
        self.ecr.get_authorization_token.return_value = {'authorizationData': [
            {'authorizationToken': 'fixture-only', 'proxyEndpoint': module.ENDPOINT}]}
        self.session = Mock()
        self.session.get_credentials.return_value.method = 'iam-role'
        self.session.client.side_effect = lambda name, **kwargs: self.sts if name == 'sts' else self.ecr

    def test_success_never_returns_token_or_pushes(self):
        result = module.verify(self.session)
        self.assertEqual(result['status'], 'AGENT_ECR_READ_AUTH_OK')
        self.assertNotIn('fixture-only', str(result))
        self.assertFalse(result['push_tested'])
        self.ecr.describe_images.assert_called_once_with(repositoryName=module.REPOSITORY, maxResults=1)
        self.ecr.get_authorization_token.assert_called_once_with(registryIds=[module.ACCOUNT])

    def test_rejects_non_instance_credentials(self):
        self.session.get_credentials.return_value.method = 'env'
        with self.assertRaises(ValueError): module.verify(self.session)
        self.sts.get_caller_identity.assert_not_called()

    def test_rejects_wrong_role_before_ecr(self):
        self.sts.get_caller_identity.return_value['Arn'] = 'arn:aws:sts::wrong:assumed-role/admin/fixture'
        with self.assertRaises(ValueError): module.verify(self.session)
        self.ecr.describe_images.assert_not_called()

    def test_rejects_wrong_endpoint_or_missing_token(self):
        for record in ({'authorizationToken': 'fixture-only', 'proxyEndpoint': 'https://wrong'},
                       {'proxyEndpoint': module.ENDPOINT}):
            with self.subTest(record=record):
                self.ecr.get_authorization_token.return_value = {'authorizationData': [record]}
                with self.assertRaises(ValueError): module.verify(self.session)


if __name__ == '__main__':
    unittest.main()
