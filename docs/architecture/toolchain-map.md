# Bản đồ công cụ theo flow của đồ án LLMOps

**Ba môi trường:** xem [environments.md](environments.md). Terraform tạo một foundation ba EC2; Argo có ba Applications/AppProjects cho dev/staging/production. Dev smoke trước real evaluation; quality gate PASS mới cho PR staging; staging đạt mới cho PR production được duyệt. Telemetry/data/quyền/binding tách theo env; tool trong bảng vẫn là thiết kế, chưa chứng minh chạy.

**Nhóm:** 5 — NT548.R11. **Ngày cập nhật platform:** 21/10/2026 — bổ sung Ansible và trạng thái foundation.\
**Mục đích:** giúp mỗi thành viên biết công cụ nào dùng ở bước nào, tạo đầu ra gì và ai nhận bàn giao.\
**Trạng thái:** bản đồ theo code và thiết kế hiện có; không phải danh sách các dịch vụ đã triển khai thành công.\
**Phạm vi lựa chọn:** giữ hướng AWS/Kubernetes trên EC2/Argo CD; Phú quyết định model/provider và chi tiết RAG sau, đồng thời thống nhất giao diện với các phần còn lại.

Đọc cùng [kiến trúc tổng thể](overview.md), [vòng đời LLMOps](../engineering/llmops/llmops-lifecycle.md), [kế hoạch nhóm](../project/execution-plan.md) và [ràng buộc AWS Free plan/$200](aws-account-constraints.md). Bản này giải thích vai trò công cụ, không thay policy/ngưỡng hoặc hướng dẫn triển khai chuyên môn.

Xem [sơ đồ high-level architecture LLMOps](llmops-high-level.md) để thấy các công cụ phối hợp ở mức hệ thống; có cả Excalidraw chỉnh sửa được và Mermaid.

## 1. Cách hiểu trạng thái của công cụ

| Trạng thái | Ý nghĩa |
|---|---|
| **Có trong repo** | Đã thấy code, test, dependency hoặc cấu hình. Không tự xác nhận công cụ đã được chạy hoặc tích hợp đầy đủ |
| **Định hướng đã xác nhận** | AWS, ba EC2 tự dựng Kubernetes, Ansible cho OS/bootstrap và Argo CD; lựa chọn công cụ được tách với bằng chứng triển khai |
| **Đề xuất triển khai** | Có trong thiết kế nhưng chưa thấy phần tích hợp tương ứng ở snapshot source đang xem |
| **Có điều kiện** | Cần xác minh account, quyền, tài nguyên và chi phí trước khi đưa vào lab |
| **Phú quyết định** | Lựa chọn thuộc phần RAG/model; bảng công cụ không chốt thay Phú |

