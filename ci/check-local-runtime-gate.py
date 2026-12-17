import json
import sys
import math

try:
    with open(sys.argv[1]) as f:
        d = json.load(f)

    assert d["scope"] == "local_trial_40"
    assert d["total_cases"] == 40
    assert d["release_eligible"] is False
    assert d["contract_pass"] + d["contract_fail"] == 40
    assert d["ragas_answerable_cases"] == 27
    assert 0 <= d["ragas_scored_cases"] <= 27

    metrics = d["metrics_mean_scored_only"]
    required = {
        "faithfulness",
        "answer_relevancy",
        "context_precision",
        "context_recall"
    }

    assert set(metrics) == required

    failures = []

    if d["contract_fail"] > 0:
        failures.append("Runtime contract failed")

    if d["ragas_scored_cases"] != 27:
        failures.append("RAGAS coverage incomplete")

    if any(v is None or not math.isfinite(v) for v in metrics.values()):
        failures.append("Missing metrics")

    if (metrics["faithfulness"] is None
            or metrics["faithfulness"] < 0.70):
        failures.append("Faithfulness below threshold")

    if (metrics["context_recall"] is None
            or metrics["context_recall"] < 0.75):
        failures.append("Context recall below threshold")

    decision = "FAIL" if failures else "PASS"
    assert d["decision"] == decision

    result = {
        "decision": decision,
        "failures": failures,
        "scope": "local_trial",
        "release_eligible": False
    }

except Exception as e:
    result = {
        "decision": "ERROR",
        "error": type(e).__name__,
        "release_eligible": False
    }

with open("local-gate-verdict.json", "w") as f:
    json.dump(result, f, indent=2)

print(json.dumps(result, indent=2))

sys.exit({"PASS": 0, "FAIL": 1, "ERROR": 2}[result["decision"]])
