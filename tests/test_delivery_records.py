import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ci import delivery_records
from ci.gitops_release import ENVIRONMENTS, PromotionRefused, load_release, promote
from ci.release_audit import check

REPO_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "123456789012.dkr.ecr.ap-southeast-1.amazonaws.com/nt548/rag-api"
DIGEST_A, DIGEST_B = "sha256:" + "a" * 64, "sha256:" + "b" * 64


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """Temporary git repo with two commits and the real placeholder release components."""
    for environment in ENVIRONMENTS:
        source = REPO_ROOT / "gitops" / "environments" / environment / "release"
        shutil.copytree(source, tmp_path / "gitops" / "environments" / environment / "release")
    git(tmp_path, "init", "-q")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "a")
    first = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "b")
    return tmp_path, first, git(tmp_path, "rev-parse", "HEAD")


def candidate(commit, digest):
    return {"schema_version": "candidate/v1", "source_commit": commit,
            "image": {"repository": REPOSITORY, "digest": digest, "tag": f"sha-{commit}"},
            "descriptor_uri": f"s3://evidence/candidates/{commit}.json"}


def decision(commit, digest, result="PASS", policy="p" * 64):
    return {"schema_version": "gate-decision/v1", "decision": result, "reason": "test",
            "candidate": {"source_commit": commit, "digest": digest}, "inputs": {"policy_sha256": policy},
            "decided_by": "run"}


def gated(root, environment, commit, digest, evidence=None, policy=None):
    """Promote with the evidence fields the Promote workflow records."""
    evidence = decision(commit, digest) if evidence is None else evidence
    return promote(root, environment, candidate(commit, digest), "run", evidence,
                   f"s3://evidence/evaluations/{commit}/1-1.json", "f" * 64, policy)


def test_repository_placeholders_are_consistent():
    assert check(REPO_ROOT) == []


def test_dev_promotion_is_consistent_and_idempotent(repo):
    root, _, newer = repo
    assert promote(root, "dev", candidate(newer, DIGEST_B), "run-1") is True
    assert check(root) == []
    release = load_release(root, "dev")
    assert release["source_commit"] == newer and release["image"]["digest"] == DIGEST_B
    component = (root / "gitops/environments/dev/release/kustomization.yaml").read_text(encoding="utf-8")
    assert f"digest: {DIGEST_B}" in component and f"RELEASE_ID={newer}" in component
    assert promote(root, "dev", candidate(newer, DIGEST_B), "run-2") is False


def test_older_candidate_cannot_overwrite_newer_release(repo):
    root, older, newer = repo
    promote(root, "dev", candidate(newer, DIGEST_B), "run-1")
    with pytest.raises(PromotionRefused):
        promote(root, "dev", candidate(older, DIGEST_A), "run-2")


def test_staging_requires_pass_for_the_image_serving_dev(repo):
    root, _, newer = repo
    with pytest.raises(PromotionRefused):
        promote(root, "staging", candidate(newer, DIGEST_B), "run", decision(newer, DIGEST_B))
    promote(root, "dev", candidate(newer, DIGEST_B), "run-1")
    for evidence in (None, decision(newer, DIGEST_B, "FAIL"), decision(newer, DIGEST_B, "ERROR"),
                     decision(newer, DIGEST_A)):
        with pytest.raises(PromotionRefused):
            promote(root, "staging", candidate(newer, DIGEST_B), "run-2", evidence)
    assert gated(root, "staging", newer, DIGEST_B) is True
    staging = load_release(root, "staging")
    assert staging["promoted_from"] == "dev" and staging["evaluation"]["decision_sha256"] == "f" * 64
    assert check(root) == []


def test_production_only_accepts_the_staging_image(repo):
    root, _, newer = repo
    promote(root, "dev", candidate(newer, DIGEST_B), "run-1")
    with pytest.raises(PromotionRefused):
        gated(root, "production", newer, DIGEST_B)
    gated(root, "staging", newer, DIGEST_B)
    assert gated(root, "production", newer, DIGEST_B) is True
    assert check(root) == []


def test_hand_edited_component_is_reported(repo):
    root, _, _ = repo
    component = root / "gitops/environments/staging/release/kustomization.yaml"
    component.write_text(component.read_text(encoding="utf-8").replace("not-promoted", "manual"), encoding="utf-8")
    assert check(root) == ["staging: release/kustomization.yaml was edited by hand or is stale"]


@pytest.mark.parametrize("gate_output, gate_exit, expected", [
    ({"passed": True, "issues": []}, 0, "PASS"),
    ({"passed": False, "issues": ["faithfulness: 0.70 below 0.85"]}, 1, "FAIL"),
    ({"passed": False, "error": "evaluation did not complete"}, 2, "ERROR"),
    ({"passed": False, "issues": []}, 0, "ERROR"),
])
def test_decision_mirrors_gate_result(tmp_path, gate_output, gate_exit, expected):
    commit = "c" * 40
    (tmp_path / "candidate.json").write_text(json.dumps(candidate(commit, DIGEST_A)), encoding="utf-8")
    (tmp_path / "gate.json").write_text(json.dumps(gate_output), encoding="utf-8")
    (tmp_path / "policy.json").write_text("{}", encoding="utf-8")
    code = delivery_records.main([
        "decision", "--candidate", str(tmp_path / "candidate.json"), "--run-url", "run",
        "--output", str(tmp_path / "decision.json"), "--gate-output", str(tmp_path / "gate.json"),
        "--gate-exit", str(gate_exit), "--input", f"policy={tmp_path / 'policy.json'}"])
    result = json.loads((tmp_path / "decision.json").read_text(encoding="utf-8"))
    assert code == 0 and result["decision"] == expected
    assert result["candidate"] == {"source_commit": commit, "digest": DIGEST_A}
    assert len(result["inputs"]["policy_sha256"]) == 64


def test_missing_evaluator_is_recorded_as_error(tmp_path):
    (tmp_path / "candidate.json").write_text(json.dumps(candidate("d" * 40, DIGEST_A)), encoding="utf-8")
    delivery_records.main(["decision", "--candidate", str(tmp_path / "candidate.json"), "--run-url", "run",
                           "--output", str(tmp_path / "decision.json"), "--error", "EVALUATOR_NOT_AVAILABLE"])
    result = json.loads((tmp_path / "decision.json").read_text(encoding="utf-8"))
    assert result["decision"] == "ERROR" and result["reason"].startswith("EVALUATOR_NOT_AVAILABLE")


def test_cli_exit_codes_distinguish_refusal_from_bad_input(repo, tmp_path, capsys):
    root, _, newer = repo
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(candidate(newer, DIGEST_B)), encoding="utf-8")
    args = ["promote", "--root", str(root), "--candidate", str(path), "--run-url", "run"]
    assert delivery_records.main(args + ["--env", "staging"]) == 1
    path.write_text(json.dumps(candidate("not-a-sha", DIGEST_B)), encoding="utf-8")
    assert delivery_records.main(args + ["--env", "dev"]) == 2
    capsys.readouterr()
