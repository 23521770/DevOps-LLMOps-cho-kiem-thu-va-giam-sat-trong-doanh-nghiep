"""Read completed worker evidence and produce local_trial_40 gate input; no model calls.
Usage: python3 summarize_ollama.py DATASET COLLECT SCORE --out FILE
Does not write on invalid/incomplete input; exit 2 on invalid evidence, 0 on saved report.
Run ci/check-local-runtime-gate.py separately for actual gate exit 0/1/2.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

METRICS=("faithfulness","answer_relevancy","context_precision","context_recall")

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def index(rows):
    result={r["id"]:r for r in rows}
    if len(result)!=len(rows):
        raise ValueError("Duplicate case ID")
    return result

def summarize(dataset,collect,score):
    rows=index(dataset)
    actual=index(collect["cases"])
    scored=index(score["cases"])
    answerable={i for i,r in rows.items() if r["kind"]=="answerable"}
    if len(rows)!=40 or len(answerable)!=27 or len(set(rows)-answerable)!=13:
        raise ValueError("Wrong dataset scope")
    if set(actual)!=set(rows) or set(scored)!=answerable:
        raise ValueError("Incomplete/incompatible case IDs")
    if any(r.get("status") in (None,"RUNNING") for r in (collect,score)) or any(r.get("status") in (None,"RUNNING") for r in scored.values()):
        raise ValueError("Nonterminal report")
    if collect.get("mock") is not False or score.get("mock") is not False:
        raise ValueError("Mock or unverified report")
    if not collect.get("dataset_manifest_sha256") or collect["dataset_manifest_sha256"]!=score.get("dataset_manifest_sha256"):
        raise ValueError("Dataset manifest mismatch")
    if not all(isinstance(c.get("contract_pass"),bool) for c in actual.values()):
        raise ValueError("Missing contract")
    values=[]
    for i,c in scored.items():
        if c["status"]!="SCORED":
            continue
        if actual[i]["result"]["status"]!="ANSWERED":
            raise ValueError("Scored case has no valid runtime answer")
        m=c.get("metrics")
        if not isinstance(m,dict) or set(m)!=set(METRICS) or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in m.values()):
            raise ValueError("Invalid metric")
        values.append(m)
    averages={k:mean(v[k] for v in values) if values else None for k in METRICS}
    n=sum(c["contract_pass"] for c in actual.values())
    failed=40-n
    decision="FAIL" if failed or len(values)!=27 or averages["faithfulness"] is None or averages["faithfulness"]<.70 or averages["context_recall"] is None or averages["context_recall"]<.75 else "PASS"
    return {"scope":"local_trial_40","total_cases":40,"contract_pass":n,"contract_fail":failed,
            "ragas_answerable_cases":27,"ragas_scored_cases":len(values),"metrics_mean_scored_only":averages,
            "status_counts":dict(Counter(c["result"]["status"] for c in actual.values())),
            "failed_ids":[i for i,c in actual.items() if not c["contract_pass"]],
            "score_status_counts":dict(Counter(c["status"] for c in scored.values())),
            "dataset_manifest_sha256":collect["dataset_manifest_sha256"],
            "decision":decision,"release_eligible":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path)
    p.add_argument("collect",type=Path)
    p.add_argument("score",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        result=summarize([json.loads(x) for x in a.dataset.read_text(encoding="utf-8").splitlines() if x.strip()],read(a.collect),read(a.score))
        result["source_sha256"]={k:hashlib.sha256(getattr(a,k).read_bytes()).hexdigest() for k in ("dataset","collect","score")}
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open("x",encoding="utf-8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    except (OSError,ValueError,KeyError,TypeError) as e:
        p.exit(2,f"Invalid evidence: {e}\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
