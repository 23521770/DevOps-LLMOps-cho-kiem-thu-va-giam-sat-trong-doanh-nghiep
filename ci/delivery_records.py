"""Release records that link a built image to evaluation evidence and GitOps desired state.

Run from the repository root:  python -m ci.delivery_records <command> ...
Subcommands (exit 0 = ok, 1 = policy refused, 2 = invalid input):
  candidate  write candidate/v1 after an image is built, scanned, smoke-tested and pushed
  decision   wrap ci/quality_gate.py output (or a contract error) as gate-decision/v1
  promote         write the CI-owned release component of one environment
  check           release.json matches its component; staging/production carry gate evidence
  verify-release  after merge: the stored decision is the PASS recorded for what an env serves
  latest-decision newest gate decision key in an S3 listing of evaluations/<commit>/
"""

import argparse
import hashlib
import sys
from pathlib import Path

from ci.gitops_release import (ENVIRONMENTS, ROOT, PromotionRefused, load_candidate, now, promote, read_json,
                               validate_image, write_json)
from ci.release_audit import check, gate_decision_keys, verify_release

GATE_DECISIONS = {0: "PASS", 1: "FAIL", 2: "ERROR"}


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_candidate(args):
    candidate = {
        "schema_version": "candidate/v1",
        "source_commit": args.source_commit,
        "image": {"repository": args.repository, "digest": args.digest, "tag": args.tag},
        "descriptor_uri": args.descriptor_uri,
        "built_by": args.run_url,
        "built_at": now(),
        "checks": {
            "image_scan": {"tool": "trivy", "result": "passed", "report_sha256": sha256_file(args.scan_report)},
            "smoke": {"mode": "mock", "result": "passed", "report_sha256": sha256_file(args.smoke_result)},
        },
    }
    validate_image(candidate["source_commit"], candidate["image"])
    return candidate


def build_decision(args):
    candidate = load_candidate(args.candidate)
    if args.error:
        decision, reason, gate = "ERROR", f"{args.error}: {args.reason}", None
    else:
        gate = read_json(args.gate_output)
        decision = GATE_DECISIONS.get(args.gate_exit, "ERROR")
        reason = gate.get("error") or "; ".join(gate.get("issues", [])) or "ALL_GATES_PASSED"
        # Exit code and gate JSON must agree; otherwise the evidence is not trustworthy.
        if (decision == "PASS") != (gate.get("passed") is True):
            decision, reason = "ERROR", "gate exit code and output disagree"
    inputs = {}
    for item in args.input or []:
        name, _, path = item.partition("=")
        inputs[f"{name}_sha256"] = sha256_file(path)
    return {
        "schema_version": "gate-decision/v1",
        "decision": decision,
        "reason": reason,
        "candidate": {"source_commit": candidate["source_commit"], "digest": candidate["image"]["digest"]},
        "gate": gate,
        "inputs": inputs,
        "decided_by": args.run_url,
        "decided_at": now(),
    }


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    candidate = commands.add_parser("candidate")
    for name in ("source-commit", "repository", "digest", "tag", "run-url", "descriptor-uri",
                 "scan-report", "smoke-result", "output"):
        candidate.add_argument(f"--{name}", required=True)
    decision = commands.add_parser("decision")
    for name in ("candidate", "run-url", "output"):
        decision.add_argument(f"--{name}", required=True)
    decision.add_argument("--gate-output")
    decision.add_argument("--gate-exit", type=int)
    decision.add_argument("--error", help="contract error code when the gate could not run")
    decision.add_argument("--reason", default="")
    decision.add_argument("--input", action="append", help="name=path of an evaluated input to hash")
    promotion = commands.add_parser("promote")
    promotion.add_argument("--env", required=True, choices=ENVIRONMENTS)
    promotion.add_argument("--candidate", required=True)
    promotion.add_argument("--run-url", required=True)
    promotion.add_argument("--gate-decision")
    promotion.add_argument("--decision-uri")
    promotion.add_argument("--policy", help="current ci/quality-policy.json; the PASS must use the same policy")
    commands.add_parser("check")
    verification = commands.add_parser("verify-release")
    verification.add_argument("--env", required=True, choices=ENVIRONMENTS)
    verification.add_argument("--decision", required=True, help="gate decision downloaded from decision_uri")
    verification.add_argument("--decision-listing", help="S3 listing of evaluations/<commit>/ (strict mode)")
    verification.add_argument("--policy", help="current ci/quality-policy.json (strict mode)")
    commands.add_parser("latest-decision").add_argument("--listing", required=True)
    for command in commands.choices.values():
        command.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if args.command == "decision" and not args.error and (args.gate_output is None or args.gate_exit is None):
        parser.error("decision needs --gate-output and --gate-exit, or --error")
    return args


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.command == "candidate":
            write_json(args.output, build_candidate(args))
        elif args.command == "decision":
            write_json(args.output, build_decision(args))
        elif args.command == "promote":
            decision = read_json(args.gate_decision) if args.gate_decision else None
            changed = promote(args.root, args.env, load_candidate(args.candidate), args.run_url, decision,
                              args.decision_uri, sha256_file(args.gate_decision) if args.gate_decision else None,
                              sha256_file(args.policy) if args.policy else None)
            print(f"changed={'true' if changed else 'false'}")
        elif args.command == "verify-release":
            keys = gate_decision_keys(read_json(args.decision_listing)) if args.decision_listing else None
            verified = verify_release(args.root, args.env, Path(args.decision).read_bytes(), keys,
                                      sha256_file(args.policy) if args.policy else None)
            print(f"{args.env}: {'gate evidence verified' if verified else 'not promoted'}")
        elif args.command == "latest-decision":
            keys = gate_decision_keys(read_json(args.listing))
            if not keys:
                raise PromotionRefused("no gate decision recorded for this commit; run the Evaluation workflow")
            print(f"key={keys[-1]}\ncount={len(keys)}")
        else:
            problems = check(args.root)
            for problem in problems:
                print(f"::error::{problem}", file=sys.stderr)
            return 1 if problems else 0
    except PromotionRefused as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"::error::{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
