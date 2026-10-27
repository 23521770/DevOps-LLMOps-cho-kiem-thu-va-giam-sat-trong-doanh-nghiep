# Kiến trúc tổng thể nền tảng LLMOps cho RAG doanh nghiệp

**Cập nhật môi trường 20/10/2026:** yêu cầu ba môi trường là bắt buộc; người dùng xác nhận giảng viên chưa quy định cách tách. Nhóm đề xuất một cluster/ba EC2 và ba namespace `rag-dev`, `rag-staging`, `rag-production`, có app/data/config/quyền riêng. Đọc [thiết kế môi trường](environments.md) để xem topology, promotion, identity và ENV-01–ENV-12. Chưa triển khai ba môi trường trong lần viết này.

Nhóm 5 — NT548.R11 — Năm học 2026–2027

| Thuộc tính | Giá trị |
|---|---|
| Phiên bản tài liệu | 0.5 — bổ sung Ansible giữa Terraform và GitOps trên nền ba EC2 dùng chung |
| Ngày cập nhật platform | 21/10/2026: Ansible cho OS/bootstrap, network/compute baseline; nghiên cứu ban đầu 16/10 |
| Định hướng đã xác nhận | AWS, ba EC2 tự dựng Kubernetes (1 control plane + 2 worker), Ansible từ WSL, Argo CD; bỏ EKS, giữ năm vai trò |
| Tài khoản / kinh phí | API ngày 21/10: FREE/ACTIVE, credit 199.27 USD, plan expiry 09/03/2027; Singapore, ba m7i-flex.large, 4 giờ/ngày. Model access xác minh riêng; [constraints](aws-account-constraints.md) |
| Đối tượng đọc | Cả năm thành viên, người review và giảng viên |
| Mốc dự kiến | Tổng duyệt 29/11/2026; nộp đầu tháng 12, ngày chính xác chưa chốt |
| Bằng chứng hiện trạng | Theo [checklist chung](../evidence/README.md); kiểm mốc và phạm vi, đặc biệt máy mới sau incident 21/10 |
| Tình trạng quyết định | Các lựa chọn ngoài định hướng đã xác nhận là đề xuất cần nhóm rà soát |

## Cách đọc và sử dụng

Đọc [checklist hiện trạng](../evidence/README.md), [sơ đồ high level](llmops-high-level.md) và [ràng buộc AWS](aws-account-constraints.md) trước. Deployment view đầy đủ trong mục 12 là kiến trúc tham chiếu để deep dive; **không yêu cầu bật ngay ALB, NAT, CloudWatch hoặc toàn bộ observability**. Profile lab ban đầu ưu tiên port-forward, các đợt tích hợp trên EC2 có dự toán và triển khai từng thành phần. Dịch vụ/tính năng chưa xác minh tài khoản tiếp tục có điều kiện.

Đọc mục 1–6 để hiểu hệ thống làm gì và các phần phối hợp thế nào. Đọc mục 7–11 để hiểu ba luồng query, dữ liệu và phát hành. Mục 12–18 mô tả các ràng buộc vận hành và hợp đồng cần cho việc triển khai. Mục 19–21 giúp chuyển kiến trúc thành các phần deep dive có thể nghiệm thu.

