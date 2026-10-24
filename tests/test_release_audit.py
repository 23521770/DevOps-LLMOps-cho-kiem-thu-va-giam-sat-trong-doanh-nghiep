import hashlib
import json

import pytest

from ci import delivery_records
from ci.gitops_release import PromotionRefused, load_release, promote, release_dir, write_json
from ci.release_audit import check, gate_decision_keys, verify_release
from test_delivery_records import DIGEST_A, DIGEST_B, candidate, decision, gated, repo  # noqa: F401 (fixture)


def promoted_to_staging(root, commit):
    promote(root, "dev", candidate(commit, DIGEST_B), "run")
    gated(root, "staging", commit, DIGEST_B)


def test_hand_written_staging_release_without_pass_is_reported(repo):
    root, _, newer = repo
    promoted_to_staging(root, newer)
    release = load_release(root, "staging")
    release["evaluation"] = None
    write_json(release_dir(root, "staging") / "release.json", release)
    assert check(root) == ["staging: promoted without a recorded quality gate PASS"]


def test_decision_uri_must_belong_to_the_deployed_commit(repo):
    root, older, newer = repo
    promoted_to_staging(root, newer)
    release = load_release(root, "staging")
    release["evaluation"]["decision_uri"] = f"s3://evidence/evaluations/{older}/1-1.json"
    write_json(release_dir(root, "staging") / "release.json", release)
    assert check(root) == ["staging: decision_uri must point to evaluations/<source_commit>/ in S3"]


def test_verify_release_requires_the_recorded_pass(repo):
    root, _, newer = repo
    evidence = json.dumps(decision(newer, DIGEST_B)).encode("utf-8")
    promote(root, "dev", candidate(newer, DIGEST_B), "run")
    promote(root, "staging", candidate(newer, DIGEST_B), "run", decision(newer, DIGEST_B),
            f"s3://evidence/evaluations/{newer}/1-1.json", hashlib.sha256(evidence).hexdigest())
    assert verify_release(root, "staging", evidence) is True
    assert verify_release(root, "production", b"{}") is False
    swapped = json.dumps(decision(newer, DIGEST_B, "FAIL")).encode("utf-8")
    with pytest.raises(PromotionRefused):
        verify_release(root, "staging", swapped)


def test_upstream_must_serve_the_same_commit_not_only_the_same_digest(repo):
    root, older, newer = repo
    promote(root, "dev", candidate(newer, DIGEST_B), "run")
    with pytest.raises(PromotionRefused):
        gated(root, "staging", older, DIGEST_B)


def test_pass_must_use_the_current_gate_policy(repo):
    root, _, newer = repo
    promote(root, "dev", candidate(newer, DIGEST_B), "run")
    with pytest.raises(PromotionRefused):
        gated(root, "staging", newer, DIGEST_B, policy="0" * 64)
    assert gated(root, "staging", newer, DIGEST_B, policy="p" * 64) is True


@pytest.mark.parametrize("evidence", [[], {"schema_version": "gate-decision/v1", "candidate": None}])
def test_malformed_decision_is_refused(repo, evidence):
    root, _, newer = repo
    promote(root, "dev", candidate(newer, DIGEST_B), "run")
    with pytest.raises(PromotionRefused):
        gated(root, "staging", newer, DIGEST_B, evidence=evidence)


def listing(commit, *names):
    """S3 list-objects-v2 shape; names are given oldest first."""
    return {"Contents": [{"Key": f"evaluations/{commit}/{name}", "LastModified": f"2026-10-24T0{i}:00:00+00:00"}
                         for i, name in enumerate(names)]}


def test_gate_decision_keys_are_ordered_and_skip_reports():
    keys = gate_decision_keys(listing("c" * 40, "2-1.json", "2-1-report.json", "3-1.json"))
    assert keys == [f"evaluations/{'c' * 40}/2-1.json", f"evaluations/{'c' * 40}/3-1.json"]
    assert gate_decision_keys({}) == []


def test_strict_verify_refuses_a_stale_pass_and_an_old_policy(repo):
    root, _, newer = repo
    evidence = json.dumps(decision(newer, DIGEST_B)).encode("utf-8")
    promote(root, "dev", candidate(newer, DIGEST_B), "run")
    promote(root, "staging", candidate(newer, DIGEST_B), "run", decision(newer, DIGEST_B),
            f"s3://evidence/evaluations/{newer}/1-1.json", hashlib.sha256(evidence).hexdigest())
    current = gate_decision_keys(listing(newer, "1-1.json"))
    assert verify_release(root, "staging", evidence, current, "p" * 64) is True
    with pytest.raises(PromotionRefused):  # a later evaluation (e.g. FAIL) superseded the bound PASS
        verify_release(root, "staging", evidence, gate_decision_keys(listing(newer, "1-1.json", "2-1.json")))
    with pytest.raises(PromotionRefused):
        verify_release(root, "staging", evidence, [])
    with pytest.raises(PromotionRefused):
        verify_release(root, "staging", evidence, current, "0" * 64)


def test_cli_latest_decision(tmp_path, capsys):
    path = tmp_path / "listing.json"
    path.write_text(json.dumps(listing("c" * 40, "1-1.json", "1-1-report.json", "4-2.json")), encoding="utf-8")
    assert delivery_records.main(["latest-decision", "--listing", str(path)]) == 0
    assert capsys.readouterr().out.split() == [f"key=evaluations/{'c' * 40}/4-2.json", "count=2"]
    path.write_text("{}", encoding="utf-8")
    assert delivery_records.main(["latest-decision", "--listing", str(path)]) == 1
    capsys.readouterr()


def test_cli_verify_release(repo, tmp_path, capsys):
    root, _, newer = repo
    promote(root, "dev", candidate(newer, DIGEST_A), "run")
    path = tmp_path / "decision.json"
    path.write_text(json.dumps(decision(newer, DIGEST_A)), encoding="utf-8")
    promote(root, "staging", candidate(newer, DIGEST_A), "run", decision(newer, DIGEST_A),
            f"s3://evidence/evaluations/{newer}/1-1.json", hashlib.sha256(path.read_bytes()).hexdigest())
    args = ["verify-release", "--root", str(root), "--env", "staging", "--decision", str(path)]
    assert delivery_records.main(args) == 0
    path.write_text(json.dumps(decision(newer, DIGEST_A)) + " ", encoding="utf-8")
    assert delivery_records.main(args) == 1
    capsys.readouterr()