Snapshot source ban đầu là nhánh docs tại commit `528357f`; cập nhật platform ngày 20/10 là quyết định thiết kế, chưa phải kiểm thử source mới. Xem [baseline ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md). Các số liệu test lịch sử nằm trong [audit 16/10](../archive/reports/rag-review-history.md#repository-16-10); không được hiểu là kết quả chạy lại trong tài liệu này.

Cập nhật 23/10: [network/compute và preflight 21/10](../archive/reports/infrastructure-history.md#preflight) là bằng chứng lịch sử. [Ansible](../../infrastructure/kubernetes/README.md#5-ansible-cụm-a-controller-inventory-và-kết-nối) có source/hướng dẫn cạnh code; kết quả remote trên máy mới và phần chưa triển khai giữ tại [checklist](../evidence/README.md). Chưa có cluster Ready hoặc Argo CD được nghiệm thu.

## 2. Flow phát triển và phát hành

```mermaid
flowchart TB
    A["Issue, code và PR: Git/GitHub"] --> B["CI: GitHub Actions chạy tests và security"]
    B --> C["Build Docker image, scan bằng Trivy"]
    C --> D["Candidate registry: Amazon ECR, định danh bằng digest"]
    D --> DV["PR dev / Argo dev / smoke nội bộ"]
    DV --> E["Evaluation: evaluator/Ragas, dataset và baseline"]
    E --> F{"Quality gate"}
    F -->|FAIL hoặc ERROR| X["Giữ release hiện tại; sửa issue/candidate"]
    X --> A
    F -->|PASS và review| G["PR staging rồi PR production có evidence/review"]
    G --> H["Argo staging acceptance → production được duyệt"]
    H --> I["Smoke, query, version và telemetry"]
    I --> J["Quan sát và feedback; tạo việc cải tiến"]
    J --> A
    T["Terraform: chuẩn bị hạ tầng AWS"] --> AN["Ansible: cấu hình Ubuntu và bootstrap Kubernetes"]
    AN --> K["Cluster đã nghiệm thu và bootstrap Argo CD"]
    K --> H
```

Đây là flow đích đề xuất. Terraform chuẩn bị AWS; Ansible cấu hình OS/runtime và bootstrap cluster trước khi Argo nhận workload. Không chạy lại toàn bộ Terraform hoặc init/join cluster cho mỗi PR ứng dụng. GitHub Actions điều phối các job; các công cụ bên trong job thực hiện test, scan, build hoặc evaluation.

| Bước | Công cụ | Công việc và đầu ra | Phụ trách | Hiện trạng |
|---|---|---|---|---|
| 1. Giao việc và development | Git, GitHub, Markdown; Issues/Projects khi nhóm chọn dùng | Version code/docs, issue, nhánh và PR; review thay đổi | Cả nhóm | Git/Markdown/workflows có trong repo; không tạo hoặc xác minh board Issues/Projects trong lần này |
| 2. Điều phối CI | GitHub Actions | Chạy jobs theo sự kiện; gom kết quả và artifacts | Vân | Có bốn workflows; security/evaluation/deploy hiện là placeholder |
| 3. Kiểm thử và chất lượng code | pytest, Ruff | Tests, kiểm tra format/lint; report đúng commit | Vân + người viết code | pytest/tests đã có; Ruff là đề xuất; CI chưa nối đầy đủ các suite |
| 4. Kiểm tra code/dependency | Bandit, pip-audit | SAST Python và advisory của dependencies; kết quả theo policy đã review | Vân | Đề xuất trong thiết kế, chưa tích hợp workflow thực |
| 5. Đóng gói local và candidate | Docker, Docker Compose | Build image, chạy app/dependencies local; bàn giao build/start contract | Lân + Phú | Có Compose cho Qdrant; Compose gốc còn trỏ Dockerfile ứng dụng chưa có |
| 6. Scan image | Trivy | Quét image đã build; lưu findings và quyết định theo policy | Vân | Đề xuất; không coi workflow security hiện tại là đã scan |
| 7. Lưu candidate | Amazon ECR | Lưu image bất biến theo digest cho evaluation và deployment | Vân + Lân | Hướng thiết kế; quyền/account và repository thực tế cần xác minh |
| 8. Đánh giá hành vi | Evaluator Python; Ragas theo hướng hiện có | Dataset + candidate + baseline → outputs/scores/errors/usage từng case | Phú; Vân nối CI | Chưa có evaluator tích hợp. Phú chốt implementation, metrics và judge |
| 9. Quyết định phát hành | Quality gate do nhóm triển khai | Kiểm identity, coverage, report, baseline và policy → PASS/FAIL/ERROR có lý do | Vân + Phú | Có test tham chiếu `ci.quality_gate`, chưa có module đó trong source |
| 10. Promotion | GitHub PR, Kubernetes manifests, release descriptor | Dev nhận candidate đã test/security; PASS → staging acceptance → production approval; cùng digest/semantic config/KB content | Vân → Phúc review/nhận | Đề xuất; chưa thấy manifests/release implementation |
| 11. Reconcile và chạy workload | Argo CD, Kubernetes tự quản lý trên ba EC2 | Desired state trong Git → workload; ghi revision và release thực chạy | Phúc + Lân | Định hướng đã xác nhận; ba EC2 theo quyết định 20/10; chưa nghiệm thu cluster/Argo/workload |
| 12. Xác minh và phục hồi | Smoke tests Python/HTTP, kubectl, Git revert phù hợp | Kiểm health/query/version; khôi phục bộ release tương thích khi cần | Phúc; phối hợp Phú/Lân/Kiệt | Thiết kế SRE đã có; chưa có API/smoke/GitOps tích hợp |

GitHub Actions là nền tảng tự động hóa workflows; Argo CD là công cụ GitOps CD cho Kubernetes. Trong flow nhóm, CI tạo artifacts/evidence và đề xuất promotion; Argo CD lấy desired state đã được duyệt từ Git để reconcile. [GitHub Actions](https://docs.github.com/en/actions/get-started/understand-github-actions), [Argo CD](https://argo-cd.readthedocs.io/en/stable/).

### Những điểm cần nhớ

- **ECR chứa candidate trước khi gate đạt:** registry lưu image; gate/promotion kiểm soát quyền đưa image đó tới người dùng.
- **Ragas và quality gate là hai phần:** Ragas hỗ trợ tạo metric; gate áp policy lên report hợp lệ. Gate là code nhóm phải có, không phải một tính năng tự xuất hiện khi cài Ragas.
- **PASS chưa phải deploy thành công:** phải kiểm tra revision, image/config/KB thực chạy và query sau rollout.
- **Rollback phải khớp cả ứng dụng và KB/index:** đổi riêng image có thể không phục hồi hành vi cũ.
- **Security checks cần được cấu hình và chạy thực:** tên tool hoặc file workflow không thay thế scan report.

## 3. Flow người dùng hỏi đáp và cập nhật tri thức

```mermaid
flowchart LR
    U["Người dùng"] --> API["RAG API: Python; framework cần chốt"]
    API --> Q["Retrieval trên KB/index có version"]
    Q --> L["LLM do Phú chọn"]
    L --> V["Kiểm tra output/citation"]
    V --> R["Answer, refusal hoặc error"]
    DATA["Corpus + ingestion recipe"] --> ING["Ingestion theo đợt"]
    ING --> NEW["KB/index candidate, validate và duyệt"]
    NEW -->|Release chọn version| Q
```

| Phần | Công cụ/hướng hiện tại | Vai trò | Quyền quyết định |
|---|---|---|---|
| Chuẩn bị dữ liệu | Notebook, Hugging Face datasets, pandas, BeautifulSoup | Thu thập/xử lý dữ liệu, xuất corpus/QA | Có trong notebook; Phú có thể cải thiện thành pipeline tái lập |
| RAG application/API | Python; FastAPI là đề xuất hiện tại | Nhận query, điều phối retrieval/generation, trả response theo contract | Có CLI/pipeline; chưa có HTTP API. Phú phối hợp Phúc/Vân chốt giao diện |
| Embedding | Prototype đang dùng Sentence Transformers/BKAI và PyVi; có mock | Biến document/query thành vector theo cùng binding | **Phú quyết định** model, preprocessing và cấu hình cuối |
| Vector store | Qdrant đang có trong prototype | Lưu vector, text và metadata; tìm contexts theo KB version | Hiện có code/config; Phú quyết định phần RAG, review storage với Lân/Phúc |
| Generation | Prototype có adapter Bedrock, OpenAI và Ollama; có mock | Sinh đáp án và ghi usage theo provider được chọn | **Phú quyết định** provider/model/params, xác minh access/cost trước real run |
| Ingestion | Python CLI; Kubernetes Job là hướng cloud | Build và validate KB candidate riêng với serving | Phú về dữ liệu/logic; Lân/Phúc về runtime/storage |
| Evaluation dataset và judge | Dataset có version; Ragas/evaluator theo lựa chọn của Phú | Đo quality trên inputs/rubric đã review | Phú chốt với Vân về report/gate contract |

Các adapter có trong code không chứng minh account đã dùng được mọi provider. Không mặc định Bedrock là bắt buộc hoặc tự fallback model khi lỗi. Model/judge có thể thay đổi sau, nhưng metadata phiên bản, response/error contract, evaluator report và policy chi phí phải được cập nhật cùng bên nhận bàn giao.

## 4. Công cụ quan sát và học từ vận hành

Các công cụ trong bảng được đưa vào theo nhu cầu và tài nguyên đo được; chưa có instrumentation/backend tích hợp trong source hiện tại.

| Công cụ | Dùng ở đâu trong flow? | Đầu ra cần thấy | Chủ trì |
|---|---|---|---|
| OpenTelemetry/OpenInference | Instrument các bước xử lý trong app/evaluator | Spans và metadata nối với request/release/KB/model | Kiệt + Phú |
| Phoenix | Xem và điều tra traces của RAG, feedback/evaluation liên quan | Từ request ID/trace ID thấy retrieval, generation, thời gian và lỗi | Kiệt; Phú hỗ trợ instrumentation |
| Prometheus | Thu thập metrics khi runtime đang phục vụ | Request count, lỗi, duration, tài nguyên và tín hiệu thiếu dữ liệu | Kiệt |
| Grafana | Hiển thị metrics từ datasource | Dashboard có dữ liệu thật, đúng version/cửa sổ đo | Kiệt |
| Alertmanager | Nhận alerts từ Prometheus, gom/định tuyến thông báo | Cảnh báo tới người xử lý, tránh thông báo trùng không cần thiết | Kiệt; Phúc review ý nghĩa SLO/runbook |
| MLflow | Lưu và so sánh các experiment sau evaluation | Params, metrics, run IDs, artifact/report references và quyết định chọn cấu hình | Phú về experiment; Kiệt về backend |
| Structured logs qua stdout | Diagnostic của API, ingestion, evaluation và deployment | Log có request/release/job ID; không ghi secret hoặc nội dung nhạy cảm mặc định | Người viết module; Kiệt thống nhất format |
| CloudWatch Logs | Lựa chọn thu thập/tìm logs trên AWS | Logs có retention và quyền truy cập phù hợp | Kiệt + Lân; có điều kiện |
| GitHub issue/PR và dataset đã review | Feedback/incident → sửa → regression → candidate mới | Lỗi nối được với case, PR và kết quả kiểm tra lại | Cả nhóm |

Phoenix hỗ trợ tracing/evaluation cho ứng dụng AI; MLflow Tracking lưu params, metrics và artifacts của runs. Prometheus thu thập time series; Alertmanager xử lý thông báo cảnh báo. Phân công trong bảng là lựa chọn thiết kế của nhóm, không phải giới hạn chức năng của từng sản phẩm. [Phoenix](https://arize.com/docs/phoenix/), [MLflow Tracking](https://mlflow.org/docs/latest/tracking/), [Prometheus](https://prometheus.io/docs/introduction/overview/), [Alertmanager](https://prometheus.io/docs/alerting/latest/alertmanager/).

### Phân biệt những thứ dễ nhầm

| Câu hỏi | Nơi xem chính theo thiết kế nhóm |
|---|---|
| Case này được chấm quality ra sao? | Evaluator report/Ragas; review rubric và output |
| Vì sao request cụ thể này chậm hoặc lỗi? | Trace trên Phoenix và logs liên quan |
| Trong một khoảng thời gian, error/latency/tải thay đổi thế nào? | Prometheus và Grafana |
| Cấu hình A so với B có trade-off gì? | Experiment report và MLflow |
| Ai đang làm task nào, chờ ai? | Bảng công việc/Issues; không dùng Grafana làm bảng quản lý công việc |

Ragas có nhiều metric cho các khía cạnh khác nhau; Phú cần chốt input, biến thể metric và judge/rubric. Tên metric không tự tạo ra một benchmark đáng tin. [Ragas metrics](https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/).

## 5. Công cụ hạ tầng, identity và lưu trữ

| Công cụ/dịch vụ | Phần của flow | Đầu ra và ranh giới | Chủ trì / điều kiện |
|---|---|---|---|
| Terraform | Chuẩn bị/thay đổi hạ tầng AWS | S3 state, VPC/subnet/routes/SG, EC2/EBS; outputs cho bootstrap; không cài OS thay Ansible | Lân; code bootstrap/shared và log apply đã có |
| Ansible | Sau Terraform, trước GitOps | Từ WSL qua SSH: inventory, Ubuntu/runtime, packages, init/join/CNI và kiểm chạy lại; một inventory shared | Lân, Phúc review; source/hướng dẫn ở domain Kubernetes; kết quả theo checklist |
| Amazon VPC, ba EC2 và Kubernetes tự quản lý | Nền chạy workload | 1 control plane + 2 worker; runtime/CNI, bootstrap, etcd backup và capacity profile | Lân; EC2 đã apply theo log, Kubernetes chưa bootstrap |
| AWS IAM | Quyền của CI/workload/người dùng | Roles/policies theo nhiệm vụ; tách push registry với quyền invoke model | Lân, phối hợp Vân/Phú |
| GitHub OIDC → AWS | Trusted CI cần truy cập AWS | Credentials tạm theo trust policy; không hard-code access key vào workflow | Lân + Vân; cần xác minh cấu hình/account |
| Kubernetes manifests và kubectl | Khai báo/kiểm tra workload | Deployment/Service/config/probes/resources; Argo quản lý desired state ứng dụng | Phúc; chưa có manifests tích hợp |
| PVC, Amazon EBS, EBS CSI | Workload cần persistent disk | Dữ liệu còn sau thay Pod; có retention/backup/restore được thử | Lân + Phúc; phối hợp Phú về KB/schema |
| GitHub Actions artifacts | Sau test/build/evaluation | Test/scan/evaluation report gắn đúng workflow run và commit | Vân; chức năng lưu artifacts còn cần triển khai |
| Amazon S3 | State; corpus, report/artifact và backup theo quyền khi cần | State backend đã có bằng chứng riêng; buckets/prefix cho dữ liệu và backup chưa tự có theo | Lân; [bootstrap evidence](../archive/reports/infrastructure-history.md#bootstrap) |
| PostgreSQL | Metadata bền vững của tracking backends khi triển khai | Database/users riêng theo công cụ; không mặc định phải dùng RDS | Lân + Kiệt; sau khi chốt backend/version và tài nguyên |
| AWS Billing; cảnh báo budget khi được cấu hình | Theo dõi chi phí các phiên lab | Usage/billing record, lịch dùng và người kiểm tra | Lân + Kiệt; cảnh báo không thay thế giới hạn calls/tokens của app |

OIDC cho phép workflow AWS dùng danh tính tạm; trust policy phải khớp repo/ref/environment được phép. [GitHub OIDC với AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

Không mặc định thêm Helm, service mesh, Redis, GPU, nhiều cluster hoặc managed observability để hoàn thiện bảng công cụ. Nếu một phần cần chúng, nhóm phải chốt vấn đề cần giải quyết và tiêu chí nghiệm thu trước.

## 6. Thứ tự đưa công cụ vào với Free plan/$200

Đây là thứ tự ưu tiên đề xuất, không phải dự toán hoặc xác nhận mọi dịch vụ được dùng:

| Mốc | Công cụ ưu tiên | Điều kiện để đi tiếp |
|---|---|---|
| 1. Một flow local | Python, pytest, GitHub Actions, Docker/Compose, mock/fixture và Qdrant hiện có | App contract, health/query, tests và report chạy được; mock có nhãn rõ |
| 2. Ba app env trong một lab chung | Security tools, ECR, Terraform, Ansible bootstrap Kubernetes trên EC2, Argo CD | Quyền/cost/capacity cho cả ba đã xác minh; data/config/quyền riêng và query/version từng env |
| 3. Đánh giá chất lượng thật | Evaluator/Ragas và provider/judge do Phú chọn | Dataset/rubric, baseline, identity và budget trước khi chạy |
| 4. Quan sát và phục hồi | Instrumentation/Phoenix, Prometheus/Grafana, alerts và backup phù hợp | Trace/metrics có dữ liệu thật; có owner/runbook và query sau recovery |
| 5. So sánh và lưu trữ rộng hơn | MLflow, PostgreSQL/backend, S3 hoặc CloudWatch theo nhu cầu | Có giá trị sử dụng rõ, tài nguyên/retention và chi phí đã đo |

Thứ tự xây các năng lực có thể đan xen: có thể đưa mock lên Kubernetes/EC2 để thử deployment, nhưng **release RAG thật vẫn phải qua evaluation/gate trước promotion staging/production**. Bảng ưu tiên không cho phép bỏ gate trong flow mục 2.

Discovery API chỉ đọc ngày 21/10 xác nhận FREE/ACTIVE, còn 199.27 USD, plan expiry 09/03/2027; đã đối chiếu type m7i-flex.large, AMI Ubuntu 24.04, quota Singapore và dự toán lịch 4 giờ/ngày. ECR, Bedrock/model và các tính năng khác tiếp tục xác minh riêng theo nhu cầu; không suy quyền launch hoặc capacity từ eligibility. Không tự chuyển Paid plan. Xem [ràng buộc tài khoản của nhóm](aws-account-constraints.md) và [AWS: Choosing a plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html).

Không bật toàn bộ stack thường trực chỉ để có đủ dashboard. Instrument app và lưu reports đúng trước; bổ sung từng backend khi đã biết nhu cầu. Quyền model/provider của Phú cũng phải đi cùng budget thực, không giả định credits AWS thanh toán mọi API bên ngoài.

## 7. Mỗi người cần nắm phần nào?

| Thành viên | Công cụ cần làm sâu | Đầu ra cho đồng đội |
|---|---|---|
| **Lân** | Docker/Compose, Terraform, Ansible, AWS/Kubernetes trên EC2/IAM/ECR/storage | Build/runtime contract; inventory/playbooks và rerun; hạ tầng/quyền; storage/backup; cost record |
| **Vân** | GitHub Actions, pytest/Ruff, Bandit/pip-audit/Trivy, gate và registry workflow | Checks/report thật; image digest; quyết định gate và promotion PR |
| **Phú** | RAG/data/model do mình chọn, evaluator/Ragas theo quyết định, experiments | API/ingestion/evaluation contract; KB/config/model identities; outputs/baseline; report dùng được |
| **Kiệt** | OpenTelemetry/OpenInference, Phoenix, Prometheus/Grafana/Alertmanager; tracking backend khi cần | Instrumentation, trace lookup, metric/dashboard/alert và usage/cost |
| **Phúc** | Kubernetes manifests/kubectl, Argo CD, smoke/recovery và GitOps | Desired state đúng release; deploy/query verify; rollback/restore và runbook |

Mỗi task có một owner; bảng trên không giao thêm toàn bộ integration cho một người. Người tạo đầu ra phải bàn giao lệnh, cấu hình, version và cách xác minh cho bên nhận. Hướng dẫn chi tiết/task board là bước tài liệu tiếp theo; file này chưa tạo các task hoặc triển khai các công cụ.

## 8. Đọc tiếp và nguồn chức năng công cụ

- [Kiến trúc tổng thể](overview.md): thành phần, runtime, security và contracts.
- [Thiết kế Ansible](../engineering/infrastucture/ansible-bootstrap.md): inventory/controller, ownership, các cụm triển khai và nghiệm thu; [Ansible playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_intro.html).
- [Vòng đời LLMOps](../engineering/llmops/llmops-lifecycle.md): cách các công cụ phối hợp để kiểm soát thay đổi và học từ feedback.
- [DevSecOps](../engineering/devsecops/README.md), [hạ tầng](../engineering/infrastucture/README.md), [GitOps/SRE](../engineering/gitops/README.md), [observability](../engineering/observability/README.md), [RAG/LLMOps](../engineering/llmops/README.md): thiết kế và đầu mối từng phần.
- [GitHub Actions](https://docs.github.com/en/actions/get-started/understand-github-actions), [Argo CD](https://argo-cd.readthedocs.io/en/stable/): workflow automation và GitOps CD.
- [Ragas metrics](https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/), [Phoenix](https://arize.com/docs/phoenix/), [MLflow Tracking](https://mlflow.org/docs/latest/tracking/): evaluation, tracing và experiments.
- [Prometheus](https://prometheus.io/docs/introduction/overview/), [Alertmanager](https://prometheus.io/docs/alerting/latest/alertmanager/): metrics và cảnh báo.

Các phân công và thứ tự ưu tiên là đề xuất áp dụng cho nhóm. Tài liệu không cài tool, chạy scan/evaluation/model trả phí, sửa AWS hoặc xác nhận hệ thống cloud đang hoạt động.
