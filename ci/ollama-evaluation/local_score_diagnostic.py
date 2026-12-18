import asyncio
import math
from evaluation.io import save

def score(dataset, collected, scorer, behavior, report, output, budget):
    assert collected.get("mock") is False
    assert collected["dataset_manifest_sha256"] == dataset.manifest_hash
    assert collected["status"] in {"COMPLETE", "FAIL"}

    cases = collected["cases"]
    raw = {c["id"]: c for c in cases}

    assert len(raw) == len(cases) == 40
    assert len(dataset.cases) == 27

    report.update({
        "command": "score",
        "scope": "local_diagnostic",
        "status": "RUNNING",
        "release_eligible": False,
        "cases": []
    })

    required = set(report["selected_metrics"])
    save(output, report)

    for case in dataset.cases:
        collected_case = raw[case["id"]]
        result = collected_case["result"]

        assert result["question"] == case["question"]

        entry = {
            "id": case["id"],
            "kind": case["kind"],
            "contract_pass": collected_case["contract_pass"],
            "runtime_status": result["status"],
            "status": "RUNNING",
            "metrics": None
        }

        report["cases"].append(entry)

        def checkpoint(metrics):
            report["budget"] = budget.summary()
            save(output, report)

        try:
            if result["status"] == "ERROR":
                entry.update(status="FAIL", reason="RUNTIME_ERROR")

            elif result["status"] != "ANSWERED":
                entry.update(status="FAIL", reason="ANSWERABLE_REFUSED")

            elif (
                result.get("embedding_mode") != "bkai"
                or result.get("model_version") != collected["config"]["model_id"]
                or result.get("snapshot_id") != collected["snapshot_id"]
            ):
                entry.update(status="FAIL", reason="IDENTITY_MISMATCH")

            else:
                metrics = asyncio.run(
                    scorer.score(case, result, checkpoint)
                )

                assert set(metrics) == required

                metrics = {k: float(v) for k, v in metrics.items()}

                assert all(
                    math.isfinite(v) and 0 <= v <= 1
                    for v in metrics.values()
                )

                entry.update(status="SCORED", metrics=metrics)

        except Exception as e:
            entry.update(
                status="ERROR",
                reason=type(e).__name__,
                metrics=None
            )

        report["budget"] = budget.summary()
        save(output, report)

        print(
            entry["id"],
            entry["status"],
            entry.get("metrics"),
            entry.get("reason", ""),
            flush=True
        )

    report["status"] = (
        "COMPLETE"
        if all(c["status"] == "SCORED" for c in report["cases"])
        else "FAIL"
    )

    save(output, report)

    return 0 if report["status"] == "COMPLETE" else 1
