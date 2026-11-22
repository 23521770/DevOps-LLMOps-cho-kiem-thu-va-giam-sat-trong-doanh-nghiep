> Tài liệu thiết kế đã được gom về [docs/](../docs/README.md). Bắt đầu từ [kiến trúc tổng thể](../docs/architecture/overview.md) và [kế hoạch nhóm](../docs/project/execution-plan.md). README này tiếp tục hướng dẫn phần RAG/dataset/prototype.

**Phạm vi triển khai:** lệnh prototype/local ở đây chưa tạo dev/staging/production. Xem [thiết kế ba môi trường](../docs/architecture/environments.md) cho namespace/data/credentials/release bindings và promotion; mock/CLI local không thay thế bằng chứng ba môi trường trên cluster.

# Hệ Thống LLMOps Cho Ứng Dụng RAG Doanh Nghiệp (Pháp Luật Đấu Thầu)

> **Nhận bàn giao và chạy lại runtime:** xem [GUIDE_HANDOFF.md](rag_prototype/GUIDE_HANDOFF.md). Nhận gói KB vectors từ Phú, restore vào Qdrant bằng CLI, chạy image CPU và kiểm HTTP; mặc định không cần AWS token và không embedding lại corpus. Gói vectors nằm ở `artifacts/kb-release/` trên máy Phú, gửi riêng vì không đưa vào Git.

> **Phát triển và demo từ source:** xem [GUIDE_LOCAL.md](rag_prototype/GUIDE_LOCAL.md) để cấu hình BKAI thật, AWS Bedrock, `.env` và Qdrant Docker. Mặc định hiện tại nạp 1 văn bản, 10 Điều đầu từ corpus đã xử lý. Mock chỉ kiểm tra luồng; chương trình không tự fallback từ BKAI sang mock.

**Môn học:** NT548 - Đồ án Thực tập / Phát triển hệ thống  
**Trường:** Đại học Công nghệ Thông tin - ĐHQG-HCM (UIT)  
**Thành viên đảm nhiệm:** Trần Phú — *LLMOps & Automated Evaluation Gate*  

---

## 🗺️ Bản Đồ Cấu Trúc Dự Án (Project Sitemap)

```text
llmops-model-eval-db-design/
├── README.md                    # Bản đồ phần RAG/dataset và liên kết tài liệu nhóm
├── HANDOVER.md                  # Tài liệu bàn giao chính thức của Phú (kết quả thực nghiệm, ma trận bàn giao)
├── results/                     # Toàn bộ bằng chứng thực nghiệm (Holdout 100, Behavior 30, CI 50, Gate, Benchmarks)
├── rag_prototype/               # Code RAG, API, công cụ KB và cấu hình chạy local
│   ├── README.md                # Giới thiệu luồng RAG, output và lệnh tra cứu nhanh
│   ├── GUIDE_LOCAL.md           # Python/local, demo nhỏ và Bedrock
│   ├── GUIDE_HANDOFF.md         # Docker CPU, chuyển KB và contract bàn giao
│   ├── run_prototype.py         # CLI: preflight / demo / ingest / query / verify
│   ├── service.py               # API /ask, health, version và metrics
│   ├── snapshots.py             # Recipe, identity và manifest KB building/ready
│   ├── kb_transfer.py           # Export / inspect / restore / verify gói vectors
│   ├── smoke_runtime.py          # Smoke retrieval, generation có budget và HTTP
│   ├── check_bedrock.py         # Kiểm kết nối Bedrock; gọi model thật có phí
│   ├── config.py, chunker.py, embeddings.py, vector_store.py,
│   │   generator.py, pipeline.py, __init__.py
│   ├── Dockerfile               # Image CPU cho runtime và công cụ KB
│   ├── compose.runtime.yaml         # Qdrant → restore/verify → API; generator mặc định mock
│   ├── requirements.cpu.lock    # Dependencies khóa phiên bản cho image CPU
│   ├── requirements_prototype.txt  # Dependencies cho môi trường phát triển Python
│   ├── .env.example             # Mẫu cấu hình; .env thật giữ local, Git bỏ qua
│   ├── compose.yaml             # Qdrant cho prototype và profile observability local
│   ├── Dockerfile.observability, requirements_observability.txt
│   ├── observability.py         # Hooks trace, metrics và usage của RAG
│   ├── observability/           # Cấu hình Prometheus, alerts và Grafana
│   └── tests/                   # Fixtures/hồi quy: RAG, API, snapshots, transfer, budget, telemetry
├── crawl_dataset/               # Notebook thu thập và tiền xử lý; giữ để truy lại nguồn
│   ├── raw_datasets.ipynb
│   └── explore_datasets.ipynb
├── datasets_raw/                # Corpus, QA và evidence; QA/đáp án không nạp vào Qdrant
│   ├── bidding_knowledge_corpus.jsonl  # 405 văn bản (5 core + 400 distractors); nguồn KB
│   ├── vietnamese_legal_testset.json   # 999 QA nguồn; tuyển Dev/CI/Holdout cho evaluation
│   ├── testset_ci_gate_100.json        # Subset 100 QA có sẵn; chưa phải bộ CI 50 đã duyệt
│   └── vibid_lqa_contexts.json         # 298 contexts chứng cứ để đối soát QA
├── verify/                      # Công cụ đối soát QA/corpus để chuẩn bị evaluation
│   ├── verify_evidence.py       # Kiểm evidence/source/span; chưa xác minh ngữ nghĩa
│   ├── test_verify_evidence.py
│   └── verify_evidence_README.md
├── .gitignore, .dockerignore    # Loại secrets, cache và output khỏi Git/build context
└── artifacts/                   # Local, Git bỏ qua; không tự có khi clone repo
    ├── kb-full.json             # Manifest KB đã ingest
    ├── kb-release/              # Gói bàn giao riêng: bundle.json, kb-manifest.json, collection.snapshot
    ├── runtime/                 # Manifest được xuất sau restore/verify
    └── ...                      # Reports/logs của các lần kiểm tra
```

