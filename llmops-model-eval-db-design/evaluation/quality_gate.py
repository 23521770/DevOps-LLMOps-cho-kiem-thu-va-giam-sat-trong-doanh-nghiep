"""So sánh report CI với baseline cùng cấu hình. Exit 0 PASS, 1 FAIL, 2 ERROR."""
import argparse
import math
from pathlib import Path
import re

from .io import read

METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")


def scores(report, allow_subset=False):
    if (report["command"], report["split"], report["mock"]) != ("score", "ci", False):
        raise ValueError("Cần report score thật trên CI")
    if report["status"] not in {"COMPLETE", "FAIL"}:
        raise ValueError("Report chưa chấm xong")
    ids = report["selected_ids"]
    rows = report["cases"]
    if not allow_subset and (len(ids) != 50 or len(set(ids)) != 50 or [row["id"] for row in rows] != ids):
        raise ValueError("Report phải có đủ 50 ca CI theo manifest")
    elif allow_subset and (len(ids) < 1 or len(set(ids)) != len(ids) or [row["id"] for row in rows] != ids):
        raise ValueError("Report danh sách ca không hợp lệ")
    values = {metric: [] for metric in METRICS}
    for row in rows:
        if row["kind"] != "answerable":
            raise ValueError("CI Ragas chỉ nhận ca answerable")
        if row["status"] == "FAIL" and row.get("reason") == "ANSWERABLE_REFUSED":
            for metric in METRICS:
                values[metric].append(0.0)
            continue
        if row["status"] != "SCORED" or set(row["metrics"]) != set(METRICS):
            raise ValueError("Thiếu kết quả chấm")
        for metric in METRICS:
            score = row["metrics"][metric]
            if type(score) not in (float, int) or not math.isfinite(score) or not -1 <= score <= 1:
                raise ValueError("Điểm metric ngoài phạm vi")
            values[metric].append(score)
    return {metric: math.fsum(series) / len(series) for metric, series in values.items()}


def evaluate(baseline, candidate, max_drop, allow_subset=False):
    if not math.isfinite(max_drop) or not 0 <= max_drop <= 1:
        raise ValueError("Ngưỡng suy giảm phải trong [0,1]")
    for key in ("dataset_manifest_sha256", "config_sha256"):
        for label, report in (("Baseline", baseline), ("Candidate", candidate)):
            value = report.get(key)
            if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
                raise ValueError(f"{label} thiếu hoặc có SHA-256 không hợp lệ: {key}")
        if baseline[key].lower() != candidate[key].lower():
            raise ValueError("Baseline và candidate khác " + key)
    if not allow_subset:
        if baseline["selected_ids"] != candidate["selected_ids"]:
            raise ValueError("Baseline và candidate khác selected_ids")
        before, after = scores(baseline, allow_subset=False), scores(candidate, allow_subset=False)
    else:
        # Lấy tập ca chung giữa baseline và candidate để so sánh đối ứng
        common_ids = [cid for cid in candidate["selected_ids"] if cid in baseline["selected_ids"]]
        if not common_ids:
            raise ValueError("Không có ID chung giữa baseline và candidate")
        baseline_filtered = dict(baseline)
        baseline_filtered["selected_ids"] = common_ids
        baseline_filtered["cases"] = [c for c in baseline["cases"] if c["id"] in common_ids]
        candidate_filtered = dict(candidate)
        candidate_filtered["selected_ids"] = common_ids
        candidate_filtered["cases"] = [c for c in candidate["cases"] if c["id"] in common_ids]
        before, after = scores(baseline_filtered, allow_subset=True), scores(candidate_filtered, allow_subset=True)

    # Dung sai chỉ cho sai số float tại đúng biên; không nới ngưỡng policy.
    regressions = [metric for metric in METRICS if before[metric] - after[metric] > max_drop + 1e-12]
    return regressions, before, after


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--max-drop", type=float, required=True)
    parser.add_argument("--allow-subset", action="store_true", help="Cho phép so sánh trên tập test cases chung (subset)")
    args = parser.parse_args(argv)
    try:
        regressions, before, after = evaluate(read(args.baseline), read(args.candidate), args.max_drop, allow_subset=args.allow_subset)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("ERROR", error)
        return 2
    print("FAIL" if regressions else "PASS", {"regressions": regressions, "baseline": before, "candidate": after})
    return int(bool(regressions))


if __name__ == "__main__":
    raise SystemExit(main())
