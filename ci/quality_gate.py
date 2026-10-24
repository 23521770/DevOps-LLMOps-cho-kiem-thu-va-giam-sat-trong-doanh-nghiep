"""Kiểm bằng chứng evaluation, từ chối báo cáo thiếu hoặc summary không được đối soát."""

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

METRICS = ("faithfulness", "answer_relevance", "context_precision", "context_recall")


def number(value, label, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label}: expected a number")
    if (
        not math.isfinite(value)
        or value < 0
        or (maximum is not None and value > maximum)
    ):
        raise ValueError(f"{label}: number outside valid range")
    return value


def summarize(report, minimum_cases):
    if report.get("status") != "completed":
        raise ValueError("evaluation did not complete")
    if not re.fullmatch(r"[a-f0-9]{40}", report.get("commit_sha", "")):
        raise ValueError("invalid commit_sha")
    if not re.fullmatch(r"[a-f0-9]{64}", report.get("dataset_sha256", "")):
        raise ValueError("invalid dataset_sha256")
    for key in ("judge_id", "configuration_id"):
        if not isinstance(report.get(key), str) or not report[key].strip():
            raise ValueError(f"missing {key}")
    cases = report.get("cases")
    if not isinstance(cases, list) or len(cases) < minimum_cases:
        raise ValueError("insufficient evaluation cases")
    identifiers = set()
    scores = {key: [] for key in METRICS}
    latencies, costs = [], []
    for case in cases:
        identifier = case.get("id")
        if (
            not isinstance(identifier, str)
            or not identifier.strip()
            or identifier in identifiers
        ):
            raise ValueError("missing or duplicate case ID")
        identifiers.add(identifier)
        if case.get("status") != "ok":
            raise ValueError(f"{identifier}: evaluation case failed")
        for metric in METRICS:
            scores[metric].append(number(case.get(metric), f"{identifier}.{metric}", 1))
        latencies.append(number(case.get("latency_ms"), f"{identifier}.latency_ms"))
        costs.append(number(case.get("cost_usd"), f"{identifier}.cost_usd"))
    return {
        "case_count": len(cases),
        "case_ids": identifiers,
        "metrics": {
            key: math.fsum(values) / len(values) for key, values in scores.items()
        },
        "p95_latency_ms": sorted(latencies)[math.ceil(len(latencies) * 0.95) - 1],
        "total_cost_usd": math.fsum(costs),
    }


def evaluate(report, baseline, policy, dataset, expected_commit):
    minimum = policy["minimum_cases"]
    if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 1:
        raise ValueError("minimum_cases must be a positive integer")
    summary, previous = summarize(report, minimum), summarize(baseline, minimum)
    dataset_hash = hashlib.sha256(dataset).hexdigest()
    if report["commit_sha"] != expected_commit:
        raise ValueError("report commit does not match the release commit")
    if (
        report["dataset_sha256"] != dataset_hash
        or baseline["dataset_sha256"] != dataset_hash
    ):
        raise ValueError("report or baseline dataset differs from the checked-in dataset")
    if report["judge_id"] != baseline["judge_id"]:
        raise ValueError("baseline uses a different evaluation judge")
    if summary["case_ids"] != previous["case_ids"]:
        raise ValueError("report and baseline use different evaluation cases")
    dataset_ids = set()
    for line in dataset.decode("utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        identifier = item.get("id")
        if (
            not isinstance(identifier, str)
            or not identifier.strip()
            or identifier in dataset_ids
        ):
            raise ValueError("dataset has a missing or duplicate case ID")
        dataset_ids.add(identifier)
    if summary["case_ids"] != dataset_ids:
        raise ValueError("evaluation must cover every case in the regression dataset")
    regression_limit = number(policy["maximum_regression"], "maximum_regression", 1)
    issues = []
    for metric in METRICS:
        minimum_score = number(policy["metric_minimums"][metric], f"policy.{metric}", 1)
        actual = summary["metrics"][metric]
        if actual < minimum_score:
            issues.append(f"{metric}: {actual:.4f} below {minimum_score:.4f}")
        decline = previous["metrics"][metric] - actual
        if decline > regression_limit + 1e-12:
            issues.append(
                f"{metric}: regression {decline:.4f} exceeds {regression_limit:.4f}"
            )
    for actual_key, limit_key in (
        ("p95_latency_ms", "maximum_p95_latency_ms"),
        ("total_cost_usd", "maximum_total_cost_usd"),
    ):
        limit = number(policy[limit_key], limit_key)
        if summary[actual_key] > limit:
            issues.append(f"{actual_key}: {summary[actual_key]:.4f} exceeds {limit:.4f}")
    summary.pop("case_ids")
    return {"passed": not issues, "issues": issues, "summary": summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("report", "baseline", "policy", "dataset", "expected-commit"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    try:
        result = evaluate(
            json.loads(Path(args.report).read_text(encoding="utf-8")),
            json.loads(Path(args.baseline).read_text(encoding="utf-8")),
            json.loads(Path(args.policy).read_text(encoding="utf-8")),
            Path(args.dataset).read_bytes(),
            args.expected_commit,
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({"passed": False, "error": str(error)}))
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
