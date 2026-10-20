# Sổ Tay Tri Thức & Lộ Trình Tự Học: LLMOps & Evaluation

**Ghi chú sử dụng 20/10:** đây là tài nguyên học theo thời điểm, không phải lịch/kiến trúc đã nghiệm thu. Baseline mới dùng [ba môi trường](../architecture/environments.md) trên một cluster ba EC2 tự quản lý; model/provider do Phú quyết định, budget theo AWS constraints. Đối chiếu execution plan hiện hành trước áp dụng mốc cũ.

> **Tài liệu tự học, không phải policy hay hướng dẫn chạy hiện tại.** Các ví dụ API, model, chunk size và ngưỡng cần đối chiếu version/code. XML và chỉ dẫn grounding không bảo đảm chống injection hoặc loại hết hallucination. Lịch điều phối dùng [execution plan](../project/execution-plan.md), cách chạy dùng [prototype GUIDE](../../llmops-model-eval-db-design/rag_prototype/GUIDE.md); xem [audit 16/10](../evidence/reports/project-audit-2026-10-16.md) trước khi triển khai ví dụ.

**Dành riêng cho vai trò:** Trần Phú (Member 3)  
**Trọng tâm:** RAG Pipeline, Vector Database, RAGAS (Evaluation Framework), MLflow & Quality Gate  
**Dự án:** Xây dựng và Triển khai Khung LLMOps Tự Động Hóa Kiểm Thử & Giám Sát Ứng Dụng RAG Doanh Nghiệp (NT548)

---

## 1. Bản Đồ Trách Nhiệm & Vị Trí Trong Hệ Thống (Big Picture)

Trong hệ sinh thái LLMOps của nhóm (5 thành viên), bạn là **"Trái tim AI & Cổng kiểm định chất lượng" (Quality Gatekeeper)**:
* Nếu không có bạn, đội ngũ CI/CD (Tường Vân) và GitOps/SRE (Phúc Phan) chỉ deploy một "hộp đen" mà không ai biết mô hình đang trả lời đúng hay đang bị ảo giác (Hallucination).
* Bạn tạo ra con RAG Chatbot, thiết lập bộ thước đo đánh giá tự động (RAGAS), ghi lại nhật ký thử nghiệm (MLflow), và đưa ra quyết định Pass/Fail để chặn những phiên bản code/prompt kém chất lượng đẩy lên Production.

```mermaid
flowchart LR
    A[Code/Prompt Mới] --> B[CI/CD Workflow\nTường Vân]
    B --> C{Quality Gate\nTrần Phú}
    C -->|RAGAS Pass\nFaithfulness >= 0.85| D[GitOps Deploy AWS\nPhúc Phan + Lân]
    C -->|Fail| E[Chặn Merge / Alert lỗi]
    D --> F[Monitoring & FinOps\nKiệt]
    F -.->|Log câu trả lời kém 👍/👎| G[Dataset Cải Tiến HITL\nTrần Phú]
    G -.-> A
```

---

## 2. Toàn Bộ Khối Kiến Thức Cốt Lõi Cần Làm Chủ

### 2.1. Kiến Trúc RAG (Retrieval-Augmented Generation) & Prompt Engineering
1. **Data Ingestion & Chunking:**
   * Hiểu lý do tại sao không thể nhét cả cuốn tài liệu 100 trang vào LLM (Context window limit, chi phí token, hiện tượng *"Lost in the Middle"*).
   * **Chunking Strategies:** Fixed-size chunking vs `RecursiveCharacterTextSplitter` (cắt theo đoạn văn, xuống dòng, dấu chấm câu).
   * **Hyperparameters cần tune:** `chunk_size` (độ dài đoạn cắt) và `chunk_overlap` (độ gối đầu giữa các đoạn để không đứt gãy ngữ cảnh).
