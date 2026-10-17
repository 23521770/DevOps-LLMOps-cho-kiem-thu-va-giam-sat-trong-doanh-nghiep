> Ghi chép và prompt ban đầu, lưu để tham khảo; không phải kế hoạch triển khai đã chốt. Xem [kiến trúc tổng thể](../../architecture/overview.md).

AI Evaluation Engineer
Đây là người chịu trách nhiệm trả lời:

"Làm sao biết RAG chatbot trả lời tốt?"
Công việc
Xây dựng Evaluation Dataset:

evaluation/
├── dataset.json
├── run_evaluation.py
├── metrics.py
└── results/

Dataset:

Question
Ground Truth
Context
Expected Answer

Ví dụ:

Question:
"Nhân viên được nghỉ phép bao nhiêu ngày?"

Ground truth:
"12 ngày/năm"

Metrics
Nghiên cứu và triển khai:


Faithfulness

Answer Relevance

Context Relevance

Context Recall

ROUGE nếu phù hợp

Latency

Token usage
Sử dụng RAGAS cho phần đánh giá RAG.

Quan trọng nhất
TV2 phải tạo một script có thể chạy tự động:

python evaluate.py


và trả về:

Faithfulness: 0.91
Answer Relevance: 0.89
Context Relevance: 0.87

Sau đó output được xuất thành JSON:

evaluation_result.json


để TV3 đưa vào CI/CD. enterprise-rag-llmops/
│
├── app/                    # TV1
│   ├── api/
│   ├── rag/
│   ├── prompts/
│   └── config/
│
├── evaluation/             # TV2
│   ├── dataset/
│   ├── evaluate.py
│   ├── metrics.py
│   └── results/
│
├── observability/          # TV4
│   ├── phoenix/
│   └── tracing/
│
├── monitoring/             # TV5
│   ├── prometheus/
│   └── grafana/
│
├── deployment/             # TV3 + TV5
│   ├── docker/
│   └── docker-compose.yml
│
├── .github/
│   └── workflows/          # TV3
│       ├── ci.yml
│       ├── evaluation.yml
│       └── deploy.yml
│
├── tests/
│
├── Dockerfile
├── requirements.txt
└── README.md                ┌─────────────────────┐
                 │       Git Repo      │
                 └──────────┬──────────┘
                            │
                            ▼
                  ┌──────────────────┐
                  │  Bạn 2           │
                  │  DevSecOps CI/CD │
                  └────────┬─────────┘
                           │
              ┌────────────┼─────────────┐
              ▼            ▼             ▼
           Security      Build         Test
                           │
                           ▼
                  ┌──────────────────┐
                  │     Bạn 3        │
                  │ LLM Evaluation   │
                  └────────┬─────────┘
                           │
                     Quality Gate
                           │
                     ┌─────┴─────┐
                     │           │
                   PASS         FAIL
                     │           │
                     ▼           ▼
                  Deploy       Reject
                     │
                     ▼
              ┌───────────────┐
              │     Bạn 1     │
              │ Infrastructure │
              └───────┬───────┘
                      │
                      ▼
                Production RAG
                      │
            ┌─────────┴──────────┐
            ▼                    ▼
        Bạn 4                  Bạn 5
   Observability/FinOps      SRE/GitOps
            │                    │
            ▼                    ▼
        Metrics/Trace       Reliability
        Cost/Latency        Automation Tôi là người 2 hoặc người 3 tùy context (LLM evaluation á tôi phụ trách phần LLMOPS đồ đúng không ) Đây là trái tim AI của đề tài.
Bạn 3 trả lời:

"Làm thế nào để biết RAG của chúng ta đang tốt hay đang tệ?"
Phần 1: Evaluation Dataset
Ví dụ:

evaluation_dataset.json


Question
Context
Ground Truth

Ví dụ:

Question:
"Nhân viên được bao nhiêu ngày phép?"

Ground Truth:
"12 ngày/năm"

Bạn có thể tạo khoảng:
100–500 câu hỏi tùy khả năng nhóm.
Chia thành:

Easy
Medium
Hard
Unanswerable
Multi-hop

Phần 2: RAG Evaluation
Dùng RAGAS để đo:

Faithfulness
Answer Relevance
Context Relevance
Context Recall

và có thể thêm:

ROUGE


nếu dataset có reference answer phù hợp.
Phần 3: Prompt Versioning
Ví dụ:

Prompt v1
Prompt v2
Prompt v3

Bạn 3 quản lý:

prompts/
├── v1.txt
├── v2.txt
└── v3.txt

Sau đó đánh giá:

Prompt v1
     ↓
RAGAS
     ↓
0.81

Prompt v2
     ↓
RAGAS
     ↓
0.89

Phần 4: Quality Gate
Đây là chỗ Bạn 3 kết nối với Bạn 2.
Ví dụ:

Faithfulness >= 0.85
Answer Relevance >= 0.80

Nếu:

Faithfulness = 0.91


→ PASS.
Nếu:

Faithfulness = 0.63


→ FAIL.
CI/CD của Bạn 2 sẽ nhận kết quả này. 3. Vậy LLMOps là gì?
Bạn có thể hiểu:
LLMOps = cách quản lý, triển khai, kiểm thử và giám sát ứng dụng LLM trong môi trường thực tế.
Nó tương tự như:

Software
    ↓
DevOps

Machine Learning
    ↓
MLOps

Large Language Model / RAG
    ↓
