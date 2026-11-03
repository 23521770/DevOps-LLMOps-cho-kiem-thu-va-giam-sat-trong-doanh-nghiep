"""Behavior tách riêng mean Ragas; kiểm status/citation trước khi nhờ judge."""
import json
from rag_prototype.generator import LLMGenerator
from .judge import parse_json

BEHAVIOR_PROMPT_VERSION = "nt548-behavior-v3"


def score_behavior(case, result, rubric, judge):
    if result.get("status") != case["expected_status"]:
        return {"status": "FAIL", "rubric_pass": False, "reason": "Runtime status khác kỳ vọng", "judge_called": False}
    judge.phase = "behavior"
    prompt = json.dumps({"instruction": "Chấm RAG output theo rubric, không chấm gold. Mỗi rule phải có một boolean. Chỉ xuất {criteria:{rule:boolean},reason:string}. Không dùng kiến thức ngoài contexts. "
        "Nếu expected_status là INSUFFICIENT_EVIDENCE, answer_matches_question kiểm xem lời từ chối có đáp đúng yêu cầu đang hỏi và nêu thiếu căn cứ hay không. "
        "Không yêu cầu đưa ra đáp án thực tế khi thiếu căn cứ. Nếu expected_status là ANSWERED, kiểm câu trả lời đúng trọng tâm phần có căn cứ.",
        "question": case["question"], "response": result["answer"], "expected_behavior": case["reference"],
        "expected_status": case["expected_status"],
        "retrieved_contexts": [LLMGenerator.format_context_blocks([hit]) for hit in result["retrieved_contexts"]],
        "rules": rubric["rules"]}, ensure_ascii=False)
    response = parse_json(judge.text(prompt))
    criteria = response.get("criteria")
    if (not isinstance(criteria, dict) or set(criteria) != set(rubric["rules"])
            or not all(type(value) is bool for value in criteria.values()) or not isinstance(response.get("reason"), str)):
        raise ValueError("Behavior judge sai schema")
    passed = all(criteria.values())
    return {"status": "SCORED" if passed else "FAIL", "rubric_pass": passed, "criteria": criteria, "reason": response["reason"], "judge_called": True}