2. **Embedding & Vector Search:**
   * Biến văn bản thô thành vector biểu diễn ngữ nghĩa trong không gian đa chiều (Dense Vectors).
   * Các mô hình Embedding: `text-embedding-3-small` (OpenAI), `bkai-foundation-models/vietnamese-bi-encoder` (Hugging Face - chuyên tiếng Việt).
   * **Vector Search Algorithm:** Thuật toán xấp xỉ láng giềng gần nhất **HNSW** (Hierarchical Navigable Small World) và độ đo khoảng cách **Cosine Similarity**.
3. **Prompt Engineering Nâng Cao cho Doanh Nghiệp:**
   * Sử dụng cấu trúc System Prompt + Rules/Constraints + XML Tags (`<context>`, `<question>`).
   * *Tại sao dùng thẻ XML thay vì JSON ở Prompt?* XML giúp LLM phân định ranh giới ngữ cảnh rõ ràng, tránh xung đột dấu ngoặc kép/xuống dòng của văn bản và chống kỹ thuật tấn công Prompt Injection hiệu quả.
   * Kỹ thuật **Grounding & Guardrails:** Bắt buộc LLM phải nói *"Tôi không có đủ thông tin để trả lời câu hỏi này"* khi context không chứa câu trả lời, triệt tiêu ảo giác.

### 2.2. Vector Database: Qdrant
1. **Bản chất của Qdrant:**
   * Vector Database chuyên dụng viết bằng Rust, tiêu tốn ít RAM/CPU, hỗ trợ tìm kiếm siêu tốc độ qua HNSW.
   * Điểm khác biệt so với pgvector: Quản lý Collection, Payload (Metadata) filtering và Vector indexing chuyên biệt thay vì là một extension gắn thêm vào RDBMS.
2. **Khái niệm then chốt:**
   * **Collection:** Tương tự như 1 bảng dữ liệu, chứa các Points.
   * **Point:** Gồm `id`, `vector` (embedding), và `payload` (chứa text gốc, số trang, tiêu đề văn bản, metadata).
   * **Search Filter:** Tìm kiếm vector kết hợp lọc metadata (ví dụ: chỉ tìm trong tài liệu ban hành năm 2024).

### 2.3. Đánh Giá RAG Tự Động (RAG Evaluation Framework - RAGAS)
1. **Hạn chế của Metric truyền thống (BLEU, ROUGE):**
   * ROUGE/BLEU chỉ đếm số từ trùng khớp (N-gram overlap). Nếu LLM dùng từ đồng nghĩa hoặc hành văn khác đi nhưng ý nghĩa đúng 100%, ROUGE sẽ chấm điểm rất thấp.
2. **Bộ ba RAG Triad & Các chỉ số RAGAS:**
   * **Faithfulness (Độ trung thực):** Đo lường câu trả lời có được suy ra hoàn toàn từ Context hay không (phát hiện Hallucination).
   * **Answer Relevance (Độ liên quan câu trả lời):** Câu trả lời có giải quyết trực tiếp câu hỏi của user không (tránh trả lời vòng vo).
   * **Context Precision (Độ chuẩn xác ngữ cảnh):** Trong các chunk lấy về từ Vector DB, thông tin hữu ích có nằm ở top đầu không.
   * **Context Recall (Độ bao phủ ngữ cảnh):** Retriever có lấy đủ tất cả thông tin cần thiết từ văn bản gốc để trả lời câu hỏi hay không.
3. **Cơ chế LLM-as-a-Judge:**
   * Sử dụng một LLM mạnh (như GPT-4o hoặc Claude 3.5 Sonnet) đóng vai trò thẩm phán, nhận prompt chứa câu hỏi, context, câu trả lời và ground truth để chấm điểm từ 0.0 đến 1.0 theo các công thức logic toán học chặt chẽ.
4. **Synthetic Test Data Generation:**
   * Kỹ thuật dùng LLM tự động đọc tài liệu Knowledge Base và tạo ra 50 - 100 cặp (Question, Ground Truth, Context) để làm bộ dữ liệu kiểm thử mà không cần soạn thủ công từng câu.

