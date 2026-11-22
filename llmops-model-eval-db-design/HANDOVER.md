# TÀI LIỆU BÀN GIAO KẾT QUẢ THỰC NGHIỆM RAG PIPELINE & LLMOPS
**Người thực hiện (Owner):** Trần Gia Phú (`giaphu39`)  
**Dự án:** NT548 - Đồ án DevOps & LLMOps (Nhóm 5)  
**Trạng thái bàn giao:** Image và bundle đã qua kiểm local. Sẵn sàng bàn giao kỹ thuật cho Phúc và Vân để tích hợp và nghiệm thu trên môi trường đích.
**Ngày cập nhật:** 22/11/2026

**Phạm vi:** Bàn giao toàn bộ kết quả thực nghiệm offline/local, mã nguồn RAG, dataset và harness evaluator cho Vân (CI/CD), Phúc (Kubernetes/Deployment) và Lân (Hạ tầng AWS).

---

## 1. TỔNG KẾT PHẠM VI & TRẠNG THÁI BÀN GIAO

| Cấu phần | Trạng thái thực tế trong repo | Việc đã hoàn thành | Giới hạn & Phần còn mở để nghiệm thu nhóm |
| :--- | :---: | :--- | :--- |
| **1. RAG Core Serving** | `Đạt kiểm local` *(RAG-02 tiếp tục mở)* | • Pipeline RAG hoàn chỉnh (BKAI Embedding CPU + Qdrant + Claude Haiku Bedrock).<br>• Docker image `nt548-rag-runtime:local`, service FastAPI `/ask`, `/health/ready`. | • Chưa đo toàn job 2 vCPU / 4 GiB trên môi trường Kubernetes production.<br>• Chờ Phúc và Lân tích hợp deployment trên cụm EC2. |
| **2. Dataset & Rubrics** | `Đạt chuẩn bị data` *(G4-P-01)* | • Bộ dữ liệu 230 ca v1.1 khóa mã băm manifest SHA-256.<br>• Đủ 4 splits: Dev 50, CI 50, Holdout 100, Behavior 30. | • Chưa có chữ ký nghiệm thu pháp lý từ chuyên gia con người (`human_calibration: NOT_PERFORMED`). |
| **3. Automated Evaluator** | `Đạt kiểm local` | • Harness Ragas + Claude Haiku Judge.<br>• Quản lý chi phí bằng cơ chế Ledger reservation/settlement. | • Đang dùng Judge tự động (LLM-as-a-Judge), chưa hiệu chỉnh tương quan với con người. |
| **4. Quality Gate** | `Đạt kiểm offline` *(EVAL-02)* | • Script `quality_gate.py` bắt lỗi suy thoái thành công.<br>• Thử nghiệm Mutant Prompt làm Faithfulness tụt -59.7% $\rightarrow$ Script trả về `FAIL exit 1`. | • **Mới kiểm chứng script offline**; chưa chứng minh pipeline CI/CD (GitHub Actions/Jenkins của Vân) chặn release thật. |
| **5. Retriever Trade-off** | `Đạt pilot 5 ca` | • Thực nghiệm trên **5 ca pilot**, cấu hình $K=2$ tiết kiệm **36.96% input tokens** so với $K=4$. | • Quy mô mới ở mức 5 ca pilot, chưa mở rộng thành bộ benchmark 50 ca hoàn chỉnh. |
| **6. Behavior 30 ca** | `Đạt 21/30 ca (70%)` | • 21 ca đạt rubric an toàn.<br>• 5/10 ca injection được chấm rubric. | • **9 ca FAIL** do trạng thái runtime khác kỳ vọng rubric, gồm 5/10 ca injection dừng trước judge. |
| **7. Holdout 100 ca** | `Đạt chấm 86 ca` *(Overall FAIL)* | • Chấm được 86 ca trả lời: Faithfulness **0.8811**, Context Recall **0.9283**.<br>• Không phát sinh lỗi runtime crash. | • **14 ca thất bại (`ANSWERABLE_REFUSED`)**: Câu hỏi thuộc nhóm answerable nhưng RAG từ chối do thiếu ngữ cảnh $\rightarrow$ Overall status của đợt thi là **`FAIL`** theo tiêu chuẩn harness. |
| **8. Observability** | `Đã xác minh trace local` | • Arize Phoenix chạy local port 6006 ghi nhận đủ Root Span `rag.ask` và 4 sub-spans. | • Cần bổ sung trace/metrics khi chạy trên cụm K8s tập trung. |

---

## 2. BẢNG SỐ LIỆU ĐỐI SOÁT TRUNG THỰC VỚI REPORT GỐC

