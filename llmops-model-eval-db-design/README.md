> Tài liệu thiết kế đã được gom về [docs/](../docs/README.md). Bắt đầu từ [kiến trúc tổng thể](../docs/architecture/overview.md) và [kế hoạch nhóm](../docs/project/execution-plan.md). README này tiếp tục hướng dẫn phần RAG/dataset/prototype.

**Phạm vi triển khai:** lệnh prototype/local ở đây chưa tạo dev/staging/production. Xem [thiết kế ba môi trường](../docs/architecture/environments.md) cho namespace/data/credentials/release bindings và promotion; mock/CLI local không thay thế bằng chứng ba môi trường trên cluster.

# Hệ Thống LLMOps Cho Ứng Dụng RAG Doanh Nghiệp (Pháp Luật Đấu Thầu)

> **Chạy prototype GĐ2:** xem [GUIDE.md](rag_prototype/GUIDE.md) để cấu hình BKAI thật, AWS Bedrock, `.env` và Qdrant Docker. Mặc định hiện tại nạp 1 văn bản, 10 Điều đầu từ corpus đã xử lý. Mock chỉ kiểm tra luồng; chương trình không tự fallback từ BKAI sang mock.

**Môn học:** NT548 - Đồ án Thực tập / Phát triển hệ thống  
**Trường:** Đại học Công nghệ Thông tin - ĐHQG-HCM (UIT)  
**Thành viên đảm nhiệm:** Trần Phú — *LLMOps & Automated Evaluation Gate*  

---

## 🗺️ Bản Đồ Cấu Trúc Dự Án (Project Sitemap)

```text
Project/
├── ../docs/                    # Tài liệu tập trung tại thư mục docs ở gốc repo
├── rag_prototype/               # Toàn bộ code và cấu hình demo GĐ2
│   ├── GUIDE.md, README.md      # Hướng dẫn và bắt đầu nhanh
│   ├── run_prototype.py         # CLI chạy demo
│   ├── check_bedrock.py         # Kiểm tra kết nối AWS
│   ├── config.py, chunker.py, embeddings.py, vector_store.py,
│   │   generator.py, pipeline.py, __init__.py
│   ├── compose.yaml, requirements_prototype.txt, .env.example
│   └── tests/                   # Kiểm thử hồi quy, không bắt buộc khi demo
├── crawl_dataset/               # Thu thập và tiền xử lý
├── datasets_raw/                # Corpus, QA và evidence; QA/đáp án không nạp vào Qdrant
│   ├── bidding_knowledge_corpus.jsonl  # 405 văn bản (5 core + 400 distractors); corpus nạp Qdrant cho RAG
│   ├── vietnamese_legal_testset.json   # 999 QA nguồn; tuyển bộ Dev/CI/Holdout cho evaluation
│   ├── testset_ci_gate_100.json        # 100 QA subset CI tạm thời; chưa phải manifest/gate đã tích hợp
│   ├── vibid_lqa_contexts.json         # 298 contexts chứng cứ; đối soát QA, không thay contexts RAG truy xuất
│   ├── vietnamese_legal_corpus.json    # Dữ liệu tải thô (~2,5 GiB); chỉ lưu local, Git bỏ qua
│   └── vietnamese_legal_corpus.jsonl   # Bản sao corpus bidding_knowledge; chỉ lưu local, Git bỏ qua
├── ../docs/reference/          # Tài liệu tự học và mẫu; GPU_CPU_RAM_FOR_AI.md chưa có trong repo
├── verify/                      # Đối soát QA với corpus; không thuộc luồng demo RAG
│   ├── verify_evidence.py        # Audit evidence, đáp án extractive, source/span; chưa xác minh ngữ nghĩa
│   ├── test_verify_evidence.py   # Kiểm thử hồi quy công cụ audit bằng fixtures, không gọi LLM
│   ├── verify_evidence_README.md # Hướng dẫn chạy, đọc trạng thái và giới hạn của audit
│   └── evidence_verification/   # Output tự sinh (Git bỏ qua): summary, QA results, candidates, needs_review
└── README.md
```

