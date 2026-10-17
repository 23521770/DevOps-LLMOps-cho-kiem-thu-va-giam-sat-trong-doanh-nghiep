> Phạm vi công việc LLMOps ban đầu. Giao việc theo tuần và tiêu chí bàn giao dùng [kế hoạch chung](../../project/execution-plan.md); kiến trúc dùng [overview.md](../../architecture/overview.md).

> Đây là ghi chép tư vấn ban đầu, **không phải chính sách bảo mật/nhà cung cấp được duyệt**. Không áp dụng các khẳng định tuyệt đối về API public, SLA, VPC hoặc tự phục hồi như kết luận đã được kiểm chứng. Baseline hiện dựa prototype BKAI/Qdrant, model access cần xác minh riêng; phương án GPU không mặc định phù hợp [AWS Free plan/$200](../../architecture/aws-account-constraints.md). Xem [hiện trạng và việc bàn giao còn thiếu](../../evidence/reports/project-audit-2026-10-16.md).

Chào Phú. Ở giai đoạn đầu tiên "Thiết kế RAG pipeline, chọn LLM, Vector DB và Evaluation Metrics", mục tiêu của bạn là chốt hạ kiến trúc tổng thể, stack công nghệ và bộ tiêu chuẩn đo lường chất lượng trước khi bắt tay vào code.

Dưới đây là các công việc cụ thể bạn cần hoàn thành trong bước này:

1. Thiết kế RAG Pipeline
Bạn cần vẽ ra (bằng draw.io hoặc công cụ tương tự) luồng đi của dữ liệu từ khi người dùng đặt câu hỏi đến khi nhận câu trả lời, bao gồm:

Data Ingestion: Cách xử lý tài liệu nguồn (PDF, TXT, HTML...), chiến lược chunking (chia nhỏ văn bản) size bao nhiêu, overlap thế nào.

Retrieval: Luồng query đi qua Embedding Model, search trong Vector DB, lọc metadata, và top-K documents trả về.

Generation: Cấu trúc của template Prompt kết hợp Context (từ Vector DB) và Question (từ user) để đưa vào LLM.

2. Chọn LLM và Embedding Model
Cần xác định rõ model nào sẽ đảm nhận nhiệm vụ nào để cân bằng giữa chi phí, tốc độ (Latency) và độ chính xác:

Generation Model (LLM): Chọn model dùng để sinh câu trả lời (ví dụ: GPT-4o-mini, Gemini 1.5 Flash cho tốc độ/giá rẻ, hoặc các model mã nguồn mở như Llama 3 8B, Qwen2 chạy qua API/Ollama). Cần ưu tiên model hỗ trợ tiếng Việt tốt.

Embedding Model: Chọn model để chuyển đổi text thành vector (ví dụ: text-embedding-3-small của OpenAI, hoặc các model multilingual mã nguồn mở).

Metric Cần Đánh Giá Khi Chọn: Context window limit, API cost, và Token limits.

3. Chọn Vector Database
Xác định nơi lưu trữ và truy vấn vector.

Bạn có thể sử dụng Milvus nếu muốn tối ưu cho scale lớn và tìm kiếm similarity tốc độ cao.

Hoặc sử dụng PostgreSQL với pgvector nếu hệ thống cần quản lý chặt chẽ metadata hoặc bạn muốn tận dụng luôn RDBMS.

Cần quyết định cấu hình index (như HNSW hay IVF) và metric tính khoảng cách (Cosine Similarity, L2).

4. Xác định Evaluation Metrics & Quality Gate (Trọng tâm của LLMOps)
Đây là phần cốt lõi cho vai trò của bạn. Bạn cần chốt bộ metrics sẽ dùng để đánh giá tự động và các ngưỡng (thresholds) để quyết định Pass/Fail trong CI/CD.

RAGAS Metrics (Đánh giá ngữ nghĩa):

Faithfulness: Tránh Hallucination (câu trả lời có hoàn toàn dựa vào context hay không).