### 2.4. MLflow trong LLMOps (Experiment Tracking & Versioning)
1. **Experiment Tracking:**
   * Theo dõi các lần chạy thử nghiệm với các cấu hình khác nhau (`chunk_size`, `chunk_overlap`, `top_k`, Prompt versions).
   * Ghi log tham số (`mlflow.log_params`) và kết quả đo đạc RAGAS (`mlflow.log_metrics`).
2. **Prompt Versioning & Artifacts:**
   * Quản lý các phiên bản Prompt template (Prompt v1, Prompt v2) kèm theo metadata.
   * Lưu trữ các artifact: file kết quả test JSON, biểu đồ phân phối điểm số RAGAS, bảng so sánh giữa các phiên bản.
3. **Evaluation Harness:**
   * Viết script chạy batch tự động: Đọc dataset -> Gửi qua RAG -> Đưa sang RAGAS -> Xuất file `evaluation_result.json` -> Log vào MLflow Server.

### 2.5. Tích Hợp CI/CD & Quality Gate (Bắt tay với Tường Vân)
1. **Cơ chế Quality Gate:**
   * Script Python trả về Exit Code `0` nếu tất cả chỉ số vượt ngưỡng (PASS), trả về Exit Code `1` nếu có chỉ số rớt (FAIL).
   * Ngưỡng tiêu chuẩn:
     * `Faithfulness >= 0.85`
     * `Answer Relevance >= 0.80`
     * `Context Recall >= 0.75`
     * `Latency < 3.5s`
2. **Định dạng file giao tiếp JSON:**
   * Đầu vào: `dataset.json` (question, ground_truth, context).
   * Đầu ra: `evaluation_result.json` chứa trung bình metrics và trạng thái `PASSED` / `FAILED`.

---

## 3. Lộ Trình Triển Khai Thực Chiến Từng Giai Đoạn (GĐ1 -> GĐ9)

| Giai đoạn | Thời hạn | Công việc cụ thể của Trần Phú | Kiến thức cần nạp | Sản phẩm đầu ra (Deliverables) |
| :--- | :--- | :--- | :--- | :--- |
| **GĐ1** | 04/10 | Chốt kiến trúc RAG, chọn LLM (Claude 3.5 Sonnet / Qwen2.5), Vector DB (Qdrant), bộ Metrics RAGAS. | Kiến trúc RAG tổng quan, RAG Triad, Vector DB concepts. | File `rag_pipeline_design.md`, sơ đồ kiến trúc draw.io/mermaid. |
| **GĐ2** | 11/10 | Viết code Prototype RAG cơ bản chạy local/notebook. | Thư viện LangChain/LlamaIndex, Qdrant Python Client, Embedding model. | File Python/Notebook chạy thử hỏi đáp từ 1-2 file văn bản mẫu. |
| **GĐ3** | 18/10 | Hoàn thiện RAG pipeline hoàn chỉnh, nạp toàn bộ Knowledge Base (Dataset Doanh nghiệp). | Data Ingestion, Text Splitter tuning, Metadata extraction, Prompt Template nâng cao. | Module RAG chuẩn (`rag_service.py`), Knowledge Base đã index trong Qdrant. |
| **GĐ4** | 25/10 | Xây dựng bộ dữ liệu đánh giá `evaluation_dataset.json` (50-100 mẫu) + Tích hợp RAGAS. | Synthetic Test Data Generation (RAGAS Testset Generator), LLM-as-a-judge. | File `evaluation_dataset.json` chuẩn format và script đo RAGAS độc lập. |
| **GĐ5** | 01/11 | Viết Evaluation Harness tự động xuất `evaluation_result.json`, tích hợp Quality Gate vào GitHub Actions (phối hợp Tường Vân). | CI/CD basics, CLI scripting, Exit codes, Quality Gate logic. | Script `eval_pipeline.py` chạy tự động trong CI runner, chặn build nếu điểm thấp. |
| **GĐ6** | 08/11 | Thiết lập MLflow để theo dõi thử nghiệm, versioning Prompt và so sánh các siêu tham số. | MLflow Tracking, MLflow Models, Hyperparameter tuning cho RAG. | Bảng Dashboard MLflow ghi nhận lịch sử các lần chạy thử nghiệm với các chunk_size khác nhau. |
| **GĐ7** | 15/11 | Chạy Benchmark so sánh có hệ thống: Prompt A vs B, Chunk size nhỏ vs lớn, Model A vs B. | Phương pháp luận thực nghiệm (Empirical Benchmark), phân tích Trade-off. | Báo cáo phân tích số liệu: Chất lượng (RAGAS) vs Tốc độ (Latency) vs Chi phí. |
| **GĐ8** | 22/11 | Chốt kết quả thực nghiệm cuối cùng, đóng gói tài liệu kỹ thuật phần LLMOps. | Viết báo cáo khoa học, phân tích biểu đồ. | Tài liệu chương LLMOps & Evaluation trong báo cáo tổng kết đồ án. |
| **GĐ9** | 29/11 | **FINAL DEMO & BÁO CÁO HỘI ĐỒNG.** | Kỹ năng thuyết trình, Demo trực tiếp Quality Gate chặn code lỗi. | Demo trực tiếp luồng RAG và kịch bản test tự động. |

