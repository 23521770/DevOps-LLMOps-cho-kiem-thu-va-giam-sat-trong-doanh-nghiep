# Kế hoạch triển khai chung — Nhóm 5, NT548.R11

**Bổ sung yêu cầu 20/10/2026:** ba môi trường dev/staging/production được đưa vào phạm vi bắt buộc. Mốc cũ không tự được đánh dấu hoàn thành. Theo [thiết kế môi trường](../architecture/environments.md), triển khai một foundation dùng chung và ba app env; đọc E1–E7/ENV-01–ENV-12 để giao việc và nghiệm thu.

Ngày soạn: 16/10/2026. Trạng thái: **bản đề xuất để nhóm cùng rà soát**.

Đọc [hướng dẫn làm đồ án DevOps có ý nghĩa](devops-project-guide.md) để hiểu mỗi đầu việc dưới đây cần đóng góp gì cho flow chung, cách đo và bộ demo. Tài liệu đó bổ sung góc nhìn đánh giá, không thay ngưỡng/policy hoặc deadline trong kế hoạch này.

Kiến trúc tổng thể và hợp đồng chi tiết: [architecture.md](../architecture/overview.md). Phần kiến trúc ngắn bên dưới được đối chiếu với bản này; lịch công việc vẫn cần nhóm xác nhận năng lực và tiến độ thực tế.

Định hướng đã chốt lại ngày 20/10/2026: AWS + Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker) + Argo CD; bỏ EKS, giữ năm vai trò cũ và nộp đầu tháng 12/2026. Người dùng xác nhận **Free account plan và $200 credit theo thông tin ngày 16/10; chưa kiểm tra Billing hiện tại**. Đọc [audit hiện trạng](../evidence/reports/project-audit-2026-10-16.md) và [ràng buộc AWS](../architecture/aws-account-constraints.md) trước khi giao việc cloud. Các lựa chọn bổ sung vẫn là đề xuất; ngày nộp chính xác, ngày hết hạn plan và phân bổ chi phí cần chốt.

## 1. Việc cần làm trước tiên

Trong buổi họp kế tiếp, nhóm cần chốt một kiến trúc có thể triển khai, các giao diện bàn giao và bản demo tối thiểu. Sau đó giao việc tuần này theo những giao diện đó. Kiến trúc và phân việc phải được xử lý cùng nhau.

Mỗi tuần phải có một kết quả cả nhóm chạy cùng nhau. Ví dụ: tuần này một câu hỏi đi qua API và có trace; tuần sau cùng luồng đó chạy trên Kubernetes/EC2. Việc viết xong tài liệu hoặc cài được một công cụ chỉ là một phần của kết quả.

Giữ GĐ1–GĐ9 để đối chiếu bảng cũ. GĐ1–GĐ2 là phần cần kiểm kê và bù thiếu, không tự đánh dấu hoàn thành theo ngày. Dùng 29/11 làm tổng duyệt nội bộ; chừa thời gian đến ngày nộp đầu tháng 12 để sửa và đóng gói.

## 2. Đề tài đăng ký và vị trí của nhóm

Nguồn: `C:\Users\MSi\Downloads\NT548.R11_DangKyDoAn.xlsx`, sheet `NT548.R11 - LT`. Sheet thực hành không có đăng ký đề tài.

| Nhóm | Trọng tâm theo bản đăng ký | Ô nguồn |
|---|---|---|
| 1 | DevSecOps, GitOps nhiều môi trường và observability cho Web 3-tier trên Kubernetes/Azure | E11 |
| 2 | Bảo mật chuỗi cung ứng image: SBOM, ký image, admission policy | E15 |
| 3 | DevSecOps cho microservices trên EKS, Terraform, Argo CD, monitoring | E19 |
| 4 | Canary/Blue-Green, Argo Rollouts và rollback theo metrics | E23 |
| **5** | **Tự động đánh giá, kiểm thử, triển khai và giám sát RAG doanh nghiệp** | **E27** |
| 6 | Nền tảng học DevOps 3-tier trên EKS/RDS | E32 |
| 7 | DevSecOps cho Zomato clone | E37 |
| 8 | GitOps, observability và AI Agent phân tích sự cố trên GKE | E41 |
| 9 | DevSecOps trên EKS, AI hỗ trợ phân tích cảnh báo bảo mật | E46 |
| 10 | DevSecOps/LLMOps triển khai GenAI an toàn trên Kubernetes | E49 |
| 11 | DevOps BlogApp, Kubernetes tự quản lý trên AWS, nhiều môi trường | E52 |
| 12 | GitOps nhiều môi trường, Istio, distributed observability trên EKS | E55 |
| 13 | CI/CD DevSecOps trên ECS Fargate, AWS CodePipeline/CodeBuild, X-Ray | E58 |

Nhóm 10 gần nhóm 5 nhất về tên đề tài. Tuy nhiên ô E49 chỉ có tên, chưa đủ nội dung để kết luận họ sẽ triển khai hay thực nghiệm gì.