Answer Relevance: Câu trả lời có đúng trọng tâm câu hỏi không.

Context Relevance: Retriever lấy ra thông tin có sạch và đúng không (hay lấy rác).

Context Recall: Retriever có lấy đủ thông tin để trả lời không.

Traditional Metrics (Đánh giá Text): ROUGE (chỉ dùng tham khảo xem có khớp keyword với Ground Truth không, cần ghi chú rõ hạn chế của ROUGE trong RAG).

Operational Metrics:

Latency: Thời gian phản hồi trung bình (ví dụ: phải < 3.5s).

Token usage/Cost: Chi phí cho mỗi truy vấn.

Thiết lập Quality Gate: Định nghĩa rõ luật cho CI/CD. Ví dụ: RAG pipeline chỉ được push lên Production nếu Faithfulness >= 0.85 VÀ Answer Relevance >= 0.80.

5. Định nghĩa định dạng I/O cho Evaluation
Xác định schema cho file đầu vào và đầu ra để chuẩn bị cho bước code tự động:

Input (dataset.json): Cấu trúc gồm question, ground_truth, context (tùy chọn).

Output (evaluation_result.json): Thống nhất format kết quả xuất ra (chứa các điểm số RAGAS, Latency) để team CI/CD (bạn số 2) có thể đọc được bằng script và chặn merge code nếu rớt Quality Gate.

Đầu ra (Deliverable) của bước này: Một tài liệu/document ngắn gọn liệt kê kiến trúc pipeline, các model/DB đã chọn, bộ metrics cụ thể (kèm Quality Gate), và cấu trúc file JSON sẽ dùng để liên kết với hệ thống CI/CD.

Bạn muốn bắt đầu thảo luận chi tiết vào việc chọn LLM hay xác định các tiêu chí cho Quality Gate trước?

1. Giải đáp thắc mắc: "Có phải dùng Model chạy tại doanh nghiệp (Local) không dùng API ngoài?"
Đúng một phần, nhưng bối cảnh ở đây là Cloud (AWS) chứ không phải máy chủ vật lý đặt ở công ty (On-premise).
Nhìn vào task của Lân (IaC & Infrastructure): bạn ấy dùng AWS, Terraform (VPC, Subnet, Security Group). Điều này có nghĩa là hệ thống của bạn được host trên môi trường Cloud (AWS) nhưng nằm trong một mạng riêng ảo (VPC) cực kỳ bảo mật.

Đối với bài toán Enterprise (Doanh nghiệp) yêu cầu bảo mật dữ liệu, bạn có 2 lựa chọn chính cho Model trong kiến trúc này:

Self-hosted Open-source LLM (Khuyên dùng cho đề tài này): Bạn tải các model mã nguồn mở (như Llama-3-8B, Qwen2, v.v.) và deploy chúng chạy trực tiếp trên các máy ảo (EC2) hoặc cluster của AWS. Dữ liệu hoàn toàn không đi ra khỏi mạng VPC của Lân.

Enterprise API (Managed Service): Dùng các dịch vụ dành riêng cho doanh nghiệp như AWS Bedrock hoặc Azure OpenAI. Các dịch vụ này có cam kết pháp lý (SLA) là không lưu lại dữ liệu prompt của user để train model.
(Lưu ý: Tuyệt đối KHÔNG dùng API OpenAI public thông thường vì sẽ vi phạm bảo mật dữ liệu doanh nghiệp).

Vì Kiệt có làm phần FinOps (Cost tracking) và tính Latency/Token, nếu bạn chọn Self-hosted, chi phí sẽ tính theo giờ thuê server AWS. Nếu dùng Enterprise API, chi phí tính theo Token. Cả hai đều phù hợp với đề tài.

2. Bức tranh tổng thể của đề tài (The Big Picture)
Đề tài này KHÔNG CHỈ LÀ "xây dựng một con RAG chatbot".
Đề tài này là: Xây dựng một hệ sinh thái Vận hành LLM chuẩn Enterprise (LLMOps) hoàn toàn tự động, an toàn và chịu lỗi cao.