---

## 4. Tài Liệu & Nguồn Tự Học Tuyển Chọn (Curated Resources)

### 4.1. Nền Tảng RAG & Prompt Engineering
* **Khóa học miễn phí (DeepLearning.AI):**
  * [Building Systems with the ChatGPT API](https://www.deeplearning.ai/short-courses/building-systems-with-chatgpt/) – Hiểu về luồng dữ liệu, context evaluation, chaining.
  * [LangChain for LLM Application Development](https://www.deeplearning.ai/short-courses/langchain-for-llm-application-development/) – Cách dựng RAG từng bước.
* **Tài liệu Prompt Engineering chuẩn mực:**
  * [Anthropic Claude Prompt Engineering Guide](https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/overview) – Hướng dẫn số 1 thế giới về cấu trúc thẻ XML, System Prompt và Guardrails.
  * [Prompt Engineering Guide (DAIR.AI)](https://www.promptingguide.ai/) – Cẩm nang toàn diện về kỹ thuật prompt.

### 4.2. Vector Database (Qdrant)
* **Tài liệu chính thức:**
  * [Qdrant Documentation & Quickstart](https://qdrant.tech/documentation/quick-start/) – Hướng dẫn cài đặt bằng Docker và kết nối qua Python.
  * [Qdrant Course: Vector Databases for Beginners](https://qdrant.tech/course/) – Giải thích trực quan về Vector Search, Cosine Similarity và HNSW.
* **Mô hình Embedding Tiếng Việt:**
  * [BKAI Vietnamese Bi-Encoder trên Hugging Face](https://huggingface.co/bkai-foundation-models/vietnamese-bi-encoder) – Model embedding chuẩn do trường ĐH Bách Khoa Hà Nội huấn luyện.

### 4.3. RAGAS Framework & Đánh Giá Tự Động (Trọng Tâm Nhất)
* **Trang chủ & Tài liệu RAGAS:**
  * [RAGAS Official Documentation](https://docs.ragas.io/en/stable/) – Bắt buộc phải đọc phần `Concepts` (Metrics: Faithfulness, Answer Relevance, Context Precision, Context Recall).
  * [RAGAS Testset Generation Guide](https://docs.ragas.io/en/stable/getstarted/rag_eval/) – Cách tạo Synthetic Dataset tự động từ file văn bản.
* **Bài báo khoa học gốc:**
  * [RAGAS: Automated Evaluation of Retrieval Augmented Generation (EACL 2024)](https://aclanthology.org/2024.eacl-demo.16/) – Đọc abstract và mục 3 (Metrics) để trích dẫn vào báo cáo đồ án.
* **Khóa học ngắn:**
  * [Evaluating and Debugging Generative AI Models Using Weights & Biases / RAGAS](https://www.deeplearning.ai/short-courses/evaluating-debugging-generative-ai/) (DeepLearning.AI).

### 4.4. MLflow cho LLMs
* **Tài liệu chính thức:**
  * [MLflow LLM Tracking & Evaluation Guide](https://mlflow.org/docs/latest/llms/index.html) – Hướng dẫn theo dõi Prompt, tham số và kết quả đánh giá LLM trên MLflow UI.
  * [MLflow Evaluate for RAG](https://mlflow.org/docs/latest/llms/rag/index.html) – Tích hợp trực tiếp RAG evaluation vào MLflow.

---

## 5. Hướng Dẫn Thực Hành Nhanh (Quickstart Checklist Dành Cho Phú)

Để không bị ngợp, hãy làm theo đúng 5 bước sau đây:

### Bước 1: Dựng môi trường & Thử nghiệm RAG Local (Hoàn thành trước 11/10)
Cài đặt các thư viện cần thiết:
```bash
pip install langchain langchain-community qdrant-client sentence-transformers ragas mlflow
```
Chạy một Docker container chứa Qdrant local:
```bash
docker run -p 6333:6333 -p 6334:6334 qdrant/qdrant
```

### Bước 2: Viết script nạp văn bản và test truy vấn
* Dùng `RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)` để cắt văn bản.
* Dùng mô hình embedding tạo vector và đẩy vào Qdrant Collection.
* Viết hàm `retrieve(query, top_k=4)` để lấy ra các đoạn text liên quan nhất.

### Bước 3: Lắp ráp Prompt và gọi LLM
* Ghép `{context}` lấy từ Qdrant và `{question}` của user vào Prompt Template có thẻ XML `<context>`.
* Gọi API Claude 3.5 Sonnet (AWS Bedrock) hoặc Ollama Local để nhận câu trả lời.

### Bước 4: Tạo bộ test `evaluation_dataset.json` (Hoàn thành trước 25/10)
Tạo file dữ liệu kiểm thử tối thiểu gồm 10-20 câu hỏi đầu tiên:
```json
[
  {
    "question": "Quy định về thời gian thử việc của nhân viên là bao lâu?",
    "ground_truth": "Thời gian thử việc tối đa là 60 ngày đối với vị trí có trình độ cao đẳng trở lên và 30 ngày đối với vị trí chuyên môn trung cấp.",
    "context": ["Căn cứ Bộ luật Lao động, thời gian thử việc đối với vị trí cần chuyên môn cao đẳng trở lên không quá 60 ngày, vị trí khác không quá 30 ngày..."]
  }
]
```

### Bước 5: Viết script `eval_pipeline.py` kích hoạt Quality Gate (Hoàn thành trước 01/11)
Đo lường bằng RAGAS và quyết định Pass/Fail:
```python
import sys
import json
from ragas import evaluate
from ragas.metrics import faithfulness, answer_relevance, context_recall
from datasets import Dataset

# 1. Load dataset và chạy evaluate
# (Giả sử kết quả trả về đối tượng score)
# 2. Kiểm tra điều kiện Quality Gate:
faithfulness_score = result["faithfulness"]
answer_relevance_score = result["answer_relevance"]

print(f"Faithfulness: {faithfulness_score}, Relevance: {answer_relevance_score}")

if faithfulness_score < 0.85 or answer_relevance_score < 0.80:
    print("❌ QUALITY GATE FAILED! Chất lượng câu trả lời không đạt chuẩn.")
    sys.exit(1) # Trả về lỗi để GitHub Actions của Tường Vân chặn build

print("✅ QUALITY GATE PASSED! Sẵn sàng để deploy.")
sys.exit(0)
```

---
*Tài liệu này được biên soạn bám sát theo [overview.md](../archive/planning/initial-project-overview.md), [task.md](../archive/planning/llmops-responsibilities.md) và [rag_pipeline_design.md](../engineering/llmops/pipeline-design.md).*
