> Bản tổng quan và lịch phân công ban đầu được giữ để đối chiếu. Kế hoạch điều phối mới: [execution-plan.md](../../planning/execution-plan.md); kiến trúc chung: [overview.md](../../architecture/overview.md).

# Tổng quan Đề tài: LLMOps cho Ứng dụng RAG Doanh Nghiệp

## 1. Chủ đề Đề tài
**XÂY DỰNG VÀ TRIỂN KHAI KHUNG LLMOPS TỰ ĐỘNG HÓA KIỂM THỬ VÀ GIÁM SÁT ỨNG DỤNG RAG DOANH NGHIỆP**

## 2. Nội dung & Mục tiêu cốt lõi
*   Xây dựng ứng dụng **RAG (Retrieval-Augmented Generation)** phục vụ hỏi đáp và tra cứu thông tin từ bộ tài liệu/chính sách doanh nghiệp.
*   Xây dựng **Evaluation Dataset** và áp dụng các chỉ số (Faithfulness, Answer Relevance, Context Precision, Context Recall) để tự động đánh giá chất lượng, hạn chế Hallucination.
*   Thiết lập pipeline **CI/CD (Continuous Integration/Continuous Deployment)** tích hợp Build, Test, Security Check, Automated Evaluation và Quality Gate.
*   Áp dụng **Infrastructure as Code (IaC)** với Terraform và Docker để tự động hóa hạ tầng triển khai.
*   Xây dựng hệ thống **Observability và Monitoring** (Phoenix/MLflow, Prometheus, Grafana) để theo dõi hệ thống RAG, độ trễ, Token Usage, Error Rate và chi phí LLM.
*   Quản lý độ tin cậy của hệ thống qua các chỉ số **SRE, Health Check** và kiểm thử phục hồi lỗi (Chaos Engineering).
*   Thực hiện thực nghiệm, benchmark các cấu hình Prompt, Chunking, Retriever và Model để tìm ra điểm cân bằng giữa Chất lượng - Độ trễ - Chi phí.

## 3. Phân công Công việc (Roles & Responsibilities)
Đội ngũ phát triển (5 thành viên) được chia thành 5 trụ cột chính trong hệ sinh thái LLMOps & DevOps:
1.  **Lân:** IaC & Infrastructure (Terraform, AWS, Docker).
2.  **Tường Vân:** DevSecOps & CI/CD (GitHub Actions, Security Scanning).
3.  **Trần Phú:** LLMOps & Evaluation (RAG Pipeline, RAGAS, MLflow).
4.  **Kiệt:** Observability & FinOps (Phoenix, Prometheus, Grafana, Cost tracking).
5.  **Phúc Phan:** GitOps, SRE & Chaos (Argo CD, Reliability test, Health-check).

## 4. Lộ trình Triển khai (Timeline GĐ1 - GĐ9)

| Giai đoạn | Deadline | Lân (IaC) | Tường Vân (CI/CD) | Trần Phú (LLMOps) | Kiệt (Observability) | Phúc Phan (SRE) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **GĐ1** | 04/10 | TK AWS architecture, Terraform, Docker | TK Git workflow, CI/CD, GH Actions | TK RAG pipeline, LLM, Vector DB, Metrics | TK logging, metrics, tracing arch | TK SRE arch, health-check, reliability |
| **GĐ2** | 11/10 | Terraform VPC, subnet, IAM, SG, Compute | CI cơ bản: build + unit test | Xây dựng RAG prototype | Setup Phoenix và tracing cơ bản | Xây dựng health-check, service monitoring |
| **GĐ3** | 18/10 | Dockerize RAG + deployment infra | SAST + dependency/SCA scanning | Hoàn thiện RAG pipeline + Knowledge Base | Setup Prometheus + collect system metrics | Monitoring service health + alerting |
| **GĐ4** | 25/10 | Hoàn thiện TF modules + deploy RAG (AWS) | Trivy container scanning + security CI | Xây dựng Evaluation Dataset + RAGAS | Grafana dashboard cơ bản | Thiết lập SLI/SLO + alerting |
| **GĐ5** | 01/11 | Infra optimization + backup/recovery | Hoàn thiện CI/CD pipeline | Automated Evaluation + Quality Gate | LLM tracing + latency/token metrics | GitOps với Argo CD / automated deploy |
| **GĐ6** | 08/11 | Review infra + security config | Security Gate + pipeline optimization | Prompt versioning + experiment + benchmark| Cost tracking + FinOps dashboard | Chaos testing + failure recovery |
| **GĐ7** | 15/11 | Final infra review | Security report + CI/CD stabilization | So sánh Prompt/RAG configs + final benchmark | Hoàn thiện Observability/FinOps dashboard| Reliability test + recovery validation |
| **GĐ8** | 22/11 | Final deployment + IaC documentation | Final security audit + CI/CD docs | Final Evaluation + kết quả thực nghiệm | Final Monitoring/FinOps report | Final SRE/Chaos report + demo tích hợp |
| **GĐ9** | 29/11 | **FINAL DEMO / SUBMISSION** | **FINAL DEMO / SUBMISSION** | **FINAL DEMO / SUBMISSION** | **FINAL DEMO / SUBMISSION** | **FINAL DEMO / SUBMISSION** |

