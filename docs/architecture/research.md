# Ghi chép nghiên cứu và rà soát kiến trúc

**Bổ sung nghiên cứu 20/10 — ba môi trường:** [environments.md](environments.md) tổng hợp quyết định shared cluster, namespace/RBAC/NetworkPolicy/quota, AppProjects, promotion và Terraform state với nguồn Kubernetes/Argo/HashiCorp/GitHub chính thức. Các ghi chép ngày 16/10 bên dưới là cơ sở nghiên cứu theo thời điểm; baseline môi trường hiện hành đọc tài liệu mới.

Ngày đối chiếu: 16/10/2026. Áp dụng cho [kiến trúc tổng thể](overview.md); v0.2 bổ sung [audit repo](../archive/reports/rag-review-history.md#repository-16-10) và [ràng buộc AWS Free plan/$200](aws-account-constraints.md). Các lựa chọn dịch vụ bên dưới cần đọc cùng profile lab, không phải danh sách dịch vụ đã được tài khoản cấp quyền.

> **Cập nhật 20/10/2026:** các nguồn EKS trong bản nghiên cứu gốc giữ để đối chiếu, không còn là hướng dẫn cấu hình hiện hành. Baseline hiện tại và các ràng buộc cloud integration được ghi ở [Kubernetes trên ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md).

## 1. Phạm vi và cách phân biệt bằng chứng

Đầu vào gồm sơ đồ bảy khối gửi trong cuộc trao đổi, source local tại `f1757ae`, thiết kế CI/CD/SRE/RAG và kế hoạch nhóm. Hướng AWS/EKS/Argo CD thuộc nghiên cứu ban đầu; ngày 20/10/2026 người dùng chốt thay EKS bằng ba EC2 tự dựng Kubernetes. Các tài liệu bên ngoài dưới đây là nguồn chính thức của tổ chức/công cụ; không dùng bài tổng hợp bên thứ ba làm căn cứ cho đặc tính kỹ thuật.

Có ba mức thông tin:

- **Quan sát source:** code/config đang có trong repository, chưa đồng nghĩa đã chạy trong cloud.
- **Đặc tính có nguồn:** hành vi được tài liệu chính thức mô tả, cần xác minh lại với version/account lúc triển khai.
- **Đề xuất cho nhóm:** lựa chọn từ các ràng buộc đồ án, không phải yêu cầu bắt buộc của nhà cung cấp.

Công việc nghiên cứu thực hiện bằng tra cứu web, đọc nguồn chính thức, đối chiếu source và viết kết luận thiết kế. Không tạo cluster, gọi model trả phí hoặc chỉnh cấu hình GitHub/AWS.

## 2. Các câu hỏi nghiên cứu quan trọng

### R1. Evaluation trước khi build image có đủ kiểm soát release không?

Không đủ nếu sau đó image/config khác với đối tượng đã được đánh giá. Đề xuất build một candidate, scan và đưa vào ECR theo digest; evaluator chạy đúng digest với config/KB có version. Gate kiểm tra evidence rồi mới cho cập nhật GitOps. Image đã vào registry có thể vẫn chưa được promote.

Đây là kết luận thiết kế về chuỗi bằng chứng. Argo chỉ theo dõi desired state trong Git; công cụ không tự biết image nào đã đạt RAG evaluation. Tham khảo S12–S15; đặc tả nhóm ở mục 9–11 của tài liệu chính.

### R2. CI chạy bên ngoài VPC có cần mở Qdrant/MLflow ra Internet không?

Đề xuất không làm vậy. Trusted runner dùng Qdrant tạm và cùng corpus/recipe để evaluation; staging kiểm chứng riêng bằng smoke/load tests. Report được đưa vào S3 và import vào MLflow từ Job nội bộ. Như vậy không cần cấp quyền cluster hoặc mở DB private chỉ để nối evaluator đầu tiên.

Trade-off: phải đối soát KB và phân biệt latency runner với latency EKS. Nếu đổi sang dữ liệu nhạy cảm hoặc vượt runner capacity, vị trí chạy evaluator phải được quyết định lại. Đây là lựa chọn của nhóm, không phải giới hạn bắt buộc của EKS/GitHub.

### R3. Phoenix và MLflow có cần cùng nhận mọi trace không?

Hai công cụ có tính năng chồng lấn. Kiến trúc chọn Phoenix làm nơi chính xem trace và MLflow làm nơi chính so experiment; report có version được lưu riêng. Backend PostgreSQL và artifact S3 được mô tả rõ thay vì chỉ đặt hai logo cạnh dashboard.

Tài liệu Phoenix mô tả các thành phần UI/collector/SQL backend; MLflow phân biệt backend metadata với artifact store. Việc dùng chung một PostgreSQL instance với DB/user riêng là tối ưu lab được đề xuất, có điểm lỗi chung, không phải HA. Tham khảo S25–S29.

### R4. Những chữ health, quality và availability có đang bị trộn không?

Kubernetes probe kiểm soát vòng đời/routing instance; Ragas đánh giá những khía cạnh của nội dung; SLI đo trải nghiệm theo population và cửa sổ. Một câu từ chối hợp lệ có thể good về availability nhưng refusal nhầm câu answerable vẫn là lỗi chất lượng.

Vì vậy có tests và report riêng. Không lấy health 200 hoặc trace xuất hiện làm chứng minh answer correctness. Tham khảo S16 và S21–S24, S32–S33.

### R5. Rollback image có đủ quay về bản RAG cũ không?

Không đủ khi corpus/collection/embedding/config đã đổi. Kiến trúc pin toàn bộ tuple release và giữ KB/image/evidence trong cửa sổ rollback. Data-preparation tạo KB mới; API restart không tự re-ingest corpus.

Qdrant collection snapshot không chứa aliases; restore phải xét compatibility và manifest. Argo auto-sync cần desired state trong Git nhất quán với bản muốn phục vụ. Tham khảo S14–S15 và S30.

### R6. EKS và HPA có tự tạo reliability/chi phí hợp lý không?

Không thể kết luận như vậy. Multi-AZ control plane/subnets không làm Qdrant một Pod/EBS tự có HA; HPA cũng không tăng quota model hoặc tự cấp node. Cần capacity tests, storage topology, resource metrics và budget.

Kiến trúc ghi các điểm lỗi của baseline lab và để node/NAT sizing chờ phép đo/ngân sách. EKS còn phí cluster khi worker không chạy. Tham khảo S04, S08–S11, S17–S18.

### R7. Dùng Bedrock nghĩa là dữ liệu chỉ nằm trong VPC/region EKS?

Không. Question/contexts đi đến dịch vụ model theo endpoint/profile và quyền đã cấu hình. Cross-region inference profile có danh sách destination regions; tên prefix không thay việc xác minh routing. Kiến trúc yêu cầu quyết định này trước khi dùng dữ liệu nội bộ thật. Tham khảo S35.

### R8. Các ngưỡng Ragas trong bản cũ có phải chuẩn chung không?

Không có căn cứ coi 0,85/0,80/0,75 là chuẩn bảo đảm chất lượng cho mọi bài toán. Giữ làm số khởi đầu để thử, sau đó hiệu chỉnh bằng dataset, judge calibration và phân tích case. Metric variant/version cần được pin; Response Relevancy dựa cosine có thể có giá trị âm, vì vậy adapter không giả định mọi score thuộc [0,1]. Tham khảo S21–S24.

## 3. Điểm giữ, sửa và hoãn từ sơ đồ gốc

| Giữ | Sửa/bổ sung | Hoãn đến khi có nhu cầu |
|---|---|---|
| Vòng Develop → Evaluate → Deploy → Monitor → Improve | Candidate digest, release descriptor và provenance | Nhiều cloud/registry/vector DB song song |
| GitHub Actions và GitOps | Build/scan image trước khi đánh giá đúng artifact | Redis cache |
| RAGAS và quality gate | Tách answerable/behaviour, lỗi và budget | Queue ingestion và upload platform lớn |
| IaC/Docker/Kubernetes | AWS IAM/network/storage, remote state, secrets | Service mesh và canary phức tạp |
| Phoenix/MLflow/Prometheus/Grafana | Luồng telemetry, PostgreSQL/S3, retention, alert owner | HPA trước khi có capacity test |
| Evaluation dataset và feedback | KB lifecycle, baseline compatibility, rollback dữ liệu | Multi-region/HA đầy đủ cho mọi thành phần |

Không loại một công cụ vì nó “không phải DevOps”; quyết định phụ thuộc nhu cầu và năng lực cần chứng minh. Những mục hoãn có thể được đưa lại khi có yêu cầu hoặc số đo.

## 4. Nguồn chính thức đã đối chiếu

Các URL dưới đây được đọc/đối chiếu trong ngày 16/10/2026. Tên version/API trên trang `stable`/`latest` có thể đổi; cần pin dependency thật trong bước triển khai. Mỗi hàng ghi phạm vi sử dụng, không ngụ ý toàn bộ kiến trúc nhóm được nguồn đó xác nhận.

| ID | Nguồn | Dùng để đối chiếu |
|---|---|---|
| S01 | [DORA — Continuous delivery](https://dora.dev/capabilities/continuous-delivery/) | Vòng phản hồi, continuous testing/delivery |
| S02 | [DORA — Loosely coupled teams](https://dora.dev/capabilities/loosely-coupled-teams/) | Contract, khả năng kiểm thử và bàn giao độc lập |
| S03 | [DORA — Monitoring and observability](https://dora.dev/capabilities/monitoring-and-observability/) | Đo trải nghiệm và điều tra, không chỉ cài công cụ |
| S04 | [EKS — VPC/subnet requirements](https://docs.aws.amazon.com/eks/latest/userguide/network-reqs.html) | Subnets/AZ và network constraints |
| S05 | [EKS — ALB ingress](https://docs.aws.amazon.com/eks/latest/userguide/alb-ingress.html) | Controller/Ingress/ALB, tránh đồng nhất với API Gateway |
| S06 | [EKS — Workload AWS access](https://docs.aws.amazon.com/eks/latest/userguide/service-accounts.html) | Pod Identity và IRSA |
| S07 | [EKS — Pod Identity](https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html) | Agent, association, service account và SDK |
| S08 | [EKS — EBS CSI](https://docs.aws.amazon.com/eks/latest/userguide/ebs-csi.html) | Persistent volumes, driver và IAM |
| S09 | [EKS — Networking cost](https://docs.aws.amazon.com/eks/latest/best-practices/cost-opt-networking.html) | Traffic/topology và chi phí network |
| S10 | [Amazon EKS pricing](https://aws.amazon.com/eks/pricing/) | Phí cluster và tài nguyên chạy workload |
| S11 | [EKS — Cost optimization](https://docs.aws.amazon.com/eks/latest/best-practices/cost-opt.html) | Right sizing, đo resource và expenditure |
| S12 | [GitHub — OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) | Trust, token permissions và AWS role |
| S13 | [GitHub — Secure use](https://docs.github.com/en/actions/reference/security/secure-use) | Untrusted PR, quyền job, action pinning |
| S14 | [Argo CD — Automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) | Desired state, self-heal và rollback semantics |
| S15 | [Argo CD — Sync phases/waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/) | Thứ tự data-preparation/workload/verification |
| S16 | [Kubernetes — Probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/) | Startup/readiness/liveness khác nhau |
| S17 | [Kubernetes — HPA](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/) | Metrics API, resource requests và scaling |
| S18 | [Kubernetes — StatefulSets](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/) | Identity/storage, giới hạn của một StatefulSet |
| S19 | [Terraform — S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3) | Versioning/lockfile; DynamoDB locking deprecated |
| S20 | [Terraform — State backends](https://developer.hashicorp.com/terraform/language/state/backends) | State storage và sensitive data |
| S21 | [Ragas — Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) | Mức độ claim được contexts hỗ trợ |
| S22 | [Ragas — Response Relevancy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/answer_relevance/) | Relevance khác correctness; cosine/score domain |
| S23 | [Ragas — Context Precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/) | Ranking và variant có/không reference |
| S24 | [Ragas — Context Recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/) | Độ phủ reference/evidence |
| S25 | [Phoenix — Self-hosting](https://arize.com/docs/phoenix/self-hosting) | Cách triển khai và pin image |
| S26 | [Phoenix — Architecture](https://arize.com/docs/phoenix/self-hosting/architecture) | SQL storage, collector, UI |
| S27 | [MLflow — Backend store](https://mlflow.org/docs/latest/self-hosting/architecture/backend-store/) | Metadata database |
| S28 | [MLflow — Artifact store](https://mlflow.org/docs/latest/self-hosting/architecture/artifact-store/) | Lưu report/artifacts qua S3 và phân biệt metadata |
| S29 | [MLflow — Tracking server](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/) | Tracking endpoint, artifact proxy và cấu hình bảo vệ |
| S30 | [Qdrant — Snapshots](https://qdrant.tech/documentation/snapshots/) | Backup, aliases, restore compatibility |
| S31 | [OpenTelemetry — Signals](https://opentelemetry.io/docs/concepts/signals/) | Phân biệt instrumentation/transport và nơi lưu |
| S32 | [Google SRE — Implementing SLOs](https://sre.google/workbook/implementing-slos/) | SLI/population/measurement objectives |
| S33 | [Google SRE — Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/) | Burn rate, ít traffic, synthetic và alerts |
| S34 | [OWASP — Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) | Trust của question/context, quyền và test hành vi |
| S35 | [Bedrock — Inference profiles support](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html) | Source/destination regions và routing profile |

## 5. Các giới hạn chưa được giải quyết bằng nghiên cứu giấy

- Cập nhật 23/10: đã bỏ EKS; discovery/credit/type/AMI/quota là snapshot có ngày trong [AWS constraints](aws-account-constraints.md). [Compute apply và recovery](../archive/reports/infrastructure-history.md#recovery) là bằng chứng lịch sử. Ansible có source/hướng dẫn cạnh code; kết quả local/remote trên máy mới giữ tại [checklist](../evidence/README.md). Chưa có cluster Ready; quyền/model/profile khác vẫn cần kiểm.
- Chưa xác minh Python/dependency tương thích, image size/RAM, runner capacity và startup time.
- Chưa chạy corpus coverage, judge calibration, benchmark hoặc quality gate thật cho bản kiến trúc này.
- Chưa có thử nghiệm EKS persistent storage, backup/restore, rollout/rollback hoặc SLO dài ngày.
- Các mục tiêu, retention và topology chi phí cần được chốt bằng dữ liệu của nhóm, không thể xác nhận chỉ bằng việc đọc tài liệu nhà cung cấp.

Những giới hạn này được đưa thành decision/deep dive trong tài liệu chính. Bản kiến trúc có thể dùng ngay để học và thống nhất giao diện; kết quả triển khai phải được bổ sung bằng bằng chứng thực chạy ở các bước sau.


## Bổ sung nghiên cứu platform ngày 20/10/2026

- Quyết định mới: ba EC2 tự dựng Kubernetes, baseline 1 control plane + 2 worker và Argo CD; loại EKS khỏi triển khai mới.
- [Kubeadm: tạo cluster](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/create-cluster-kubeadm/): bootstrap/CNI, quản trị và phạm vi đội tự vận hành.
- [Kubernetes HA topology](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/ha-topology/): baseline một control plane không phải HA.
- [AWS EBS CSI installation](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/master/docs/install.md): tích hợp storage ngoài EKS managed add-on.
- [AWS NAT instances](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_NAT_Instance.html): NAT EC2 riêng là tài nguyên bổ sung ngoài ba máy Kubernetes, nếu được chọn.
- Cấu hình public/private, số AZ, egress, workload identity và Kubernetes/CNI version vẫn Open; nghiên cứu này không xác nhận triển khai AWS hoặc phép đo mới.

## Bổ sung nghiên cứu Ansible ngày 21/10/2026

Quyết định áp dụng cho nhóm: Terraform quản lý AWS, Ansible từ Ubuntu WSL cấu hình OS/runtime/bootstrap Kubernetes, Argo CD tiếp nhận workload sau handoff. [Thiết kế và tiêu chí nghiệm thu](../engineering/infrastucture/ansible-bootstrap.md) là nguồn hiện hành; đoạn platform 20/10 phía trên giữ bối cảnh của ngày đó. Profile public một AZ và ba EC2 nay đã có evidence riêng.

- [Installation/control and managed nodes](https://docs.ansible.com/projects/ansible/latest/installation_guide/intro_installation.html): controller WSL; managed EC2 dùng SSH/Python, không cần thêm Ansible controller EC2.
- [Playbooks và idempotency](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_intro.html): cấu hình có thể review/chạy lại; command init/join vẫn cần guard và verify theo trạng thái thực.
- [Inventory](https://docs.ansible.com/projects/ansible/latest/inventory_guide/intro_inventory.html): groups/host variables; một inventory shared cho cùng cluster, không biến ba app namespaces thành ba cluster.
- [Check/diff mode](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html): mô phỏng theo hỗ trợ module; không thay apply/verify hoặc tương đương saved Terraform plan.
- [Ping module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/ping_module.html): kiểm transport/login/Python; quyền sudo và Kubernetes kiểm riêng.
- [Handlers](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_handlers.html): tác vụ khi được notify do thay đổi, hữu ích cho service restart.

Đợt nghiên cứu/docs này không cài Ansible, không tạo playbook, không gọi AWS/SSH hoặc sửa Terraform. Pin versions/CNI/endpoint và kết quả controller/preflight/apply/rerun sẽ bổ sung khi triển khai.