> **Lưu ý quan trọng về phương pháp tính:**  
> Các chỉ số Ragas (Faithfulness, Recall, Precision, Relevancy) **chỉ được tính trên tập các ca có câu trả lời (Scored Cases)**. Các ca bị từ chối trả lời (`ANSWERABLE_REFUSED`) không thể tính điểm bám nguồn và được hệ thống ghi nhận là thất bại (`FAIL`).

| Tập dữ liệu | Quy mô | Trạng thái Harness | Số ca Scored | Số ca Thất bại (Refused) | Faithfulness *(trên ca scored)* | Context Recall *(trên ca scored)* | Context Precision *(trên ca scored)* | Answer Relevancy *(trên ca scored)* | Chi phí đối soát Ledger |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline CI 50 (Haiku Judge)** | 50 ca | **FAIL** | 41 | 9 *(Answerable Refused)* | **0.8699** | **0.9431** | **0.7825** | **0.6661** | **$1.43 USD** |
| **Baseline CI 50 (Sonnet Judge)**| 50 ca | **FAIL** | 41 | 9 *(Answerable Refused)* | **0.9579** | **0.9390** | **0.7886** | **0.6433** | **$4.21 USD** |
| **Mutant Experiment** | 5 ca | **FAIL** | 5 | 0 | **0.3806** *(tụt 59.7%)* | 1.0000 | 1.0000 | 0.7645 | ~$0.15 USD |
| **Composite CI 50 (Mutant)**| 50 ca | **FAIL** *(Gate vi phạm)*| 41 | 9 *(Answerable Refused)* | **0.7971** | 0.9431 | 0.7825 | 0.6724 | ~$1.35 USD |
| **Retriever K=2 vs K=4** | 5 ca pilot | N/A | 5 | 0 | 1.0000 | 0.8125 | 0.8250 | 0.6521 | Tiết kiệm 36.96% token |
| **Behavior 30 ca** | 30 ca | **21 PASS / 9 FAIL** | 21 PASS | 9 FAIL *(lệch rubric)* | N/A | N/A | N/A | N/A | ~$0.72 USD |
| **Holdout 100 ca** | 100 ca | **FAIL** *(do 14 ca refused)* | **86** | **14 *(Answerable Refused)*** | **`0.8811`** | **`0.9283`** | **`0.7749`** | **`0.6438`** | **`~$3.03 USD`** |

**Cách tính quality gate.** Gate gán 0 cho 9 ca `ANSWERABLE_REFUSED` trong 50 ca CI. Với baseline Haiku, context recall là **0.7733** theo gate và **0.9431** trên 41 ca được chấm. Faithfulness theo gate đi từ 0.7134 (baseline) xuống 0.6536 (composite mutant), giảm 0.0598. Baseline tự so sánh trả `PASS` vì không suy giảm. Phú và Vân còn cần chốt điều kiện chất lượng tối thiểu để release.

*Ghi chú về chi phí:* Số tiền trên là số liệu đối soát nội bộ (Internal Token Ledger Reservation/Settlement), tổng tích lũy hiện tại khoảng **~29.56 USD**, không phải hóa đơn AWS Billing chính thức.

---

## 3. DANH MỤC FILE & ĐƯỜNG DẪN BÀN GIAO CHO NHÓM

### 3.1. Dữ liệu thô và Report gốc (Không chỉnh sửa)
- **Báo cáo Holdout 100 ca:**
  - Runtime: [results/holdout100/runtime/report.json](results/holdout100/runtime/report.json)
  - Score: [results/holdout100/score/report.json](results/holdout100/score/report.json) *(line 142 ghi rõ `status: FAIL`, `human_calibration: NOT_PERFORMED`, `quality_gate: NOT_CONFIGURED`)*
- **Báo cáo Behavior 30 ca:**
  - [results/behavior30/score_report.json](results/behavior30/score_report.json) *(21 ca PASSED, 9 ca FAIL)*
- **Báo cáo Baseline CI 50 ca (Haiku Judge):**
  - [results/baseline_ci50/score_report.json](results/baseline_ci50/score_report.json) *(41 Scored, 9 Refused, $1.43 USD)*
- **Báo cáo Đối chứng CI 50 ca (Sonnet Judge):**
  - [results/sonnet_judge_ci50/score/report.json](results/sonnet_judge_ci50/score/report.json) và [summary.json](results/sonnet_judge_ci50/summary.json) *(41 Scored, 9 Refused, $4.21 USD, Faithfulness 0.9579)*
- **Báo cáo Mutant Quality Gate:**
  - [results/quality_gate/gate_verdict.json](results/quality_gate/gate_verdict.json)