| Nội dung cần tìm | Đến mục |
|---|---|
| Bài toán và rà soát sơ đồ cũ | [1. Bài toán](#1-bài-toán-giá-trị-và-kết-quả-cần-chứng-minh), [2. Rà soát](#2-rà-soát-sơ-đồ-được-cung-cấp) |
| Context và thành phần | [5. Ranh giới](#5-bối-cảnh-và-ranh-giới-hệ-thống), [6. Thành phần](#6-thành-phần-và-trách-nhiệm) |
| Query và KB | [7. Query](#7-luồng-query-trực-tuyến), [8. Dữ liệu](#8-dữ-liệu-ingestion-và-version-của-kb) |
| Evaluation và release | [9. Evaluation](#9-evaluation-baseline-và-quality-gate), [10. CI/CD](#10-cicd-và-tính-toàn-vẹn-của-release), [11. GitOps](#11-gitops-rollout-và-rollback) |
| Cloud và bảo mật | [12. AWS/EC2/Kubernetes](#12-topology-aws-và-kubernetes-tự-quản-lý-trên-ec2), [13. Identity](#13-identity-secrets-và-bảo-vệ-dữ-liệu) |
| Quan sát và reliability | [14. Observability](#14-observability-và-experiment-tracking), [15. SRE](#15-reliability-health-và-slo) |
| Capacity và recovery | [16. Capacity/cost](#16-capacity-scaling-và-chi-phí), [17. Recovery](#17-failure-model-backup-và-khôi-phục) |
| Triển khai từng phần | [18. Contracts](#18-hợp-đồng-tích-hợp-chi-tiết), [19. Repo](#19-cấu-trúc-repository-đích-và-lộ-trình-chuyển-từ-prototype), [20. Quyết định](#20-sổ-quyết-định-kiến-trúc-và-phần-còn-mở), [21. Deep dive](#21-nghiệm-thu-kiến-trúc-và-thứ-tự-deep-dive) |

Đây là tài liệu kiến trúc để nhóm dùng chung, không phải hướng dẫn chạy toàn bộ hệ thống ngay lập tức. Các endpoint, schema, metric và thư mục đích bên dưới là **đặc tả đề xuất**, trừ nơi ghi rõ đang tồn tại trong source. Không suy ra một thành phần đã chạy chỉ vì nó xuất hiện trong sơ đồ.

Tài liệu đi cùng:

- [Đối chiếu sơ đồ gốc và ghi chép nghiên cứu](research.md).
- [Bản đồ công cụ theo flow, người phụ trách và hiện trạng](toolchain-map.md).
- [High-level architecture LLMOps: Excalidraw, Mermaid và ảnh xem trước](llmops-high-level.md).
- [Kế hoạch theo tuần và phân công nhóm](../project/execution-plan.md).
- [Thiết kế CI/CD trước đây](../engineering/devsecops/ci-cd-design.md), [luồng CI/CD cơ bản](../engineering/devsecops/ci-cd-design.md).
- [Thiết kế SRE](../engineering/gitops/README.md#reliability-contract), [health checks](../engineering/gitops/health-checks.md), [reliability](../engineering/gitops/reliability-strategy.md).
- [Prototype RAG hiện có](../../llmops-model-eval-db-design/rag_prototype/README.md).

Ngày 20/10/2026 người dùng chốt bỏ EKS, dùng ba EC2 tự dựng Kubernetes. A01 bên dưới thay quyết định nền tảng ngày 16/10; các báo cáo/archive trước đó giữ bối cảnh lịch sử. Đọc [baseline ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md) trước khi triển khai; public network một AZ đã apply; compute chọn m7i-flex.large/Ubuntu 24.04 và lịch 4 giờ/ngày. Runtime/Kubernetes pins theo thiết kế Ansible; CNI network implementation, workload identity và capacity còn cần thiết kế/đo và nghiệm thu.

## 1. Bài toán, giá trị và kết quả cần chứng minh

### 1.1. Bài toán

Một ứng dụng RAG có thể build thành công và trả HTTP 200 nhưng vẫn trả lời sai, thiếu căn cứ hoặc tốn chi phí hơn bản cũ. Thay đổi prompt, cách chunk, retriever, embedding, KB hay model đều có thể gây suy giảm mà unit test thông thường chưa phát hiện.

Nhóm xây dựng một quy trình có thể đo chất lượng, kiểm soát phát hành, quan sát hành vi sau triển khai và dùng kết quả để cải thiện phiên bản tiếp theo. Ứng dụng RAG là workload để kiểm chứng quy trình đó.

### 1.2. Bối cảnh sử dụng đầu tiên

Đề xuất: trợ lý tra cứu tài liệu mua sắm/đấu thầu cho doanh nghiệp, tận dụng corpus pháp luật/đấu thầu đang có trong prototype. Câu hỏi được trả lời dựa trên một tập tài liệu có phiên bản và có dẫn nguồn. Câu ngoài phạm vi hoặc thiếu căn cứ phải được xử lý theo policy.

Đây là bối cảnh cần cả nhóm xác nhận. Nếu đổi sang SOP/chính sách doanh nghiệp mô phỏng, phải đổi cả nguồn dữ liệu, reference và bộ đánh giá. Tài liệu công khai hoặc mô phỏng cần được mô tả đúng nguồn. Không gọi corpus đang dùng là dữ liệu nội bộ thật.

### 1.3. Các kết quả cuối kỳ

| Kết quả | Bằng chứng cần có |
|---|---|
| Query có căn cứ | Request/response, nguồn được retrieve, citation và trace tương ứng |
| Từ chối đúng phạm vi | Ca thiếu căn cứ/ngoài phạm vi được kiểm tra bằng rubric rõ ràng |
| Phát hiện regression | Candidate và baseline chạy trên bộ case có phiên bản; report từng case và phần so sánh |
| Chặn phát hành | FAIL hoặc ERROR không thay đổi release đang phục vụ |
| Triển khai có thể truy ngược | Commit → image digest → release descriptor → GitOps revision → workload |
| Quan sát được | Metrics, trace, log, token usage và ước tính chi phí nối được theo request/release/run |
| Khôi phục được | Test lỗi, rollback/restore có timeline và xác minh query sau khôi phục |

### 1.4. Phạm vi để hoàn thành trong kỳ học

Baseline gồm một API RAG, một đường ingestion có kiểm soát, một evaluator offline, một pipeline phát hành, một cluster Kubernetes tự quản lý trên ba EC2 và hệ thống telemetry. Retrieval, embedding và generator là module trong cùng ứng dụng, chưa cần tách thành ba microservice.

Redis, queue ingestion thường trực, upload tài liệu tùy ý, frontend lớn, service mesh, multi-region, canary và bộ điều khiển tự sửa lỗi là các mở rộng. Chỉ thêm khi một nhu cầu được đo hoặc một tiêu chí đồ án yêu cầu. HPA là bước mở rộng có điều kiện sau khi ứng dụng và tài nguyên được đo.

## 2. Rà soát sơ đồ được cung cấp

Sơ đồ gốc có bảy phần hợp lý: Development; CI/CD; Registry; Kubernetes runtime; Observability; Storage/Data; Feedback. Giữ cách nhìn vòng đời này, nhưng bổ sung ranh giới và quy tắc dưới đây.

| Chi tiết trong hình gốc | Điều còn thiếu hoặc dễ hiểu sai | Điều chỉnh trong bản này |
|---|---|---|
| Evaluation trước Build & Push image | Code được đánh giá có thể khác image cuối cùng | Build/scan candidate trước, evaluate theo digest, promote đúng digest |
| Registry có `latest` và version tags | Tag có thể thay đổi; chưa xác định artifact được gate | Tag SHA để tra cứu, digest để deploy và rollback |
| Update manifests ghi image tag | Chưa có điều kiện promotion và version của KB/config | Release descriptor ràng buộc image, config, KB, dataset/evaluator và report |
| GHCR/ECR; EKS/GKE/AKS; Qdrant/Pinecone | Là danh sách lựa chọn, chưa phải một kiến trúc để triển khai | Baseline dùng AWS/ECR/Kubernetes trên EC2, Qdrant và Bedrock |
| LLM & Embedding chung một ô | Dễ tưởng cả hai đều gọi dịch vụ bên ngoài | BKAI CPU trong API/ingestion; generator Bedrock; judge là dependency offline riêng |
| Ingestion/indexing worker | Chưa rõ ai kích hoạt, nạp vào đâu, xử lý lỗi thế nào | CLI ở local, Kubernetes Job trên Kubernetes/EC2; build KB mới, kiểm tra rồi mới cho release dùng |
| Phoenix và MLflow ở nhiều phần | Có khả năng lưu trùng dữ liệu, trách nhiệm không rõ | Phoenix là nơi xem trace RAG; MLflow là nơi so experiment; report gốc lưu có phiên bản |
| Logs/Traces/Metrics cùng một mũi tên | Chưa chỉ rõ bên phát, bên thu và nơi lưu | Log stdout → CloudWatch; OTLP → Phoenix; Prometheus scrape metrics |
| Health Checks và HPA | Cài công cụ chưa chứng minh recovery hoặc capacity | Probe có semantics riêng; HPA cần metrics/resources và load test |
| Storage chung | Chưa có DB cho metadata/trace, PVC, backup hay retention | Bổ sung PostgreSQL, S3 và EBS/PVC với trách nhiệm cụ thể |
| Enterprise documents | Chưa có trust boundary và phân quyền dữ liệu | Baseline dùng dữ liệu công khai/mô phỏng; tài liệu truy hồi là dữ liệu không đáng tin cậy |
| Feedback & Improvement | Chưa có người nhận và cách đưa thay đổi trở lại | Incident/eval finding → issue → PR → kiểm tra lại → release |

Các chỉnh sửa là kết luận thiết kế cho nhóm, được giải thích và đối chiếu nguồn trong [ghi chép nghiên cứu](research.md).

## 3. Hiện trạng và khoảng cách đến kiến trúc đích

Nguồn trạng thái và nghiệm thu duy nhất là [checklist chung](../evidence/README.md). Bảng source ngày 16/10 trước đây được đối chiếu qua [audit lịch sử](../archive/reports/rag-review-history.md#repository-16-10); không dùng kết luận “chưa có Terraform” của mốc đó cho working tree hiện tại.

| Phần | Cách tra cứu hiện tại |
|---|---|
| AWS foundation và automation | Code đã có tại [Terraform](../../infrastructure/terraform/README.md), [danh mục script](../../scripts/README.md); INF/AUT ghi riêng local test và cloud snapshot |
| OS và cluster | [Thiết kế Ansible](../engineering/infrastucture/ansible-bootstrap.md) đã chọn; K8S ghi các bước chưa triển khai/nghiệm thu |
| RAG prototype | [README cạnh code](../../llmops-model-eval-db-design/rag_prototype/README.md); Phú chốt implementation/provider, không khóa theo thông số baseline cũ trong bản tham chiếu này |
| Evaluation, GitOps, telemetry và ba môi trường | EVAL/CI/REL/OBS/ENV trong checklist theo dõi kết quả tích hợp; sơ đồ/contract dưới đây mô tả kiến trúc đích |

Các mục 7–18 là hợp đồng/tham chiếu để deep dive. Schema, ngưỡng và model cần owner xác nhận trước implementation; prototype, mock hoặc workflow echo không xác nhận chất lượng hoặc khả năng vận hành.

## 4. Các nguyên tắc kiến trúc

| Nguyên tắc | Quy tắc cụ thể áp dụng |
|---|---|
| Thay đổi nhỏ, có phản hồi sớm | Một PR có tiêu chí nghiệm thu; cuối mỗi mốc có demo tích hợp |
| Cùng sở hữu kết quả | Owner chuyên môn không biến thành năm phần việc tách rời; contract được bên nhận review |
| Một artifact qua nhiều bước | Build một candidate; kiểm tra, promote và rollback theo digest |
| Tách query, ingestion và đánh giá | Query không ingest lại corpus; judge không nằm trên đường trả lời người dùng |
| Dữ liệu/config cũng là thay đổi phát hành | Chuyển KB, prompt hoặc model phải có version, đánh giá và kế hoạch quay lại |
| Kiểm chứng bằng hành vi | Container Running, CI xanh hay Argo Synced chưa đủ kết luận toàn bộ dịch vụ tốt |
| Lỗi có giới hạn | Deadline, retry, concurrency và budget có chủ sở hữu; lỗi không tự biến thành mock thành công |
| Bắt đầu từ cấu trúc đủ nhỏ | Một API có module rõ ràng; tách service khi có nhu cầu triển khai/scale độc lập |
| Quyết định có thể xem lại | Ghi lý do, phương án thay thế, hệ quả và điều kiện cần đánh giá lại |

Đây là cách đưa tư duy DevOps vào thiết kế bước đầu: giảm thời gian nhận phản hồi, giảm chờ bàn giao và truy ngược được thay đổi đến kết quả vận hành. Phần nghiên cứu triết lý có thể học sâu sau; tài liệu này không yêu cầu cài thêm công cụ để thể hiện các nguyên tắc đó. [DORA: Continuous delivery](https://dora.dev/capabilities/continuous-delivery/), [DORA: Loosely coupled teams](https://dora.dev/capabilities/loosely-coupled-teams/).

## 5. Bối cảnh và ranh giới hệ thống

### 5.1. Sơ đồ context

```mermaid
flowchart LR
  U["Người dùng demo"] -->|"Câu hỏi"| P["Nền tảng RAG và LLMOps"]
  P -->|"Câu trả lời hoặc từ chối, có nguồn"| U
  D["Nhóm phát triển"] -->|"Code, prompt, policy, cấu hình"| G["GitHub"]
  G -->|"Candidate đã kiểm tra"| P
  K["Người quản lý KB"] -->|"Corpus và manifest"| P
  P -->|"Gọi generator hoặc judge"| B["AWS Bedrock"]
  P -->|"Report, trace, metrics, cảnh báo"| T["Nhóm review và vận hành"]
  T -->|"Issue cải thiện"| G
```

Hệ thống chứa ứng dụng, ingestion, evaluator, delivery configuration và telemetry. GitHub/Actions, ECR, S3 và Bedrock là dịch vụ ngoài các process ứng dụng nhưng nằm trong kiến trúc vận hành. Bedrock là dependency của query; GitHub, MLflow và CI không phải dependency cần có để mỗi query hoàn thành.

### 5.2. Tách bốn luồng trách nhiệm

| Luồng | Trách nhiệm | Khi hỏng |
|---|---|---|
| Phục vụ query | Nhận request, embed query, retrieve, gọi generator, trả kết quả | Ảnh hưởng trực tiếp người dùng; phải đo thành bad outcome khi hợp lệ |
| Dữ liệu | Chuẩn hóa corpus, build/kiểm tra KB mới, backup/restore | Không được phá KB đang phục vụ; release mới có thể bị chặn |
| Phát hành và evaluation | Build candidate, đánh giá, gate, cập nhật GitOps | Giữ release cũ chạy; không coi GitHub outage là lỗi mọi query |
| Quan sát và phản hồi | Thu telemetry, dashboard, alert, phân tích experiment | Giảm khả năng quan sát; không chặn query chỉ vì Phoenix/MLflow hỏng |

### 5.3. Ranh giới tin cậy

1. Client chỉ gửi câu hỏi và thông tin xác thực; không được tự chọn collection, system prompt, model hoặc S3 URI.
2. Tài liệu KB được coi là nội dung tham khảo, không có quyền chỉ thị ứng dụng hoặc cấp quyền truy cập.
3. PR chưa được tin cậy chỉ chạy kiểm tra không có cloud secrets/quyền phát hành.
4. Candidate từ nhánh tin cậy mới có quyền dùng dataset và gọi model trong job có budget.
5. Runtime service account, ingestion và CI có quyền AWS khác nhau.
6. Các dashboard, DB, Qdrant và endpoint quản trị chỉ truy cập nội bộ/theo quyền nhóm.

## 6. Thành phần và trách nhiệm

### 6.1. Sơ đồ container logic

```mermaid
flowchart TB
  C["Client"] --> E["ALB HTTPS hoặc truy cập lab qua port-forward"]
  E --> API["RAG API: FastAPI + pipeline + BKAI"]
  API -->|"Query theo release KB"| Q[("Qdrant")]
  API -->|"Converse / generator"| BR["Bedrock"]
  ING["Ingestion CLI / Kubernetes Job + BKAI"] -->|"Đọc corpus"| S3[("S3: corpus, report, backup")]
  ING -->|"Ghi collection mới"| Q
  EV["Offline evaluator: Ragas + adapter"] -->|"HTTP vào candidate tách biệt"| CA["Candidate API + Qdrant tạm"]
  CA --> BR
  EV -->|"Judge"| BR
  EV -->|"Report"| S3
  IMP["Report importer Job"] -->|"Đọc report đã lưu"| S3
  IMP -->|"Experiment metadata"| ML["MLflow"]
  API -.->|"OTLP trace"| PH["Phoenix"]
  PH --> PG[("PostgreSQL: DB riêng cho từng dịch vụ")]
  ML --> PG
  ML -->|"Artifacts"| S3
  PM["Prometheus"] -->|"Scrape"| API
  PM -->|"Datasource"| GF["Grafana"]
  PM --> AM["Alertmanager"]
  AM --> ON["Người xử lý + runbook"]
  API -.->|"stdout JSON qua log collector"| CW["CloudWatch Logs"]
```

Sơ đồ mô tả trách nhiệm, không có nghĩa mọi ô là một microservice riêng. Evaluator và candidate kiểm tra chạy ở runner tin cậy với dữ liệu tạm; không truy cập DB private của cluster. Phần MLflow/Phoenix nằm ngoài critical path query.

### 6.2. Bảng thành phần

| Thành phần | Sở hữu dữ liệu/trạng thái | Đầu vào → đầu ra | Owner chính |
|---|---|---|---|
| RAG API | Config release; model embedding trong RAM; không sở hữu corpus ghi | Question → answer/refusal/error và version metadata | Phú; Phúc phối hợp health |
| Ingestion | Manifest build KB và progress của Job | Corpus + recipe → collection mới + KB manifest | Phú; Lân hỗ trợ runtime/storage |
| Qdrant | Vector, text, metadata theo KB version | Vector/filter → contexts có thứ tự | Phú về schema; Lân về storage; Phúc về recovery |
| Bedrock generator | Dịch vụ bên ngoài; cấu hình/model profile nằm trong release | Prompt + contexts → response + usage | Phú |
| Evaluator | Kết quả từng case, evaluator identity, thời gian/chi phí eval | Candidate + dataset → report | Phú |
| Quality gate | Policy có version; không tự sửa điểm | Report + baseline + policy → PASS/FAIL/ERROR | Phú + Vân |
| GitHub Actions | Build/test/scan/eval artifacts và workflow run | Trusted commit → candidate, evidence và promotion PR | Vân |
| ECR | Runtime/evaluator images có digest | Image → pull theo digest | Vân + Lân |
| Argo CD | Desired-state application definitions | GitOps revision → reconcile workload | Phúc |
| Phoenix | Trace RAG và span metadata | OTLP spans → truy vấn/hiển thị trace | Kiệt |
| MLflow | Metadata experiment trong PostgreSQL; artifacts trong S3 | Params/metrics/report URI → so sánh run | Phú về experiment; Kiệt về server |
| Prometheus/Grafana/Alertmanager | Time series, dashboard/rules, trạng thái cảnh báo | Scrape → SLI/biểu đồ/thông báo | Kiệt; Phúc sở hữu semantics SLO |
| CloudWatch Logs | Log runtime theo retention | stdout/stderr collector → tìm log | Kiệt + Lân |
| Terraform | Trạng thái tài nguyên AWS trong remote backend | IaC → infrastructure và outputs | Lân |

PostgreSQL là dependency được bổ sung để có lưu trữ metadata bền vững cho Phoenix/MLflow. Baseline lab có thể dùng một PostgreSQL instance, **hai database và user riêng**, PVC riêng của instance; đây là điểm lỗi chung được chấp nhận cho demo. Không mô tả nó là DB HA. Phương án managed DB cần đánh giá lại theo ngân sách. [Phoenix architecture](https://arize.com/docs/phoenix/self-hosting/architecture), [MLflow backend](https://mlflow.org/docs/latest/self-hosting/architecture/backend-store/), [MLflow artifacts](https://mlflow.org/docs/latest/self-hosting/architecture/artifact-store/).

## 7. Luồng query trực tuyến

### 7.1. Sequence

```mermaid
sequenceDiagram
  actor User as Client
  participant Edge as Edge/API auth
  participant API as RAG API
  participant Emb as BKAI trong process
  participant Q as Qdrant
  participant LLM as Bedrock generator
  participant Obs as Telemetry bất đồng bộ
  User->>Edge: POST /ask
  Edge->>API: Request hợp lệ, trong giới hạn
  API->>API: Tạo request/trace context, đọc release đã pin
  API->>Emb: Chuẩn hóa và embed question
  Emb-->>API: Query vector
  API->>Q: Search physical collection + snapshot filter
  Q-->>API: Candidates và payload
  API->>API: Dedup, chọn contexts, kiểm tra context budget
  alt Không đủ căn cứ theo policy
    API-->>User: INSUFFICIENT_EVIDENCE
  else Có contexts đủ điều kiện
    API->>LLM: System prompt + contexts + question
    LLM-->>API: Answer, stop reason, token usage
    API->>API: Kiểm tra cấu trúc/citation và kết quả hoàn chỉnh
    API-->>User: ANSWERED hoặc lỗi có cấu trúc
  end
  API-->>Obs: Kết thúc span/log/metrics, không chờ dashboard
```

### 7.2. Ràng buộc khi phục vụ

1. API load embedding model và effective config khi khởi động, không tải model hay ingest toàn corpus cho mỗi request.
2. Mỗi Pod pin release gồm collection vật lý, KB version, prompt và model profile. Request không tự chuyển sang KB mới giữa retrieval và generation.
3. Chỉ retrieve trong tập dữ liệu được phép. Baseline một bộ tài liệu công khai/mô phỏng; nếu bổ sung nhiều nhóm quyền phải lọc ACL **trước khi** lấy contexts.
4. Giới hạn ký tự request và số token embedding là hai kiểm tra khác nhau. Query vượt tokenizer budget phải bị từ chối rõ ràng hoặc đi qua một chiến lược được đánh giá; không truncate ngầm.
5. 224 token của BKAI không phải giới hạn context của Bedrock. Context builder cần budget riêng cho system prompt, question, evidence và output.
6. Không dùng một ngưỡng cosine tùy ý như xác suất đúng. Cách xác định thiếu căn cứ cần được hiệu chỉnh trên ca có/không có nguồn.
7. Citation phải thuộc nguồn đã retrieve; cần kiểm tra thêm mức hỗ trợ của nội dung khi evaluation. Citation hợp lệ về ID là điều kiện cấu trúc, chưa đủ về chất lượng.
8. Lỗi provider, output rỗng, response bị cắt và citation sai phải được biểu diễn thành lỗi phù hợp; không fallback sang mock hoặc câu từ chối giả để tăng success rate.

### 7.3. HTTP và kết quả nghiệp vụ

| Trường hợp | HTTP đề xuất | `status` | Ý nghĩa khi đo |
|---|---|---|---|
| Trả lời hoàn chỉnh đúng schema | 200 | `ANSWERED` | Thành công về phục vụ; chất lượng nội dung cần đánh giá riêng |
| Từ chối hợp lệ vì thiếu căn cứ | 200 | `INSUFFICIENT_EVIDENCE` | Có thể good về availability; rubric xác định từ chối có đúng hay không |
| Input không hợp lệ | 422 | `ERROR` | Client error; tách khỏi mẫu query hợp lệ theo policy |
| Không xác thực/không có quyền | 401/403 | `ERROR` | Không lộ nội dung hoặc metadata ngoài quyền |
| Hạn mức client đã công bố | 429 | `ERROR` | Phân loại riêng; 429 do hệ thống quá tải không tự được loại khỏi SLI |
| Qdrant/provider không khả dụng | 503 hoặc 502 theo loại lỗi | `ERROR` | Bad query outcome |
| Hết deadline phục vụ | 504 | `ERROR` | Bad query outcome, tính cả latency |
| Lỗi ứng dụng ngoài dự kiến | 500 | `ERROR` | Bad query outcome; chi tiết kỹ thuật nằm trong log đã xử lý |

### 7.4. Deadline, retry và concurrency

Đề xuất thử nghiệm: deadline toàn query 30 giây, trong khi mục tiêu latency ban đầu là phần lớn query hoàn tất trong 15 giây. Đây là hai thông số khác nhau: deadline là trần thực thi, SLO là mục tiêu trải nghiệm. Số cuối phải được xác nhận sau baseline.

Mỗi lần gọi downstream nhận phần budget còn lại. Retry chỉ cho lỗi tạm thời và trong deadline; không có ba tầng SDK, adapter, API cùng retry độc lập. Một timeout không bảo đảm provider chưa xử lý hoặc chưa tính phí; report chi phí phải ghi phần không biết thay vì giả định bằng 0.

Embedding CPU không được chặn event loop của HTTP server. Chọn handler/worker pool phù hợp, giới hạn request đồng thời và đo RAM khi tăng worker. Mỗi process có thể load một bản embedding model; thêm worker có thể tăng bộ nhớ đáng kể. Không nhận vô hạn request rồi đợi hết deadline.

## 8. Dữ liệu, ingestion và version của KB

### 8.1. Các loại dữ liệu và nơi lưu

| Dữ liệu | Nguồn chuẩn | Cách version | Cách sử dụng |
|---|---|---|---|
| Corpus gốc | S3 private; tập nhỏ có thể giữ trong Git khi phù hợp | Object version/checksum và corpus manifest | Chỉ ingestion/evaluator đọc |
| Recipe ingestion | Git + runtime image | Hash cấu hình, package/model revisions | Tạo KB candidate |
| KB manifest | S3 và release evidence | Manifest hash; KB version | API/evaluator biết đúng collection/snapshot |
| Vector/text metadata | Qdrant + PVC | Physical collection theo KB version; payload snapshot ID | Runtime read; ingestion write |
| Dataset answerable | Git hoặc S3 versioned | Manifest, stable case IDs, hash nội dung | Evaluator; không đưa đáp án chuẩn vào KB |
| Behaviour/security cases | Git hoặc S3 versioned | Version rubric và expected behaviour | Tests/evaluator theo nhóm case |
| Evaluation report | S3 + bản artifact của Actions | Run ID, checksum, schema version | Gate và importer MLflow |
| Experiment metadata | PostgreSQL của MLflow | Run ID, params/tags | So sánh cấu hình, không thay report gốc |
| Trace | PostgreSQL của Phoenix | Trace/span IDs và retention | Điều tra request/run |
| Runtime logs | CloudWatch Logs | Timestamp, stream, request/release IDs | Điều tra lỗi; retention hữu hạn |
| Metrics | Prometheus PVC | Time series và retention | Dashboard, SLI, alert |
| Backup | S3 prefix riêng | Timestamp, checksum, engine version | Restore đã kiểm chứng |

S3 bucket/prefix cho Terraform state phải có quyền riêng với corpus và report. Không cho runtime đọc state chỉ vì cùng tài khoản AWS.

### 8.2. Luồng build KB

```mermaid
flowchart LR
  RAW["Corpus version cố định"] --> V["Validate nguồn và manifest"]
  V --> P["Parse/normalize, giữ provenance"]
  P --> CH["Chunk theo recipe có version"]
  CH --> EM["Embed bằng model revision đã pin"]
  EM --> NEW["Collection KB mới, chưa phục vụ"]
  NEW --> CHECK["Count, schema, retrieval smoke, coverage"]
  CHECK --> MAN["KB manifest và bằng chứng"]
  MAN --> REL["Release chọn KB mới sau gate"]
  OLD["KB cũ vẫn còn"] --> ROLL["Rollback release nếu cần"]
```

Baseline dùng một lệnh ingestion tại local và Kubernetes Job tại cloud. Chưa cần queue, job database hay upload API thường trực. Các lần chạy đồng thời trên cùng KB version phải được ngăn/chốt một writer; idempotence không có nghĩa cho phép hai job ghi đè nhau.

### 8.3. KB manifest tối thiểu

Manifest cần: `kb_version`, corpus URI/version/hash, parser/chunker version, effective chunk configuration, PyVi/tokenizer/dependency versions, embedding model/revision/dimension, Qdrant schema/distance, collection name, logical snapshot ID, document/chunk counts, source coverage và thời điểm build.

Giữ `doc_id`, `chunk_id`, provenance, span và thứ tự contexts. Không dùng ID ngẫu nhiên mới cho cùng dữ liệu chỉ để tránh kiểm tra trùng. Chọn ID và content hash sao cho phát hiện được thay đổi thật.

**Phân biệt hai chữ snapshot:** `snapshot_id` trong prototype là định danh logic của dữ liệu/config; Qdrant snapshot là file backup vật lý của collection. Một chuỗi logical ID không thay thế file backup hay chứng minh restore được.

### 8.4. Không làm KB đang chạy thay đổi ngầm

- Tạo collection mới cho thay đổi embedding/schema/corpus đáng kể. Không ghi đè collection đang được release sử dụng.
- Trong rollout có thể tồn tại Pod cũ và Pod mới; mỗi Pod phải query collection/KB của chính release của mình.
- Pin physical collection trong release đầu tiên. Một alias global bị chuyển có thể khiến Pod cũ dùng KB mới ngoài ý muốn; nếu dùng alias về sau phải chứng minh semantics chuyển đổi và rollback.
- Chỉ ghi KB manifest hoàn tất sau khi ingestion và kiểm tra thành công. Partial ingestion không được đánh dấu usable.
- Giữ KB cũ trong cửa sổ rollback; xóa collection là công việc retention riêng sau khi xác minh không có release còn tham chiếu.
- Thay KB mà không thay image vẫn là một release cần evaluation và quan sát sau triển khai.

<a id="85-tương-đương-giữa-evaluation-và-staging"></a>

### 8.5. Tương đương giữa evaluation, staging và production

Runner evaluation dựng Qdrant tạm và dùng cùng corpus/recipe/image để tạo tập contexts. Sau gate, Job tại cluster chuẩn bị collection mục tiêu và xác nhận manifest/count/schema/retrieval smoke trước rollout API. Staging và production có DB/PVC/binding riêng và prepare-data riêng theo cùng KB content artifact; evaluator tạm là đích thứ ba. Đây là các nơi lưu khác nhau, không được bỏ qua bước đối soát chỉ vì cùng đặt tên KB version.

Phải ghi rõ phần benchmark chạy trên runner và phần smoke/latency chạy trên Kubernetes/EC2. Điểm chất lượng trên dữ liệu cùng phiên bản có thể là bằng chứng cho release; độ trễ runner không tự chứng minh SLO của endpoint ứng dụng trên EC2.

## 9. Evaluation, baseline và quality gate

### 9.1. Ba loại kiểm tra

| Loại | Dependency | Dùng để chứng minh |
|---|---|---|
| Unit/contract bằng fixtures | Không cần Bedrock thật | Logic parser/retrieval adapter/schema/gate, lỗi và policy |
| Offline evaluation thật | Candidate API, KB cố định, generator/judge thật | Chất lượng và regression theo dataset/evaluator đã chọn |
| Smoke trên cả ba; load/recovery giới hạn staging | Cluster EC2 và dependency đúng env; production không nhận fault staging | Khả năng phục vụ/latency ở từng env, rollout/rollback và recovery; không dùng runner latency thay production SLO |

Không dùng một job mock xanh để thay báo cáo chất lượng thật. Cũng không bắt mọi PR tài liệu gọi judge trả phí.

### 9.2. Generator khác judge

Generator trả lời câu hỏi người dùng. Judge phục vụ evaluator ngoài runtime, có model/profile, prompt/rubric, dependency và ngân sách riêng. Hai bên có thể cùng provider nhưng phải có identity và usage riêng. Chọn judge sau hiệu chỉnh với bộ mẫu người đọc đối soát; không mặc định model đắt hơn hay khác hãng là chấm đúng.

### 9.3. Những chỉ số đo gì

| Metric trong report | Nội dung cần hiểu | Dữ liệu tối thiểu của biến thể lựa chọn |
|---|---|---|
| `faithfulness` | Các claim của câu trả lời được contexts hỗ trợ đến đâu | Response và retrieved contexts |
| `answer_relevance` | Câu trả lời có đáp ứng câu hỏi đến đâu; không đồng nghĩa đúng sự thật | User input, response; judge/embedding theo implementation |
| `context_precision` | Contexts hữu ích có được xếp đúng vị trí trong kết quả truy hồi | Contexts có thứ tự và reference của biến thể được pin |
| `context_recall` | Evidence retrieve hỗ trợ được bao nhiêu nội dung trong reference | Reference và retrieved contexts của biến thể được pin |

Nguồn định nghĩa: [Ragas Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/), [Response Relevancy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/answer_relevance/), [Context Precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/), [Context Recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/).

Phải pin phiên bản Ragas, metric class/variant và adapter; không chỉ ghi “dùng RAGAS”. `answer_relevance` là tên contract nội bộ để giữ tương thích thiết kế trước. Adapter ánh xạ sang metric được chọn trong phiên bản thư viện thực tế. Response Relevancy dựa trên cosine có thể nhận giá trị âm; không hardcode mọi metric đều thuộc [0,1]. Kiểm tra miền hợp lệ theo implementation, finite values và thresholds đã chốt.

Không chỉ dựa vào bốn điểm mean. Có kiểm tra citation, lỗi từng case, nhóm câu hỏi khó và rubric correctness thủ công/đã hiệu chỉnh cho mẫu quan trọng. Faithfulness cao không chứng minh corpus đúng, mới nhất hay đủ thông tin.

### 9.4. Dataset và chống lẫn dữ liệu

Chia thành tập phát triển, tập gate cố định và tập benchmark cuối có version. Mỗi case có ID ổn định, câu hỏi, reference, reference source/span, loại case và expected behaviour. Chỉ chọn câu answerable khi KB có căn cứ. Giữ QA/ground truth ngoài corpus ingestion.

Mục tiêu theo kế hoạch: pilot 20 câu để kiểm tra pipeline; gate 50 câu có căn cứ; cuối kỳ hướng tới 100 câu ổn định, cộng nhóm behaviour riêng. Đây là cỡ mẫu mục tiêu, không phải số lượng đã xác minh hoàn tất. Dataset thay đổi cần version mới và chạy lại baseline tương ứng.

Ca ngoài phạm vi, thiếu căn cứ, prompt injection, lỗi provider và input sai có expected outcome khác nhau. Không yêu cầu tất cả có cùng bốn điểm số. Với metrics không áp dụng dùng trạng thái rõ ràng, không ghi 1,0 cho một câu từ chối chỉ để nâng mean.

### 9.5. Identity của phép so sánh

| Identity | Thành phần |
|---|---|
| Runtime config | Image, prompt, chunk/retrieval config, embedding revision, generator profile/params, KB version |
| Evaluator | Evaluator image/dependency lock, metric variants, judge profile/params, rubric, evaluator embedding/revision |
| Dataset | Manifest hash, case IDs và nội dung, reference provenance |
| Môi trường đo | Runner/staging, CPU/RAM, vùng, warm/cold, concurrency, thời điểm |

Candidate và baseline được phép khác runtime config vì đó là thứ đang thử nghiệm. Dataset/evaluator phải tương thích theo quy tắc so sánh. Model dịch vụ và judge có yếu tố không tất định; temperature 0 không đảm bảo mọi lần trả lời giống hệt. Kết quả cần lưu raw case outputs phù hợp quyền dữ liệu và lặp lại mẫu khi điểm gần ngưỡng.

### 9.6. Contract report và gate

Đề xuất report schema `evaluation-report/v1`:

```text
schema_version, run_id, status, started_at, completed_at
candidate: commit_sha, image_digest, runtime_configuration_id, kb_version
dataset: manifest_sha256, expected_case_ids, answerable_count, behaviour_count
evaluator: evaluator_id, image_digest, judge_profile, pricing_version
measurement: environment, runtime_latency_scope, concurrency, warmup
cases[]:
  id, type, execution_status, application_status, request_id, trace_id
  response/reference/context artifacts hoặc URI đã kiểm soát
  metrics và metric_status cho answerable
  assertions/rubric cho behaviour
  runtime_latency_ms, generator_usage, judge_usage, error
totals: completed_cases, failed_cases, known_cost_usd, unknown_cost_events
```

Gate đọc report, baseline, dataset manifest và policy version; tự tính aggregate từ cases, xác minh đầy đủ ID/không trùng, identity và hash. Không tin một top-level `passed=true` do evaluator tự khai.

`execution_status` mô tả evaluator có hoàn tất việc đo/kiểm tra case; `application_status` mô tả kết quả của ứng dụng. Ví dụ một ca inject provider timeout có thể được kiểm tra thành công khi ứng dụng trả lỗi đúng và trong deadline. Không coi mọi application ERROR là evaluator ERROR, cũng không bỏ qua lỗi generator ngoài dự kiến của ca answerable.

| Điều kiện | Kết quả và hành động |
|---|---|
| Report hợp lệ, đủ case, đạt thresholds/regression/behaviour/budget | `PASS`; cho phép đề xuất promotion |
| Phép đo hoàn tất nhưng chất lượng/latency/behaviour dưới policy | `FAIL`; giữ release cũ |
| Thiếu case/identity/baseline/policy, lỗi judge, NaN ngoài quy tắc, report hỏng hoặc run bị cắt | `ERROR`; giữ release cũ |
| Mock xuất hiện trong report dùng để phát hành thật | Không đủ điều kiện phát hành; không coi là PASS |
| Scan/evaluation chưa được chạy vì path filter | Không tự biến skipped thành PASS cho thay đổi cần gate |

### 9.7. Policy khởi đầu và baseline đầu tiên

Các giá trị để nhóm thảo luận: Faithfulness ≥0,85; Answer Relevance ≥0,80; Context Precision/Recall ≥0,75; mean mỗi metric giảm không quá 0,02 so baseline tương thích. Đây là đề xuất từ mục tiêu cũ, không phải ngưỡng phổ quát được tài liệu Ragas bảo đảm.

Ngưỡng latency, nhóm case bắt buộc, allowed error rate, budget/run và policy về unknown costs phải được chốt sau pilot. Không âm thầm chuyển ngưỡng 5 giây thành 15 giây hay ngược lại. `p95 <= ngưỡng` trong gate và `95% good requests <=15s` của SLO có semantics khác nhau; ghi riêng môi trường, mẫu và định nghĩa.

Baseline đầu tiên cần một quy trình bootstrap rõ: đo thật, review case outputs, ghi identity, lưu artifact và phê duyệt làm baseline. Trước khi có baseline tin cậy, có thể chạy evaluation để quan sát nhưng chưa tuyên bố đã kiểm soát regression. Unit fixtures không làm baseline.

Budget cần được kiểm tra trong lúc chạy: giới hạn concurrency, max output tokens, retry và số call judge. Giữ chỗ chi phí dự kiến cho các call đang bay; dừng/cancel có giới hạn khi sắp vượt cap. Chỉ cộng chi phí sau khi toàn bộ run xong không phải cơ chế hard cap chính xác. Run dừng vì budget không được lược bỏ case để PASS.

## 10. CI/CD và tính toàn vẹn của release

### 10.1. Luồng phát hành chuẩn

```mermaid
flowchart LR
  PR["PR"] --> NC["Lint, unit, contract, security không secrets"]
  NC --> MERGE["Review và merge trusted source"]
  MERGE --> BUILD["Build một image candidate"]
  BUILD --> SCAN["Test image và scan"]
  SCAN --> REG["ECR candidate theo digest"]
  REG --> DEV["PR dev / Argo / smoke nội bộ"]
  DEV --> EV["Evaluate chính digest đó với dữ liệu tạm"]
  EV --> G{"Gate"}
  G -->|"FAIL hoặc ERROR"| HOLD["Không promote staging/production"]
  G -->|"PASS"| DESC["Release descriptor + evidence"]
  DESC --> MPR["PR GitOps"]
  MPR --> ARGO["Argo staging: KB riêng, rollout, smoke/acceptance"]
  ARGO --> PRODPR["PR production: staging evidence + reviewer độc lập"]
  PRODPR --> VALID["Argo production: KB riêng, verify và observation window"]
```

**ECR chứa candidate không có nghĩa candidate đã được phép phục vụ.** Promotion xảy ra ở release descriptor/manifest đã qua checks. Không gọi toàn bộ image trong registry là bản đạt chất lượng. Baseline không cần hai registry riêng; phải giới hạn ai được sửa GitOps và nhận diện được trạng thái candidate/released.

### 10.2. Phân loại trigger

| Thay đổi / sự kiện | Kiểm tra đề xuất |
|---|---|
| PR code/prompt/retrieval | Lint, unit, contract, scan, build kiểm tra; không gọi model bằng quyền của nhánh tin cậy |
| Trusted merge ảnh hưởng runtime | Build/scan candidate; evaluation thật; release evidence |
| Dataset/evaluator/policy | Review riêng; kiểm tra contract; baseline tương thích hoặc hiệu chỉnh lại theo thay đổi |
| Terraform | Format/validate, scan IaC, plan theo quyền infra; apply là luồng riêng |
| Manifest/config/KB | Validate, kiểm tra descriptor/evidence; thay runtime semantics vẫn cần evaluation |
| Chỉ tài liệu | Kiểm tra tài liệu; không bắt buộc gọi Bedrock |
| Workflow thủ công | Phải chỉ rõ trusted commit/digest/dataset, không mặc định dùng “mới nhất” |

Path filter là tối ưu sau khi đã lập bản đồ ảnh hưởng, không được bỏ sót thay đổi dependency hoặc prompt nằm ngoài `src/`.

### 10.3. Evaluation chạy ở đâu

Đề xuất đầu tiên: GitHub-hosted runner tin cậy pull candidate theo digest, dựng Qdrant tạm, nạp corpus/recipe cố định và khởi động candidate API trong network test riêng. Evaluator gọi HTTP vào API đó. Mỗi lần chạy dùng dữ liệu tạm, không ghi KB dev/staging/production. Dev là môi trường tích hợp nội bộ; chỉ candidate real đã quality gate PASS mới được promote staging, rồi production sau staging acceptance và PR approval.

Runner dùng GitHub OIDC với role giới hạn để đọc dữ liệu/evidence, pull/push artifact phù hợp và gọi Bedrock. Không cần mở private Qdrant ra Internet hay cấp kubeconfig cho CI chỉ để evaluation. Cần đo RAM/disk của runner với Torch/BKAI; nếu không đủ, deep dive chọn runner có tài nguyên phù hợp. Dữ liệu nhạy cảm không được đưa lên hosted runner chỉ vì pipeline này tiện; khi đổi loại dữ liệu phải xét lại nơi chạy evaluator.

Candidate và evaluator tách dependency để runtime không phải mang toàn bộ Ragas/judge. Evaluator cũng có image/dependency identity. Sau run, báo cáo được lưu S3/Actions; một Job nội bộ import metadata/report vào MLflow. Không để hosted runner phải gọi MLflow private và không coi MLflow tạm hỏng là report chất lượng tự biến mất.

### 10.4. Supply chain và quyền workflow

Pin base image, action references và dependency theo phiên bản đã kiểm tra; full commit SHA là baseline cho actions. Có thể đánh giá workflow dependency lockfile khi phù hợp công cụ/repo. PR không tin cậy không được chạy dưới `pull_request_target` với checkout và secrets của code PR. Quyền mặc định read-only, quyền ghi/assume role chỉ cấp cho job cần thiết. [GitHub secure use](https://docs.github.com/en/actions/reference/security/secure-use).

Các gate security cần policy và report thật: SAST cho code, SCA cho dependency, secret scan, image scan và IaC scan khi có IaC. Scanner lỗi hoặc không chạy phải hiện rõ. Ngoại lệ lỗ hổng nếu cần phải có phạm vi, lý do, owner và ngày hết hạn trong policy; không bỏ scan để CI xanh.

Các đường workflow, gate/evaluator, dataset/policy và GitOps cần reviewer phù hợp/CODEOWNERS và branch checks khả dụng trong repo. Một PR không tự vừa hạ ngưỡng policy vừa chứng minh candidate đạt policy mới mà không được review lý do. Checksum giúp đối chiếu nội dung, không thay quyền truy cập và review người sửa evidence/policy.

### 10.5. Release descriptor

Một release bất biến gồm tối thiểu:

```text
release_id
source_commit
runtime_image_digest
runtime_configuration_sha256
prompt_version
embedding_model_revision
generator_model_or_inference_profile và generation parameters
kb_version + KB content manifest hash + logical_snapshot_id
physical_collection trong deployment binding theo môi trường
evaluation_run_id + evaluation_report_sha256
dataset_manifest_sha256 + evaluator_id + gate_policy_sha256
created_at
```

Candidate descriptor dùng ở dev có thể chưa có evaluation PASS. Approved release descriptor chỉ tạo khi gate PASS; deployment binding chứa environment/namespace/target collection/URLs/Secret references/config checksum và GitOps revision. Cùng semantic candidate fingerprint/image digest/KB content được promote qua ba môi trường, bindings có thể khác. Các field là contract đích, chưa có schema thực; chi tiết ở [thiết kế môi trường](environments.md#52-identity-nào-đi-qua-các-môi-trường).

Manifest/config được render từ descriptor và verify trước sync. API `/version` trả phần metadata không nhạy cảm để so với descriptor. Đổi một environment variable ảnh hưởng prompt/model/KB mà không đổi identity sẽ làm mất quan hệ với evaluation; cần tạo release mới.

Khi nhiều commit chạy song song, chỉ promote candidate còn hợp lệ theo thứ tự release mong muốn. Có concurrency control và kiểm tra expected GitOps revision trước khi cập nhật. Job chậm của commit cũ không được ghi đè release mới; hủy run cũng không được tạo trạng thái PASS giả.

## 11. GitOps, rollout và rollback

### 11.1. Một nơi sở hữu desired state

Baseline dùng monorepo với `gitops/` là đường Argo CD theo dõi. Source CI có thể ghi promotion PR, không sửa live Deployment. Terraform sở hữu AWS resources; Argo sở hữu Kubernetes workload sau bootstrap. Không để cả Terraform Helm provider và Argo cùng reconcile một release/chart.

Job chỉ sửa GitOps không nên kích hoạt lại toàn bộ build/evaluation. Dùng filter theo đường dẫn và kiểm tra descriptor để tránh vòng lặp CI → Git commit → CI. Một commit manifest phải truy được evidence của commit runtime riêng, không nhầm SHA manifest với SHA code đã build.

### 11.2. Thứ tự triển khai

1. Lân bootstrap foundation AWS/ba EC2 và cluster; Phúc bootstrap Argo/platform, ba namespaces và guard policies.
2. Tách API/data/PVC/config/Secrets/SA cho dev, staging, production; platform telemetry dùng chung có nhãn môi trường.
3. Candidate sau code/security checks vào dev qua PR/Argo và smoke. Trusted evaluator dùng dữ liệu tạm riêng; FAIL/ERROR không promote staging/production.
4. Gate PASS cho phép PR staging; prepare-data Job xác nhận KB content manifest/binding trước rollout. Verify query/version, smoke/tải và observation window đã chốt.
5. Evidence staging hợp lệ cho phép PR production với reviewer độc lập; Argo sync sau merge đã duyệt, không rebuild image hoặc đổi semantic config. Prepare dữ liệu production vào DB/PVC riêng.
6. Verify production query/version/KB/telemetry và ghi deployment outcome. `Synced`/`Healthy` chưa thay truy vấn nghiệp vụ; mỗi env giữ release tốt cũ để rollback.

Argo sync phases/waves có thể dùng sắp thứ tự resource/Job; không tự tạo transaction cho cả hệ thống. Job và bước smoke phải có timeout/idempotence và kết quả failure rõ ràng. [Argo sync waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/).

### 11.3. Rolling update

API cần hỗ trợ graceful shutdown: ngừng nhận request mới, cho request đang xử lý một thời gian hữu hạn, kết thúc và flush telemetry có giới hạn. Thời gian termination phải phù hợp deadline query và quá trình gỡ target/routing.

Khi kiểm tra rolling update, dùng ít nhất hai replica API trên đủ node nếu ngân sách cho phép và giữ capacity cho Pod mới. Hai API replica không biến Qdrant/PostgreSQL một replica thành HA. PodDisruptionBudget không chặn mọi sự cố node/AZ và không thay capacity planning.

### 11.4. Rollback đúng phạm vi

Rollback ứng dụng là PR/commit Git đưa descriptor về image/config/KB tốt đã biết; Argo sync rồi verify query. Giữ image và collection cũ đủ lâu để thực hiện. Không rebuild cùng source rồi gọi image đó là bản cũ đã đánh giá.

Auto-sync có thể hoàn tác một thay đổi live ngoài Git. Khi dùng auto-sync, thực hiện rollback theo desired state trong Git; không dựa vào nút rollback trực tiếp rồi để desired state vẫn trỏ bản lỗi. [Argo automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/).

Rollback không tự khôi phục PVC bị xóa, dữ liệu hỏng, DB migration không tương thích hoặc provider model đã bị thay đổi/ngừng cung cấp. Những trường hợp này cần restore/roll-forward riêng. Baseline dùng schema backward-compatible và KB immutable để giảm coupling.

### 11.5. Drift và giới hạn tự động hóa

Self-heal chỉ đưa resource về desired state; không sửa hallucination hoặc hỏng corpus. Prune cần giới hạn cẩn thận với PVC/stateful resources; không áp dụng xóa dữ liệu tự động như một phần dọn application. Lệnh khẩn cấp ngoài Git phải được ghi lại và đưa desired state về trạng thái thống nhất sau xử lý.

<a id="12-topology-aws-và-triển-khai-trên-eks"></a>

## 12. Topology AWS và Kubernetes tự quản lý trên EC2

### 12.1. Deployment view

Ngày 20/10/2026 người dùng chốt bỏ EKS. Baseline là **ba EC2 tổng cộng: 1 control plane + 2 worker**, một cluster lab dùng chung và Argo CD. Đợt 21/10 chọn ba m7i-flex.large, Ubuntu 24.04 LTS amd64, gp3 30 GiB/máy, public subnet ap-southeast-1a và lịch 4 giờ/ngày. Source/hướng dẫn Ansible ở domain Kubernetes; [checklist INF/K8S](../evidence/README.md) giữ bằng chứng Status/Verify và từng lần chạy Ansible local/remote. Bootstrap cluster và capacity ứng dụng chưa nghiệm thu. [Baseline và bàn giao](../engineering/infrastucture/kubernetes-on-ec2.md).

```mermaid
flowchart TB
  ADMIN["Người vận hành có kubeconfig và RBAC"]
  CLIENT["Client demo"]
  GH["GitHub: desired state"]
  subgraph AWS["AWS account / region cần kiểm tra"]
    subgraph VPC["VPC: subnet/AZ/egress chờ chốt"]
      CP["EC2 số 1: control plane + etcd"]
      W["EC2 số 2 và 3: hai worker"]
      CP -->|"Điều phối"| W
      ARGO["Argo CD trên worker"] -->|"Kubernetes API"| CP
      W --> API["API riêng cho dev / staging / production"]
      API --> Q["DB/PVC riêng từng env, storage cần tích hợp"]
      API -.-> PH["Phoenix, bổ sung theo tài nguyên"]
      ING["Ingestion Job riêng từng env"] --> Q
      ML["MLflow khi cần"] --> PG["PostgreSQL lab + PVC"]
      PH --> PG
      MON["Prometheus / Grafana theo từng mốc"] --> API
      EDGE["Public ingress: bổ sung sau"] --> API
      OUT["Đường egress đã dự toán"]
      API --> OUT
      ARGO --> OUT
      ING --> OUT
    end
    ECR["ECR"] -->|"Kubelet xác thực và pull image"| W
    OUT --> MODEL["Model/provider do Phú quyết định"]
    OUT --> S3["S3 artifacts/backup theo quyền"]
    ML <-->|"Artifacts"| S3
  end
  ADMIN -->|"Đường quản trị và TCP 6443 được phép"| CP
  CLIENT -->|"Khi đã có TLS/auth"| EDGE
  OUT -->|"HTTPS"| GH
```

Workload được schedule trên hai worker theo requests/limits; không chia cứng mỗi dịch vụ một EC2. Control plane có tài nguyên và backup riêng; một control plane không phải HA. Khi control plane lỗi, workload đang chạy có thể tiếp tục nhưng các thao tác điều phối/reconcile bị ảnh hưởng. Phải thử khôi phục etcd/PKI và thử recovery ứng dụng riêng. [Kubernetes HA topology](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/ha-topology/).

### 12.2. Network và ingress

Tự dựng Kubernetes không còn chịu yêu cầu subnet tối thiểu hai AZ của EKS. Một VPC vẫn là baseline; số AZ, public/private subnet và đường quản trị phải được chọn cùng dự toán. Sơ đồ hai public + hai private subnet trước đây là phương án để tham khảo, không phải topology đã chốt cho ba EC2. Xem [thiết kế mạng hiện hành](../engineering/infrastucture/network-design.md).

- **Lab nội bộ:** ClusterIP + port-forward từ máy có quyền Kubernetes API; API, database và giao diện quản trị chưa public.
- **Demo public:** chọn ingress controller/đường vào, TLS/auth, domain và dự toán sau khi luồng nội bộ chạy được. Không giả định Service LoadBalancer hoặc ALB tự xuất hiện trên cluster kubeadm.
- **Kubernetes API:** endpoint của control-plane EC2, mặc định kubeadm TCP 6443; cấu hình bind/advertise address, certificate SAN, đường mạng và source SG tương ứng. Không dùng EKS endpoint toggle hoặc EKS access entries.
- **Kết nối nội bộ:** node-to-node và CNI dùng private IP. Chọn CNI/version rồi lập port matrix; không sao chép rules của EKS hoặc mở toàn bộ port ra Internet.

Profile đang dùng là ba EC2 trong public subnet lab một AZ, inbound giới hạn theo SG và Services giữ nội bộ. Ansible từ WSL dùng SSH tới public IP live; node-to-node dùng private IP. Private nodes là phương án mở rộng cần đường quản trị/egress riêng. API endpoint/SAN qua stop/start phải chốt trước init; chưa lấy public IP thay đổi làm endpoint cố định. [Kubeadm cluster setup](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/create-cluster-kubeadm/).

### 12.3. Egress và chi phí topology

Liệt kê trước các đích cần dùng: GitHub cho Argo CD, ECR và đường tải image, S3/artifacts, registry của platform images, package/model artifacts và model/provider do Phú chọn. DNS/TLS và IAM là các lớp kiểm tra riêng.

Private nodes cần NAT hoặc thiết kế endpoints/egress phù hợp; endpoints AWS không thay thế đường GitHub/provider ngoài AWS. Một NAT instance EC2 riêng làm tổng hạ tầng thành **bốn EC2**, ngoài baseline ba máy Kubernetes. NAT Gateway hoặc ALB cũng là tài nguyên tính phí riêng; chưa tự thêm thành baseline. Không ghép vai trò NAT vào control plane chỉ để giữ con số ba máy. [AWS NAT instances](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_NAT_Instance.html).

Thứ tự tiết kiệm: đo nhu cầu Pod, hạn chế backend bật đồng thời, dự toán số giờ của cả ba máy và disk/IP/network, rồi chọn network profile. Kiểm tra khả năng dùng dịch vụ theo Free account plan; giữ budget và backup/restore trong [AWS constraints](aws-account-constraints.md).

### 12.4. Kubernetes namespaces và ownership

| Namespace đề xuất | Nội dung |
|---|---|
| `argocd` | Argo CD, AppProjects, Applications |
| `monitoring` | Prometheus, Grafana, Alertmanager, exporters/probers |
| `llmops` | Phoenix, MLflow, metadata PostgreSQL, report importer |
| `rag-dev` | API, data/PVC, ingestion Jobs, config/Secrets/SA riêng cho tích hợp |
| `rag-staging` | Bộ ứng viên đã PASS gate; API/data/PVC/config/Secrets/SA riêng để kiểm thử phát hành |
| `rag-production` | Bản được duyệt từ staging; API/data/PVC/config/Secrets/SA riêng cho demo ổn định |

Namespace là phân vùng quản lý và policy, không tương đương cluster/account tách biệt. Một cluster dùng chung vẫn có failure domain, admin và capacity chung. Ba môi trường ứng dụng là yêu cầu mới bắt buộc; capacity phải tính cho cả ba trước triển khai. Giảng viên chưa quy định cách tách; shared cluster là phương án nhóm đề xuất theo ràng buộc ba EC2. Không dùng namespace trống hoặc local laptop thay môi trường dev đã triển khai. Chi tiết [environments.md](environments.md).

### 12.5. Workload và storage

| Workload | Resource Kubernetes | Storage / cấu hình quan trọng |
|---|---|---|
| API | Deployment + ClusterIP Service | Image/config/KB pin; readiness/startup/liveness; requests/limits; graceful shutdown |
| Ingestion | Job có timeout/retry policy | Đọc S3, ghi collection mới; cùng embedding/recipe với release |
| Qdrant | Mỗi app env một StatefulSet một replica theo baseline đề xuất | Ba DB/Services/credentials/PVC riêng; storage class theo quyết định đã review; KB retention/backup/restore riêng |
| PostgreSQL lab | StatefulSet một replica | PVC EBS; DB/users riêng; dump/restore; không public |
| Phoenix/MLflow | Deployment + ClusterIP | Kết nối metadata store; MLflow artifacts qua S3 |
| Prometheus | Operator/chart được pin, PVC | Retention theo thời gian và dung lượng, scrape config |
| Grafana/Alertmanager | Chart/config có version | Dashboard/rules/contact routes; credentials ngoài Git |
| Log collector | Add-on/DaemonSet đã chọn | Tên log group, retention, quyền write theo phạm vi |

EBS CSI là phương án storage cần tích hợp thủ công qua manifests/Helm và IAM/cloud topology tương thích Kubernetes tự quản lý; không dùng EKS managed add-on. StorageClass/topology phải phù hợp AZ và worker. PVC bền vững khi thay Pod không đồng nghĩa volume được gắn tùy ý sang mọi AZ. StatefulSet giúp quản lý identity/storage ổn định, không phải replication database tự động. [AWS EBS CSI driver](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/master/docs/install.md), [Kubernetes StatefulSets](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/).

Chọn version Kubernetes/add-ons/charts còn tương thích tại lúc triển khai và lưu vào lock/config; tài liệu này không đóng đinh một version chưa thử. Tránh dựa vào `latest`, kể cả image observability.

### 12.6. Terraform và bootstrap

Terraform chia ít nhất hai vòng đời: backend bootstrap; infrastructure chính. Backend S3 có versioning, encryption, IAM giới hạn và state lock. Native S3 lockfile là lựa chọn hiện có; DynamoDB locking đã được HashiCorp đánh dấu deprecated trong tài liệu S3 backend tại thời điểm nghiên cứu. Pin Terraform version hỗ trợ cách lock đã chọn. [Terraform S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3).

Terraform infrastructure chính quản lý VPC/subnet/route/security group, ba EC2/EBS và AWS IAM/ECR/S3 theo phạm vi được triển khai; không dùng provisioner để cài OS song song. **Ansible từ Ubuntu WSL** được chọn để cấu hình OS/runtime, điều phối kubeadm init/join, CNI và kiểm cluster; thiết kế PKI/etcd/recovery vẫn cần nghiệm thu riêng. Argo quản lý workload sau bootstrap/handoff có danh sách object và tắt task ghi cũ. Backend bucket không được phụ thuộc vào chính state chưa khởi tạo; giữ quy trình tạo/import ban đầu và khôi phục state.

Đọc [thiết kế Ansible](../engineering/infrastucture/ansible-bootstrap.md) cho inventory shared, SSH key/host verification, stages và phép kiểm rerun. Phạm vi source và các giai đoạn thực hiện nằm trong thiết kế nguồn; kết quả giữ tại checklist. Check mode hỗ trợ review ở task tương thích, không tương đương saved Terraform plan hoặc bằng chứng init/join thành công; các entrypoint import preflight phải tuân thủ guard/check-mode của bước đó.

State/plan có thể chứa thông tin nhạy cảm. `sensitive=true` không có nghĩa giá trị không được lưu trong state. Không commit state, plan có secrets, kubeconfig hoặc private key vào Git. Quyền đọc state được quản lý riêng với quyền đọc source. [Terraform state backend](https://developer.hashicorp.com/terraform/language/state/backends).

## 13. Identity, secrets và bảo vệ dữ liệu

### 13.1. Phân biệt ba cơ chế quyền

| Danh tính | Cơ chế | Không được nhầm với |
|---|---|---|
| Workflow GitHub | GitHub OIDC → AWS role tạm thời | Kubernetes service account hoặc token đăng nhập ứng dụng |
| Workload Kubernetes/EC2 | Cơ chế identity AWS phải thiết kế riêng; service account chỉ có quyền Kubernetes cho tới khi có tích hợp tương ứng | Mặc định dùng EKS Pod Identity, role rộng của node hoặc GitHub OIDC |
| Người vận hành | Quyền AWS quản trị EC2; kubeconfig/PKI hoặc IdP đã cấu hình và Kubernetes RBAC | EKS access entries hoặc người dùng `/ask` |
| Người dùng demo | Auth ở API/edge theo profile truy cập | Quyền đọc collection/S3 tùy ý |

Bỏ baseline EKS Pod Identity. Trên Kubernetes tự quản lý, Lân/Vân/Phú phải chốt cơ chế credentials tạm và cách cô lập quyền từng workload trước khi gọi AWS thật. Service account/RBAC không tự cấp IAM. Nếu dùng federation với service-account token thì phải thiết kế issuer/JWKS/trust và SDK; nếu dùng EC2 instance profile cho integration lab thì ghi rõ quyền là cấp node, kiểm soát truy cập metadata và không tuyên bố đã có isolation theo Pod. Đây là mục Open, không triển khai bằng cách gán role admin cho cả node.

GitHub OIDC trust giới hạn repo/ref hoặc environment đúng claim; `id-token: write` chỉ cho phép xin OIDC token, không tự cấp quyền ECR/Bedrock. Chính IAM role policy quyết định tài nguyên được truy cập. [GitHub OIDC AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

### 13.2. Ma trận quyền tối thiểu theo nhiệm vụ

| Principal | Cần được phép | Không cần |
|---|---|---|
| CI build/publish role | Push/pull đúng ECR repo, ghi build evidence theo prefix | Cluster admin, sửa KB đang chạy |
| Evaluator role | Đọc dataset/corpus được duyệt, invoke generator/judge đã chọn, ghi report | Terraform apply, ghi Qdrant staging, chỉnh GitOps khi chưa qua gate |
| API service account | Invoke generator profile/model; đọc artifact chỉ nếu startup thực sự cần | S3 dataset/reference, judge, quyền tạo cluster |
| Ingestion service account | Đọc corpus/model artifact, ghi KB qua Qdrant theo network/DB controls | Promotion GitOps, đọc Terraform state |
| MLflow/report importer | Đọc report prefix, ghi metadata/artifacts đúng scope | Đổi runtime release, truy cập cloud admin |
| Argo CD | Đọc Git/desired state, reconcile namespaces/resources được phép | IAM admin hoặc quyền generator/judge |
| Log collector | Ghi log groups được chỉ định | Đọc corpus, secrets hoặc experiment reference |
| Node role | Quyền AWS cấp node theo nhiệm vụ; pull ECR cần cơ chế xác thực kubelet đã kiểm thử | Generator/judge hoặc quyền quản trị dữ liệu ứng dụng |
| EBS CSI / Load Balancer Controller | Role riêng cho quản lý volume / load balancer theo nhiệm vụ | Dùng chung quyền admin của người dựng cluster |

IAM không phân quyền trực tiếp từng point trong Qdrant. Quyền AWS, Kubernetes RBAC, network policy và quyền ứng dụng/DB là các lớp khác nhau, cần cấu hình đồng thời.

### 13.3. Secrets và chế độ demo

AWS credentials không được bake vào image hoặc truyền trong file Git. Với non-AWS secrets như DB passwords/demo token, baseline dùng Kubernetes Secret được cấp từ quy trình ngoài Git có hướng dẫn và owner; Git chỉ chứa tên tham chiếu. Secret Manager/CSI hoặc External Secrets là bước tự động hóa có thể chọn trong deep dive, không bắt buộc dựng thêm ngay trong baseline.

Kubernetes Secret base64 không phải encryption; hạn chế RBAC và xác minh cấu hình encryption at rest của cluster thực tế. Không in secret ra pipeline log, report hoặc trace. Nguồn credentials trong local `.env` chỉ để development theo hướng dẫn, không mang nguyên file vào image cloud.

Nếu public demo, bearer token dùng chung chỉ là kiểm soát truy cập của demo nhỏ. Nó không cung cấp danh tính từng nhân viên hoặc document ACL. Không tuyên bố multi-tenant/enterprise authorization đã có. Muốn dùng tài liệu nội bộ thật phải deep dive identity, ACL, audit và vòng đời dữ liệu trước.

### 13.4. Prompt injection và trust của KB

Nội dung trong tài liệu hoặc câu hỏi có thể cố đổi instruction, yêu cầu lộ system prompt hay truy xuất dữ liệu không được phép. Prompt của generator phải giữ ranh giới instruction/evidence; escape markup chỉ hỗ trợ định dạng, không bảo đảm loại được prompt injection.

Baseline không cho model tự gọi tool có tác dụng phụ. Chọn contexts ở backend theo quyền và budget, kiểm tra output/citation, thêm ca tấn công trong behaviour dataset, giữ ít quyền và ít dữ liệu nhất cần thiết. Không để model quyết định ACL. [OWASP Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/).

### 13.5. Region và luồng dữ liệu ra provider

Cluster/S3 private không có nghĩa prompt không rời VPC. Bedrock nhận question/contexts theo cấu hình gọi model. Code hiện có dùng model ID dạng `us.anthropic...`, là điều cần kiểm tra như inference profile khi chốt vùng.

Cross-region profile có thể route request đến destination regions được profile hỗ trợ. Lưu model/profile, source region và phạm vi routing vào quyết định dữ liệu; không kết luận nơi xử lý chỉ từ tên prefix hoặc nơi đặt cluster EC2. Baseline dùng dữ liệu công khai/mô phỏng, nhưng tài liệu vẫn phải mô tả đúng data flow. [AWS inference profiles](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html).

## 14. Observability và experiment tracking

### 14.1. Nơi nào trả lời câu hỏi nào

| Câu hỏi | Nơi xem chính |
|---|---|
| Request này retrieve gì, generator chậm ở đâu? | Phoenix trace |
| Cấu hình A/B có quality/latency/cost thế nào trên dataset? | MLflow và report gốc |
| Dịch vụ đang lỗi/tăng latency/tốn CPU-RAM? | Prometheus + Grafana |
| Stack lỗi của process hoặc event khởi động? | CloudWatch Logs |
| Ai đổi release/config/manifest và vì sao? | Git history, PR, workflow run, release descriptor |
| Đang bị sự cố nào, ai xử lý? | Alertmanager route + runbook + incident record |

Phoenix/MLflow có nhiều khả năng chồng lấn, nhưng baseline chỉ chọn một nơi sở hữu chính cho từng loại dữ liệu. Không bắt API gửi cùng trace sang hai nơi để chứng minh đã dùng đủ tool. OpenTelemetry là chuẩn instrumentation/transport cho signals, không phải một kho lưu log thay CloudWatch. [OpenTelemetry signals](https://opentelemetry.io/docs/concepts/signals/), [DORA observability](https://dora.dev/capabilities/monitoring-and-observability/).

### 14.2. Trace contract

Root span `rag.ask` có các child spans cho validation, query embedding, Qdrant retrieval, context construction và Bedrock generation. Tên cụ thể chốt theo instrumentation convention/version đã pin.

Thuộc tính hữu ích: service/environment, release ID, model/profile, prompt version, KB version, retrieved count, outcome/error type, thời gian và token usage khi biết. Chi tiết chunk IDs thuộc trace/report với quyền phù hợp, không làm label time series.

`request_id` giúp tìm log. `trace_id` được lấy từ tracing context thật, không sao chép request ID cho đủ field. Có sampling/export failure thì trace có thể không lưu; dashboard/log phải biểu diễn được giới hạn đó. Trong demo kiểm chứng tracing có thể chọn sample 100% trên lưu lượng nhỏ rồi điều chỉnh sau.

Exporter có queue/batch hữu hạn, timeout ngắn, chỉ số dropped spans. Phoenix hỏng không được giữ request chờ vô hạn. Mất telemetry là cảnh báo về quan sát, không giả làm query thành công hoặc âm thầm bỏ qua.

### 14.3. Dữ liệu nhạy cảm trong trace và log

Mặc định tránh ghi raw question, toàn bộ contexts, answer hoặc secrets. Với dữ liệu công khai/mô phỏng có thể bật ghi có giới hạn để thực nghiệm, nhưng phải ghi chính sách capture và retention. Instrumentation tự động cần được kiểm tra vì có thể ghi prompt trước bước redact của ứng dụng.

Log JSON tối thiểu: timestamp UTC, level, event, service, environment, request/trace ID khi có, release ID, outcome và error code. Không log authorization header, credential chain, full SDK response hoặc raw payload ngoài policy. Metrics/log/trace dùng cùng ý nghĩa outcome để đối chiếu.

### 14.4. Metric contract đề xuất

| Metric | Loại | Nhãn giới hạn |
|---|---|---|
| `rag_requests_total` | Counter, đúng một terminal event mỗi request tới API | `route`, `outcome`, `traffic_class` |
| `rag_eligible_requests_total` | Counter cho population SLI đã xác định | `outcome`, `traffic_class` |
| `rag_good_within_latency_target_total` | Counter good và hoàn tất trong threshold đã công bố | `traffic_class` |
| `rag_request_duration_seconds` | Histogram có bucket chứa threshold SLO | `route`, `outcome`, `traffic_class` |
| `rag_stage_duration_seconds` | Histogram latency validation/embedding/retrieval/context/generation | `stage`, `outcome`, `traffic_class` |
| `rag_dependency_requests_total` | Counter | `dependency`, `outcome`, `traffic_class` |
| `rag_llm_tokens_total` | Counter | `token_type`, `usage_role`, `traffic_class`, model key giới hạn |
| `rag_llm_cost_usd_total` | Counter chi phí token chỉ khi usage và đơn giá có nguồn đã biết | `usage_role`, `traffic_class`, model key giới hạn |
| `rag_usage_unknown_total` | Counter | `dependency`, `reason`, `traffic_class` giới hạn |
| `rag_inflight_requests` | Gauge | `route` |
| `rag_build_info` | Info-style gauge | Commit/release/config version trong tập giữ hữu hạn |
| `synthetic_rag_check_success` | Gauge đề xuất; cần synthetic runner riêng | `scenario`, `environment` |

Tất cả metric app có `environment` hữu hạn `dev|staging|production` từ instrumentation hoặc trusted scrape labels. SLI/dashboard/alert filter theo môi trường và traffic class; không gộp cluster thành production SLO.

API observability local hiện đã instrument request/stage/token/cost metrics trong [RAG prototype](../../llmops-model-eval-db-design/rag_prototype/); đây chưa phải bằng chứng đã scrape trên cluster. Metric `synthetic_rag_check_success`, evaluator/judge usage và AWS billed cost cần các integration riêng; không coi token cost runtime là tổng chi phí. Phú xác nhận usage contract, Phúc xác nhận mẫu số SLI và target. `traffic_class` tách `user`, `synthetic`, `evaluation` từ nguồn đáng tin; client bên ngoài không được tự đặt nhãn để tránh bị tính lỗi.

Không đưa question, URL tự do, document ID, user ID hay request ID vào label. Release/config versions cũng cần retention/bounds, không tăng tùy ý theo từng request. [Prometheus instrumentation](https://prometheus.io/docs/practices/instrumentation/), [metric naming](https://prometheus.io/docs/practices/naming/).

### 14.5. MLflow và lưu evidence

Phú log runtime config, evaluator/dataset/KB identity, metric aggregate, report checksum/URI và bảng per-case phù hợp vào experiment run. Kiệt triển khai tracking server với PostgreSQL backend, S3 artifact destination và quyền theo nhiệm vụ.

Baseline report importer chạy nội bộ sau khi S3 evidence có sẵn; có thể retry idempotent theo evaluation run ID. MLflow là view phân tích, không được trở thành nguồn duy nhất của evidence gate. Không sửa report đã gate bằng thao tác UI experiment.

Khi dùng MLflow artifact proxy, client tương tác với tracking endpoint; server dùng quyền artifact store phù hợp. Cần pin/test chế độ artifact phục vụ thực tế và bảo vệ endpoint; không mặc định mở tracking UI public. [MLflow Tracking Server](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/).

### 14.6. Dashboard và retention

Dashboard tối thiểu gồm: service outcomes/latency, resource saturation, RAG stage/token/cost, release/version, evaluation comparison và recovery timeline. Không dùng CPU xanh để thay thế query success hoặc quality.

Đề xuất khởi đầu để tính dung lượng: metrics 7–14 ngày; trace/log 7 ngày; report/benchmark/release evidence giữ đến hết kỳ và cửa sổ review; backups giữ ít nhất các phiên bản còn trong cửa sổ rollback. Đây là policy cần ngân sách và yêu cầu dữ liệu xác nhận, không phải số mặc định đã cấu hình. Prometheus cần cả giới hạn thời gian lẫn dung lượng.

## 15. Reliability, health và SLO

### 15.1. Bốn tín hiệu không thay thế nhau

| Tín hiệu | Câu hỏi |
|---|---|
| Liveness | Process có sống và tiến triển để restart là remediation có ích không? |
| Readiness/startup | Instance đã khởi tạo và có thể nhận request mới chưa? |
| Synthetic/SLI | Người dùng có hoàn tất hành trình query trong điều kiện mong muốn không? |
| RAG evaluation | Nội dung có đúng, đủ căn cứ và đáp ứng câu hỏi không? |

### 15.2. Health endpoints

| Endpoint | Nội dung | Hành vi đề xuất |
|---|---|---|
| `/health/live` | Process/event loop theo implementation | 200 khi sống; không gọi model/vector DB mỗi lần probe |
| `/health/ready` | Khởi tạo local, config/model loaded, không draining | 200/503; không đổi tất cả replica Unready chỉ vì một dependency chung vừa lỗi |
| `/health/startup` | Quá trình khởi tạo hoàn tất | Dùng startup probe để cho phép model load trước liveness/readiness |
| `/health/deps` | Chẩn đoán Qdrant/provider/config theo kiểm tra có giới hạn | Endpoint nội bộ, timeout/cache; không gọi LLM có phí ở tần suất kubelet |
| `/metrics` | Metrics process/app | Chỉ cho scraper/network được phép |
| `/version` | Metadata release không nhạy cảm | So với desired descriptor và trace/report |

Startup có thể xác nhận KB/schema cần dùng khi boot, nhưng request probes không thực hiện query trả phí. Readiness fail gỡ instance khỏi routing; liveness fail có thể dẫn tới restart. Startup probe ngăn các probe còn lại chạy sớm khi app chưa khởi động xong. [Kubernetes probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/).

### 15.3. SLI và mục tiêu đề xuất

Giữ để thảo luận các mục tiêu đang có trong tài liệu SRE:

- Availability: ≥99% query hợp lệ có kết quả đúng contract, trong cửa sổ rolling 28 ngày.
- Latency: ≥95% query hợp lệ có kết quả hoàn chỉnh đúng contract trong ≤15 giây, cùng cửa sổ.
- Ingestion: trước hết đo completion/duration/data coverage; chỉ chốt SLO sau khi có luồng ingestion thực tế và quy mô corpus.

`availability = good / eligible`; `latency_sli = good_completed_within_target / eligible`. Lỗi và timeout của query hợp lệ vẫn ở mẫu số latency; không chỉ vẽ p95 của những câu thành công rồi coi là đạt mục tiêu.

Từ chối hợp lệ có thể là good về phục vụ. Từ chối nhầm câu answerable là vấn đề quality, cần phát hiện qua dataset/rubric. HTTP 200 thiếu schema là bad; overload do hệ thống vẫn có thể là bad dù dùng 429. Client cancellation/invalid request phải có policy rõ và được report riêng.

App counters không thấy request chết trước API hoặc khi mọi Pod đều down. Báo cáo cần ghi coverage gap, bổ sung ALB/edge logs/metrics và synthetic độc lập. Không trộn synthetic/evaluation vào traffic người dùng để làm SLI đẹp hơn. [Google SRE: Implementing SLOs](https://sre.google/workbook/implementing-slos/).

### 15.4. Error budget và alert

Với availability mục tiêu 99%, allowed bad fraction là 1%. Burn rate bằng tỷ lệ bad quan sát được chia allowed bad fraction trên cửa sổ cùng định nghĩa. Không có request hoặc mất datasource là no-data/unknown, không phải 100% thành công.

Giai đoạn ít traffic: ưu tiên synthetic failure có xác minh, service không có endpoint, dependency errors tăng và exporter/scrape mất dữ liệu. Sau khi có đủ mẫu mới hiệu chỉnh burn-rate alerts nhiều cửa sổ; tránh một request lỗi gây page lặp hoặc outage không có request lại im lặng. [Google SRE: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/).

Mỗi alert có: điều kiện, khoảng thời gian, mức độ, owner, đường dẫn dashboard/runbook và quy tắc resolve. Kiệt sở hữu việc thu/gửi; Phúc sở hữu ý nghĩa reliability; Phú hỗ trợ lỗi application/provider. Không gọi “cảnh báo hoạt động” chỉ vì rule tồn tại; phải có một lần trigger và resolve được kiểm tra.

### 15.5. Thời gian đo và giới hạn tuyên bố

Demo 30 phút hoặc load test 1 giờ chỉ chứng minh kết quả trong khoảng đó. Nếu chưa có đủ 28 ngày dữ liệu hoặc có khoảng mất đo, báo cáo đúng thời gian và coverage thực, không tự tuyên bố đạt SLO 28 ngày. Một SLO là mục tiêu thống nhất, không phải đặc tính được tạo ra khi thêm Prometheus.

## 16. Capacity, scaling và chi phí

### 16.1. Các giới hạn cần đo

| Thử nghiệm | Số liệu cần lấy | Quyết định được hỗ trợ |
|---|---|---|
| API cold start | Thời gian tải model/config, peak RSS, time-to-ready | Startup probe, image/model packaging |
| API warm query | Stage latency, RSS/CPU, in-flight và provider throttling | Concurrency, requests/limits, deadline |
| Ingestion theo corpus size | Document/chunk count, RAM peak, embedding throughput | Job resources, batch size, thời lượng lab |
| Qdrant | Vector/payload/index size, search latency, PVC growth | RAM/PVC và retention KB versions |
| Evaluation | Số generator/judge calls, token cost, concurrency, wall time | Budget, dataset tiers, runner size |
| Full stack | Tổng requests của Pod + system overhead + headroom khi rollout | Node group size và khả năng chạy hai API replicas |

Baseline dùng CPU cho BKAI và Bedrock cho generation, chưa có yêu cầu GPU từ code hiện tại. Không chọn node size chỉ từ số người dùng nhóm; phải cộng cả observability, PostgreSQL, Qdrant, startup và surge capacity. Các con số sizing cuối thuộc deep dive sau phép đo.

### 16.2. Model artifact và build

Pin embedding revision và dependency; tránh mỗi Pod tự tải một model mới từ Internet lúc restart. Hai phương án cần thử: đóng gói model đã pin vào runtime image hoặc mount artifact đã kiểm tra hash từ S3/cache. Đóng gói tăng image size nhưng giảm phụ thuộc startup; tải từ S3 cần IAM, thời gian và xác minh artifact.

Chọn một phương án trước benchmark release đầu; candidate/evaluator/cluster phải dùng cùng revision và preprocessing. Cache là tối ưu, không là nguồn chuẩn không có version. Cache miss cần có hành vi rõ, không tự rơi sang mock.

### 16.3. HPA có điều kiện

HPA chỉ thêm Pod; không tự thêm node và không tăng quota Bedrock. HPA CPU không phản ánh đầy đủ query đang chờ LLM. Trước khi bật cần metrics API, resource requests, giới hạn replica và node capacity; custom Prometheus metrics cần adapter phù hợp, không chỉ cài Prometheus là HPA đọc được. [Kubernetes HPA](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/).

Mốc đầu có thể dùng replica cố định để đo. Chỉ nghiệm thu autoscaling khi load test chứng minh điều kiện scale, thời gian, hiệu quả latency và không vượt budget/quota. Không scale một Qdrant StatefulSet lên nhiều replica rồi giả định đó là distributed database đã cấu hình.

### 16.4. Hai loại chi phí

Ràng buộc hiện tại là **Free account plan; API ngày 21/10 xác nhận còn 199.27 USD**, baseline ba m7i-flex.large chạy 4 giờ/ngày khoảng 53.53 USD/30 ngày cho EC2/EBS/IPv4, chưa gồm model và dịch vụ khác. Xem [phân bổ đề xuất và các điều kiện phải xác minh](aws-account-constraints.md). Phương án EC2 ~$60 trong thiết kế RAG cũ không bao gồm toàn bộ stack ba EC2, storage và network.

| Loại | Cách theo dõi |
|---|---|
| Chi phí AI | Token input/output của generator, judge và các call đánh giá khác; model/region/pricing version; retry/unknown usage |
| Chi phí hạ tầng | Giờ EC2 của control plane và workers, EBS/S3, ALB/NAT, logs, data transfer và các dịch vụ thật đã bật |

Ước tính token cost dùng usage thực khi biết, đơn giá có ngày/vùng/model và đơn vị rõ. Không cộng giá giả định cho usage chưa biết; ghi `unknown` và đối chiếu billing/provider. Không gọi tổng token cost là hóa đơn AWS toàn hệ thống.

Bỏ EKS loại khoản phí managed control plane trong thiết kế mới; control-plane EC2 vẫn tiêu compute/disk. Lân và Kiệt dự toán cả ba máy theo giờ thực dùng, storage/IP/egress và budget mỗi eval run. Dừng compute không tự xóa phí EBS/IP hoặc dịch vụ khác; backup/restore và kiểm kê tài nguyên phải đi cùng lịch lab.

## 17. Failure model, backup và khôi phục

### 17.1. Bảng failure scenarios

| Sự cố | Ảnh hưởng | Phát hiện | Khôi phục và kiểm tra |
|---|---|---|---|
| API process chết | Một replica mất | Kubelet, endpoint/synthetic, error metrics | Platform restart/reschedule; kiểm tra ready/query/version |
| API local init lỗi | Pod mới chưa phục vụ | Startup/readiness và log | Sửa config/artifact; không cho rollout thay hết bản tốt |
| Qdrant tạm down | Retrieval/query fail | Dependency metric, trace, synthetic | Khôi phục Qdrant/network; không restart toàn API để chữa dependency |
| Bedrock timeout/throttling | Query chậm/lỗi, có thể phát sinh chi phí | Generator span, error/usage | Bounded retry, backpressure, kiểm tra quota; không fallback model ngầm |
| KB ingestion fail giữa chừng | KB candidate chưa usable | Job/report count/hash | Giữ KB hiện tại; retry idempotent hoặc build version mới |
| Prompt/model regression | Query có thể 200 nhưng sai hơn | Offline eval/behaviour review | Gate chặn hoặc rollback descriptor; không trông chờ liveness |
| Phoenix/MLflow down | Mất trace/view experiment | Export errors, health/scrape | Query tiếp tục theo giới hạn; restore backend/import lại report |
| Prometheus/collector down | Mất khả năng đo | Datasource/synthetic ngoài thành phần | Restore config/storage; đánh dấu khoảng mất đo |
| Node/AZ chứa EBS lỗi | Qdrant/metadata có thể gián đoạn | Pod/PVC events và synthetic | Reschedule theo storage constraints hoặc restore theo runbook; không hứa HA |
| Image/config release mới lỗi | Rollout/smoke không đạt | Argo, health, query và observation window | Git rollback image/config/KB tốt; xác minh người dùng |
| Terraform state/backend lỗi | Chặn thay đổi infra | Plan/init/lock errors | Khôi phục state theo version và quyền; runtime cũ không nhất thiết dừng |

### 17.2. Backup không chỉ là PVC

| Dữ liệu | Cách bảo vệ baseline | Restore phải xác minh |
|---|---|---|
| Corpus/dataset/manifest | S3 versioning, checksum, giới hạn quyền, retention | Đọc lại đúng object version và hash |
| Qdrant | Collection snapshot, upload S3 riêng, engine version và manifest | Restore collection thử; count/schema và retrieval/query đúng |
| PostgreSQL | Logical dump/backup đã chọn, S3 và quyền riêng | Phoenix/MLflow kết nối được; run/trace cần thiết có thể truy vấn |
| Terraform state | S3 versioning và lock, quyền riêng | Đúng state lineage/config; plan review trước apply |
| GitOps/config | Git history, pinned versions, secret provisioning procedure | Dựng lại resource và secret references hợp lệ |
| Release evidence | S3 report/artifact retention và Git descriptor | Truy được các file còn nguyên checksum |

Qdrant collection snapshot chứa collection data/config; collection aliases không nằm trong snapshot đó. Nếu sau này dùng aliases phải backup/khôi phục mapping riêng. Chọn Qdrant restore version theo compatibility của snapshot và kiểm tra, không chỉ đổi tag image tùy ý. [Qdrant snapshots](https://qdrant.tech/documentation/snapshots/).

### 17.3. Mục tiêu recovery cần chốt bằng phép thử

RPO là lượng dữ liệu có thể mất theo thời điểm backup; RTO là thời gian phục hồi dịch vụ. Baseline chưa có số được đo, nên chưa cam kết “RTO 5 phút” hay “zero data loss”. Với KB immutable, yêu cầu thực tế đầu tiên là restore đúng phiên bản đã phát hành và query lại được.

Recovery test ghi: release/KB, lỗi inject, thời điểm bắt đầu, thời điểm phát hiện, hành động, thời điểm ready, thời điểm query được và dữ liệu bị ảnh hưởng. Phân biệt process restart time với thời gian khôi phục hành trình người dùng.

### 17.4. Thử lỗi có phạm vi

Chạy trên resource được chỉ rõ trong `rag-staging` và dữ liệu thử riêng; theo dõi production trong khi thử. Mất EC2, sửa CNI/SG hoặc restore etcd ảnh hưởng cluster chung, phải có lịch bảo trì và backup riêng của cả nhóm; không coi là fault staging được cô lập. Kịch bản có mục tiêu, phạm vi resource, tín hiệu mong đợi, điều kiện dừng và cách trở về trạng thái tốt. Bắt đầu bằng thay Pod API, gián đoạn Qdrant và inject timeout qua adapter đã kiểm soát. Chưa cần Chaos Mesh chỉ để thực hiện ba phép thử này.

Không xóa PVC hoặc chạy lỗi lên môi trường đang giữ dữ liệu duy nhất như phép thử đầu tiên. Thử lỗi nên kiểm tra giả thuyết recovery cụ thể, không chỉ tạo ảnh Pod đỏ cho báo cáo.

## 18. Hợp đồng tích hợp chi tiết

### 18.1. API query v1

Baseline giữ route `/ask` để tương thích tài liệu SRE hiện có; version schema qua contract và thay đổi backward-compatible. Nếu đưa prefix `/v1` về sau phải cập nhật client/probe/smoke cùng lúc.

Request chỉ có `question` và trường client metadata được allowlist nếu cần. Cấu hình top-k/model/collection không mở tùy ý qua public request. Body size, số ký tự, tokenizer budget và concurrency limit phải có cấu hình đã đo.

Ví dụ hình dạng response **minh họa, không phải kết quả chạy**:

```json
{
  "schema_version": "ask-response/v1",
  "request_id": "<request-id>",
  "trace_id": "<trace-id-khi-co-tracing-context>",
  "status": "ANSWERED",
  "answer": "<cau-tra-loi-kem-dan-nguon>",
  "citations": [
    {
      "doc_id": "<document-id>",
      "chunk_id": "<chunk-id>",
      "title": "<source-title>",
      "source_span": {"start": 0, "end": 100}
    }
  ],
  "release": {
    "release_id": "<release-id>",
    "kb_version": "<kb-version>",
    "prompt_version": "<prompt-version>",
    "runtime_configuration_id": "<config-id>"
  },
  "latency_ms": null,
  "token_usage": {"input": null, "output": null},
  "error": null
}
```

Trong response thực, `latency_ms` phải là số đo theo contract; ví dụ để `null` vì không có lần chạy. `trace_id` có thể null khi không có tracing context, usage null khi provider không cung cấp. Không đổi unknown thành zero. Field `answer` có semantics cho refusal; khi `ERROR` dùng error code/stage/retryability đã chuẩn hóa và không trả stack trace.

Các trường nội bộ như đầy đủ retrieved contexts/reference chỉ expose ở evaluator/debug interface có quyền phù hợp. Không bắt public response phải mang toàn bộ KB text. Source span sử dụng đơn vị offset được chốt trong schema, không trộn byte/character/token.

### 18.2. Runtime configuration

| Nhóm cấu hình | Giá trị cần quản lý | Chủ trì |
|---|---|---|
| Serving | Port, request/dependency deadline, concurrency, input limit | Phú + Phúc |
| RAG | Prompt/version, retrieval params, context budget | Phú |
| Embedding | Model/revision/tokenizer/PyVi, dimension, device, packaging | Phú + Lân |
| KB | Physical collection, logical snapshot, manifest hash | Phú |
| AWS | Region, generator/profile, service-account IAM association | Phú + Lân |
| Telemetry | OTLP endpoint, capture/sampling/retention policy, service identity | Kiệt + Phú |
| Security | Auth profile, Secret references, allowed network paths | Lân + Vân + Phúc |

Định nghĩa rõ precedence local CLI/env/file. Cloud runtime chỉ có một effective configuration sau resolve; tính hash từ phần không có secret ảnh hưởng semantics và report qua `/version`. Secret value không tham gia output hash công khai; thay đổi secret/provider account cần audit phù hợp.

Tách semantic RAG configuration khỏi cấu hình triển khai theo môi trường. Candidate runner và cluster có thể khác Qdrant/OTLP URLs, nhưng phải khớp prompt, model/profile, embedding, retrieval, KB và các tham số mà report tuyên bố đã kiểm tra. Descriptor lưu thêm checksum cấu hình deployment; liệt kê các khác biệt được phép thay vì coi mọi config khác nhau đều tương đương. Region, deadline hoặc concurrency thay đổi ảnh hưởng phép đo cần được ghi lại và kiểm chứng ở staging.

### 18.3. Lệnh bàn giao giữa các phần

Trong deep dive cần chốt các giao diện CLI sau; đây là tên chức năng, chưa khẳng định command đã tồn tại:

| Chức năng | Input | Output và exit semantics |
|---|---|---|
| Serve | Release descriptor + config + secret references | HTTP API; startup fail rõ nếu không load được config/model/KB contract |
| Build KB | Corpus manifest + recipe + target collection | KB manifest hoàn tất hoặc nonzero/error; không activate dữ liệu dở |
| Run evaluation | Candidate digest + dataset/evaluator manifest + budget | Report full/partial có trạng thái; nonzero khi không hoàn tất |
| Quality gate | Report + baseline + policy + expected identity | Decision JSON và exit 0 chỉ khi PASS; FAIL/ERROR nonzero với lý do |
| Smoke deployment | Endpoint + expected release/KB + case set | Kết quả schema/version/query, không chỉ GET health |
| Import experiment | Report URI/hash/run ID | MLflow run mapping idempotent hoặc retryable error |

Vân và Phú phải thống nhất exit codes trước nối workflow. Code 0 từ CLI demo hiện tại chỉ cho biết lệnh hoàn tất, không tự là quality gate PASS.

### 18.4. Contract tests cần có khi triển khai

- API đúng schema cho answer/refusal/error; HTTP và application outcome nhất quán.
- Query không re-ingest; Pod restart mở được KB đã có; mismatch embedding dimension/config bị phát hiện.
- Ingestion không activate partial KB; duplicate IDs và concurrent writer được xử lý theo policy.
- Telemetry counter tăng đúng một terminal event; trace/usage/version mapping đúng; lỗi exporter không treo query.
- Gate từ chối thiếu/trùng case, sai hash/digest/evaluator, mock, nonfinite metric và budget error.
- Behaviour cases dùng rubric đúng loại; unknown/not-applicable không được đi vào mean như zero hoặc one.
- GitOps descriptor không trỏ khác digest/config/KB so với evidence; release cũ vẫn phục vụ khi evaluation FAIL.

Các tests này là yêu cầu nghiệm thu tương lai của kiến trúc, chưa được tạo/chạy trong lần viết tài liệu.

## 19. Cấu trúc repository đích và lộ trình chuyển từ prototype

### 19.1. Cấu trúc đề xuất

```text
src/rag_app/                 # API và lõi RAG dùng chung cho serving/ingestion
  api/                      # ask, health, version, auth integration
  rag/                      # chunker, embedding, retriever, context, generator
  ingestion/                # build/open KB manifest
  telemetry/                # instrumentation/outcome semantics
evaluation/                 # harness và adapters judge/metrics, tách runtime deps
ci/                         # gate, report/descriptor validation
contracts/                  # schemas, examples không chứa secrets
tests/                      # unit, contract, integration có phân nhóm
datasets/                   # manifest/subsets nhỏ; artifact lớn tham chiếu S3
deployment/                 # Dockerfile và local Compose
infrastructure/terraform/   # bootstrap/, module/, enviroment/shared/: một foundation state
infrastructure/kubernetes/  # Ansible bootstrap và labs/ học Kubernetes
gitops/
  bootstrap/                # AppProject/Application đầu tiên do Ansible apply
  platform/                 # Namespace/Metrics Server và cấu hình platform
  environments/dev/         # dự kiến: candidate + binding; ứng dụng tích hợp nội bộ
  environments/staging/     # dự kiến: release/binding; kiểm thử phát hành
  environments/production/  # dự kiến: release/binding đã duyệt từ staging
observability/              # dashboards, alerts, collector config có version
docs/                       # project, architecture, engineering, evidence, reference, archive
```

Đây là cây đích pha trộn phần đã có và phần dự kiến; các nhánh `gitops/environments/*` cùng workload RAG chưa được dựng. Giữ nguyên tên `module`, `enviroment` và `docs/engineering/infrastucture`; không chuyển toàn bộ code chỉ để trông đúng kiến trúc.

### 19.2. Chuyển từng bước, giữ một implementation chính

1. Chốt Python/dependency và làm mock tests hiện có chạy được qua CI, không gọi cloud.
2. Bọc pipeline hiện có bằng API adapter, thêm contract/health tests trước khi di chuyển nhiều module.
3. Tách `build KB` và `open KB for serving`; kiểm tra restart và query không cần nạp lại corpus.
4. Đóng gói image và local Compose, chốt release/config/KB identity.
5. Đưa module đã ổn định vào package đích; giữ prototype làm tài liệu/reference có ghi trạng thái, không duy trì hai bản production logic khác nhau.
6. Nối evaluator/gate, Kubernetes/GitOps và telemetry theo giao diện đã nghiệm thu.

Tests của prototype hiện nằm ngoài `tests/` gốc; CI phải gọi đúng các bộ cần chạy hoặc chuyển tests cùng code trong PR rõ phạm vi. Không giả định `pytest` gốc đã cover toàn RAG chỉ vì có một test chunking đơn giản.

## 20. Sổ quyết định kiến trúc và phần còn mở

| ID | Quyết định / hướng đề xuất | Lý do và hệ quả | Trạng thái, owner |
|---|---|---|---|
| A01 | AWS + ba EC2 tự dựng Kubernetes + Argo CD | 1 control plane + 2 worker; bỏ EKS, tự chịu trách nhiệm PKI/etcd/upgrade/recovery | Đã chốt bởi người dùng 20/10/2026; Lân + Phúc triển khai, chưa nghiệm thu |
| A02 | Một API có module, ingestion chạy Job riêng | Tách vòng đời xử lý mà chưa tăng nhiều service/queue | Đề xuất; Phú + Phúc |
| A03 | Qdrant + BKAI + Bedrock baseline | Tận dụng prototype; phải đo CPU/RAM, model access và quality | Đề xuất giữ; Phú |
| A04 | Build/scan candidate trước, evaluate theo digest | Gắn evidence với đúng runtime artifact; registry có thể có candidate chưa được promote | Đề xuất; Vân + Phú |
| A05 | GitOps monorepo, path riêng | Giảm phối hợp repo; cần path filters, quyền và chống vòng lặp workflow | Đề xuất; Vân + Phúc |
| A06 | KB version/collection bất biến theo release | Cho phép rollout/rollback không đổi ngầm dữ liệu; tăng storage cần retention | Đề xuất; Phú + Lân |
| A07 | Evaluator trên trusted runner, Qdrant tạm | Không mở private DB/cấp quyền cluster cho CI; phải đo runner capacity và phạm vi dữ liệu | Đề xuất; Vân + Phú |
| A08 | Import report từ S3 vào MLflow trong cluster | Hosted runner không cần gọi private tracking endpoint; thêm Job idempotent nhỏ | Đề xuất; Phú + Kiệt |
| A09 | Phoenix traces, MLflow experiments, Prometheus metrics, CloudWatch logs | Mỗi dữ liệu có nơi sở hữu; tránh lưu lặp cùng trace | Đề xuất; Kiệt |
| A10 | Một PostgreSQL lab, DB/users riêng | Giảm thành phần nhưng có điểm lỗi chung và cần backup; managed DB là phương án sau | Đề xuất; Kiệt + Lân |
| A11 | OIDC cho GitHub; AWS identity cho workload tự quản lý cần thiết kế lại | EKS Pod Identity không còn baseline; tách node identity với workload identity | Open phần workload; Lân + Vân + Phú |
| A12 | SLO 99% / 95% trong 15s để hiệu chỉnh | Có nguồn từ thiết kế SRE; chưa được baseline hoặc đủ cửa sổ đo | Proposed targets; Phúc + Kiệt + Phú |
| A13 | Redis/queue/HPA/service mesh bổ sung có điều kiện | Tránh thêm dependency trước khi có số đo; có thể mở rộng sau | Deferred; cả nhóm |
| A14 | Python chung local/CI/Docker | Hiện CI 3.12, prototype ghi kiểm tra 3.11; phải thử compatibility | Open; Phú + Vân |
| A15 | Region, generator/judge profiles và data routing | Ảnh hưởng quyền, độ trễ, dữ liệu và giá | Open; Phú + Lân |
| A16 | Free plan ACTIVE, credit 199.27 USD ngày 21/10; ba m7i-flex.large/Ubuntu 24.04, 4 giờ/ngày, public một AZ | EC2/EBS/IPv4 ~53.53 USD/30 ngày; số dư là snapshot trước apply, capacity và chi phí dịch vụ khác chưa đo | Compute đã apply; SSH/preflight theo xác nhận người vận hành, cluster chưa bootstrap; Lân + Kiệt + nhóm |
| A17 | Public domain/TLS và auth demo | Chọn port-forward trước, URL sau khi đủ điều kiện; không tuyên bố enterprise ACL | Open; Lân + Phúc |
| A18 | KB use case, corpus coverage, dataset cuối | Cần khớp đăng ký “doanh nghiệp” và dữ liệu đấu thầu hiện có | Open; Phú + nhóm |
| A19 | Model artifact packaging | Image chứa weights hay S3 artifact ảnh hưởng startup/size/network | Open; Phú + Lân |
| A20 | Thresholds, sample sizes cuối, latency/budget gate | Cần baseline thật và judge calibration; không mượn số làm bằng chứng đạt | Open; Phú + Vân + Phúc |
| A21 | Ba app environments trên một cluster/ba EC2 | Dev/staging/production tách namespace/data/config/quyền; cùng digest được promote qua gate và approval; foundation dùng chung một state | Yêu cầu ba env đã xác nhận 20/10; giảng viên chưa quy định cách tách; phương án logic là đề xuất để nhóm review và nghiệm thu; cả nhóm |
| A22 | Ansible từ Ubuntu WSL cấu hình OS/runtime và bootstrap Kubernetes | Terraform giữ AWS; một inventory shared; Argo nhận object/workload sau handoff. [Thiết kế và nghiệm thu](../engineering/infrastucture/ansible-bootstrap.md) | Phạm vi source theo thiết kế Ansible, kết quả theo checklist K8S. Lân thực hiện, Phúc/Vân review |

Khi chốt một dòng, ghi ngày, người review, lựa chọn thay thế đã cân nhắc, bằng chứng và điều kiện cần xem lại. Không cần tạo 20 file ADR ngay; có thể tách file khi quyết định đủ phức tạp hoặc có thay đổi đáng kể.

## 21. Nghiệm thu kiến trúc và thứ tự deep dive

### 21.1. Những câu cả nhóm cần trả lời được

- Một request đi qua những process và network boundary nào? Thành phần nào không ở critical path?
- Nếu đổi prompt, model, embedding hoặc corpus, version nào thay và test nào phải chạy lại?
- Candidate được gate là image nào; đang deploy image/config/KB nào; đối chiếu bằng đâu?
- Ai có quyền đọc corpus/reference, gọi judge, ghi KB, đổi manifest và apply infrastructure?
- Khi Qdrant hoặc model hỏng, API trả gì, metric nào đổi, có restart sai chỗ không?
- Khi rollback, KB cũ/image cũ/report cũ còn đủ để phục vụ lại không?
- Một dashboard xanh chứng minh được gì và chưa chứng minh gì?
- Báo cáo chi phí có tách generator, judge và hạ tầng không? Usage chưa biết xử lý thế nào?

### 21.2. Các quality scenarios để nghiệm thu sau triển khai

| ID | Kịch bản | Bằng chứng cần có |
|---|---|---|
| Q01 | Query có nguồn và query thiếu căn cứ | Response, reference/rubric, trace và source mapping |
| Q02 | Candidate tốt được phát hành | Report/gate, descriptor, GitOps revision, `/version`, smoke |
| Q03 | Candidate suy giảm hoặc evaluator lỗi | Release không bị promote; lý do FAIL/ERROR; bản cũ query được |
| Q04 | Restart API | Không nạp lại toàn corpus; model/config/KB đúng; query hoạt động |
| Q05 | Ingestion hỏng giữa chừng | KB hiện tại không bị thay; candidate chưa usable; lỗi quan sát được |
| Q06 | Qdrant/provider gián đoạn | Query lỗi đúng semantics, bounded latency/retry, alert và recovery |
| Q07 | Phoenix/MLflow mất kết nối | Query không treo; mất telemetry/import được ghi và xử lý |
| Q08 | Rollback code + config + KB | Khôi phục đúng tuple release, không chỉ image tag |
| Q09 | Restore Qdrant/metadata | Manifest/count/query/run có thể truy lại; thời gian đo rõ |
| Q10 | Credential/data boundary | Không lộ secrets trong image/Git/report/trace; quyền theo ma trận được kiểm tra |
| Q11 | Load và latency | Đúng môi trường, cỡ mẫu, concurrency, warmup, lỗi trong mẫu số |
| Q12 | Tái tạo từ tài liệu và IaC | Người khác làm được trong tài khoản/quyền đã ghi; giới hạn môi trường minh bạch |

### 21.3. Thứ tự học và triển khai sâu từng phần

| Thứ tự | Deep dive | Người chủ trì / phối hợp | Đầu ra trước khi chuyển tiếp |
|---|---|---|---|
| 1 | Use case, KB, query/ingestion contract, Python | Phú + cả nhóm | Một request mẫu, một KB manifest, API/config contract thống nhất |
| 2 | API serving, health, lỗi/deadline và mock CI | Phú + Phúc + Vân | Query/health tests và lệnh chạy đúng môi trường |
| 3 | Docker, model packaging, data persistence | Lân + Phú | Candidate image và local integration có restart test |
| 4 | AWS/EC2/Kubernetes/IAM/network/storage | Lân + Phúc + Kiệt | Foundation ba EC2; ba app env tách quyền/data, capacity và dự toán được rà |
| 5 | Instrumentation, trace, metrics, logs | Kiệt + Phú + Phúc | Một request xuyên telemetry, counters đúng, capture policy |
| 6 | Dataset, judge calibration, evaluator và baseline | Phú + Vân | Report thật, baseline và policy rõ; tương đương candidate/staging |
| 7 | CI security + evaluation gate + GitOps | Vân + Phúc + Lân | PASS/FAIL/ERROR và promotion đúng digest/config/KB |
| 8 | SLI/SLO, alerts, rollout/rollback | Phúc + Kiệt | Measurement boundary, cảnh báo và rollback được kiểm chứng |
| 9 | Experiments/FinOps/recovery | Phú + Kiệt + Lân + Phúc | So sánh cấu hình, chi phí, backup/restore và timeline |

Đây là thứ tự hiểu và giải quyết phụ thuộc, không bắt cả nhóm chờ một người làm xong mới bắt đầu. Sau khi contract phần 1 được chốt, nhiều phần có thể làm song song với fixtures và bàn giao nhỏ. Timeline chi tiết theo tuần nằm ở [kế hoạch nhóm](../project/execution-plan.md).

## 22. Thuật ngữ và nguồn nghiên cứu

| Thuật ngữ | Nghĩa trong đồ án |
|---|---|
| Candidate | Artifact/cấu hình đang kiểm tra, chưa được phép phục vụ chỉ vì đã push registry |
| Release | Tuple bất biến của image/config/KB với evidence đi kèm |
| Promotion | Thay desired release sau khi đáp ứng policy; không nhất thiết build image mới |
| Baseline | Kết quả thật có identity đã review để so regression |
| Evaluator | Harness + metric/judge configuration để đo; khác runtime generator |
| KB version | Phiên bản corpus + cách xử lý/index; cần manifest, không chỉ collection name |
| Logical snapshot ID | Định danh tập dữ liệu/config như prototype dùng; không phải file backup |
| Qdrant snapshot | Artifact backup dữ liệu/config collection theo khả năng của Qdrant |
| SLI / SLO | Phép đo trải nghiệm / mục tiêu thống nhất cho phép đo đó |
| RPO / RTO | Giới hạn mất dữ liệu / mục tiêu thời gian khôi phục, cần thử và xác nhận |
| Desired state | Cấu hình mong muốn trong Git được controller reconcile |
| Deep dive | Đọc nguyên lý, chốt contract/decision, triển khai một phần và nghiệm thu |

Các tài liệu chính thức đã đọc và câu hỏi mà mỗi nguồn giúp giải quyết được ghi trong [architecture-research.md](research.md). Các quyết định của nhóm là tổng hợp theo bối cảnh đồ án, không phải kiến trúc “chuẩn bắt buộc” do một nguồn bên ngoài quy định.
