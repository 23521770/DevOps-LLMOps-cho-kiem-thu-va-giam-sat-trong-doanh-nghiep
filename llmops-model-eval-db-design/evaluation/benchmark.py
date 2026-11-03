"""Tổng hợp benchmark từ cặp report collect/score đã lưu, không gọi model."""
import argparse
from pathlib import Path
from statistics import mean

from .io import digest, read, save


def summarize(runtime_path, score_path):
    runtime, score = read(runtime_path), read(score_path)
    runtime_hash = digest(runtime_path)
    if score["runtime_report_sha256"] != runtime_hash:
        raise ValueError("Report score không thuộc runtime này")
    if (runtime["command"], score["command"]) != ("collect", "score"):
        raise ValueError("Cần một report collect và một report score")
    for report in (runtime, score):
        if report["mock"] is not False or report["status"] != "COMPLETE":
            raise ValueError("Cần report thật đã hoàn thành")
    for key in ("split", "dataset_manifest_sha256", "selected_ids"):
        if runtime[key] != score[key]:
            raise ValueError("Report khác " + key)
    ids = score["selected_ids"]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Danh sách ca rỗng hoặc trùng")
    metrics = score["selected_metrics"]
    for report in (runtime, score):
        if [row["id"] for row in report["cases"]] != ids:
            raise ValueError("Danh sách ca trong report không đầy đủ")
    if any(row["status"] != "SCORED" or set(row["metrics"]) != set(metrics) for row in score["cases"]):
        raise ValueError("Chỉ tổng hợp lượt đã chấm đủ metric Ragas")
    rows = []
    for collected, scored in zip(runtime["cases"], score["cases"], strict=True):
        rows.append({"id": scored["id"], "metrics": scored["metrics"],
                     "latency_ms": collected["result"]["latency_ms"],
                     "contract_pass": collected["contract_pass"]})
    return {
        "schema_version": "nt548-benchmark-v1", "split": score["split"], "case_count": len(rows),
        "dataset_manifest_sha256": score["dataset_manifest_sha256"],
        "runtime_report_sha256": runtime_hash, "score_report_sha256": digest(score_path),
        "runtime_identity": score["runtime_identity"],
        "evaluator_id": score["evaluator_id"], "evaluator_config_sha256": score["config_sha256"],
        "candidate_image_digest": score.get("candidate_image_digest"),
        "mean_metrics": {name: mean(row["metrics"][name] for row in rows) for name in metrics},
        "mean_latency_ms": mean(row["latency_ms"] for row in rows),
        "estimated_usage_usd": {report["command"]: report["budget"]["known_usage_estimate_usd"]
                                for report in (runtime, score)},
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--score", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("Chọn output mới để giữ report cũ")
        save(args.output, summarize(args.runtime, args.score))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Benchmark dừng: {error}\n")


if __name__ == "__main__":
    main()