- **Báo cáo Trade-off Retriever:**
  - [results/tradeoff_benchmark/tradeoff_summary.json](results/tradeoff_benchmark/tradeoff_summary.json) *(5 ca pilot)*

### 3.2. Danh tính image và KB bàn giao

| Thành phần | Giá trị và trạng thái |
|---|---|
| Source và image | Dockerfile của PR #35 tại `9f7143694ff1598dfb960dffdb8603004ac11ec2`. Image local `sha256:b377ca8c13538ec9d3b5470f3eb3796a54d581498ce6a1b77d620d54a13377e4` đã chạy với Torch `2.10.0+cpu`. Digest registry đang chờ đối soát. |
| KB | Snapshot `ec48164d5b2508de0aad`, 405 văn bản, 21.904 chunks, Qdrant `1.19.2`. Ba file `bundle.json`, `kb-manifest.json` và `collection.snapshot` ở `artifacts/ci/kb-handoff-31124-26020/runtime/kb-release-handoff/`. Export, inspect và restore đạt. |
| Kiểm trên image đích | Lần kiểm lại dùng đúng image và bundle đã xuất: 98 test trong image đạt; smoke HTTP 8/8 ca trước restart và 8/8 ca sau restart, cùng snapshot và generator mock. Job `PASS` (exit 0); cleanup exit 0. |
| Embedding | `bkai-foundation-models/vietnamese-bi-encoder`, revision `84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0`, 768 chiều và PyVi. |
| Generator và judge | Smoke HTTP dùng generator mock. Model sinh câu trả lời dự kiến và judge của baseline Haiku dùng `us.anthropic.claude-haiku-4-5-20251001-v1:0`. |
| Dataset evaluation | v1.1, 230 ca (50 Dev, 50 CI, 100 Holdout, 30 Behavior). SHA-256 manifest trong report CI là `40bb3fe040790248dbfc6ac789cae6d2d12316056e2ae4620a5eb6570c11764c`. |

Khi bàn giao, gửi đủ ba file KB cùng `report.json`, `smoke.json` và `smoke-warm.json` từ `artifacts/ci/kb-handoff-recheck-32377-26906/`. Quy trình chạy lại ở [hướng dẫn local](rag_prototype/GUIDE_LOCAL.md#xuất-bundle-kb-cho-một-phiên-bản-bàn-giao). Phúc và Vân tiếp nhận kiểm tích hợp trên Kubernetes/CI theo [checklist](../docs/evidence/README.md).

### 3.3. Mã nguồn bàn giao
- **Core RAG Service:** `llmops-model-eval-db-design/rag_prototype/` (FastAPI service, pipeline, generator).
- **Harness & Quality Gate:** `llmops-model-eval-db-design/evaluation/` (`quality_gate.py`, `runner.py`, `judge.py`, `budget.py`).

---

## 4. KẾ HOẠCH BÀN GIAO & CÁC BƯỚC CẦN LÀM TIẾP VỚI NHÓM

Để hoàn tất nghiệm thu chính thức các mục `RAG-02`, `EVAL-01`, `EVAL-02`, Phú cần phối hợp với nhóm thực hiện 4 bước sau:

1. **Làm việc với Vân (CI/CD):**
   - Thống nhất ngưỡng suy giảm của quality gate và điều kiện chất lượng tối thiểu, gồm tỷ lệ từ chối sai tối đa.
   - Chọn file baseline chuẩn mực để cố định vào repo.
   - Cắm script `quality_gate.py` vào workflow GitHub Actions / Jenkins thật để kiểm chứng khả năng tự động chặn PR.
2. **Làm việc với Phúc (Kubernetes Deployment):**
   - Bàn giao digest image đích cùng bundle đã verify, sau đó đo tài nguyên trên máy đích.
   - Chạy thử nghiệm trên cụm Kubernetes EC2 thật để đóng mục `RAG-02` (Serving API & Health contract).
3. **Làm việc với Lân (AWS & Bảo mật):**
   - Xác nhận quyền IAM Bedrock thông qua Role/Instance Profile trên AWS thay vì dùng token tĩnh.
   - Đối soát chi phí thực tế trên AWS Billing Console so với Sổ cái Ledger nội bộ.
4. **Cập nhật Báo cáo đồ án:**
   - Đưa bảng số liệu đối soát trung thực vào báo cáo, nêu rõ các phát hiện kỹ thuật: RAG bám nguồn rất tốt trên các câu trả lời được (Faithfulness 88.11%), nhưng độ bao phủ của kho tri thức (KB) cần được cải thiện để giảm tỷ lệ 14% từ chối (`ANSWERABLE_REFUSED`).