## 5. Kết quả Dự kiến (Deliverables)
1.  **Ứng dụng RAG Doanh nghiệp:** Hoạt động ổn định trên môi trường Cloud/Container.
2.  **LLMOps Evaluation Pipeline:** Tự động đo lường và phát hiện suy giảm chất lượng bằng RAGAS.
3.  **CI/CD Pipeline với Quality Gate:** Chặn các bản cập nhật (code/prompt) kém chất lượng lên Production.
4.  **Hệ thống Observability:** Dashboard theo dõi sức khỏe hệ thống, độ trễ và quản lý chi phí LLM.
5.  **Hạ tầng Tự động hóa:** Source code Terraform & Docker để tái tạo tự động toàn bộ môi trường.
6.  **Báo cáo Thực nghiệm:** Phân tích độ tương quan giữa Chất lượng – Độ trễ – Chi phí.
7.  **Khung LLMOps khép kín:** Hình thành quy trình chuẩn: Develop → Evaluate → Deploy → Monitor → Improve.

## 6. Q&A Kiến Trúc: Vai Trò Của LLM & Embedding Model Trong Hệ Thống RAG

### 6.1. Luồng dữ liệu tổng thể (Data Flow)
```
User hỏi → [Embedding Model] biến câu hỏi thành vector
         → [Vector DB - Qdrant] tìm Top-K chunks gần nhất (context)
         → [LLM - Generation] đọc context + câu hỏi → sinh câu trả lời
         → [LLM - Judge / RAGAS] chấm điểm câu trả lời → Pass/Fail Quality Gate
```

### 6.2. LLM phục vụ 2 mục đích khác nhau

| Mục đích | Vai trò | Giải thích |
| :--- | :--- | :--- |
| **① Generation (RAG Runtime)** | Nhận context từ Retriever + câu hỏi user → **sinh câu trả lời** | Đây là chức năng chính của chatbot RAG |
| **② LLM-as-a-Judge (RAGAS Evaluation)** | RAGAS dùng LLM để **chấm điểm** câu trả lời (Faithfulness, Answer Relevance...) | LLM đóng vai "giám khảo", đánh giá câu trả lời có bịa đặt không |

*Nói cách khác: LLM vừa là "học sinh" (sinh câu trả lời), vừa là "giám khảo" (chấm điểm cho RAGAS). Trong thực tế, nhiều team dùng model rẻ để sinh (Haiku/Qwen), model mạnh để chấm (Sonnet/GPT-4o).*

### 6.3. Embedding Model — Thành phần QUAN TRỌNG NHẤT cho chất lượng RAG
*   **Chức năng:** Biến text thành vector trong không gian đa chiều để Qdrant có thể tìm kiếm theo ngữ nghĩa (Semantic Search).
*   **Tại sao quan trọng nhất?** Nếu Embedding kém → Retriever trả context sai → LLM dù mạnh đến đâu cũng trả lời sai → RAGAS chấm điểm thấp. **"Garbage In, Garbage Out."**
*   **Lựa chọn Embedding Model:**

| Model | Ưu điểm | Nhược điểm | Dùng khi nào |
| :--- | :--- | :--- | :--- |
| `text-embedding-3-small` (OpenAI) | Đa ngữ tốt, chuẩn mực ngành, dễ dùng | Tốn phí API, gửi data qua internet | Dev nhanh, dataset tiếng Anh |
| `vietnamese-bi-encoder` (BKAI - ĐH Bách Khoa HN) | Chuyên tiếng Việt, miễn phí, chạy local 100% | Chỉ mạnh tiếng Việt | Dataset tiếng Việt, demo DN |

### 6.4. AWS Bedrock là gì?
*   **Bedrock = "Siêu thị Model" của AWS.** Các model (Claude, Llama, Titan...) đã được AWS deploy sẵn, chỉ cần gọi API — không cần tự host, không cần GPU.
*   **Tính phí:** Theo token (pay-per-use), không cần thuê server chạy model.
*   **Lưu ý:** Tài khoản AWS thường (free tier/student) có thể **chưa được bật** Bedrock. Cần kiểm tra với Lân (IaC) xem tài khoản nhóm có quyền truy cập không. Nếu không → dùng self-hosted qua Ollama (Qwen2.5 / Llama-3).
