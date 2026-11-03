"""Điều phối collect/score và checkpoint. Không chứa công thức metric/gate release."""
import asyncio
from .io import save


def collect(dataset, runtime, report, output, budget):
    report.update({"command": "collect", "milestone": "G3-P-LOCAL", "status": "RUNNING", "cases": []})
    save(output, report)
    try:
        for case in dataset.cases:
            result = runtime.query(case["question"])
            if result.get("question") != case["question"]:
                raise ValueError("Runtime query khác case")
            ids = {hit["payload"]["chunk_id"] for hit in result.get("retrieved_contexts", [])}
            valid_citations = all(citation["chunk_id"] in ids and f"[{citation['chunk_id']}]" in (result.get("answer") or "")
                                  for citation in result.get("citations", []))
            expected = result.get("status") == case["expected_status"]
            passed = (expected and result.get("embedding_mode") == "bkai" and valid_citations
                      and result.get("model_version") == report["config"]["model_id"]
                      and result.get("snapshot_id") == report["snapshot_id"]
                      and (case["expected_status"] != "ANSWERED" or bool(result.get("citations"))) and not result.get("error"))
            report["cases"].append({"id": case["id"], "contract_pass": passed, "result": result,
                                    "semantic_review": "NOT_PERFORMED"})
            if result.get("status") == "ERROR" and getattr(runtime, "last_provider_response", None):
                report["cases"][-1]["provider_response_for_debug"] = runtime.last_provider_response
            report["budget"] = budget.summary()
            save(output, report)
            print(case["id"], result.get("status"), "contract=" + str(passed), flush=True)
            if result.get("status") == "ERROR":
                raise RuntimeError("Runtime trả ERROR; không tự retry")
        report["status"] = "COMPLETE" if all(case["contract_pass"] for case in report["cases"]) else "FAIL"
        return 0 if report["status"] == "COMPLETE" else 1
    except Exception as error:
        report["status"], report["error_type"] = "ERROR", type(error).__name__
        return 2
    finally:
        report["budget"] = budget.summary()
        save(output, report)
        runtime.close()


def score(dataset, collected, scorer, behavior, report, output, budget):
    if collected.get("mock") is not False:
        raise ValueError("Score chỉ nhận report runtime thật")
    if collected.get("dataset_manifest_sha256") != dataset.manifest_hash:
        raise ValueError("Runtime report khác dataset version")
    if collected.get("status") not in {"COMPLETE", "FAIL"}:
        raise ValueError("Runtime report chưa hoàn tất, không score giả")
    raw = {case["id"]: case["result"] for case in collected["cases"]}
    if len(raw) != len(collected["cases"]):
        raise ValueError("Runtime report trùng ID")
    if set(case["id"] for case in dataset.cases) - set(raw):
        raise ValueError("Thiếu kết quả runtime")
    for case in dataset.cases:
        result = raw[case["id"]]
        if (result.get("embedding_mode") != "bkai" or result.get("model_version") != collected["config"]["model_id"]
                or result.get("snapshot_id") != collected["snapshot_id"]):
            raise ValueError("Runtime result khác model/snapshot/embedding contract")
    report["runtime_identity"] = {key: collected.get(key) for key in (
        "source_sha256", "prompt_version", "kb_manifest_sha256", "snapshot_id", "runtime_config")}
    report.update({"command": "score", "milestone": "G4-P-HARNESS", "status": "RUNNING", "cases": [],
                   "quality_gate": "NOT_CONFIGURED", "behavior_in_ragas_mean": False})
    save(output, report)
    try:
        for case in dataset.cases:
            result = raw[case["id"]]
            if result.get("question") != case["question"] or result.get("status") == "ERROR":
                raise ValueError("Kết quả runtime không tương thích")
            entry = {"id": case["id"], "kind": case["kind"], "status": "RUNNING", "metrics": {}}
            report["cases"].append(entry)
            def checkpoint(metrics, *, faithfulness_trace=None):
                entry["metrics"] = metrics
                if faithfulness_trace:
                    entry["faithfulness_trace"] = faithfulness_trace
                report["budget"] = budget.summary()
                save(output, report)
            if case["kind"] == "answerable":
                if result["status"] != "ANSWERED":
                    entry.update({"status": "FAIL", "reason": "ANSWERABLE_REFUSED", "metrics": None})
                else:
                    entry["metrics"] = asyncio.run(scorer.score(case, result, checkpoint))
                    entry["status"] = "SCORED"
                    required = set(report.get("selected_metrics", ()))
                    if required and set(entry["metrics"]) != required:
                        raise ValueError("Thiếu hoặc thừa metric yêu cầu")
            else:
                entry.update(behavior(case, result, dataset.rubrics[case["id"]]))
            report["budget"] = budget.summary()
            save(output, report)
        report["status"] = "COMPLETE" if all(case["status"] == "SCORED" for case in report["cases"]) else "FAIL"
        if (report["status"] == "COMPLETE" and any(case["kind"] == "answerable" for case in dataset.cases)
                and set(report.get("selected_metrics", ())) != {"faithfulness", "answer_relevancy", "context_precision", "context_recall"}):
            report["status"] = "PARTIAL"
        return 0 if report["status"] == "COMPLETE" else 1
    except Exception as error:
        report["status"], report["error_type"] = "ERROR", type(error).__name__
        return 2
    finally:
        report["budget"] = budget.summary()
        save(output, report)
