"""Generate report charts offline from the checked historical/observed summary."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--summary", type=Path, default=Path(__file__).with_name("summary.json"))
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name("charts"))
    args=parser.parse_args()
    d=json.loads(args.summary.read_text())
    args.out.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False,"figure.facecolor":"white","axes.labelcolor":"#263442","xtick.color":"#263442","ytick.color":"#263442"})
    colors=["#2563A5","#128578","#C18432"]
    def save(fig,name):
        fig.savefig(args.out/name,dpi=180,bbox_inches="tight",pad_inches=.15,facecolor="white")
        plt.close(fig)
    metrics=["faithfulness","answer_relevancy","context_precision","context_recall"]
    fig,ax=plt.subplots(figsize=(8.2,3.5),layout="constrained")
    for i,(label,vals) in enumerate([("Haiku CI (41/50)",d["haiku"]["mean_scored_only"]),("Sonnet CI (41/50)",d["sonnet"]["mean_scored_only"]),("Holdout Haiku (86/100)",d["holdout"]["mean"])]):
        x=np.arange(4)+(i-1)*.25
        ax.bar(x,[vals[k] for k in metrics],width=.23,label=label,color=colors[i])
    ax.set_xticks(range(4),["Faithfulness","Answer\nRelevancy","Context\nPrecision","Context\nRecall"])
    ax.set_ylim(0,1.12);ax.set_ylabel("Điểm trung bình");ax.legend(loc="upper center",ncol=3,fontsize=9,frameon=False)
    ax.grid(axis="y",alpha=.18);ax.set_axisbelow(True)
    save(fig,"ragas-bedrock.png")
    fig,axs=plt.subplots(1,2,figsize=(8.2,3.3),layout="constrained")
    g=d["gate"]["full_ci50_composite_comparison"]
    val=[g["baseline_mean"]["faithfulness"],g["composite_candidate_mean"]["faithfulness"]]
    bars=axs[0].bar(["Baseline","Composite mutant"],val,color=[colors[0],"#C74D4D"],width=.55)
    threshold=val[0]-d["gate"]["max_drop_threshold"]
    axs[0].axhline(threshold,linestyle="--",color="#374151",label="Mức tối thiểu 0,6634")
    axs[0].bar_label(bars,labels=[f"{x:.4f}" for x in val],padding=3)
    axs[0].set_ylim(0,.85);axs[0].legend(fontsize=8,loc="lower center",frameon=False);axs[0].set_title("Gate lịch sử CI-50")
    axs[0].set_ylabel("Faithfulness (tính cả ca từ chối)")
    o=d["ollama"]; bars=axs[1].bar(["Contract PASS","Contract FAIL"],[o["contract_pass"],o["contract_fail"]],color=[colors[1],"#C74D4D"],width=.55)
    axs[1].bar_label(bars,labels=["37/40 (92,5%)","3/40 (7,5%)"],padding=3)
    axs[1].set_ylim(0,46);axs[1].set_title("Azure + Ollama thử nghiệm 40 ca")
    axs[1].set_ylabel("Số câu")
    save(fig,"quality-gate-runtime.png")
    cfg=d["tradeoff"]["configurations"]
    keys=list(cfg)
    labels=["K=4\nGrounded","K=2\nGrounded","K=4\nMutant"]
    fig,axs=plt.subplots(1,3,figsize=(8.8,3.2),layout="constrained")
    for ax,field,title,unit,scale,ymax,fmt in [(axs[0],"mean_faithfulness","Chất lượng","Faithfulness",1,1.2,".3f"),(axs[1],"mean_latency_ms","Độ trễ","Giây",.001,6.6,".2f"),(axs[2],"mean_input_tokens","Token","Input token",1,3800,".0f")]:
        vals=[cfg[k][field]*scale for k in keys]; bars=ax.bar(labels,vals,color=[colors[0],colors[1],"#C74D4D"],width=.55)
        ax.bar_label(bars,labels=[format(v,fmt) for v in vals],padding=3,fontsize=9);ax.set_ylim(0,ymax);ax.set_ylabel(unit);ax.set_title(title)
        ax.tick_params(axis="x",labelsize=8);ax.grid(axis="y",alpha=.15);ax.set_axisbelow(True)
    save(fig,"retriever-prompt-tradeoff.png")
    fig,ax=plt.subplots(figsize=(5.9,2.8),layout="constrained")
    vals=[d["haiku"]["estimated_usage_usd"],d["sonnet"]["estimated_usage_usd"]];bars=ax.barh(["Haiku 4.5","Sonnet 4.5"],vals,color=colors[:2],height=.45)
    ax.bar_label(bars,labels=[f"${v:.2f}" for v in vals],padding=6);ax.set_xlim(0,5);ax.set_xlabel("USD (ước tính ledger, CI-50)");ax.invert_yaxis()
    save(fig,"judge-cost.png")
if __name__=="__main__": main()