Điểm nhóm 5 cần chứng minh: **một thay đổi prompt/retriever có thể làm chất lượng RAG giảm; evaluator đo được; gate chặn bản đó; phiên bản đạt yêu cầu được triển khai; trace, metrics và chi phí giúp giải thích kết quả**. Kubernetes, Argo CD và dashboard là các phần hỗ trợ cho chu trình này.

Đăng ký yêu cầu bài toán tài liệu doanh nghiệp; prototype hiện dùng corpus pháp luật/đấu thầu. Đề xuất giữ dữ liệu hiện có và xác định rõ bối cảnh “trợ lý tra cứu tài liệu mua sắm/đấu thầu cho doanh nghiệp”. Nếu nhóm chọn SOP/chính sách nội bộ giả lập thì phải sửa KB và dataset cùng nhau. Chỉ chọn một bối cảnh cho demo chính. Dữ liệu công khai/mô phỏng cần được mô tả đúng nguồn, không gọi là tài liệu nội bộ thật.

## 3. Hiện trạng kiểm tra từ repository

Phạm vi kiểm tra: source tại commit `f1757ae`, bảng phân công được gửi và Excel đăng ký. Không đăng nhập AWS, không gọi model trả phí, không kiểm tra cluster từ xa.

| Phần | Bằng chứng hiện có | Khoảng trống cần đưa vào kế hoạch |
|---|---|---|
| RAG | Có các module chunking, embedding BKAI, Qdrant, generator, pipeline và CLI trong `llmops-model-eval-db-design/rag_prototype/` | Chưa tìm thấy HTTP API; query còn yêu cầu ingest trước trong cùng pipeline; cần luồng serving mở KB đã nạp |
| CI | `.github/workflows/ci.yml` cài pytest rồi chạy `python -m pytest` | Chưa cài package ứng dụng; cần nối đúng bộ test của prototype và thống nhất Python/dependencies |
| Test gate | `tests/test_quality_gate.py` import `ci.quality_gate` | Không có `ci/quality_gate.py` tại main đang kiểm tra. Cần khôi phục/cài đặt gate hoặc điều chỉnh test cùng code, không xóa test để có CI xanh |
| Evaluation/security/deploy | Có ba workflow tương ứng | Nội dung thực thi hiện là `echo` placeholder, chưa phải các chức năng đang hoạt động |
| Docker | Có `deployment/docker-compose.yml`; prototype có compose cho Qdrant | Compose gốc tham chiếu `deployment/Dockerfile` nhưng file đó chưa có |
| IaC/GitOps | Tài liệu có hướng Terraform/ECR/Argo CD | Chưa thấy Terraform hoặc manifest Kubernetes/Argo CD trong main; hạ tầng ngoài repo chưa được xác minh |
| SRE | Có tài liệu architecture, health-check, reliability strategy | Đây là thiết kế. Chưa tìm thấy health API, exporter hay alert rules triển khai trong source |
| Observability | Có kế hoạch Phoenix/Prometheus/Grafana | Chưa tìm thấy instrumentation Phoenix/OpenTelemetry/Prometheus trong mã Python đã kiểm tra |
| Tài liệu chung | Các mảng đã có thiết kế và có báo cáo lệch contract ngày 11/10 | Cần thống nhất runtime, đường dẫn, API, evaluation policy và thứ tự tích hợp |

Trong lần rà soát này, thử thu thập test bằng runtime Python đi kèm công cụ bị dừng vì môi trường không có `pytest`. Vì vậy bảng trên là kết quả kiểm tra source, không phải kết quả chạy test hay xác nhận GitHub Actions đỏ/xanh. Báo cáo review cũ có kết quả chạy riêng, không được dùng làm kết quả kiểm tra của ngày 16/10.

Python cũng đang lệch: CI chọn 3.12; requirements prototype ghi đã kiểm tra trên 3.11. Phú và Vân cần chạy thử để chọn một phiên bản chung; chưa có căn cứ để khẳng định 3.12 không tương thích.

## 4. Kiến trúc triển khai đề xuất

### 4.1. Hai luồng chính

```mermaid
flowchart LR
  U[Người dùng / demo client] --> API[RAG API trên Kubernetes/EC2]
  DATA[Corpus có phiên bản] --> ING[Ingestion chạy riêng]
  ING --> Q[(Qdrant + persistent volume)]
  API --> Q
  API --> LLM[AWS Bedrock]
  API --> PH[Phoenix: trace truy vấn]
  API --> PM[Prometheus: metrics]
  PM --> GF[Grafana + alerting]
```

```mermaid
flowchart LR
  PR[PR code/prompt] --> CI[Unit test + security + build]
  CI --> C[Image candidate trên ECR theo digest]
  C --> EV[Evaluation đúng digest và dataset có phiên bản]
  EV --> G{Quality gate}
  G -- FAIL / ERROR --> STOP[Giữ phiên bản đang chạy]
  G -- PASS --> REL[Release descriptor và evidence]
  REL --> M[PR cập nhật manifest GitOps theo digest]
  M --> AR[Argo CD sync Kubernetes/EC2]
  AR --> SM[Health + smoke test + quan sát]
```

