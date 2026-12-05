"""Fixture publish/reconcile frontend; không gọi AWS hay chạy Skopeo thật."""
import base64
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / 'publish-frontend-ecr.py'
SPEC = importlib.util.spec_from_file_location('frontend_publish', SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


@unittest.skipUnless(os.name == 'posix' and os.geteuid() != 0, 'Cần Linux user thường.')
class PublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nt548-publish-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'publish.json'
        self.manifest = '{"schemaVersion":2,"fixture":true}'
        self.expected = 'sha256:' + hashlib.sha256(self.manifest.encode()).hexdigest()
        self.binding = {'repository': MODULE.PLAN.URI, 'tag': 'frontend-' + 'a' * 12,
                        'source': {'candidate_commit': 'a' * 40, 'local_main_commit': 'b' * 40},
                        'artifact': {'report_sha256': 'c' * 64},
                        'oci': {'oci_manifest_digest': self.expected, 'oci_archive_sha256': 'd' * 64}}
        self.inputs = {'repo': str(self.root / 'repo'), 'run_dir': str(self.root / 'run'),
                       'oci_dir': str(self.root / 'oci'), 'candidate': 'a' * 40, 'main': 'b' * 40}
        self.tag = None
        self.ecr = mock.Mock()
        self.ecr.describe_images.side_effect = lambda **kwargs: {
            'imageDetails': [{'imageDigest': self.tag}] if self.tag else []}
        self.ecr.batch_get_image.return_value = {'images': [{
            'registryId': MODULE.PLAN.ACCOUNT, 'repositoryName': MODULE.PLAN.REPOSITORY,
            'imageId': {'imageDigest': self.expected}, 'imageManifest': self.manifest,
            'imageManifestMediaType': MODULE.OCI.OCI_MANIFEST}]}
        self.token = base64.b64encode(b'AWS:fixture-only').decode()
        self.ecr.get_authorization_token.return_value = {'authorizationData': [{
            'proxyEndpoint': 'https://' + MODULE.PLAN.URI.split('/')[0],
            'authorizationToken': self.token}]}
        self.session = mock.Mock()
        self.session.client.return_value = self.ecr
        self.observer_patch = mock.patch.object(MODULE, 'observe', side_effect=lambda *args: (
            copy.deepcopy(self.binding), self.tag, Path('/usr/bin/skopeo')))
        self.observe = self.observer_patch.start()
        self.addCleanup(self.observer_patch.stop)

    def plan(self):
        return MODULE.prepare(self.session, self.inputs, self.path)['plan_sha256']

    def test_plan_is_private_and_never_logs_in_or_copies(self):
        expected = self.plan()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(MODULE.read_receipt(self.path, expected)['state'], 'ready')
        self.ecr.get_authorization_token.assert_not_called()
        saved = self.path.read_bytes()
        with self.assertRaises(FileExistsError): self.plan()
        self.assertEqual(self.path.read_bytes(), saved)

    def test_apply_then_rerun_only_copies_once(self):
        expected = self.plan()
        def publish(*args): self.tag = self.expected
        with mock.patch.object(MODULE, 'copy_once', side_effect=publish) as send:
            result = MODULE.execute(self.session, self.path, expected, 'apply')
            self.assertEqual(result['registry_digest'], self.expected)
            self.assertFalse(result['deployed'])
            MODULE.execute(self.session, self.path, expected, 'apply')
            self.assertEqual(send.call_count, 1)
        self.ecr.batch_get_image.assert_called_with(
            registryId=MODULE.PLAN.ACCOUNT, repositoryName=MODULE.PLAN.REPOSITORY,
            imageIds=[{'imageDigest': self.expected}], acceptedMediaTypes=[MODULE.OCI.OCI_MANIFEST])

    def test_existing_digest_verifies_without_copy(self):
        self.tag = self.expected
        expected = self.plan()
        with mock.patch.object(MODULE, 'copy_once') as send:
            MODULE.execute(self.session, self.path, expected, 'apply')
            send.assert_not_called()

    def test_verify_is_read_only_when_tag_is_missing(self):
        expected = self.plan()
        with mock.patch.object(MODULE, 'copy_once') as send:
            with self.assertRaises(ValueError): MODULE.execute(self.session, self.path, expected, 'verify')
            send.assert_not_called()
        self.assertEqual(MODULE.read_receipt(self.path, expected)['state'], 'ready')

    def test_timeout_after_registry_commit_reconciles_without_second_copy(self):
        expected = self.plan()
        def uncertain(*args):
            self.tag = self.expected
            raise subprocess.TimeoutExpired('fixture-copy', 1)
        with mock.patch.object(MODULE, 'copy_once', side_effect=uncertain) as send:
            with self.assertRaises(subprocess.TimeoutExpired):
                MODULE.execute(self.session, self.path, expected, 'apply')
            self.assertEqual(MODULE.read_receipt(self.path, expected)['state'], 'needs_reconcile')
            MODULE.execute(self.session, self.path, expected, 'apply')
            self.assertEqual(send.call_count, 1)

    def test_failed_copy_with_absent_tag_does_not_blindly_retry(self):
        expected = self.plan()
        with mock.patch.object(MODULE, 'copy_once', side_effect=ValueError('fixture failure')) as send:
            for _ in range(2):
                with self.assertRaises(ValueError): MODULE.execute(self.session, self.path, expected, 'apply')
            self.assertEqual(send.call_count, 1)

    def test_changed_source_or_plan_hash_stops_before_copy(self):
        expected = self.plan()
        with mock.patch.object(MODULE, 'copy_once') as send:
            with self.assertRaises(ValueError): MODULE.execute(self.session, self.path, '0' * 64, 'apply')
            self.binding['artifact']['report_sha256'] = 'e' * 64
            with self.assertRaises(ValueError): MODULE.execute(self.session, self.path, expected, 'apply')
            send.assert_not_called()

    def test_old_plan_stops_before_copy(self):
        expected = self.plan()
        receipt = MODULE.read_receipt(self.path, expected)
        receipt['plan']['planned_at'] = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        receipt['plan_sha256'] = MODULE.digest(receipt['plan'])
        MODULE.write_receipt(self.path, receipt)
        with mock.patch.object(MODULE, 'copy_once') as send:
            with self.assertRaises(ValueError):
                MODULE.execute(self.session, self.path, receipt['plan_sha256'], 'apply')
            send.assert_not_called()

    def test_registry_manifest_must_match_exact_bytes(self):
        self.tag = self.expected
        expected = self.plan()
        self.ecr.batch_get_image.return_value['images'][0]['imageManifest'] = '{"tampered":true}'
        with self.assertRaises(ValueError): MODULE.execute(self.session, self.path, expected, 'verify')
        self.assertEqual(MODULE.read_receipt(self.path, expected)['state'], 'ready')

    def test_multiple_tags_for_same_digest_reconcile_without_copy(self):
        expected = self.plan()
        self.tag = self.expected
        receipt = MODULE.read_receipt(self.path, expected)
        receipt['state'] = 'needs_reconcile'
        MODULE.write_receipt(self.path, receipt)
        images = self.ecr.batch_get_image.return_value['images']
        images.append(copy.deepcopy(images[0]))
        for image, tag in zip(images, ('frontend-old', self.binding['tag'])):
            image['imageId']['imageTag'] = tag
        with mock.patch.object(MODULE, 'copy_once') as send:
            result = MODULE.execute(self.session, self.path, expected, 'verify')
            self.assertEqual(result['registry_digest'], self.expected)
            self.assertEqual(MODULE.read_receipt(self.path, expected)['state'], 'verified')
            send.assert_not_called()

    def test_every_record_for_digest_must_match_and_failures_are_rejected(self):
        self.tag = self.expected
        expected = self.plan()
        valid = copy.deepcopy(self.ecr.batch_get_image.return_value['images'][0])
        bad_records = []
        for field, value in (('registryId', '000000000000'), ('repositoryName', 'other'),
                             ('imageManifest', '{"tampered":true}'),
                             ('imageManifestMediaType', 'application/vnd.docker.distribution.manifest.v2+json'),
                             ('imageId', {'imageDigest': 'sha256:' + '0' * 64})):
            bad = copy.deepcopy(valid)
            bad[field] = value
            bad_records.append({'images': [valid, bad]})
        bad_records.extend(({'images': []}, {'images': [valid], 'failures': [{'failureCode': 'ImageNotFound'}]}))
        for response in bad_records:
            with self.subTest(response=response), mock.patch.object(MODULE, 'copy_once') as send:
                self.ecr.batch_get_image.return_value = response
                with self.assertRaises(ValueError):
                    MODULE.execute(self.session, self.path, expected, 'verify')
                send.assert_not_called()

    def test_token_is_private_not_in_args_and_removed_on_success_or_failure(self):
        for code in (0, 1, 'timeout'):
            paths = []
            def run(args, **kwargs):
                self.assertIn('--preserve-digests', args)
                self.assertNotIn(self.token, ' '.join(args))
                self.assertFalse(any(k.startswith('AWS_') for k in kwargs['env']))
                auth = Path(args[args.index('--authfile') + 1])
                paths.append(auth)
                self.assertEqual(auth.stat().st_mode & 0o777, 0o600)
                self.assertEqual(auth.parent.stat().st_mode & 0o777, 0o700)
                self.assertIn(self.token, auth.read_text())
                if code == 'timeout':
                    raise subprocess.TimeoutExpired(args, 600)
                return subprocess.CompletedProcess(args, code, b'', b'')
            with self.subTest(code=code), mock.patch.object(MODULE.subprocess, 'run', side_effect=run):
                if code == 'timeout':
                    with self.assertRaises(subprocess.TimeoutExpired):
                        MODULE.copy_once(self.session, Path('/usr/bin/skopeo'), self.root / 'image', self.binding, self.root)
                elif code:
                    with self.assertRaises(ValueError):
                        MODULE.copy_once(self.session, Path('/usr/bin/skopeo'), self.root / 'image', self.binding, self.root)
                else:
                    MODULE.copy_once(self.session, Path('/usr/bin/skopeo'), self.root / 'image', self.binding, self.root)
            self.assertTrue(paths)
            self.assertFalse(paths[0].parent.exists())

    def test_unreviewed_destination_digest_is_rejected_by_observe(self):
        self.observer_patch.stop()
        repo, oci = Path(self.inputs['repo']), Path(self.inputs['oci_dir'])
        repo.mkdir(mode=0o700)
        oci.mkdir(mode=0o700)
        (oci / 'image.oci.tar').write_bytes(b'fixture')
        (oci / 'image.oci.tar').chmod(0o600)
        current = {'existing_registry_digest': 'sha256:' + 'f' * 64}
        with mock.patch.object(MODULE, 'SOURCE_ROOT', repo), \
             mock.patch.object(MODULE.PLAN, 'plan', return_value=current), \
             mock.patch.object(MODULE.OCI, 'docker_config', return_value={}), \
             mock.patch.object(MODULE.OCI, 'check_oci', return_value=self.binding['oci']), \
             mock.patch.object(MODULE.OCI, 'check_tool', return_value=Path('/usr/bin/skopeo')):
            with self.assertRaisesRegex(ValueError, 'digest khác'):
                MODULE.observe(self.session, self.inputs)

    def test_invalid_login_response_never_starts_copy(self):
        for record in ({'proxyEndpoint': 'https://wrong', 'authorizationToken': self.token},
                       {'proxyEndpoint': 'https://' + MODULE.PLAN.URI.split('/')[0],
                        'authorizationToken': '%%%'}):
            self.ecr.get_authorization_token.return_value = {'authorizationData': [record]}
            with self.subTest(record=record), mock.patch.object(MODULE.subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    MODULE.copy_once(self.session, Path('/usr/bin/skopeo'), self.root / 'image', self.binding, self.root)
                run.assert_not_called()
            self.assertEqual(list(self.root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
