"""Audit GitOps release bindings.

check()          runs in PR CI without AWS: component matches release.json, and staging/production
                 bindings carry the evidence a promotion must have (also catches hand edits).
verify_release() runs on main after merge with read access to S3: the stored gate decision is a
                 PASS for the deployed commit and digest, byte-identical to the one recorded.
                 For an environment changed by the push it is also the latest decision of that
                 commit and uses the current gate policy, the same rules Promote applied.
Repo private gói Free không có branch protection nên đây là lớp phát hiện; Argo CD sync thủ công
cho staging/production là lớp ngăn chặn.
"""

import hashlib
import json
import re

from ci.gitops_release import (COMPONENT, ENVIRONMENTS, PROMOTION_SOURCE, PromotionRefused, load_release,
                               release_dir, verify_decision)

SHA256 = re.compile(r"[a-f0-9]{64}")


def policy_problems(environment, release):
    """Rules a promoted staging/production binding must satisfy, however it was written."""
    if environment not in PROMOTION_SOURCE or release.get("status") != "promoted":
        return []
    evaluation = release.get("evaluation")
    if not isinstance(evaluation, dict) or evaluation.get("decision") != "PASS":
        return [f"{environment}: promoted without a recorded quality gate PASS"]
    problems = []
    if release.get("promoted_from") != PROMOTION_SOURCE[environment]:
        problems.append(f"{environment}: must be promoted from {PROMOTION_SOURCE[environment]}")
    pattern = rf"s3://[a-z0-9.-]+/evaluations/{release['source_commit']}/[A-Za-z0-9._-]+\.json"
    if not re.fullmatch(pattern, str(evaluation.get("decision_uri") or "")):
        problems.append(f"{environment}: decision_uri must point to evaluations/<source_commit>/ in S3")
    if not SHA256.fullmatch(str(evaluation.get("decision_sha256") or "")):
        problems.append(f"{environment}: decision_sha256 is missing")
    return problems


def check(root):
    """Return every problem found across the three environments (empty list = consistent)."""
    problems = []
    for environment in ENVIRONMENTS:
        try:
            release = load_release(root, environment)
            component = (release_dir(root, environment) / "kustomization.yaml").read_text(encoding="utf-8")
            image = release["image"]
            release_id = release["source_commit"] if release["status"] == "promoted" else "not-promoted"
            expected = COMPONENT.format(repository=image["repository"], digest=image["digest"],
                                        release_id=release_id)
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(f"{environment}: {error}")
            continue
        if component != expected:
            problems.append(f"{environment}: release/kustomization.yaml was edited by hand or is stale")
        problems.extend(policy_problems(environment, release))
    return problems


def gate_decision_keys(listing):
    """Gate decision keys of one commit from an S3 list-objects-v2 response, oldest first."""
    objects = [item for item in (listing or {}).get("Contents") or []
               if item["Key"].endswith(".json") and not item["Key"].endswith("-report.json")]
    return [item["Key"] for item in sorted(objects, key=lambda item: (item["LastModified"], item["Key"]))]


def verify_release(root, environment, decision_bytes, decision_keys=None, policy_sha256=None):
    """Raise PromotionRefused unless the stored decision justifies what the environment serves.

    decision_keys (all decisions listed for the commit) and policy_sha256 turn on the strict rules
    used for an environment whose release changed: a stale PASS or an old policy is refused.
    """
    release = load_release(root, environment)
    if release["status"] != "promoted":
        return False
    problems = policy_problems(environment, release)
    if problems:
        raise PromotionRefused("; ".join(problems))
    if hashlib.sha256(decision_bytes).hexdigest() != release["evaluation"]["decision_sha256"]:
        raise PromotionRefused(f"{environment}: stored decision differs from the one recorded at promotion")
    verify_decision(json.loads(decision_bytes), release["source_commit"], release["image"]["digest"],
                    policy_sha256)
    if decision_keys is not None and (
            not decision_keys or not release["evaluation"]["decision_uri"].endswith("/" + decision_keys[-1])):
        raise PromotionRefused(f"{environment}: a newer gate decision exists for this commit; run Promote again")
    return True