Luồng candidate được làm rõ trong tài liệu kiến trúc: build/test/scan image, push ECR candidate theo digest, đánh giá chính digest đó rồi mới cho cập nhật manifest. Registry có thể chứa candidate chưa đạt gate; quyền phục vụ được kiểm soát ở promotion GitOps. Không rebuild nội dung khác sau gate. Ngày 01/11 phải chứng minh được quan hệ commit → cấu hình/KB → dataset/evaluator → report → image digest → deployment.

Argo CD theo dõi manifest trong Git. CI cập nhật manifest sau gate; CI không trực tiếp thay phiên bản ứng dụng bằng `kubectl set image`. Khi auto-sync bật, rollback ứng dụng nên được thực hiện bằng thay đổi Git về digest tốt đã biết, rồi sync và kiểm tra lại. [Tài liệu Argo CD](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/).

### 4.2. Quyết định và người chịu trách nhiệm

| Quyết định | Nội dung | Trạng thái / người xử lý |
|---|---|---|
| Cloud, compute, CD | AWS + ba EC2 tự dựng Kubernetes + Argo CD | Đã chốt thay EKS ngày 20/10/2026 |
| Thành viên/vai trò | Giữ Lân, Vân, Phú, Kiệt, Phúc như bảng cũ | Giữ nguyên phân công chuyên môn |
| API framework | FastAPI bọc lại pipeline hiện có, `/ask` không streaming cho demo đầu | Đề xuất; Phú + Phúc chốt trước 18/10 |
| Python | Một phiên bản chạy được local, CI, Docker | Phú + Vân xác minh trước 18/10 |
| RAG | Giữ BKAI + Qdrant + Bedrock làm baseline đầu để tận dụng prototype | Đề xuất; Phú kiểm tra quyền model, vùng và độ phủ KB |
| Kubernetes tự quản lý | Ba EC2 tổng cộng: 1 control plane + 2 worker; không có HA control plane | Đã chốt baseline; kubeadm/containerd, version, CNI và sizing tiếp tục review |
| Môi trường | Bắt buộc dev, staging, production; đề xuất một cluster/ba EC2, ba namespaces `rag-dev`, `rag-staging`, `rag-production` | Người dùng xác nhận giảng viên chưa quy định cách tách. Nhóm review phương án app/data/config/quyền riêng, cùng digest qua gate/approval; [thiết kế chi tiết](../architecture/environments.md) |
| Registry | ECR; tag gắn commit; manifest triển khai dùng digest | Vân + Lân + Phúc chốt trước 25/10 |
| Repo GitOps | Giữ cùng repo, thư mục riêng `gitops/`, Argo chỉ theo dõi manifest | Đề xuất để giảm phối hợp nhiều repo; Vân + Phúc chốt trước 18/10 |
| Terraform | `infra/` quản lý tài nguyên AWS; GitOps quản lý workload Kubernetes | Lân + Phúc thống nhất ranh giới, tránh hai công cụ cùng sở hữu một resource |
| Stateful data | Qdrant có PVC/EBS; ingestion là lệnh/job riêng; có KB/snapshot ID | Lân + Phú + Phúc thiết kế trước 25/10 |
| Observability | Phoenix cho trace RAG; Prometheus/Grafana cho metrics và cảnh báo | Kiệt sở hữu cấu hình; Phú hỗ trợ gắn instrumentation vào pipeline |
| MLflow | Dùng cho bảng run/so sánh thực nghiệm từ GĐ6 | Phú quản lý experiment; Kiệt hỗ trợ triển khai và lưu trữ |
| Ngân sách | Điền trần cloud cho toàn kỳ, trần mỗi eval run và người theo dõi | Chưa có số; Lân + Kiệt + cả nhóm chốt trước khi tạo tài nguyên |

Lân cần bàn giao VPC/subnets/routes/SG, ba EC2, bootstrap Kubernetes, runtime/CNI/DNS, PKI/RBAC, cơ chế pull ECR, identity AWS và storage. Thử etcd backup/restore riêng với Qdrant backup/restore. EBS CSI là ứng viên cho storage, phải tích hợp phù hợp Kubernetes tự quản lý và IAM/topology; không dùng EKS add-on API. Xem [baseline ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md).

