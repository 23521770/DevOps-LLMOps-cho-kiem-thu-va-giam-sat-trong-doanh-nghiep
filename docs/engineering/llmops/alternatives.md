> **Platform update 20/10/2026:** nhóm chốt Kubernetes tự quản lý trên ba EC2, bỏ EKS; xem [baseline hạ tầng](../infrastucture/kubernetes-on-ec2.md). Nội dung/ngưỡng/dự toán RAG cũ bên dưới là tham khảo theo thời điểm; model/provider và implementation RAG do Phú quyết định, không suy thành lựa chọn mới đã chốt.

**Phạm vi môi trường hiện hành:** các lựa chọn RAG do Phú quyết định; dù chọn engine/provider nào vẫn phải đáp ứng [contract ba môi trường](../../architecture/environments.md): dữ liệu/quyền riêng, immutable candidate và promotion qua gate. Split dataset Dev không đồng nghĩa namespace dev.

> Các phương án kỹ thuật thay thế được giữ để cân nhắc; không hàm ý runtime đã có fallback tự động. Đối chiếu [kiến trúc tổng thể](../../architecture/overview.md) trước khi đổi baseline.

> **Giới hạn sử dụng:** số latency/RAM/giá, thời gian chuyển đổi và các khẳng định tuyệt đối trong bản ngày 04/10 chưa phải kết quả đo. Hybrid không bảo đảm sửa mọi lỗi số hiệu; prompt không bảo đảm mọi câu trả lời đúng. Các tên `rag_config.py`, `USE_OPENAI_FALLBACK`, `ingest.py` trong kịch bản là ví dụ thiết kế, không phải runbook của source hiện tại. GPU/RDS/PrivateLink và provider ngoài AWS không mặc định nằm trong [Free plan/$200](../../architecture/aws-account-constraints.md). Kiểm tra [audit repo](../../archive/reports/rag-review-history.md#repository-16-10) trước khi áp dụng.

# Tài liệu Thiết kế Dự phòng & Các Phương án Thay thế (Backup Design & Architecture Alternatives)

**Người phụ trách:** Trần Phú — LLMOps & Evaluation  
**Dự án:** Trợ lý Tra cứu Pháp luật Đấu thầu Doanh nghiệp (NT548)  
**Phiên bản:** 1.0 (Đối chiếu từ `rag_pipeline_design_report.md` và `rag_pipeline_design_improve_v1.md`)  
**Ngày lập:** 04/10/2026  

---

## Mục đích tài liệu

Tài liệu này đóng vai trò là **Kế hoạch dự phòng kỹ thuật (Contingency & Architectural Alternatives Playbook)** cho bản thiết kế chính thức tại [rag_pipeline_design_report.md](pipeline-design.md).

Tài liệu giải quyết 4 rủi ro trọng yếu trong vòng đời đồ án:
1. **Rủi ro mô hình Embedding:** Khi `bkai-bi-encoder` bị hạn chế ngữ cảnh ngắn (256 tokens) hoặc không đạt điểm Recall kỳ vọng trên văn bản pháp luật dài.
2. **Rủi ro dữ liệu:** Khi tập dữ liệu ViBidLQA gặp vấn đề về bản quyền, độ lệch phân phối (data drift) hoặc cần mở rộng quy mô đa lĩnh vực.
3. **Rủi ro tài khoản AWS Bedrock:** Khi tài khoản AWS sinh viên/nhóm bị khóa quyền truy cập Bedrock, hết quota token hoặc gặp độ trễ cao.
4. **Rủi ro cơ chế truy xuất (Retrieval):** Khi Dense Search đơn thuần bỏ sót các số hiệu văn bản và điều khoản pháp luật chính xác.

---

## 1. Phương án Thay thế Mô hình Embedding (Embedding Model Alternatives)

### 1.1. Bảng ma trận so sánh tài nguyên và thông số kỹ thuật

| Tiêu chí | Baseline (Hiện tại)<br>`vietnamese-bi-encoder` | Ứng viên 1 (Khuyên dùng thay thế)<br>`VietLegal-E5` | Ứng viên 2 (SOTA Đa ngữ)<br>`BAAI/bge-m3` | Ứng viên 3 (Được tinh chỉnh VN)<br>`AITeamVN/Vietnamese_Embedding` | Ứng viên 4 (API Thương mại)<br>`OpenAI text-embedding-3-small` |
|---|:---:|:---:|:---:|:---:|:---:|
| **Nền tảng / Bản quyền** | Open-source (BKAI) | Open-source (Zalo Legal Fine-tuned) | Open-source (BAAI) | Open-source (Cộng đồng VN) | Proprietary API (OpenAI) |
| **Chiều vector (Dimension)** | **768** | **1.024** | **1.024** | **1.024** | **1.536** |
| **Độ dài ngữ cảnh (Context)** | **256 tokens** (Khá ngắn) | **512 tokens** (Tốt) | **8.192 tokens** (Cực đại) | **8.192 tokens** (Cực đại) | **8.191 tokens** |
| **Yêu cầu tiền xử lý** | **Bắt buộc `pyvi`** | Không cần | Không cần | Không cần | Không cần |
| **Kích thước file Model** | ~440 MB | ~2.2 GB | ~2.2 GB | ~2.2 GB | 0 MB (Gọi Cloud API) |
| **RAM tiêu thụ (khi nạp PyTorch)** | **~1.0 – 1.2 GB** | **~3.5 – 4.0 GB** | **~3.5 – 4.5 GB** | **~3.5 – 4.5 GB** | ~50 MB (Chỉ giữ HTTP Client) |
| **Yêu cầu VRAM (GPU)** | **0 GB** (Chạy CPU tốt) | **0 GB** (Chạy CPU được) | Khuyên dùng GPU (~4GB) | Khuyên dùng GPU (~4GB) | 0 GB |
| **Độ trễ CPU / 1 câu hỏi** | **~20 – 40 ms** | **~100 – 180 ms** | **~150 – 300 ms** | **~150 – 300 ms** | ~150 – 350 ms (Network latency) |
| **Máy ảo AWS EC2 tối thiểu** | **`t3.large`** (2 vCPU, 8GB RAM) | **`t3.xlarge`** (4 vCPU, 16GB RAM) | **`t3.xlarge`** hoặc `g4dn.xlarge` | **`t3.xlarge`** hoặc `g4dn.xlarge` | **`t3.medium`** (2 vCPU, 4GB RAM) |
| **Chi phí hạ tầng ước tính** | ~$60/tháng ($0.0832/h) | ~$120/tháng ($0.1664/h) | ~$120/tháng hoặc ~$380 (GPU) | ~$120/tháng hoặc ~$380 (GPU) | ~$30/tháng + $0.02/1M tokens |
| **Độ phù hợp bài toán Đấu thầu** | Khá (Mốc đối chứng) | **Rất cao (Chuyên sâu Legal VN)** | Rất cao (Đọc trọn vẹn Điều luật) | Rất cao (Hiểu sâu từ ngữ VN) | Tốt (Nhưng dữ liệu đi ra ngoài) |

### 1.2. Kịch bản kích hoạt thay thế (When to Switch)

```
[Bắt đầu với BKAI Bi-Encoder (Baseline)]
                   │
                   ▼
       Đo lường Ragas ở GĐ4
                   │
    ┌──────────────┴──────────────┐
    ▼                             ▼
Context Recall >= 0.75?       Context Recall < 0.75 HOẶC
    │                         bị cắt cụt Điều luật dài?
    ▼                                     │
GIỮ NGUYÊN BASELINE                       ▼
                             CHUYỂN SANG: VietLegal-E5
                             (Nâng cấp EC2 lên t3.xlarge)
                                          │
                                          ▼
                             Nếu vẫn thiếu bao quát từ khóa?
                                          │
                                          ▼
                             KÍCH HOẠT: BGE-M3 (Hybrid)
```

---

## 2. Phương án Thay thế Dữ liệu (Dataset Alternatives)

*(Tổng hợp và đối chiếu từ bản thiết kế `rag_pipeline_design_improve_v1.md`)*

Hiện tại, đồ án đang dùng `bidding_knowledge_corpus.jsonl` (405 văn bản pháp luật đấu thầu) và `ViBidLQA` (999 câu QA nguồn). Dưới đây là các phương án dữ liệu thay thế nếu cần mở rộng phạm vi hoặc thay đổi domain:

### 2.1. Nhóm A: Dữ liệu Pháp luật & Doanh nghiệp Việt Nam (Cùng Domain)

| Bộ Dataset | Quy mô | Vai trò kiến trúc | Ưu điểm & Điểm bảo chứng | Hạn chế / Đánh đổi |
|---|:---:|---|---|---|
| **`th1nhng0/vietnamese-legal-documents`** | 500.000+ văn bản pháp luật | **Kho tài liệu (Corpus) quy mô lớn** | Nguồn chính thống từ *thuvienphapluat.vn*. Bao quát toàn bộ Luật Doanh nghiệp, Luật Lao động, Luật Thuế. | Rất lớn (~2.5 GB), nạp toàn bộ sẽ tràn RAM và tốn nhiều giờ embedding; phải lọc theo ngành. |
| **`VLegal-Bench`** (arXiv 2025) | 10.450+ mẫu QA có chuyên gia gán nhãn | **Testset Benchmark bổ sung** | Có bài báo khoa học chuẩn quốc tế, kiểm tra khả năng suy luận logic nhiều bước (Multi-step Legal Reasoning). | Một số câu quá khó với prototype RAG cơ bản. |
| **`NamSyntax/Vietnamese-Legal-QA-RAG`** | ~420 mẫu QA pháp luật | **Dev set kiểm thử nhanh** | Mẫu nhỏ gọn, cấu trúc chuẩn QA RAG, tải và chạy thử nghiệm cực nhanh trong vài phút. | Độ bao phủ hẹp, không tập trung sâu vào luật đấu thầu doanh nghiệp. |

### 2.2. Nhóm B: Dữ liệu Tiêu chuẩn Hàn lâm & Quốc tế (Fallback Domain-Agnostic)

Nếu giảng viên hoặc hội đồng yêu cầu chứng minh hệ thống có tính **tổng quát (Domain-Agnostic)** hoặc cần bộ benchmark đã được công nhận toàn cầu:

| Bộ Dataset | Ngôn ngữ | Quy mô | Bài báo bảo chứng | Mục đích sử dụng dự phòng |
|---|:---:|:---:|---|---|
| **`UIT-ViQuAD 2.0`** | Tiếng Việt | 10.000+ QA, 2.845 bài Wikipedia | *COLING 2020* (Rank A - ĐHQG/UIT) | Dùng kiểm thử năng lực đọc hiểu tiếng Việt nói chung khi không muốn phụ thuộc domain luật. |
| **`Quivr/CRAG`** (KDD Cup 2024) | Tiếng Anh | 4.409 QA pairs, 5 domains DN | *NeurIPS 2024* (Meta / KDD) | Benchmark chuẩn quốc tế chống ảo giác (Hallucination evaluation). |
| **`hotpotqa/hotpot_qa`** | Tiếng Anh | 113.000 QA pairs, Wikipedia | *EMNLP 2018* (Rank A*) | Kiểm tra truy xuất đa bước (Multi-hop reasoning). |
| **`rungalileo/ragbench`** | Tiếng Anh | 100.000 mẫu, 5 domains DN | *arXiv 2024* (Galileo TRACe framework) | Bộ dữ liệu đánh giá tiêu chuẩn công nghiệp cho Enterprise RAG. |

---

## 3. Phương án Nâng cấp Cơ chế Truy xuất (Retrieval Strategies)

Nếu cơ chế truy xuất Dense Search đơn thuần không đạt được ngưỡng chỉ số `Context Precision >= 0.75` và `Context Recall >= 0.75`, nhóm sẽ lần lượt kích hoạt 2 phương án nâng cấp sau:

```
[Phương án A: Dense Search (Baseline)]
  └── Chỉ dùng Vector Cosine (BKAI)
             │ (Nếu bỏ sót số hiệu văn bản / Điều luật)
             ▼
[Phương án B: Hybrid Search (BM25 + Dense + RRF)]
  └── Kết hợp từ khóa chính xác BM25 và ngữ nghĩa Vector trên Qdrant
             │ (Nếu lấy đúng văn bản nhưng thứ hạng bị nhiễu)
             ▼
[Phương án C: Two-Stage Retrieval (Hybrid + Cross-Encoder Reranker)]
  └── Qdrant lấy Top-20 -> Reranker model chấm lại lấy Top-4 tinh hoa
```

### Bảng so sánh 3 cấp độ truy xuất:

| Cơ chế | Kiến trúc triển khai | Độ trễ truy xuất | Tài nguyên bổ sung | Điểm cải thiện chính |
|---|---|:---:|:---:|---|
| **Cấp 1: Dense Search (Hiện tại)** | `qdrant.search()` cosine thuần túy | **~20 – 40 ms** | Không (Mặc định) | Nhanh, nhẹ, code đơn giản cho prototype. |
| **Cấp 2: Hybrid Search (Dự phòng 1)** | Qdrant Prefetch Dense + Sparse (BM25) $\rightarrow$ Qdrant RRF Fusion | **~45 – 70 ms** | Thêm ~200MB RAM lưu sparse index | Khắc phục 100% lỗi nhầm lẫn số hiệu Điều/Khoản luật. |
| **Cấp 3: Two-Stage Rerank (Dự phòng 2)** | Hybrid lấy Top-20 $\rightarrow$ `bge-reranker-v2-m3` xếp hạng lại lấy Top-4 | **~120 – 250 ms** | Cần thêm ~1.5GB RAM cho model Reranker | Đẩy `Context Precision` lên mức tối đa (>0.85), triệt tiêu nhiễu context. |

---

## 4. Phương án Dự phòng cho LLM Generator & Judge (Khi Bedrock có sự cố)

Trong trường hợp tài khoản AWS của nhóm gặp trục trặc (tài khoản sinh viên bị giới hạn, chưa mở quota Claude 3.5/4.5, hoặc chính sách IAM chặn Bedrock), nhóm sẽ kích hoạt các phương án thay thế sau mà **không làm thay đổi cấu trúc Prompt hay logic RAG**:

### 4.1. Bảng ma trận giải pháp thay thế LLM

| Tiêu chí | Phương án A (Chính thức)<br>AWS Bedrock | Phương án B (Dự phòng Cloud)<br>OpenAI API Direct | Phương án C (Dự phòng Open-Source)<br>Self-hosted Ollama / vLLM |
|---|---|---|---|
| **Model Generator** | Claude Haiku 4.5 (`us.anthropic.claude-haiku-4-5-20251001-v1:0`) | `gpt-4o-mini` | `Qwen2.5-7B-Instruct` |
| **Model Judge** | Claude Haiku 4.5 (chính thức) / Claude Sonnet 4.5 (đối chứng) | `gpt-4o` | `Qwen2.5-14B-Instruct` hoặc DeepSeek-V2.5 |
| **Môi trường chạy** | Managed Cloud (AWS PrivateLink) | Managed Cloud (OpenAI HTTPS API) | Máy ảo EC2 riêng biệt trong VPC |
| **Yêu cầu phần cứng** | 0 GB RAM/VRAM máy chủ | 0 GB RAM/VRAM máy chủ | Cần máy ảo GPU: **AWS EC2 `g4dn.xlarge`** (16GB RAM + 16GB VRAM T4) |
| **Chi phí máy chủ** | $0 (Dùng chung `t3.large`) | $0 (Dùng chung `t3.large`) | **~$0.526 / giờ** (~$380/tháng nếu bật 24/7) |
| **Chi phí Token** | Generator: $1.0/1M in, $5/1M out<br>Judge (Haiku): $1.10/1M in, $5.50/1M out | Generator: $0.15/1M in, $0.60/1M out<br>Judge: $2.50/1M in, $10.00/1M out | **$0 tiền Token** (Miễn phí 100% token) |
| **Thời gian chuyển đổi** | 0 phút | **~5 phút** (Đổi `ChatBedrock` thành `ChatOpenAI` trong LangChain) | **~2 giờ** (Dựng EC2 GPU, cài Ollama, kéo model Qwen) |

---

## 5. Phương án Dự phòng Vector Database (Vector DB Alternatives)

Nếu Qdrant gặp sự cố tương thích trên hạ tầng ECS/EKS của bạn Lân (IaC):

| Cơ sở dữ liệu | Điểm mạnh | Điểm yếu | Kịch bản chuyển đổi |
|---|---|---|---|
| **Qdrant (Lựa chọn số 1)** | Viết bằng Rust, siêu nhẹ, hỗ trợ native Hybrid Search (Sparse + Dense), RAM thấp. | Yêu cầu quản lý volume EBS riêng biệt. | **Ưu tiên số 1** cho đồ án. |
| **pgvector (Dự phòng 1)** | Tích hợp thẳng vào PostgreSQL / AWS RDS có sẵn; nhóm IaC dễ quản lý sao lưu (Snapshot RDS). | Tốc độ HNSW chậm hơn Qdrant khi dữ liệu lớn; tốn RAM hơn. | Chuyển sang nếu hệ thống doanh nghiệp bắt buộc dùng chung CSDL quan hệ SQL. |
| **Milvus (Dự phòng 2)** | Chuẩn Enterprise, phân tán mạnh mẽ. | Kiến trúc cực kỳ cồng kềnh (cần etcd, MinIO, Pulsar), ngốn tối thiểu 8GB RAM chỉ để khởi động. | Chỉ dùng nếu đồ án yêu cầu mở rộng hàng chục triệu vector. |
| **ChromaDB (Dự phòng Local)** | Cực kỳ dễ cài đặt (`pip install chromadb`), chạy in-memory hoặc file SQLite. | Thiếu tính năng mở rộng cluster và kiểm soát tài nguyên trên production. | Chỉ dùng để test nhanh offline nếu Docker bị lỗi. |

---

## 6. Kế hoạch Hành động khi có Sự Cố (Contingency Playbook)

```markdown
### KỊCH BẢN 1: Bedrock báo lỗi "AccessDeniedException" hoặc "ModelNotAvailable"
1. Người thực hiện: Trần Phú (LLMOps).
2. Thao tác:
   - Mở file cấu hình `rag_config.py`.
   - Bật cờ `USE_OPENAI_FALLBACK = True`.
   - Cung cấp `OPENAI_API_KEY` trong file `.env`.
   - Hệ thống tự động chuyển Generator sang `gpt-4o-mini` và Judge sang `gpt-4o` trong vòng 1 phút.

### KỊCH BẢN 2: Điểm Context Recall của BKAI trên tập Dev chỉ đạt dưới 0.70
1. Người thực hiện: Trần Phú (LLMOps) phối hợp với Lân (IaC).
2. Thao tác:
   - Phú chuyển model sang `VietLegal-E5` trong script `ingest.py`.
   - Thông báo cho Lân nâng cấp cấu hình Terraform EC2 từ `t3.large` lên `t3.xlarge` (16GB RAM).
   - Chạy lại ingestion để sinh collection vector 1024 chiều mới trên Qdrant.
   - Chạy lại bài kiểm tra Ragas để ghi nhận mức độ cải thiện điểm số.

### KỊCH BẢN 3: Truy vấn chứa số hiệu "Điều X, Nghị định Y" trả về sai kết quả
1. Người thực hiện: Trần Phú (LLMOps).
2. Thao tác:
   - Kích hoạt tính năng Hybrid Search trên Qdrant (Mục 1.2 trong report).
   - Nạp thêm sparse vectors bằng FastEmbed BM25 vào Qdrant Collection.
   - Thay đổi API query sang `prefetch` + `rrf` rank fusion.
```

---
*Tài liệu này được lưu trữ tại `docs/engineering/llmops/alternatives.md` và sẵn sàng làm phụ lục kỹ thuật cho các đợt Review và Báo cáo Đồ án.*