---

## 🧭 Hướng Dẫn: Khi Nào Cần Đọc Thư Mục & File Nào?

Dưới đây là bảng tra cứu nhanh giúp bạn và các thành viên trong nhóm biết chính xác cần mở file nào tùy theo nhu cầu:

### 1. Khi cần nắm Bức Tranh Tổng Thể, Phân Công Nhóm & Deadline môn học
👉 **Vào mục lục và kế hoạch:** [docs/](../docs/README.md), [execution-plan.md](../docs/project/execution-plan.md)
* **[`overview.md`](../docs/archive/planning/initial-project-overview.md):** Đọc để đối chiếu tổng quan và lịch phân công ban đầu, danh sách 5 trụ cột (Lân - IaC, Vân - CI/CD, Phú - LLMOps, Kiệt - FinOps/Observability, Phúc - SRE) và bảng tiến độ 9 giai đoạn (GĐ1 $\rightarrow$ GĐ9).
* **[`task.md`](../docs/archive/planning/llmops-responsibilities.md):** Đọc để hiểu chi tiết sứ mệnh của bạn Trần Phú: xây dựng "Cổng kiểm định chất lượng AI" (Quality Gate) để chặn ảo giác (hallucination) trong CI/CD.
* **[`overview_knowledge.md`](../docs/reference/llmops-resources.md):** Đọc khi cần tìm tài liệu tự học, giáo trình DeepLearning.AI, khóa học Qdrant, Ragas, MLflow cho từng tuần.

### 2. Khi cần xem Chi Tiết Thiết Kế Kỹ Thuật (Architecture & Decisions)
👉 **Vào thư mục tài liệu RAG:** [`docs/engineering/llmops/`](../docs/engineering/llmops)
* **[`rag_pipeline_design_report.md`](../docs/engineering/llmops/pipeline-design.md):** **THIẾT KẾ CHUYÊN MÔN RAG.** Đọc khi cần xem thông số kỹ thuật chi tiết:
  * Chiến lược chunking: cắt theo Điều/Khoản, trần $\le 224$ tokens, overlap 32 tokens.
  * Lựa chọn mô hình: Embedding `BKAI Bi-Encoder` (768 chiều), Generator `Claude Haiku 4.5` (Bedrock), Judge `Claude Sonnet 4.5`.
  * Bộ 4 chỉ số Ragas & ngưỡng Quality Gate (Faithfulness $\ge 0.85$, Relevance $\ge 0.80$, Precision $\ge 0.75$, Recall $\ge 0.75$).
  * Ma trận đánh đổi kỹ thuật (Trade-off Matrix) và thiết kế mở rộng Hybrid Search (BM25 + Dense + RRF).
* **[`backup_design.md`](../docs/engineering/llmops/alternatives.md):** Đọc khi hệ thống gặp sự cố cần phương án B (chuyển sang pgvector, local Ollama, fallback embedding BGE-M3/VietLegal-E5).
* **[`RAG Pipeline Architecture and Evaluation Flow.png`](../docs/engineering/llmops/assets/pipeline-evaluation.png):** Sơ đồ kiến trúc luồng dữ liệu 3 pha (Ingestion, Runtime Serving, CI/CD Evaluation).

### 3. Khi cần Chạy Thử Nghiệm hoặc Chỉnh Sửa Code RAG Prototype (GĐ2)
👉 **Xem file:** [`rag_prototype/README.md`](rag_prototype/README.md) và chạy [`run_prototype.py`](rag_prototype/run_prototype.py)
* **[`rag_prototype/README.md`](rag_prototype/README.md):** Đọc để biết cách cấu hình chạy In-memory (không cần Docker), cách dùng Docker Qdrant, cách cấu hình API Key AWS Bedrock / OpenAI / Ollama.
* **[`run_prototype.py`](rag_prototype/run_prototype.py):** Chạy lệnh CLI để test nhanh:
  ```powershell
  Set-Location rag_prototype
  # Mock smoke test: không gọi LLM API hoặc tải BKAI
  python run_prototype.py --fast-test

  # Chế độ chat tương tác từ terminal
  python run_prototype.py --fast-test --interactive
  ```
