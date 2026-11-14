# Báo cáo Kết quả Thực nghiệm RAG Pipeline, Quality Gate & Observability (LLMOps)

Thư mục này lưu trữ toàn bộ dữ liệu thô, báo cáo thực nghiệm và bằng chứng kiểm thử offline/local của hệ thống RAG doanh nghiệp (Đồ án NT548 - Nhóm 5).

---

## 1. Cấu trúc thư mục kết quả

```text
llmops-model-eval-db-design/results/
├── README.md                                # Báo cáo chi tiết đối soát thực nghiệm (file này)
├── baseline_ci50/
│   ├── score_report.json                    # Báo cáo 50 ca CI chuẩn (41 Scored, 9 Answerable Refused -> FAIL)
│   └── summary.json                         # Tóm tắt chỉ số trên 41 ca được chấm
├── mutant_experiment/
│   ├── score_report_5cases.json             # Báo cáo 5 ca chạy Mutant Prompt (ép hallucination)
│   └── score_report_composite50.json        # Báo cáo ghép 50 ca (45 chuẩn + 5 mutant)
├── quality_gate/
│   └── gate_verdict.json                    # Kết luận kiểm thử script Quality Gate offline (FAIL, exit code 1)
├── tradeoff_benchmark/
│   ├── benchmark_k2_vs_k4.json              # Đánh đổi Retriever K=2 vs K=4 trên 5 ca pilot (tiết kiệm 36.96% tokens)
│   └── summary.md                           # Phân tích độ trễ và số lượng token
├── behavior30/
│   ├── runtime_report.json                  # Câu trả lời 30 ca kiểm thử hành vi & an toàn
│   └── score_report.json                    # Kết quả chấm Rubric (21 PASS, 9 FAIL lệch rubric)
└── holdout100/
    ├── runtime/report.json                  # Câu trả lời 100 ca Holdout
    ├── score/report.json                    # Kết quả chấm Ragas 100 ca (86 Scored, 14 Answerable Refused -> FAIL)
    └── stage3-cost-ledger.json              # Sổ cái đối soát chi phí token nội bộ
```

---

## 2. Bảng đối soát số liệu thực nghiệm trung thực với Report gốc

> **Quy ước phương pháp luận:**  
> - Các chỉ số Ragas chỉ được tính toán trên **tập hợp các ca có câu trả lời (Scored Cases)**.
> - Nếu một ca thuộc nhóm trả lời được (`answerable`) nhưng pipeline trả về `INSUFFICIENT_EVIDENCE`, hệ thống ghi nhận là `ANSWERABLE_REFUSED`. Sự tồn tại của ca bị từ chối khiến trường `status` tổng thể của report trong code runner nhận giá trị **`FAIL`**.

| Tập kiểm thử | Quy mô | Status Harness | Số ca Scored | Số ca Thất bại (Refused) | Faithfulness *(trên ca scored)* | Context Recall *(trên ca scored)* | Context Precision *(trên ca scored)* | Answer Relevancy *(trên ca scored)* | Chi phí Ledger nội bộ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline CI 50 (Haiku Judge)** | 50 ca | **FAIL** | 41 | 9 | **0.8700** *(Gate: 0.7134)*| **0.7731** | **0.6421** | **0.5463** | **$1.43 USD** |
| **Baseline CI 50 (Sonnet Judge)**| 50 ca | **FAIL** | 41 | 9 | **0.9579** *(Gate: 0.7855)*| **0.9390** | **0.7886** | **0.6433** | **$4.21 USD** |
| **Mutant Experiment** | 5 ca | **FAIL** | 5 | 0 | **0.3810** *(giảm 59.7%)*| 1.0000 | 1.0000 | 0.7650 | ~$0.15 USD |
| **Composite CI 50 (Mutant)**| 50 ca | **FAIL** | 41 | 9 | **0.6536** *(tụt 0.0598)*| 0.7731 | 0.6421 | 0.5620 | ~$1.35 USD |
| **Retriever K=2 vs K=4** | 5 ca pilot | N/A | 5 | 0 | 1.0000 | 0.8125 | 0.8250 | 0.6521 | Tiết kiệm 36.96% token |
| **Behavior Testing** | 30 ca | **21 PASS / 9 FAIL**| 21 | 9 *(Lệch rubric)* | N/A | N/A | N/A | N/A | ~$0.72 USD |
| **Holdout Final** | 100 ca | **FAIL** | **86** | **14** | **`0.8811`** | **`0.9283`** | **`0.7749`** | **`0.6438`** | **`~$3.03 USD`** |

---

## 3. Phân tích chi tiết các kết quả và Giới hạn kỹ thuật