GitHub Actions dùng OIDC để lấy quyền AWS tạm thời, giới hạn trust theo repo/ref hoặc environment phù hợp. Quyền push ECR của CI và quyền gọi Bedrock của Pod/evaluator phải tách theo nhiệm vụ. [GitHub OIDC với AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

Thiết kế mới không tạo EKS; chi phí compute gồm cả control-plane EC2 và hai worker, cộng disk/IP/network/storage/model. Với **$200 credit**, Lân và Kiệt dự toán theo số giờ từng máy, kiểm tra expiry và cách backup/restore; chưa chọn instance size hoặc cam kết chạy 24/7 tới ngày nộp.

**Điều kiện áp dụng lịch cloud bên dưới:** kiểm kê tài nguyên AWS đang có trước khi tạo ba EC2; ghi riêng EKS cũ nếu còn tồn tại, không tự xóa; xác minh từng dịch vụ/model theo Free plan và dự toán. Phoenix/Prometheus/Grafana, MLflow/backend, ALB/NAT/log collection được đưa vào theo tài nguyên và nhu cầu đã đo. Có thể nghiệm thu từng phần qua port-forward trong đợt lab; ghi rõ phần chưa có thay vì đánh dấu cả stack hoàn thành theo ngày.

## 5. Hợp đồng bàn giao cần chốt trước 18/10

Đây là các giao diện chung để mọi người có thể làm song song. Khi nhóm đã thống nhất, cập nhật phần tương ứng trong tài liệu chuyên môn cũ; không duy trì hai đặc tả mâu thuẫn.

| Giao diện | Nội dung tối thiểu cần ghi/chạy được | Chủ trì → người nhận |
|---|---|---|
| Khởi động ứng dụng | Một lệnh cài; một lệnh chạy; port 8000; biến môi trường trong `.env.example`; Python thống nhất | Phú → Lân, Vân, Phúc |
| Ingestion/serving | Nạp KB riêng; query dùng collection/snapshot đã có; restart API không tự nạp lại toàn corpus | Phú → Lân, Phúc |
| `POST /ask` | Input `question`; output `status`, `answer`, `citations`, `request_id`, `trace_id`, `latency_ms`, token usage và phiên bản RAG | Phú → Kiệt, Phúc, Vân |
| Kết quả query | Phân biệt `ANSWERED`, `INSUFFICIENT_EVIDENCE`, `ERROR`; thiếu bằng chứng khác lỗi provider; lỗi thực thi không báo thành công | Phú + Phúc → evaluator, monitoring |
| Health | `/health/live`: tiến trình còn hoạt động; `/health/ready`: khởi tạo cục bộ xong; `/health/deps`: chẩn đoán dependency có timeout | Phúc + Phú → Lân, Kiệt |
| Metrics | Request count theo outcome; duration histogram; token counters; version labels; không dùng request ID/prompt làm metric label | Kiệt + Phú → Phúc |
| Tracing | Một request nối được các bước retrieval/generation; `trace_id` phải trỏ tới trace thật | Kiệt + Phú → Phúc, evaluator |
| Image | Build context, Dockerfile, start command, health path, CPU/RAM đo thử, tag/digest | Lân + Phú → Vân, Phúc |
| Evaluation | Lệnh CLI; exit code; schema JSON; dataset manifest; ID và reference; cách gọi judge và giới hạn chi phí | Phú → Vân |
| Release | Chỉ mở/cập nhật PR GitOps khi test/security/evaluation đạt; manifest trỏ đúng digest | Vân → Phúc |

`/health/live` không gọi Bedrock hoặc Qdrant cho mỗi probe. Hỏng dependency dùng lỗi query, metrics và `/health/deps` để quan sát, tránh restart đồng loạt API vì sự cố bên ngoài. Đây là hướng đang có trong thiết kế SRE, cần chuyển thành code/test.

Đầu ra evaluation đề xuất chứa: `status`, `commit_sha`, `image_digest`, `dataset_sha256`, `kb_snapshot_id`, `runtime_configuration_id`, `evaluator_id`, danh sách từng case và tổng chi phí; schema đầy đủ theo tài liệu kiến trúc. Với evaluation dùng để phát hành thật, digest là bắt buộc. `evaluator_id` phải bao gồm cấu hình judge/rubric/version để so candidate với baseline công bằng.

Chính sách chất lượng đề xuất để nhóm hiệu chỉnh sau baseline 25/10:

- Pilot 20 câu có đáp án/căn cứ để kiểm tra evaluator; mục tiêu gate 50 câu có căn cứ vào 01/11 và bộ 100 câu ổn định vào 15/11. Chỉ dùng case khi KB thực sự chứa nguồn tham chiếu.
- Có thêm ít nhất 10 ca hành vi: ngoài phạm vi, thiếu căn cứ, input không hợp lệ và lỗi dependency. Chấm theo hành vi mong đợi, không ép câu từ chối có cùng bốn metric như câu answerable.
- Ngưỡng ban đầu để thảo luận: Faithfulness 0,85; Answer Relevance 0,80; Context Precision/Recall 0,75; mức giảm mean tối đa so baseline 0,02. Đây chưa phải kết quả đo hay ngưỡng đã được nhóm duyệt.
- Ngưỡng latency và budget/run phải được chốt bằng baseline và ngân sách trước khi bật gate. Tài liệu cũ có cả 5 giây trong gate và 15 giây trong SRE; cần ghi rõ mỗi số đo gì, cùng phạm vi request nào.
- Candidate/baseline phải dùng cùng bộ case được version hóa và evaluator tương thích. Không tự rút bớt câu khi hết tiền rồi kết luận PASS cho bộ lớn.
- Thiếu baseline/policy, mock ngoài bài test, report lỗi, thiếu case bắt buộc hoặc vượt budget đều phải chặn release. Unit test bằng fixture chứng minh logic gate; chất lượng RAG cần kết quả model/dataset thật.

## 6. Giữ năm vai trò, làm rõ phần sở hữu

| Thành viên | Chịu trách nhiệm chính | Đầu ra người khác cần |
|---|---|---|
| Lân — Trần Nguyễn Lân | Terraform, AWS/EC2/Kubernetes tự quản lý, ECR/IAM/storage, Docker, backup hạ tầng | Cluster truy cập được; image chạy được; storage bền vững; hướng dẫn dựng lại |
| Vân — Đỗ Ngọc Tường Vân | GitHub Actions, test/security checks, nối evaluation/gate, release pipeline | Workflow chạy code thật, artifact/report, chỉ promote khi đạt |
| Phú — Trần Gia Phú | KB, pipeline/API `/ask`, dataset, RAGAS/judge, baseline/thực nghiệm | RAG có API ổn định; evaluator có CLI/report; cấu hình có phiên bản |
| Kiệt — Dương Gia Kiệt | Phoenix, instrumentation, Prometheus/Grafana, token/cost tracking | Trace tìm được theo ID; metrics có dữ liệu; dashboard/alert datasource đúng |
| Phúc — Phan Đình Phúc | Health API phối hợp Phú, manifest/GitOps/Argo CD, SLI/SLO, rollback/recovery | Probe đúng nghĩa; rollout/rollback có xác nhận; test lỗi và runbook |

Reviewer ưu tiên: Phú ↔ Vân cho evaluation/gate; Lân ↔ Phúc cho Kubernetes/GitOps; Kiệt ↔ Phúc cho metric/alert/SLO. Với instrumentation và API cần Phú review để tránh thay đổi hành vi pipeline ngoài ý muốn.

Một issue chỉ có một người chịu trách nhiệm hoàn thành. Người hỗ trợ và reviewer được ghi riêng. Phúc có thể tổng hợp kế hoạch trong buổi họp đầu; nhóm xác nhận người điều phối chung, không mặc định giao thêm toàn bộ việc tích hợp cho SRE.

## 7. Lịch tuần từ hiện tại đến lúc nộp

Cập nhật platform ngày 20/10: giữ các mốc lịch để đối chiếu, không đánh dấu GĐ3 hoàn tất theo ngày. Lân/Phúc cần bù bootstrap, identity và etcd recovery của cluster tự quản lý; nếu chưa đạt mốc, ghi blocker/owner/hạn bù. Bỏ managed node group và EKS Pod Identity khỏi checklist triển khai.

### GĐ3 — 16–18/10: chốt giao diện và nối bản chạy local

Đây là đợt bù nền tảng ngắn, chưa phải hạn hoàn thiện toàn bộ monitoring/security như bảng cũ. Hạn 18/10 tập trung vào các đầu nối; phần triển khai đầy đủ tiếp tục trong tuần 19–25/10.

| ID / người | Việc cụ thể | Bàn giao / phụ thuộc | Nghiệm thu |
|---|---|---|---|
| G3-L / Lân | Chốt sơ đồ VPC/EC2/Kubernetes/ECR/storage và dự toán; viết Dockerfile/Compose cho API + Qdrant sau khi Phú chốt start command | Phụ thuộc G3-P; Vân nhận build command, Phúc nhận container contract | Build được image và local có thể gọi API; nếu dependency chưa xong ghi rõ blocker, không ghi Docker done |
| G3-V / Vân | Sửa lệnh cài/test theo package thật; xử lý import gate đang thiếu; đưa bộ mock tests prototype vào CI; chốt Python với Phú | Phú cung cấp dependencies/lệnh tests; bàn giao workflow URL và log | Một PR chạy đúng bộ test; một thay đổi cố tình làm test sai bị CI phát hiện |
| G3-P / Phú | Chốt use case/KB; cung cấp FastAPI adapter `/ask`, start command và mẫu JSON; xác định cách mở snapshot đã nạp | Kiệt/Phúc dùng adapter để gắn trace/health; Lân đóng gói | Có query trả cấu trúc đúng; mock phải hiện rõ; liệt kê phần còn thiếu để chạy BKAI + Bedrock thật |
| G3-K / Kiệt | Gắn trace cho request/retrieval/generation và request counter/duration; chuẩn bị cấu hình Phoenix/Prometheus local | Phụ thuộc G3-P; Phúc nhận metric names/trace lookup | Một request local tìm được trace thật và làm metric thay đổi |
| G3-F / Phúc | Phối hợp thêm live/ready; viết smoke assertions; dựng GitOps skeleton và Argo Application manifest chưa cần cluster | Phú cung cấp app hooks; Lân cung cấp namespace/port; Kiệt cung cấp metrics | Health có test pass/fail cục bộ; smoke kiểm tra status/citation shape; ghi rõ manifest chưa sync nếu chưa có cluster |

**Demo chung 18/10:** khởi động ứng dụng local, gọi một request, kiểm tra health, nhìn thấy trace và kết quả test. Nếu chỉ chạy mock, gọi đúng là demo tích hợp local; không gọi là RAG thật đã đạt chất lượng. Phần không kịp phải có owner và hạn bù trong 19–21/10.

### GĐ4 — 19–25/10: foundation dùng chung và ba môi trường ứng dụng

| Người | Việc / đầu ra | Phụ thuộc và tiêu chí xong |
|---|---|---|
| Lân | Terraform VPC/subnets/IAM/ba EC2/ECR; bootstrap Kubernetes/runtime/CNI; kiểm tra storage và etcd backup; image và tài nguyên CPU/RAM đã đo; đường truy cập demo | G3 API/image; bàn giao cluster và quyền đúng vai trò. Có Terraform plan/apply log và kiểm tra workload/storage |
| Vân | SAST/SCA/secret scan và Trivy image scan thực; build/push candidate ECR với commit/digest | Dockerfile của Lân; scan fixture không chứa secret thật; vi phạm policy phải làm job fail |
| Phú | Chạy BKAI + Bedrock thật với KB có phạm vi rõ; tách ingestion/serving; pilot evaluator 20 câu và 10 ca hành vi | Quyền model/IAM của Lân; có report từng case và bản baseline ban đầu để hiệu chỉnh ngưỡng |
| Kiệt | Triển khai Phoenix/Prometheus/Grafana; dashboard request, error, duration, CPU/RAM | API metrics/trace từ G3; request trên Kubernetes/EC2 xuất hiện trên dashboard, không chỉ dữ liệu mẫu |
| Phúc | Bootstrap Argo CD; ba Applications/AppProjects và namespace policies; dev/staging/production có Deployment/Service/data/binding riêng; chốt SLI theo env với Kiệt | Cluster Lân và image Vân; Argo Synced/Healthy kèm query thật, không lấy trạng thái Pod làm đủ |

**Demo 25/10 — mục tiêu cập nhật:** ba môi trường có app/data/config riêng và query/version phân biệt; kiểm tra deny cross-env. Staging trả câu có căn cứ/từ chối ngoài KB; trace/metrics có nhãn env. Nếu chưa đủ ba môi trường, ghi owner và hạn bù 26–28/10, không đánh dấu hoàn thành yêu cầu bằng namespace trống. Argo CD được đưa lên sớm hơn lịch cũ để có một lần tích hợp trước GĐ5.

### GĐ5 — 26/10–01/11: nối evaluator, quality gate và GitOps

| Người | Việc / đầu ra | Phụ thuộc và tiêu chí xong |
|---|---|---|
| Lân | Hoàn thiện OIDC/IAM cho CI/evaluator/Pod; lưu dataset/report/backup theo lựa chọn chung; chứng minh Qdrant không mất dữ liệu khi thay Pod | Phối hợp Vân/Phú; publish/invoke bằng role đúng phạm vi, restore có thử nghiệm nhỏ |
| Vân | Workflow candidate→dev sau test/security; evaluator thật/gate→PR staging; staging acceptance→PR production có reviewer độc lập; FAIL/ERROR không đổi staging/production | Nhận CLI/report/policy từ Phú; chứng minh được cả đường PASS và đường bị chặn |
| Phú | Bộ gate 50 câu có căn cứ, baseline cố định, schema thống nhất, giới hạn budget/retry, report quality/latency/usage từng case | KB và evaluator từ GĐ4; policy được cả nhóm chốt; không lấy output mock làm baseline |
| Kiệt | Bổ sung retrieval/generation latency, token usage, cost estimate có nguồn đơn giá; version tags trên trace/dashboard | Usage từ Phú; tách runtime token/cost với judge/evaluation; dữ liệu thiếu phải hiển thị thiếu |
| Phúc | PR manifest theo digest; sync/smoke sau release; rollback bằng Git về digest cũ; runbook ngắn | Vân chỉ promote bản PASS; rollback phải xác minh API/query/phiên bản, không chỉ Argo status |

**Demo 01/11:** cùng digest đi qua dev → staging → production bằng hai bước promotion; production chỉ nhận bản đã qua staging và review. Candidate xấu ở dev bị chặn trước staging/production; hai môi trường này vẫn giữ bản tốt. Lưu ENV-01–ENV-09, kể cả deny-data/RBAC/network và approval enforcement. Thử nghiệm gate logic bằng fixture ghi riêng với thực nghiệm regression RAG thật. Đây là mốc tích hợp quan trọng nhất.

### GĐ6 — 02–08/11: thực nghiệm và khả năng phục hồi

| Người | Việc / đầu ra | Phụ thuộc và tiêu chí xong |
|---|---|---|
| Lân | Review quyền/network/resources; thử backup/restore Qdrant; bảng chi phí hạ tầng và lịch chạy | Kiệt cung cấp usage; restore xong phải query được cùng KB/snapshot |
| Vân | Tối ưu pipeline, cache phù hợp, lưu provenance report/image; kiểm tra scan fail, evaluator error, vượt budget đều chặn promotion | Contract GĐ5 ổn định; không bỏ checks để rút ngắn thời gian |
| Phú | Version prompt/retriever; đưa runs vào MLflow; so baseline với ít nhất hai biến thể, mỗi thử nghiệm thay một yếu tố chính | Giữ dataset/evaluator/KB theo thiết kế thực nghiệm; có chất lượng–latency–cost từng cấu hình |
| Kiệt | Dashboard token/cost; đối chiếu usage với report/provider; alert về error/latency/data-source mất tín hiệu | Phú tách judge/runtime; không gọi chi phí token là tổng hóa đơn AWS |
| Phúc | Ba test lỗi giới hạn `rag-staging`: thay API Pod, gián đoạn DB staging, model timeout kiểm soát; theo dõi production đồng thời, ghi stop/cleanup. Node/CNI/etcd drills là lịch bảo trì cluster riêng | Lân/Phú hỗ trợ inject lỗi; phải khôi phục trạng thái tốt và lưu timeline |

**Demo 08/11:** lỗi xuất hiện trên metrics/trace, alert được gửi, hệ thống phục hồi và query hoạt động lại. Thay Pod chứng minh phục hồi tiến trình; không đồng nghĩa tự sửa lỗi dữ liệu hoặc trả lời đúng.

### GĐ7 — 09–15/11: benchmark cuối và xác minh lại các cam kết

| Người | Việc / đầu ra | Phụ thuộc và tiêu chí xong |
|---|---|---|
| Lân | Kiểm tra tái tạo hạ tầng bằng cấu hình đã version hóa; ghi version/add-ons/storage/chi phí thực | Thực hiện trong phạm vi lab có kế hoạch giữ dữ liệu; không phá cluster chung giữa lúc người khác chạy benchmark |
| Vân | Ổn định pipeline, báo cáo bảo mật, artifact retention và branch checks | Có ít nhất một release hợp lệ và các ví dụ bị chặn; liên kết đúng workflow run |
| Phú | Bộ 100 câu ổn định nếu đủ căn cứ trong KB; benchmark cuối cấu hình đã chốt; phân tích lỗi tiêu biểu | Mọi thay đổi dataset phải có version và chạy lại baseline tương ứng; ghi cỡ mẫu thực nếu chưa đủ 100 |
| Kiệt | Dashboard hoàn thiện; xuất số liệu benchmark vận hành và chi phí theo cùng khoảng chạy | Thống nhất cửa sổ đo và version với Phú; số trên dashboard đối chiếu được với run |
| Phúc | Chạy lại recovery/rollback; báo cáo SLI và khoảng đo thực; ghi rõ những SLO chưa đủ thời gian đánh giá | Phối hợp Kiệt; không suy từ demo ngắn ra đạt SLO 28 ngày |

**Demo 15/11:** trình bày được bảng so sánh cấu hình, nguyên nhân chọn bản cuối và bằng chứng triển khai/phục hồi của chính phiên bản đó.

### GĐ8 — 16–22/11: đóng gói bản ứng viên nộp

| Người | Việc / đầu ra | Tiêu chí xong |
|---|---|---|
| Lân | Hướng dẫn Terraform/Docker/Kubernetes trên EC2, bản vẽ triển khai, backup và chi phí | Người khác đọc và thực hiện được theo điều kiện tài khoản/quyền đã ghi |
| Vân | Hướng dẫn CI/CD, policy, đường dẫn artifacts, phần báo cáo security | Một người khác tìm được report và giải thích vì sao release PASS/FAIL |
| Phú | Hướng dẫn RAG/evaluation; dataset manifest; kết quả thực nghiệm và giới hạn | Người khác chạy được query/evaluation theo tài liệu; thiếu quyền model được ghi cụ thể |
| Kiệt | Hướng dẫn trace/dashboard/alert, báo cáo metrics và cost | Cùng một request/run truy ngược được số liệu cần trình bày |
| Phúc | Runbook rollout/rollback/recovery; kịch bản demo tích hợp; phần SRE/chaos | Cả nhóm diễn tập một lần, ghi các bước còn lỗi và giao người sửa |

**Mốc 22/11:** đóng phạm vi chức năng của bản nộp. Tập trung sửa lỗi, tái lập và minh chứng từ thời điểm này.

### GĐ9 — 23–29/11: tổng duyệt

| Người | Trách nhiệm tổng duyệt | Tiêu chí xong |
|---|---|---|
| Lân | Chuẩn bị hạ tầng, quyền truy cập, kiểm tra dữ liệu và phương án khôi phục | Demo bắt đầu được từ điều kiện đã ghi; biết chi phí duy trì đến ngày nộp |
| Vân | Điều khiển phần PR/CI/security/gate; lưu URL run và artifacts | Có cả PASS và blocked-release để trình bày |
| Phú | Điều khiển câu hỏi/KB/evaluation và giải thích benchmark | Câu hỏi và reference đã kiểm tra; không dựa vào một câu may mắn |
| Kiệt | Điều khiển trace/dashboard/cost và alert | Tìm đúng request/version đang demo |
| Phúc | Điều khiển Argo/rollback/recovery và tổng hợp checklist | Phiên bản cũ/mới rõ ràng; kết thúc demo ở trạng thái hoạt động |

Ngày 29/11: tổng duyệt trọn luồng, lưu video và bộ report dự phòng có ghi ngày/phiên bản. Đầu tháng 12: dành thời gian sửa lỗi cuối, rà báo cáo/slides và nộp theo ngày giảng viên chốt; hiện chưa có ngày cụ thể để điền.

## 8. Cách giao việc để tuần nào cũng rõ

Dùng GitHub Issues hoặc công cụ nhóm đang có. Một bảng gồm: `Todo`, `Doing`, `Blocked`, `Review`, `Done`. Mỗi người ưu tiên một việc chính đang làm; khi bị chặn phải ghi đầu vào còn thiếu và người cung cấp.

Một issue cần đủ các trường:

```text
ID / tiêu đề:
Người chịu trách nhiệm:
Reviewer / người nhận bàn giao:
Hạn tích hợp:
Đầu vào còn phụ thuộc:
Phạm vi phải làm:
Đầu ra: file/code/image/report cụ thể
Nghiệm thu: lệnh/kịch bản + kết quả mong đợi
Minh chứng: PR, workflow run, report, ảnh/trace
```

Ví dụ đầu việc của Phúc tuần này:

```text
ID: G3-F — Health endpoints cho API RAG
Owner: Phúc. Reviewer: Phú. Người nhận: Lân, Kiệt.
Hạn: 18/10, trước buổi demo chung.
Phụ thuộc: Phú bàn giao FastAPI app và trạng thái khởi tạo.
Làm: /health/live, /health/ready; test trạng thái chưa sẵn sàng.
Đầu ra: route module, test và ví dụ gọi trong hướng dẫn chạy.
Nghiệm thu:
- live trả 200 khi process hoạt động.
- ready trả 503 lúc chưa khởi tạo và 200 khi khởi tạo xong.
- không gọi Bedrock/Qdrant cho mỗi liveness probe.
- smoke test query tách riêng với probe.
Minh chứng: PR, log test, kết quả gọi endpoint.
```

Nhịp phối hợp đề xuất: đầu tuần chốt demo/issue trong 30 phút; giữa tuần kiểm tra tích hợp 15–20 phút; cuối tuần demo chung khoảng 30–45 phút. Mỗi ngày cập nhật ngắn “xong gì, tiếp theo gì, đang chờ ai”. Đầu vào cần cho người khác phải bàn giao trước hạn cuối, không đợi đến ngày demo mới push code.

`Done` khi đầu ra đã được review, có kiểm tra và người nhận sử dụng được. Với việc tích hợp, cần thêm một lần chạy trên môi trường chung. Checkbox của bảng cũ không thay thế các bằng chứng này.

## 9. Bảy kịch bản nghiệm thu cuối kỳ

1. Một người dùng hỏi trong phạm vi KB; API trả lời kèm căn cứ; trace thể hiện retrieval và generation.
2. Một câu ngoài phạm vi/thiếu căn cứ được xử lý đúng policy; không đánh đồng từ chối hợp lệ với lỗi hạ tầng.
3. Phiên bản tốt chạy test/security/evaluation thật và được triển khai qua manifest + Argo CD.
4. Phiên bản suy giảm prompt/retriever bị gate chặn; phiên bản đang phục vụ không bị promote sang bản xấu. Fixture gate và thực nghiệm RAG thật được trình bày riêng.
5. Dashboard hiển thị request/error/latency/token/cost, gắn được với phiên bản và thời gian chạy.
6. Test lỗi có kiểm soát tạo tín hiệu/alert; khôi phục xong query hoạt động, Qdrant còn dữ liệu cần thiết.
7. Rollback qua Git về digest tốt đã biết; health, query và phiên bản được xác minh sau rollback.

## 10. Agenda buổi họp chốt kế hoạch đầu tiên

| Thời lượng | Nội dung | Kết quả phải có |
|---|---|---|
| 10 phút | Mỗi bạn demo phần đã có, nêu phần chỉ mới thiết kế | Bảng hiện trạng được các owner xác nhận |
| 15 phút | Chốt use case, KB, Python, API/start command và kiến trúc AWS/EC2/Kubernetes/Argo | Quyết định có người chịu trách nhiệm; câu còn mở có hạn giải quyết |
| 15 phút | Chốt các hợp đồng ở mục 5 và danh sách việc GĐ3 | Mỗi người biết mình giao gì, cho ai và cần nhận gì |
| 10 phút | Chốt ngân sách cloud/eval, lịch dùng staging và người điều phối | Con số/cách theo dõi thực tế, không để trống rồi tạo tài nguyên |
| 10 phút | Chốt kịch bản demo 18/10 và hạn bàn giao giữa tuần | Năm issue chính cùng giờ tích hợp chung |

Sau buổi họp, cập nhật bản này thành kế hoạch đã thống nhất với tên người rà soát và ngày. Các tài liệu SRE/RAG/CI-CD cũ tiếp tục giữ chi tiết chuyên môn, nhưng cần được sửa theo các quyết định chung đã chốt. Không cần viết lại toàn bộ kiến trúc trước khi bắt đầu tích hợp.