Hãy hình dung một kịch bản: Giám đốc yêu cầu cập nhật lại file "Chính sách nhân sự" và sửa lại Prompt để Chatbot trả lời thân thiện hơn. Điều gì sẽ xảy ra trong hệ thống của nhóm bạn?

Bước 1 - Dev & Security (Bạn + Tường Vân): Bạn cập nhật code/prompt và push lên GitHub. Ngay lập tức, CI/CD của Vân chạy. Nó quét xem code có dính mã độc không (SAST), Docker image có lỗ hổng không (Trivy).

Bước 2 - Automated Evaluation (Trần Phú - Trái tim AI): CI/CD gọi đến script đánh giá của bạn (RAGAS). Hệ thống sẽ tự động dùng bộ 100 câu hỏi test (Dataset) bắn vào con Chatbot mới.

Nếu Faithfulness = 95% -> PASS Quality Gate.

Nếu Chatbot ảo giác (Hallucination), Faithfulness = 60% -> FAIL, CI/CD chặn đứng lại, không cho phép deploy.

Bước 3 - Deployment (Phúc Phan + Lân): Khi Pass bài test của bạn, công cụ GitOps (ArgoCD) của Phúc sẽ tự động kéo bản cập nhật mới nhất và deploy lên hạ tầng AWS do Lân xây dựng sẵn (VPC an toàn). Nếu lúc deploy có lỗi sập server, hệ thống của Phúc có khả năng tự phục hồi (Chaos testing/Recovery).

Bước 4 - Observability & Monitoring (Kiệt + Phúc): Chatbot chạy thực tế. Kiệt dùng Phoenix để theo dõi (Trace) xem user đang hỏi gì, tốn bao nhiêu tiền (FinOps), tốn bao nhiêu giây (Latency). Nếu server quá tải hoặc trả lời chậm, Prometheus/Grafana của Kiệt và Phúc sẽ hú còi báo động (Alerting).

3. Tóm tắt vai trò của Trần Phú trong chuỗi thời gian này
Bạn nắm giữ "Cổng kiểm định chất lượng AI" (Quality Gate). Nếu không có bạn, team sẽ mù tịt không biết con Chatbot đang trả lời đúng hay bịa chuyện (Hallucination).

Chi tiết tiến độ của bạn:

04/10 - 18/10 (Xây móng RAG): Chốt kiến trúc RAG, chọn LLM (mã nguồn mở hoặc AWS Bedrock), Vector DB (ví dụ: Milvus/pgvector). Code lên bản RAG mẫu và nạp tài liệu (Knowledge Base).

25/10 - 01/11 (Xây bộ test tự động - Quan trọng nhất): Bạn phải tạo ra evaluation_dataset.json (ground truth) và viết script dùng framework RAGAS. Script này phải tự động chạy và trả ra điểm số. Bạn phối hợp với Vân để nhét script này vào GitHub Actions. Từ đây, bất cứ ai sửa code đều phải qua ải của bạn.

08/11 - 15/11 (Tối ưu & Thử nghiệm): Bạn bắt đầu thử nghiệm các kỹ thuật (Prompt engineering, thay đổi chunk size, thay model) -> Chạy lại benchmark để chứng minh: "Phiên bản V2 tốt hơn V1 bao nhiêu phần trăm" và ghi nhận lại.

22/11 (Chốt sổ): Có bản báo cáo cuối cùng về chất lượng thực nghiệm RAG để chuẩn bị báo cáo (Demo).

Tóm lại: Bài toán của team bạn rất đồ sộ và mang tính thực tế cực cao của các tập đoàn công nghệ. Việc của Phú là đảm bảo AI phải luôn trả lời chính xác và được đo lường bằng những con số tự động, thay vì đánh giá bằng cảm tính.
