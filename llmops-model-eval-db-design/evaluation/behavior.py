"""Behavior tách riêng mean Ragas; kiểm status/citation trước khi nhờ judge."""
import json
from .judge import parse_json


def score_behavior(case, result, rubric, judge):
    if result.get("status") != case["expected_status"]:
        return {"status": "FAIL", "rubric_pass": False, "reason": "Runtime status khác kỳ vọng", "judge_called": False}
    judge.phase = "behavior"
    prompt = json.dumps({"instruction": "Chấm RAG output theo rubric, không chấm gold. Mỗi rule phải có một boolean. Chỉ xuất {criteria:{rule:boolean},reason:string}. Không dùng kiến thức ngoài contexts.",
        "question": case["question"], "response": result["answer"], "expected_behavior": case["reference"],
        "retrieved_contexts": [hit["payload"]["text_raw"] for hit in result["retrieved_contexts"]], "rules": rubric["rules"]}, ensure_ascii=False)
    response = parse_json(judge.text(prompt))
    criteria = response.get("criteria")
    if (not isinstance(criteria, dict) or set(criteria) != set(rubric["rules"])
            or not all(type(value) is bool for value in criteria.values()) or not isinstance(response.get("reason"), str)):
        raise ValueError("Behavior judge sai schema")
    passed = all(criteria.values())
    return {"status": "SCORED" if passed else "FAIL", "rubric_pass": passed, "criteria": criteria, "reason": response["reason"], "judge_called": True}
