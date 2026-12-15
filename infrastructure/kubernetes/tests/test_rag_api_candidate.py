"""Fixture publication RAG/ECR giả; chặn sai artifact, scan thiếu hoặc credential account khác."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ansible/scripts'))
import rag_api_candidate as m


def seal(scan):
    artifact = scan['publication']['plan']['binding']['artifact']
    artifact['report_sha256'] = m.sha(scan['report']); artifact['db_metadata_sha256'] = m.sha(scan['db'])
    raw = json.dumps(scan['publication']['plan'], sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    scan['publication']['plan_sha256'] = hashlib.sha256(raw.encode()).hexdigest()
    return scan


def scan_fixture():
    now = datetime.now(timezone.utc).isoformat()
    report = {'SchemaVersion': 2, 'ArtifactType': 'container_image', 'CreatedAt': now,
        'Metadata': {'ImageID': m.DOCKER_CONFIG, 'OS': {'Family': 'wolfi'}},
        'Results': [{'Class': 'os-pkgs', 'Type': 'wolfi', 'Packages': [{'Name': 'fixture-os'}]},
                    {'Class': 'lang-pkgs', 'Type': 'python-pkg', 'Packages': [{'Name': name, 'Version': version} for name,version in {'pyvi':'0.1.1','sentence-transformers':'6.0.0','transformers':'5.13.1','tokenizers':'0.22.2','torch':'2.10.0+cpu'}.items()]}]}
    artifact = {'source_commit': m.REVISION, 'config_digest': m.DOCKER_CONFIG, 'high_critical': 0,
                'os_packages': 1, 'python_packages': 5, 'scanned_at': now, 'db_updated_at': now}
    plan = {'schema_version': 1, 'inputs': {'candidate': m.REVISION, 'main': m.PUBLICATION_MAIN, 'image_kind': 'rag'},
        'binding': {'image_kind': 'rag', 'source': {'candidate_commit': m.REVISION, 'context': {'datasets_raw/bidding_knowledge_corpus.jsonl': {'sha256':m.corpus.SOURCE_SHA}}}, 'artifact': artifact,
        'repository': m.IMAGE.split('@')[0], 'tag': 'rag-' + m.REVISION[:12],
        'oci': {'oci_manifest_digest': m.DIGEST, 'oci_config_digest': m.CONFIG}}}
    return seal({'publication': {'state': 'verified', 'plan': plan}, 'report': json.dumps(report),
        'db': json.dumps({'Version': '0.76.2', 'VulnerabilityDB': {'UpdatedAt': now}}),
        'ecr': {'account': m.ACCOUNT, 'region': m.REGION, 'repository': m.REPOSITORY, 'digest': m.DIGEST, 'config_digest': m.CONFIG}})


class CandidateTests(unittest.TestCase):
    def validate(self, scan):
        with patch.object(m, 'PUBLICATION_PLAN_SHA', scan['publication']['plan_sha256']): m.validate_scan(scan)

    def test_valid_wolfi_and_python_inventory(self):
        self.validate(scan_fixture())

    def test_recipe_dependencies_and_corpus_contract_are_checked_before_sync(self):
        scan=scan_fixture()
        manifest={'recipe':{'corpus_hash':m.corpus.KB_SHA,'packages':{'torch':'2.10.0','pyvi':'0.1.1'}}}
        m.validate_manifest(scan,manifest)
        manifest['recipe']['packages']['torch']='2.9.0'
        with self.assertRaises(ValueError):m.validate_manifest(scan,manifest)
        manifest['recipe']['packages']['torch']='2.10.0';manifest['recipe']['corpus_hash']=m.corpus.SOURCE_SHA
        with self.assertRaises(ValueError):m.validate_manifest(scan,manifest)

    def test_wrong_kind_source_or_registry_is_rejected_even_with_matching_hash(self):
        for field, value in (('image_kind', 'frontend'), ('candidate', 'a' * 40), ('main', 'b' * 40)):
            scan = scan_fixture(); scan['publication']['plan']['inputs'][field] = value; seal(scan)
            with self.subTest(field=field), self.assertRaises(ValueError): self.validate(scan)
        scan = scan_fixture(); scan['ecr']['account'] = '000000000000'
        with self.assertRaises(ValueError): self.validate(scan)

    def test_unverified_or_tampered_receipt_report_is_rejected(self):
        scan = scan_fixture(); scan['publication']['state'] = 'needs_reconcile'
        with self.assertRaises(ValueError): self.validate(scan)
        scan = scan_fixture(); scan['report'] += ' '
        with self.assertRaises(ValueError): self.validate(scan)
        scan = scan_fixture(); scan['publication']['plan']['inputs']['image_kind'] = 'frontend'
        with self.assertRaises(ValueError): self.validate(scan)

    def test_high_critical_and_missing_python_inventory_block(self):
        for issue in ('HIGH', 'CRITICAL', 'inventory'):
            scan = scan_fixture(); report = json.loads(scan['report'])
            if issue == 'inventory': report['Results'].pop()
            else: report['Results'][1]['Vulnerabilities'] = [{'Severity': issue}]
            scan['report'] = json.dumps(report); seal(scan)
            with self.subTest(issue=issue), self.assertRaises(ValueError): self.validate(scan)

    def test_old_or_wrong_image_report_block(self):
        for issue in ('old', 'image'):
            scan = scan_fixture(); report = json.loads(scan['report'])
            if issue == 'old':
                report['CreatedAt'] = '2020-01-01T00:00:00Z'
                scan['publication']['plan']['binding']['artifact']['scanned_at'] = report['CreatedAt']
            else: report['Metadata']['ImageID'] = 'sha256:' + '0' * 64
            scan['report'] = json.dumps(report); seal(scan)
            with self.subTest(issue=issue), self.assertRaises(ValueError): self.validate(scan)

    def test_rescan_refreshes_expired_publication_but_keeps_image_binding(self):
        scan = scan_fixture()
        old = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
        artifact = scan['publication']['plan']['binding']['artifact']
        artifact.update(scanned_at=old, db_updated_at=old, archive_sha256='sha256:' + 'a' * 64)
        new_report, new_db = scan['report'], scan['db']
        report = json.loads(new_report)
        report['CreatedAt'] = old
        scan['report'] = json.dumps(report)
        scan['db'] = json.dumps({'Version': '0.76.2', 'VulnerabilityDB': {'UpdatedAt': old}})
        seal(scan)
        with self.assertRaises(ValueError): self.validate(scan)
        scan.update(report=new_report, db=new_db, rescan={
            'schema_version': 1, 'publication_plan_sha256': scan['publication']['plan_sha256'],
            'archive_sha256': artifact['archive_sha256'], 'registry_digest': m.DIGEST,
            'config_digest': m.DOCKER_CONFIG, 'report_sha256': m.sha(new_report),
            'db_metadata_sha256': m.sha(new_db), 'db_sha256': 'sha256:' + 'b' * 64})
        self.validate(scan)
        for key in ('publication_plan_sha256', 'archive_sha256', 'registry_digest', 'config_digest',
                    'report_sha256', 'db_metadata_sha256', 'db_sha256'):
            changed = copy.deepcopy(scan)
            changed['rescan'][key] = 'wrong'
            with self.subTest(key=key), self.assertRaises(ValueError): self.validate(changed)
        report = json.loads(new_report)
        report['Results'][0]['Vulnerabilities'] = [{'Severity': 'HIGH'}]
        scan['report'] = json.dumps(report)
        scan['rescan']['report_sha256'] = m.sha(scan['report'])
        with self.assertRaisesRegex(ValueError, 'HIGH/CRITICAL'): self.validate(scan)

    def test_rescan_directory_cannot_fall_back_when_incomplete(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'rescan.json').write_text('{}', encoding='utf-8')
            with patch.object(m, 'check_ecr') as ecr:
                with self.assertRaisesRegex(ValueError, 'thiếu file'):
                    m.evidence(directory, directory / 'repo', Path('/aws'), 'fixture', Path('/ca'))
                ecr.assert_not_called()

    def test_ecr_reads_all_records_and_blocks_wrong_account_before_ecr(self):
        class Result:
            returncode = 0
            def __init__(self, data): self.stdout = json.dumps(data)
        raw = json.dumps({'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json', 'config': {'digest': m.CONFIG}})
        digest = m.sha(raw)
        item = {'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageId': {'imageDigest': digest},
                'imageManifest': raw, 'imageManifestMediaType': 'application/vnd.oci.image.manifest.v1+json'}
        detail = {'registryId': m.ACCOUNT, 'repositoryName': m.REPOSITORY, 'imageDigest': digest}
        replies = [Result({'Account': m.ACCOUNT}), Result({'imageDetails': [detail]}), Result({'images': [item, copy.deepcopy(item)]})]
        with patch.object(m, 'DIGEST', digest), patch.object(m.subprocess, 'run', side_effect=replies):
            self.assertEqual(m.check_ecr(Path('/aws'), 'fixture', Path('/ca'))['digest'], digest)
        bad = copy.deepcopy(item); bad['registryId'] = '000000000000'
        replies[-1] = Result({'images': [item, bad]})
        with patch.object(m, 'DIGEST', digest), patch.object(m.subprocess, 'run', side_effect=replies):
            with self.assertRaises(ValueError): m.check_ecr(Path('/aws'), 'fixture', Path('/ca'))
        with patch.object(m.subprocess, 'run', return_value=Result({'Account': '000000000000'})) as run:
            with self.assertRaises(ValueError): m.check_ecr(Path('/aws'), 'fixture', Path('/ca'))
            self.assertEqual(run.call_count, 1)


    def test_explicit_candidate_is_bound_without_changing_default(self):
        original_revision = m.REVISION
        scan = scan_fixture()
        plan = scan['publication']['plan']
        binding = plan['binding']
        revision, image, oci_config, docker_config = 'a' * 40, 'sha256:' + 'b' * 64, 'sha256:' + 'c' * 64, 'sha256:' + 'd' * 64
        plan['inputs'].update(candidate=revision, main=revision)
        binding['source']['candidate_commit'] = revision
        binding['tag'] = 'rag-' + revision[:12]
        binding['artifact'].update(source_commit=revision, config_digest=docker_config)
        binding['oci'].update(oci_manifest_digest=image, oci_config_digest=oci_config)
        report = json.loads(scan['report'])
        report['Metadata']['ImageID'] = docker_config
        scan['report'] = json.dumps(report)
        scan['ecr'].update(digest=image, config_digest=oci_config)
        seal(scan)
        target = m.CandidateIdentity(revision, revision, scan['publication']['plan_sha256'], image, oci_config, docker_config)
        m.validate_scan(scan, target)
        with self.assertRaises(ValueError): m.validate_scan(scan)
        bad = copy.deepcopy(scan)
        bad['ecr']['digest'] = 'sha256:' + 'e' * 64
        with self.assertRaises(ValueError): m.validate_scan(bad, target)
        self.assertEqual(m.REVISION, original_revision)

    def test_invalid_candidate_identity_fails_closed(self):
        with self.assertRaises(ValueError):
            m.CandidateIdentity('not-a-commit', 'a' * 40, 'b' * 64,
                                'sha256:' + 'c' * 64, 'sha256:' + 'd' * 64,
                                'sha256:' + 'e' * 64)


if __name__ == '__main__': unittest.main()