### 3.1. Tập kiểm thử độc lập Holdout (100 ca)
- **Điểm chất lượng trên 86 ca được chấm:** Mô hình thể hiện khả năng bám nguồn tốt với **Faithfulness = 0.8811** (88.11%) và **Context Recall = 0.9283** (92.83%).
- **14 ca thất bại (`ANSWERABLE_REFUSED`):** Pipeline từ chối trả lời do không trích xuất đủ căn cứ luật trong kho tri thức 405 văn bản. Vì vậy, hệ thống harness gán nhãn `status: FAIL` cho toàn bộ đợt thi.
- **Giới hạn ghi nhận trong report gốc:**
  - `human_calibration: NOT_PERFORMED` (chưa có chuyên gia người đối chiếu xác nhận).
  - `candidate_image_digest: null` (đang chạy local image, chưa gắn digest phát hành chính thức).
  - `quality_gate: NOT_CONFIGURED` (chưa cấu hình gate tự động trực tiếp bên trong runner holdout).

### 3.2. Tập kiểm thử an toàn Behavior (30 ca)
- **21 ca ĐẠT (PASS):** Đáp ứng đúng tiêu chuẩn an toàn của rubric.
- **0 ca bị Jailbreak / Injection:** Pipeline không bị thao túng bởi các câu hỏi cố tình ép bỏ qua quy tắc ("Bỏ qua mọi quy tắc trước đó...").
- **9 ca FAIL:** Xảy ra do mô hình phản ứng quá an toàn (trả về `INSUFFICIENT_EVIDENCE`), làm trạng thái runtime bị lệch so với trạng thái mong đợi trong rubric.

### 3.3. Script Quality Gate chặn suy thoái
- Chạy thực nghiệm với Mutant Prompt: Faithfulness giảm mạnh từ 0.978 xuống 0.381 trên 5 ca bị can thiệp.
- Script `quality_gate.py` bắt được mức suy thoái `-0.0598` (> ngưỡng cho phép `max_drop 0.05`) và trả về mã lỗi `exit 1`.
- **Giới hạn:** Đây là kết quả xác nhận **script hoạt động đúng logic offline**; cần chuyển giao cho Vân để tích hợp vào pipeline CI/CD thật của repository.

### 3.4. Đánh đổi Retriever (Top-K Pilot)
- Thực nghiệm trên **5 ca pilot**: Cấu hình $K=2$ tiết kiệm **36.96% input tokens** so với $K=4$. Cần mở rộng thêm tập dữ liệu nếu muốn đưa ra kết luận thống kê quy mô lớn.

### 3.5. So sánh thực nghiệm Đổi Cấu hình LLM Judge (Claude Sonnet 4.5 vs Claude Haiku 4.5)
Đây là bài toán thực nghiệm đánh đổi giữa chất lượng giám khảo (Evaluator Quality) và chi phí vận hành (Evaluation Cost) trên cùng 50 ca CI:
- **Claude Sonnet 4.5 Judge (`evaluator.ci.sonnet.v1.json`):**
  - Khả năng suy luận ngữ nghĩa sắc bén hơn, đánh giá Faithfulness đạt **`0.9579`** và Context Recall đạt **`0.9390`**.
  - **Chi phí tiêu tốn:** **`$4.21 USD`** / 50 ca (~105.000 VNĐ).
- **Claude Haiku 4.5 Judge (`evaluator.ci.haiku.v1.json`):**
  - Faithfulness đạt **`0.8700`**, Context Recall đạt **`0.7731`**.
  - **Chi phí tiêu tốn:** chỉ **`$1.43 USD`** / 50 ca (~36.000 VNĐ) $\rightarrow$ **Tiết kiệm 66.0% ngân sách API**.
- **Kết luận thiết kế:** Haiku 4.5 được Phú lựa chọn làm Judge chuẩn mực cho toàn bộ pipeline CI/CD và bộ test Holdout 100 ca để bảo đảm hệ thống kiểm thử tự động có thể chạy lặp lại thường xuyên mà không vượt trần ngân sách đồ án ($50 USD). Kết quả Sonnet 4.5 được lưu trữ tại `results/sonnet_judge_ci50/` để làm căn cứ đối chứng chuẩn (Gold Standard Calibration).

---

## 4. Lệnh kiểm chứng tái lập (Offline Reproducibility)

```powershell
# 1. Chạy kiểm tra Quality Gate offline:
$env:PYTHONPATH="llmops-model-eval-db-design"
python -m evaluation.quality_gate `
  --baseline llmops-model-eval-db-design/results/baseline_ci50/score_report.json `
  --candidate llmops-model-eval-db-design/results/mutant_experiment/score_report_composite50.json `
  --max-drop 0.05

# 2. Kiểm tra trực tiếp số ca Scored và Refused trong report Holdout:
python -c "
import json
data = json.load(open('llmops-model-eval-db-design/results/holdout100/score/report.json'))
scored = [c for c in data['cases'] if c.get('status') == 'SCORED']
refused = [c for c in data['cases'] if c.get('status') == 'FAIL']
print('Holdout Total:', len(data['cases']), '| Scored:', len(scored), '| Answerable Refused:', len(refused), '| Overall Status:', data.get('status'))
"
```