---

## 🧭 Hướng Dẫn: Khi Nào Cần Đọc Thư Mục & File Nào?

Dưới đây là bảng tra cứu nhanh giúp bạn và các thành viên trong nhóm biết chính xác cần mở file nào tùy theo nhu cầu:

### 1. Khi cần nắm tiến độ, phân công và flow chung
- [Checklist](../docs/evidence/README.md): đã có gì, còn thiếu gì và bằng chứng.
- [Kế hoạch nhóm](../docs/project/execution-plan.md): năm vai trò, lịch GĐ1–GĐ9 và bàn giao.
- [Vòng đời LLMOps](../docs/engineering/llmops/llmops-lifecycle.md): thay đổi → evaluation → gate → release → feedback.
- [Nguồn tự học](../docs/reference/llmops-resources.md): tài liệu RAG, Qdrant, Ragas và MLflow.

### 2. Khi cần xem Chi Tiết Thiết Kế Kỹ Thuật (Architecture & Decisions)
👉 **Vào thư mục tài liệu RAG:** [`docs/engineering/llmops/`](../docs/engineering/llmops)
* **[`pipeline-design.md`](../docs/engineering/llmops/pipeline-design.md):** **THIẾT KẾ CHUYÊN MÔN RAG ĐANG THAM KHẢO.** Các lựa chọn dưới đây là baseline trong tài liệu; Phú quyết định model/provider và policy cuối. Đọc khi cần xem thông số:
  * Chiến lược chunking: cắt theo Điều/Khoản, trần $\le 224$ tokens, overlap 32 tokens.
  * Lựa chọn mô hình: Embedding `BKAI Bi-Encoder` (768 chiều), Generator `Claude Haiku 4.5` (Bedrock), Judge `Claude Haiku 4.5` (ID: `us.anthropic.claude-haiku-4-5-20251001-v1:0`, tối ưu ngân sách theo quyết định của Phú).
  * Bộ 4 chỉ số Ragas & ngưỡng Quality Gate (Faithfulness $\ge 0.85$, Relevance $\ge 0.80$, Precision $\ge 0.75$, Recall $\ge 0.75$).
  * Ma trận đánh đổi kỹ thuật (Trade-off Matrix) và thiết kế mở rộng Hybrid Search (BM25 + Dense + RRF).
