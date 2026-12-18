from evaluation.io import save

def collect_fresh(dataset, runtime, report, output, budget):
    if output.exists():
        raise FileExistsError("CI yêu cầu thư mục evaluation mới")

    report.update({
        "command": "collect",
        "scope": "local_diagnostic",
        "status": "RUNNING",
        "cases": [],
        "release_eligible": False
    })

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
                print("RECORDED_ERROR_CONTINUING", flush=True)
        report["status"] = "COMPLETE" if all(case["contract_pass"] for case in report["cases"]) else "FAIL"
        return 0 if report["status"] == "COMPLETE" else 1
    except Exception as error:
        report["status"], report["error_type"] = "ERROR", type(error).__name__
        return 2
    finally:
        report["budget"] = budget.summary()
        save(output, report)
        runtime.close()