* **[`rag_prototype/`](rag_prototype):** Mở các file trong này khi cần tùy biến logic:
  * [`chunker.py`](rag_prototype/chunker.py): Tùy chỉnh quy tắc cắt Điều/Khoản và tách từ tiếng Việt.
  * [`vector_store.py`](rag_prototype/vector_store.py): Tùy chỉnh kết nối và truy vấn Qdrant.
  * [`generator.py`](rag_prototype/generator.py): Tùy chỉnh System Prompt chống Hallucination và gọi LLM.

### 4. Khi cần Tải Lại Dữ Liệu hoặc Xem Cách Lọc Dữ Liệu Tri Thức
👉 **Vào thư mục:** [`crawl_dataset/`](crawl_dataset)
* **[`raw_datasets.ipynb`](crawl_dataset/raw_datasets.ipynb):** Đọc/chạy khi cần tải lại kho dữ liệu thô từ HuggingFace `th1nhng0/vietnamese-legal-documents` và `ntphuc149/ViBidLQA`.
* **[`explore_datasets.ipynb`](crawl_dataset/explore_datasets.ipynb):** Đọc khi cần hiểu lý do vì sao trích xuất được file [`bidding_knowledge_corpus.jsonl`](datasets_raw/bidding_knowledge_corpus.jsonl) gồm 405 văn bản (5 văn bản cốt lõi + 400 văn bản gây nhiễu).

### 5. Khi cần Đối Soát Dữ Liệu QA & Chuẩn Bị Ground Truth Testset (GĐ4)
👉 **Vào thư mục:** [`verify/`](verify).
* **[`verify_evidence_README.md`](verify/verify_evidence_README.md):** Hướng dẫn đối soát QA với corpus; 472/999 câu là ứng viên `TEXT_ALIGNED`, chưa được xác minh ngữ nghĩa.
* **[`verify_evidence.py`](verify/verify_evidence.py):** Chạy lại audit khi cập nhật corpus hoặc testset: `python verify/verify_evidence.py --expected-matches 473` từ thư mục dự án này. Số 473 là evidence khớp sau chuẩn hóa/bỏ tiền tố, khác số 472 ứng viên đạt thêm kiểm tra source/span/đáp án.
* **[`test_verify_evidence.py`](verify/test_verify_evidence.py):** Chạy hồi quy: `python -m unittest discover -s verify -p "test_verify_evidence.py" -v`.

### 6. Khi cần Bàn Giao & Phối Hợp với Thành Viên Khác trong Team
* **Gửi bạn Tường Vân (CI/CD):**
  * File [`test_prototype.py`](rag_prototype/tests/test_prototype.py): Để bạn Vân cấu hình kiểm thử tự động trong GitHub Actions:
    ```powershell
    # Từ thư mục Project/rag_prototype
    python -m pytest tests -q
    ```
  * File [`requirements_prototype.txt`](rag_prototype/requirements_prototype.txt): Danh sách thư viện để CI cài đặt.
* **Gửi bạn Kiệt (FinOps & Observability):**
  * Hàm `pipeline.query()` trong [`rag_prototype/pipeline.py`](rag_prototype/pipeline.py): Để bạn Kiệt bọc tracer của thư viện **Phoenix** để theo dõi traces, token usage và latency.
* **Gửi bạn Lân (IaC):**
  * Vector DB sử dụng là **Qdrant** (port 6333), embedding baseline sử dụng **BKAI Bi-Encoder** (768 chiều). Bạn Lân chuẩn bị trước hạ tầng Docker/Terraform cho Giai đoạn 3.

---

## ⚡ Bắt Đầu Nhanh

1. **Cài đặt thư viện:**
   ```powershell
   Set-Location rag_prototype
   python -m pip install -r requirements_prototype.txt
   ```
2. **Chạy thử RAG Prototype ngay:**
   ```powershell
   python run_prototype.py --fast-test
   ```
3. **Chạy Unit Test:**
   ```powershell
   python -m pytest tests -q
   ```