* **[`alternatives.md`](../docs/engineering/llmops/alternatives.md):** Đọc khi hệ thống gặp sự cố cần phương án B (chuyển sang pgvector, local Ollama, fallback embedding BGE-M3/VietLegal-E5).
* **[`RAG Pipeline Architecture and Evaluation Flow.png`](../docs/engineering/llmops/assets/pipeline-evaluation.png):** Sơ đồ kiến trúc luồng dữ liệu 3 pha (Ingestion, Runtime Serving, CI/CD Evaluation).

### 3. Khi cần chạy hoặc chỉnh RAG

- [README runtime](rag_prototype/README.md): luồng RAG, thành phần, output và lệnh nhanh.
- [GUIDE_LOCAL.md](rag_prototype/GUIDE_LOCAL.md): cài Python, chạy demo từ source và thử model.
- [GUIDE_HANDOFF.md](rag_prototype/GUIDE_HANDOFF.md): nhận bundle, Docker CPU, restore, HTTP và contract AWS.
- [bàn giao và việc còn mở](HANDOVER.md): ưu tiên bàn giao CI trên agent 4 GiB và lộ trình GĐ4–GĐ8; kế hoạch chưa phải nghiệm thu.

### 4. Khi cần Tải Lại Dữ Liệu hoặc Xem Cách Lọc Dữ Liệu Tri Thức
👉 **Vào thư mục:** [`crawl_dataset/`](crawl_dataset)
* **[`raw_datasets.ipynb`](crawl_dataset/raw_datasets.ipynb):** Đọc/chạy khi cần tải lại kho dữ liệu thô từ HuggingFace `th1nhng0/vietnamese-legal-documents` và `ntphuc149/ViBidLQA`.
* **[`explore_datasets.ipynb`](crawl_dataset/explore_datasets.ipynb):** Đọc khi cần hiểu lý do vì sao trích xuất được file [`bidding_knowledge_corpus.jsonl`](datasets_raw/bidding_knowledge_corpus.jsonl) gồm 405 văn bản (5 văn bản cốt lõi + 400 văn bản gây nhiễu).

### 5. Khi cần Đối Soát Dữ Liệu QA & Chuẩn Bị Ground Truth Testset (GĐ4)
👉 **Vào thư mục:** [`verify/`](verify).
* **[`verify_evidence_README.md`](verify/verify_evidence_README.md):** Hướng dẫn đối soát QA với corpus; 472/999 câu là ứng viên `TEXT_ALIGNED`, chưa được xác minh ngữ nghĩa.
* **[`verify_evidence.py`](verify/verify_evidence.py):** Chạy lại audit khi cập nhật corpus hoặc testset: `python verify/verify_evidence.py --expected-matches 473` từ thư mục dự án này. Số 473 là evidence khớp sau chuẩn hóa/bỏ tiền tố, khác số 472 ứng viên đạt thêm kiểm tra source/span/đáp án.
* **[`test_verify_evidence.py`](verify/test_verify_evidence.py):** Chạy hồi quy: `python -m unittest discover -s verify -p "test_verify_evidence.py" -v`.

### 6. Khi cần bàn giao cho nhóm

| Người nhận | Nội dung bàn giao |
|---|---|
| Vân — CI/CD | Lệnh build/start/test/smoke, fixtures, exit code và giới hạn job; tích hợp Jenkins theo issue, phần còn thiếu tại [bàn giao và việc còn mở](HANDOVER.md) |
| Lân — GitOps | Image/runtime, restore KB, env/storage/probes và version; Argo CD sở hữu deploy |
| Phúc — hạ tầng | Inputs/config dev, bundle/model cache, Qdrant/storage và quyền model; phối hợp manifest dev |
| Kiệt — observability | Hooks trong `rag_prototype/observability.py`, traces, metrics và usage |

Chi tiết chạy và contract duy trì tại [GUIDE_HANDOFF.md](rag_prototype/GUIDE_HANDOFF.md). Người mới bắt đầu từ [README runtime](rag_prototype/README.md); các lệnh cài/chạy theo [GUIDE_LOCAL.md](rag_prototype/GUIDE_LOCAL.md).