LLMOps

Một ứng dụng web bình thường có:

Code
 ↓
Git
 ↓
CI/CD
 ↓
Deploy
 ↓
Monitoring

Một ứng dụng RAG cần thêm rất nhiều thứ:

Prompt
RAG pipeline
Embedding model
Vector database
LLM
Knowledge base
Evaluation
Token usage
Latency
Hallucination

Nên cần một pipeline quản lý riêng.
4. Đề tài này thực chất muốn xây dựng cái gì?
Có thể hình dung toàn bộ hệ thống như sau:

                 ┌────────────────────┐
                 │   Developer        │
                 │ Prompt / RAG Code  │
                 └─────────┬──────────┘
                           ↓
                     Git Repository
                           ↓
                     CI/CD Pipeline
                           ↓
                 ┌────────────────────┐
                 │ Automated Testing  │
                 │                    │
                 │ RAGAS              │
                 │ ROUGE              │
                 │ Accuracy           │
                 └─────────┬──────────┘
                           ↓
                    Evaluation Result
                           ↓
                 ┌────────────────────┐
                 │ Deploy RAG Chatbot │
                 └─────────┬──────────┘
                           ↓
                       Production
                           ↓
              ┌────────────┴────────────┐
              ↓                         ↓
        Monitoring                 Monitoring
              ↓                         ↓
        Phoenix/MLflow           Prometheus
                                      ↓
                                   Grafana

Đây chính là xương sống của đề tài.
5. Phần quan trọng nhất: Evaluation
Evaluation nghĩa là:

Đánh giá chất lượng của chatbot một cách tự động.
Thay vì mỗi lần sửa prompt lại phải ngồi hỏi chatbot bằng tay:

Q1 → đúng
Q2 → đúng
Q3 → sai
Q4 → đúng
...

Bạn tạo một dataset:
QuestionExpected AnswerChính sách nghỉ phép?12 ngàyChính sách hoàn tiền?7 ngàyThời gian làm việc?8:00–17:00......
Sau đó chạy chatbot qua toàn bộ dataset.
6. Ví dụ Evaluation
Giả sử có 100 câu hỏi.
Phiên bản RAG cũ:

Accuracy: 82%
Faithfulness: 79%
Answer relevance: 85%
Average latency: 3.2s

Bạn sửa prompt.
Chạy lại:

Accuracy: 89%
Faithfulness: 91%
Answer relevance: 88%
Average latency: 3.4s

Bạn có thể chứng minh:

Prompt mới cải thiện chất lượng câu trả lời.
Đây chính là giá trị học thuật rất rõ của đề tài.
7. RAGAS là gì?
RAGAS là framework rất phù hợp cho phần Evaluation RAG.
Nó cho phép đánh giá nhiều khía cạnh của hệ thống RAG.
Ví dụ:

Faithfulness
Câu trả lời có dựa trên context được truy xuất không?
Ví dụ:
Context:

Công ty cho phép nghỉ phép 12 ngày/năm.
Answer:

Nhân viên được nghỉ 12 ngày/năm.
→ Faithfulness cao.
Nhưng:

Nhân viên được nghỉ 15 ngày/năm.
→ Faithfulness thấp.
Context Relevance
Retriever có lấy đúng thông tin cần thiết không?
User hỏi:

"Chính sách hoàn tiền?"
Retrieved:

refund_policy.pdf


→ tốt.
Retrieved:

employee_salary.pdf


→ không tốt.
Answer Relevance
Câu trả lời có thực sự trả lời câu hỏi không?
Question:

"Công ty làm việc mấy giờ?"
Answer:

"Công ty được thành lập năm 2010..."
→ Answer relevance thấp.
8. ROUGE thì sao?
ROUGE thường dùng để so sánh câu trả lời với reference answer.
Ví dụ:
Reference:

"Nhân viên được nghỉ 12 ngày phép mỗi năm."
Model:

"Mỗi nhân viên được hưởng 12 ngày nghỉ phép hàng năm."
Hai câu khác nhau về wording nhưng cùng ý.
ROUGE có thể giúp đánh giá mức độ tương đồng về mặt từ/ngữ.
Tuy nhiên, không nên chỉ dùng ROUGE cho RAG vì câu trả lời đúng về nghĩa có thể dùng từ hoàn toàn khác reference.
Đây là một điểm bạn có thể đưa vào phần phân tích hạn chế của Evaluation trong đồ án.
9. Monitoring khác Evaluation như thế nào?
Đây là phần rất quan trọng.

Evaluation
Thường trả lời:

"Trước khi deploy, hệ thống có tốt không?"
Ví dụ:

RAG version 1
→ Faithfulness = 82%

RAG version 2
→ Faithfulness = 91%
 Trần Phú
— LLMOps & EvaluationThiết kế RAG pipeline, chọn LLM, Vector DB và Evaluation MetricsXây dựng RAG prototypeHoàn thiện RAG pipeline + Knowledge BaseXây dựng Evaluation Dataset + RAGASAutomated Evaluation + Quality GatePrompt versioning + experiment tracking + benchmarkSo sánh Prompt/RAG configurations + final benchmarkFinal Evaluation + kết quả thực nghiệm Đây là phần làm việc của tôi còn phía trên là toàn bộ context cần thiết Tổng kết lại tôi cần làm gì trong bước Thiết kế RAG pipeline, chọn LLM, Vector DB và Evaluation Metrics này vậy 