# Thiết kế ba môi trường dev, staging, production

**Đối chiếu cấu trúc:** 27/10/2026. **Trạng thái:** AWS/cluster và ba Namespace đã được triển khai theo bằng chứng trong [checklist](../evidence/README.md); ba môi trường ứng dụng với workload, dữ liệu và quyền riêng vẫn là thiết kế chưa nghiệm thu.

**Yêu cầu đã xác nhận:** giảng viên yêu cầu ba môi trường. **Ràng buộc đã chốt:** AWS, Kubernetes tự quản lý trên **ba EC2 tổng cộng**, gồm một control plane và hai worker; Argo CD; không EKS. Phú quyết định phần RAG/model/provider. Discovery chỉ đọc ngày 21/10 xác nhận Free plan ACTIVE, còn 199.27 USD; loại máy/Ubuntu và lịch 4 giờ/ngày đã chốt trong [AWS constraints](aws-account-constraints.md). Đây chưa phải bằng chứng ba môi trường đã chạy.

**Làm rõ yêu cầu ngày 20/10/2026:** người dùng xác nhận giảng viên chưa quy định cách tách ba môi trường. **Phương án đề xuất của nhóm:** một cluster dùng chung, ba môi trường ứng dụng riêng bằng namespace, dữ liệu, cấu hình, quyền và luồng promotion. Cách bố trí này dựa trên ràng buộc ba EC2 và cần được chứng minh bằng acceptance bên dưới; không phải topology do giảng viên chỉ định. Không dùng tên `production` để tuyên bố đã đạt độ sẵn sàng của hệ thống thương mại.

## 1. Vì sao cần ba môi trường?

Ví dụ nhóm sửa prompt: dev dùng để nhận phản hồi nhanh; staging kiểm tra bản ứng viên cùng dependency và cấu hình RAG dự kiến phát hành; production giữ bản được duyệt để demo/người dùng thử. Một thay đổi hỏng ở dev hoặc bị gate từ chối không được tự thay bản production.

| Môi trường | Câu hỏi cần trả lời | Người dùng và kiểu thay đổi | Điều kiện nhận phiên bản |
|---|---|---|---|
| `dev` | Các phần mới đã tích hợp và chạy cùng nhau được chưa? | Thành viên phát triển; thay đổi thường xuyên; dữ liệu thử có thể tái tạo | Code đã review, test/build/security đạt; candidate có identity; smoke sau deploy |
| `staging` | Bộ ứng viên này đủ điều kiện phát hành chưa? | Nhóm kiểm thử; regression, smoke, kiểm tra tải có giới hạn và recovery đã lên lịch | Dev smoke đạt, evaluation thật và quality gate PASS, PR promotion được review |
| `production` | Phiên bản được duyệt đang phục vụ đúng và có thể khôi phục không? | Demo ổn định/người dùng thử được cấp quyền; hạn chế thay đổi trực tiếp | Evidence staging hợp lệ, người độc lập duyệt PR production; smoke và quan sát sau sync |

Local laptop và môi trường tạm trên CI vẫn tồn tại để test. Chúng **không thay thế** môi trường dev được triển khai trong cluster. Split dữ liệu `Dev/CI/Holdout` cũng không phải ba môi trường triển khai; xem mục 6.

## 2. Bố trí trên ba EC2

```mermaid
flowchart TB
    TF["Terraform: nền AWS dùng chung, một state foundation"] --> AWS
    subgraph AWS["Một AWS account / một VPC — ba EC2 tổng cộng"]
        CP["EC2 1: control plane + etcd"]
        subgraph WORKERS["EC2 2 + EC2 3: hai worker, scheduler phân bổ Pod"]
            DEV["rag-dev: API + data/PVC + config/secrets riêng"]
            STG["rag-staging: API + data/PVC + config/secrets riêng"]
            PROD["rag-production: API + data/PVC + config/secrets riêng"]
            PLATFORM["argocd / monitoring / llmops: platform dùng chung"]
        end
        CP --> WORKERS
        PLATFORM -. "Reconcile / thu telemetry có nhãn môi trường" .-> DEV
        PLATFORM -.-> STG
        PLATFORM -.-> PROD
    end
```

Đây là phân vùng **logic trong một cluster**, không phải ba cluster, ba AWS account hoặc ba máy mỗi máy một môi trường. Control plane giữ taint ở baseline; workload của ba môi trường được schedule trên hai worker theo capacity. Không gán dev vào control plane để tiết kiệm một worker.

Ba môi trường chia sẻ kernel/node, CNI, DNS, API server, storage integration và quyền quản trị cấp cluster. Mất control plane, node pressure, lỗi CNI hoặc thay đổi cluster-wide có thể ảnh hưởng cả ba. Namespace kết hợp RBAC, policy và quota giúp chia phạm vi quản lý; không tạo isolation tương đương cluster độc lập. [Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/).

**Cơ sở lựa chọn:** giảng viên yêu cầu ba môi trường và chưa quy định cách tách, nên nhóm đề xuất cách ly logic trên nền ba EC2 đã chọn. Khi trình bày, chứng minh ba ứng dụng đang chạy, dữ liệu/quyền độc lập và promotion có kiểm soát bằng ENV-01–ENV-12. Nếu yêu cầu môn học thay đổi sau này, cập nhật quyết định kiến trúc và dự toán tương ứng.

## 3. Cái gì dùng chung, cái gì phải tách?

| Thành phần | Dùng chung | Tách theo dev / staging / production |
|---|---|---|
| AWS/VPC/EC2/Kubernetes | Một foundation và một vòng đời cluster | Không nhân bản compute chỉ vì có ba môi trường |
| ECR | Có thể một repository; tag tra cứu, digest bất biến | Desired state chọn digest riêng; dev có thể đi trước production |
| Git repository | `main` + nhánh ngắn + PR | Ba thư mục overlay và ba release/deployment records |
| Argo CD | Một installation; bootstrap/platform do maintainer quản lý | Ba Applications, ba AppProjects giới hạn destination namespace và quyền |
| API/ingestion | Cùng implementation/chart/base | Deployment/Service/Job, service account, config và credentials riêng |
| Vector DB/data | Cùng engine/version sau khi Phú chốt | Baseline Qdrant: ba instance một replica, mỗi môi trường một Service/PVC và credential riêng |
| KB artifacts | Corpus công khai và immutable artifact đã duyệt có thể dùng chung quyền đọc | Target DB/collection binding, quyền writer, backup/restore và activation riêng |
| S3 nếu dùng | Có thể chung bucket theo policy và access boundary đã thử | Prefix/permission cho env data, reports, backups; state bucket/quyền riêng |
| Phoenix/MLflow/metrics | Backends platform có thể dùng chung trong lab | Project/experiment, labels, dashboard filter, report/run identity theo môi trường |
| Secrets/IAM/RBAC | Công cụ quản lý có thể dùng chung | Secret object, service account, role scope và principal đúng nhiệm vụ |

Chung prefix/bucket không tự tạo quyền cách ly: IAM phải giới hạn object actions, prefix khi list và các resource tương ứng. Kubernetes Secret không tự làm nhà cung cấp model có ba tài khoản/quota riêng. Phải kiểm tra quyền thực tế và ghi giới hạn khi provider chỉ cấp một account/key.

Nếu ba Qdrant instance vượt capacity, **chưa tự đổi thành một DB dùng chung cho mọi môi trường**. Phú/Lân đề xuất lại và chứng minh auth/authorization cho từng vùng dữ liệu ở engine/version đã chọn, hoặc giảm corpus, backend tùy chọn, job đồng thời. Tên collection khác nhau mà credential đọc/ghi được tất cả chưa đạt yêu cầu cách ly dữ liệu.

## 4. Cấu trúc repository và ownership

Giữ đúng đường dẫn đang dùng; dấu `[đích]` chỉ phần chưa tạo, không phải file đã triển khai:

```text
infrastructure/terraform/
  bootstrap/                 # Backend S3, vòng đời riêng
  enviroment/shared/         # Một VPC + ba EC2 Kubernetes, một foundation state
  module/                    # Network và compute dùng lại
infrastructure/kubernetes/
  ansible/                   # OS/runtime/kubeadm/CNI và bootstrap Argo CD
  labs/resource-budget/      # Bài học cô lập, không được Argo CD quản lý
gitops/
  bootstrap/                 # AppProject/Application đầu tiên, Ansible apply
  platform/namespaces/       # Ba Namespace, Argo CD đọc từ Git
  platform/metrics-server/   # Helm values, Argo CD đọc từ Git
  platform/environments/     # [đích] policy/quota/RBAC sau review
  apps/rag/base/             # [đích] workload RAG chung, không chứa secret value
  environments/{dev,staging,production}/ # [đích] overlay/release từng môi trường
contracts/                   # [đích] schema candidate/release/deployment/evaluation
```

| Phạm vi | Chủ sở hữu công cụ | Người chịu trách nhiệm |
|---|---|---|
| Backend, VPC/subnets/routes/SG, ba EC2, AWS IAM/ECR/storage resources | Terraform | Lân; Kiệt review cost, Vân review identity |
| OS/containerd/kubeadm/CNI, ban đầu đưa Argo lên | Ansible từ Ubuntu WSL, một inventory `shared`; [thiết kế](../engineering/infrastucture/ansible-bootstrap.md), kết quả remote theo [checklist](../evidence/README.md) | Lân, Phúc review |
| Namespace labels, quota, LimitRange, RBAC, NetworkPolicy | GitOps platform app sau bootstrap handoff | Phúc; Lân/Vân review, app contributors không tự sửa guard |
| Ba ứng dụng và dependencies riêng của môi trường | Argo CD | Phúc rollout; Phú bàn giao runtime/data; Vân promotion |
| Trace/metric/log/evaluation views | GitOps cấu hình backend và app instrumentation | Kiệt + Phú; Phúc review SLI |

Mỗi object thật có một nơi sở hữu. Không cho Terraform Kubernetes/Helm provider và Argo cùng quản lý namespace/chart đó. Data content được ingestion quản lý theo contract, Argo không sở hữu từng vector.

Ba nhóm host Ansible `kubernetes`/`control_plane`/`workers` thể hiện vai trò máy của cùng cluster, không phải ba app env. Khi CNI hoặc Argo được bàn giao từ bootstrap sang GitOps, phải tắt task Ansible ghi object đó; không để hai lớp cùng reconcile.

Foundation shared dùng state key `nt548/shared/infrastructure.tfstate`; bootstrap key vẫn riêng. Không dùng ba Terraform workspaces dev/staging/production cho root ba EC2 rồi apply ba lần. CLI workspace tách state, không tự tách credentials/access controls. [HashiCorp workspaces](https://developer.hashicorp.com/terraform/cli/workspaces).

Nếu một tài nguyên cũ từng có state dưới key `lab`, việc đổi sang `shared` cần inventory và migration có review; không init key rỗng rồi apply lại. Root AWS riêng theo môi trường chỉ thêm khi thật sự có tài nguyên riêng cần ownership/lifecycle riêng, ví dụ bucket/IAM đã tách; không để hai states quản lý cùng VPC/EC2. Lịch sử Apply và Verify của root shared nằm trong [checklist](../evidence/README.md).

## 5. Luồng phát hành dev → staging → production

```mermaid
flowchart TD
    PR["PR source: unit / contract / security, không secrets cho PR không tin cậy"] --> MERGE["Review rồi merge main"]
    MERGE --> IMAGE["Build / scan một candidate, push ECR và ghi digest"]
    IMAGE --> DEVPR["PR overlay dev: pin candidate identity"]
    DEVPR --> DEV["Argo sync dev + smoke/schema/version"]
    DEV --> EVAL["Trusted evaluator: dữ liệu tạm riêng + regression/baseline + budget"]
    EVAL --> GATE{"Gate PASS / FAIL / ERROR"}
    GATE -->|"FAIL hoặc ERROR"| HOLD["Không promote staging/production; lưu lý do, sửa qua PR"]
    GATE -->|PASS| STGPR["PR staging: cùng candidate, evidence và binding hợp lệ"]
    STGPR --> STG["Argo sync staging: prepare data, rollout, smoke và phép đo đã chốt"]
    STG --> VERIFY{"Staging đạt, identity khớp, evidence còn áp dụng?"}
    VERIFY -->|Không| HOLD
    VERIFY -->|Có| PRODPR["PR production + reviewer độc lập phê duyệt"]
    PRODPR --> PROD["Argo sync production: đúng bộ đã duyệt, không rebuild"]
    PROD --> SMOKE["Verify query/version + observation window + deployment outcome"]
    SMOKE --> OBS["Telemetry / feedback / incident → issue / case hồi quy"]
```

**Candidate đã publish trong ECR chưa phải release được duyệt.** Dev là môi trường tích hợp nội bộ nên được nhận candidate sau code/security checks; quality gate là điều kiện để ra staging/production. Dev vẫn phải có auth, budget và giới hạn dữ liệu; candidate chưa được đánh giá không phục vụ người dùng production.

Luồng chia nhỏ như vậy giữ tốc độ phản hồi của dev, đồng thời có hai bằng chứng khác nhau: evaluator đo chất lượng trên corpus/case đã pin; staging xác minh bộ đó vận hành đúng ở cluster. Trusted runner dựng DB tạm, không có kubeconfig hoặc quyền ghi DB của ba môi trường chỉ để chạy evaluation. Smoke trong private cluster do Job/prober nội bộ thực hiện; CI đọc evidence qua kho được phép, không mở admin/DB public.

### 5.1. Chính sách GitOps và approval

| Đích | Thay desired state | Sync đề xuất | Prune / self-heal |
|---|---|---|---|
| Dev | Promotion PR có CI/review; có thể tự merge sau này nếu ruleset thực cho phép | Auto-sync sau merge | Self-heal cho app sau thử nghiệm; dữ liệu/PVC không tự prune |
| Staging | PR từ candidate đã PASS, reviewer kiểm evidence | Auto-sync sau merge | Giới hạn theo loại resource; có stop rule cho test |
| Production | PR chỉ promote từ staging đã đạt; reviewer độc lập với tác giả | Auto-sync **sau khi PR được duyệt và merge** | Self-heal app theo policy đã thử; tắt tự prune tài nguyên dữ liệu |

Baseline approval ở Git PR trước merge, không đợi duyệt sau khi production đã sync. Quyền manual sync, sửa Application/AppProject hoặc override source cũng phải giới hạn; người chỉ viết app không được bypass bằng đường Argo UI/kubectl. AppProjects giới hạn source/destination/resource types; policy guard thuộc platform app, không thuộc app project của contributor. [Argo CD projects](https://argo-cd.readthedocs.io/en/stable/user-guide/projects/), [automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/).

GitHub Environment có thể đặt tên dev/staging/production để quản lý deployment records/secrets/approval cho **Actions jobs**; `evaluation` và `registry` là các scope job phụ trợ, không phải môi trường ứng dụng thứ tư/thứ năm. GitHub Environment không tạo namespace và không tự chặn Argo pull từ Git. Protection rules phụ thuộc visibility/gói GitHub; phải thử enforcement và quyền bypass trên repo thật. Nếu ruleset/review không được enforce theo cấu hình/gói hiện có, ghi đúng giới hạn và dùng sync production thủ công với người có quyền trong lúc thiết kế biện pháp thay thế, không tuyên bố đã có approval bắt buộc. [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

### 5.2. Identity nào đi qua các môi trường?

Giữ nguyên image digest và **semantic candidate fingerprint**: source, prompt, model/profile/parameters, embedding/retrieval, corpus/KB manifest và schema. Đổi prompt/model/KB không phải thao tác chỉnh môi trường vô hại: tạo candidate mới và đánh giá lại. Dev có thể dùng mock cho kiểm thử wiring, nhưng candidate mock không đủ điều kiện thành release RAG thật.

Tách ba records để không ép địa chỉ staging giống production:

| Record đề xuất | Chứa gì | Có thay theo môi trường không? |
|---|---|---|
| Candidate descriptor | Digest, source, semantic config/hash, KB content manifest, mode real/mock | Bộ được promote giữ nguyên; candidate dev chưa có evaluation PASS |
| Approved release descriptor | Candidate fingerprint + evaluation report/run/hash + dataset/evaluator/policy + decision | Bất biến sau khi duyệt; không thêm evidence bằng cách sửa record cũ |
| Deployment binding/record | Environment, namespace, endpoint/collection đích, secret references, resources, config checksum, Argo revision, staging/approval references, thời gian và outcome | Có; phải validate từng binding và giữ hash/evidence |

Các trường này là contract đích, chưa có schema/code. Tương thích với release descriptor ở [overview §10.5](overview.md#105-release-descriptor): field `physical_collection` được hiểu trong binding môi trường; `kb_version` và KB content identity phải khớp bộ được đánh giá. Không dùng deployment URL khác nhau để kết luận RAG semantics đã khác, hoặc dùng cùng KB version tự khai để bỏ qua kiểm tra nội dung.

Allowed differences: namespace, DNS/Service URLs, OTLP destination/project, Secret references, target instance/collection name, resource/replica count. Region/provider account, auth, timeout, concurrency, packaging có thể ảnh hưởng hành vi/latency: ghi từng khác biệt, kiểm tra quyền/quota và smoke/tải ở đích. Nếu thay đổi làm evidence chất lượng không còn áp dụng thì phải evaluation lại; không tự dùng staging latency làm production latency.

### 5.3. Chống promotion nhầm hoặc lỗi thời

Mỗi PR ghi candidate/release ID, digest, gate policy/report hash, source environment, target, expected current GitOps revision và deployment evidence staging. Serialize promotion theo môi trường; kiểm tra lại base revision/identity khi merge. Staging đã chuyển sang candidate khác hoặc policy/semantic config thay đổi thì PR production cũ cần revalidate, không chỉ tin check xanh từ hôm trước.

Trong lúc chạy staging acceptance, khóa logical release window để evidence thuộc đúng phiên bản. Không đồng thời inject lỗi và chạy benchmark release. Không cố rollback dev chỉ vì candidate quality FAIL; giữ trạng thái dev có nhãn failed/hold hoặc quay về bản tốt theo quyết định nhóm, nhưng staging/production không nhận candidate đó.

## 6. Dữ liệu, KB, secrets và evaluation

### 6.1. Tách môi trường triển khai với split đánh giá

| Khái niệm | Mục đích | Không được hiểu thành |
|---|---|---|
| App environment `dev` | Tích hợp ứng dụng | Split Dev dataset |
| Dataset Dev | Tinh chỉnh và thử giả thuyết | Nơi chạy duy nhất là namespace dev |
| Dataset CI/regression | Gate các candidate theo policy đã review | Toàn bộ dữ liệu trong namespace staging |
| Holdout | Đánh giá cuối độc lập, quyền truy cập hạn chế | Một batch chạy mỗi deployment production rồi dùng đáp án để tinh chỉnh |

Phú giữ quyền chốt RAG và cách split. Evaluation phải ghi cả `deployment_environment`/execution scope và `dataset_split`; dùng mock/stub chỉ chứng minh handling của hệ thống, không chứng minh chất lượng model thật.

### 6.2. Promote KB bằng artifact có version

1. Ingestion tạo KB candidate mới, lưu corpus/recipe/embedding/schema/provenance và checksum; không ghi đè KB đang phục vụ.
2. Evaluator nạp bản tương đương từ artifact/recipe vào DB tạm và ghi nội dung đã kiểm tra.
3. Prepare-data Job của staging nạp/restore vào **DB staging**, verify manifest/schema/count/content checks phù hợp rồi mới activate qua release binding.
4. Khi production được duyệt, Job identity production nạp/restore **artifact đã duyệt** vào DB production; snapshot compatibility hoặc rebuild theo recipe do Phú xác minh. Source và target cùng KB content identity, không chạy lại crawl nguồn mutable rồi coi là cùng bản.
5. Smoke verify release/KB trên production. Giữ bản dữ liệu cũ trong cửa sổ rollback; dọn riêng sau review retention/cost.

Không copy PVC đang mount từ staging sang production. Không dùng shared writable collection để production lập tức thấy nội dung thử ở dev. API dùng credential đọc theo nhu cầu, ingestion dùng credential writer riêng; nếu engine/version chưa hỗ trợ scope cần thiết thì ghi phương án quyền hẹp thực có và kiểm thử, không phát minh chức năng RBAC.

### 6.3. Quyền và dữ liệu nhạy cảm

Secrets riêng theo namespace và nhiệm vụ; không commit `.env`, token, kubeconfig hoặc raw credentials. RBAC không cho developer dev đọc Secret/exec Pod production. Quyền tạo Pod/RoleBinding trong production cũng là quyền nhạy cảm vì có thể dẫn tới đọc secrets; không chỉ chặn `get secrets` rồi coi đã an toàn.

AWS identity của self-managed Kubernetes vẫn cần deep dive. Namespace/service account không tự tạo IAM isolation. Không cấp node admin role cho cả ba môi trường rồi mô tả đã tách quyền AWS. Theo dõi quota/calls theo môi trường ở app/evaluator; account/provider có thể vẫn là điểm giới hạn chung.

## 7. Network, RBAC và resource policy

| Kiểm soát bắt buộc | Thiết kế đích | Bằng chứng cần có |
|---|---|---|
| NetworkPolicy | Default deny ingress/egress cho app namespaces; allow DNS, đúng API→DB cùng env, telemetry, prober và provider/egress cần dùng | Dev không gọi DB/API production; luồng cùng env và dependencies hợp lệ vẫn chạy |
| CNI enforcement | Chọn plugin/version thực thi NetworkPolicy | Test allow/deny, không chỉ `kubectl apply` thành công |
| RBAC | Role theo namespace/nhiệm vụ; maintainer riêng cho cluster/platform | `auth can-i` và thử identity thực, kể cả exec/create Pod/RoleBinding |
| AppProject | Destination đúng namespace, allowlist kinds/source; không cấp quyền vào `argocd`, sửa policy nền hoặc cluster-scoped resources cho app | Thử manifest vượt phạm vi bị từ chối |
| ResourceQuota/LimitRange | Requests/limits/storage/object counts cho mỗi env và platform theo capacity đã đo | Dev job vượt quota bị từ chối; production còn tài nguyên đã dành |
| Pod security | App không privileged/hostNetwork/hostPath; service-account token chỉ mount khi cần | Policy enforcement; rà quyền có thể đi vòng namespace |
| Data protection | PVC/DB credential/backup prefix riêng; không prune dữ liệu theo app deletion | Restart, restore thử ở đích độc lập và xác minh KB |

NetworkPolicy cần network plugin hỗ trợ; policy trong YAML chưa chứng minh đã chặn traffic. Standard policy chủ yếu làm việc với IP/port/selector, không tự là allowlist tên miền model/provider. Nếu cần egress theo FQDN, deep dive chọn khả năng CNI/proxy phù hợp và tính chi phí; không mở rộng quyền rồi gọi là whitelist đã kiểm thử. [Kubernetes NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/).

Public/private subnet vẫn theo [network design](../engineering/infrastucture/network-design.md); ba namespace không bắt buộc ba subnet/VPC/NAT. SG cho node không thay NetworkPolicy theo namespace. Port-forward ban đầu đủ cho truy cập được cấp quyền; production có thể là môi trường demo nội bộ. Nếu cần public URL, tách host/route dev/staging/production, TLS/auth/rate limit và không expose DB/admin. Chưa chốt domain/controller hoặc thêm ALB mặc định.

## 8. Capacity và ngân sách khi có ba môi trường

Không chọn loại EC2 trong thiết kế này. Lân/Kiệt đo từng API (kể cả RAM model/worker), DB/PVC, platform, startup và rollout surge, rồi mới chốt requests/limits/quota và số giờ chạy.

```text
requests ba app env + platform + jobs đồng thời + rollout headroom
    <= tổng allocatable hai worker, sau phần dành cho hệ thống
```

Tổng tài nguyên còn trống chưa đủ: mỗi Pod còn phải fit trên một node, volume phải đúng topology/AZ và Pod mới phải có chỗ khi rollout. LimitRange/quota không bảo đảm chống mọi contention ở disk/network hoặc bảo đảm capacity khi mất một worker. Single replica là baseline để đo, không phải HA; tăng replica chỉ khi đo chứng minh đủ tài nguyên.

Ba API + ba DB có thể tăng memory đáng kể so với một staging trước đây. Giảm corpus lab, chỉ chạy một ingestion/evaluation nặng một lúc, giữ backend tùy chọn theo lịch và retention ngắn trước khi cân nhắc tăng compute. Evaluation trên trusted runner giảm job cluster nhưng vẫn có chi phí/quota runner/provider riêng.

**Nghiệm thu ba môi trường:** trong buổi tích hợp, cả ba có Deployment/Service/data/config thật và query riêng được. Có thể stop toàn bộ lab ngoài lịch để tiết kiệm, nhưng ghi đây là lịch vận hành, không phải uptime production 24/7. Nếu phải scale một môi trường về zero thì ghi trạng thái tạm dừng; không dùng ảnh ba namespace trống làm bằng chứng ba môi trường hoạt động.

Compute không tự nhân ba vì vẫn ba EC2. Storage của ba DB, giữ hai KB/release, backup, model calls, IPv4/network và logs vẫn tăng theo usage. [AWS constraints](aws-account-constraints.md) là nơi thống nhất trần lập kế hoạch; chưa khẳng định $200 đủ tới ngày nộp. Không cho quota Kubernetes thay giới hạn USD/token/run.

## 9. Quan sát, SLO, rollback và thử lỗi

Mọi request/log/trace/deployment record có môi trường; metrics có `environment` hữu hạn `dev|staging|production` từ config tin cậy hoặc scrape relabeling, không tin header do client tự đặt. Thêm `traffic_class=user|synthetic|evaluation` từ nguồn tin cậy để không trộn traffic đo.

Dashboard chọn env; alert/SLI tính riêng từng env và traffic class. Tách lỗi inject staging khỏi production và phân biệt production demo synthetic với người dùng thật. Không gộp `sum(rate(...))` cả cluster rồi gọi đó là SLO production. Shared Phoenix/MLflow vẫn cần access control, projects/experiments và retention phù hợp; label không thay phân quyền nội dung trace.

Rollback là PR về **bộ image + semantic config + KB đã tốt trong chính môi trường đích**; Argo sync rồi verify query/version và observation window. Dừng rollout không tự ngăn thiệt hại nếu đang sửa data tại chỗ; giữ KB cũ và migration backward-compatible. Backup etcd bảo vệ cluster, backup DB bảo vệ dữ liệu; restore một môi trường không được ghi đè môi trường khác.

Fault injection chỉ trên resource staging được chỉ rõ bằng namespace/name/selector. Vì chung cluster, dừng một EC2, sửa CNI/SG, làm đầy disk hoặc restore etcd là phép thử **ảnh hưởng toàn cluster**, cần lịch bảo trì của cả nhóm và backup phù hợp; không quảng bá là chaos staging độc lập. Cho phép thử Pod/dependency staging có giới hạn, theo dõi production liên tục và dừng nếu có ảnh hưởng. Không dùng dữ liệu production làm bản sao duy nhất để thử restore.

## 10. Công việc triển khai và bàn giao

Đây là kế hoạch bổ sung, không đánh dấu các mốc cũ hoàn thành. [Execution plan](../project/execution-plan.md) giữ lịch GĐ4–GĐ9 và điều kiện bàn giao chung.

| Thứ tự / mốc đề xuất | Owner chính | Việc phải giao | Điều kiện người nhận chấp nhận |
|---|---|---|---|
| E1 — trước apply, GĐ4 19–25/10 | Lân + Kiệt | Inventory/credit/expiry, capacity worksheet, foundation/state/network decision | Cả ba env được dự toán; không tạo chín EC2; chưa có số thì chưa kết luận đủ ngân sách |
| E2 — GĐ4 | Lân + Phúc, Vân review | Cluster bootstrap; ba namespaces/policy/RBAC/quota; quyền registry/storage | CNI deny/allow, DNS, `auth can-i`; version và access contract được ghi |
| E3 — GĐ4 | Phú + Phúc | API/data contract; ba DB/PVC/bindings; smoke/version cho từng env | Nạp dữ liệu thử riêng; query từng endpoint; dev writer không đổi dữ liệu production |
| E4 — GĐ4→GĐ5 26/10–01/11 | Vân + Phúc | Candidate→dev; evaluator gate→staging; PR approval→production; path filters/concurrency | Một bộ qua đủ ba env, cùng digest; FAIL/ERROR không đổi staging/production |
| E5 — GĐ5 | Kiệt + Phú | Env labels, dashboard/alert/usage cost theo env, evidence mapping | Cùng request/release truy được env; dashboard không trộn traffic |
| E6 — GĐ5→GĐ6 02–08/11 | Phúc + Phú + Lân | Rollback và data restore theo môi trường; test lỗi staging giới hạn | Query production không đổi bởi test staging; có timeline và dừng test |
| E7 — GĐ7→GĐ9, trước tổng duyệt 29/11 | Cả nhóm | Acceptance matrix và demo độc lập; sửa hướng dẫn thiếu | Người khác đọc và thực hiện được; phần chưa đạt ghi rõ owner/hạn bù |

Để tránh đợi cả stack mới tích hợp: chốt contracts trước, chạy local tests rồi foundation, policy và ba app environments; backend observability nâng dần theo capacity. Nếu E3 chưa chạy kịp 25/10, ghi phần thiếu và hạn bù, không bỏ production khỏi yêu cầu mới.

## 11. Acceptance matrix: bằng chứng để báo cáo với thầy

Các mục sau **chưa chạy** trong lần soạn tài liệu. Mỗi record lưu ngày/commit, env, principal, lệnh/test, expected/actual, exit code, artifact URI/hash và giới hạn; không lưu secrets.

| ID | Kịch bản | Đạt khi | Người chịu trách nhiệm |
|---|---|---|---|
| ENV-01 | Chạy ba môi trường | Ba namespaces có app/data/config thật; gọi query và `/version` riêng cùng phiên lab | Phúc + Phú |
| ENV-02 | Tách dữ liệu | Ghi fixture chỉ dev; staging/production không nhìn thấy; dùng credential dev truy DB production bị chặn | Phú + Lân |
| ENV-03 | Tách quyền | Developer dev không đọc secrets/exec/create workload hoặc đổi binding production; app project không sửa guard | Vân + Phúc |
| ENV-04 | Tách mạng | Allow nội bộ đúng env + DNS/provider/telemetry cần thiết; cross-env DB bị deny bởi CNI | Lân + Phúc |
| ENV-05 | Giới hạn capacity | Job dev vượt quota bị chặn; rollout ba env còn headroom theo worksheet và số đo | Lân + Kiệt |
| ENV-06 | Build một lần | Dev→staging→production cùng digest/fingerprint, bindings riêng hợp lệ, KB content khớp | Vân + Phú + Phúc |
| ENV-07 | Chặn regression | FAIL/ERROR có lý do; GitOps revision và release staging/production giữ nguyên | Vân + Phú |
| ENV-08 | Duyệt production | PR chưa duyệt không merge/sync vào production qua các đường được cấp; reviewer độc lập có record | Vân + Phúc |
| ENV-09 | Quan sát theo env | Tạo traffic từng env, filter đúng metrics/trace/usage; lỗi staging không tính vào SLI production | Kiệt + Phúc |
| ENV-10 | Rollback/restore đúng đích | Production quay lại bộ tốt, query/KB đúng; không ghi đè staging/dev | Phúc + Phú + Lân |
| ENV-11 | Test lỗi có giới hạn | Fault chỉ staging; đo production trong lúc thử; abort/cleanup được; cluster-wide drills có lịch riêng | Phúc + Kiệt |
| ENV-12 | Tái tạo và cost | Hướng dẫn từ foundation tới ba apps dùng được; có inventory/usage/retention/lịch stop và chi phí thực | Lân + Kiệt + cả nhóm |

Demo dễ hiểu: production đang R1; đưa R2 lên dev; R2 lỗi bị gate chặn nên production vẫn R1; R3 đạt, sang staging để verify; reviewer duyệt production R3; tạo lỗi giới hạn trên staging và chỉ ra production vẫn giữ release; cuối cùng diễn tập rollback production về R1 với dữ liệu tương thích. Không dùng cùng một Service đổi tên ba lần để mô phỏng ba môi trường.

## 12. Những điểm còn phải xác nhận khi deep dive

1. Cách tách môi trường: đã làm rõ giảng viên chưa quy định cách tách. Nhóm review phương án một cluster/ba namespace theo tài liệu này và thống nhất bộ bằng chứng ENV-01–ENV-12 để trình bày.
2. Region, network/egress, OS/Kubernetes/CNI/storage, instance sizing, số giờ và credit/expiry live: Lân + Kiệt + Phúc.
3. Engine/provider/model, DB authorization, artifact/KB content verification, API `/version` và evaluator schema: Phú; Vân/Phúc review contracts.
4. Repo rulesets/CODEOWNERS/GitHub plan, Argo/controller credentials và khả năng enforce approval: Vân + Phúc.
5. Requests/limits/quota, retry/deadline, sample sizes/ngưỡng, observation window, retention và budget/run: đo pilot rồi nhóm review; không sao chép số ví dụ thành kết quả.

[Kiến trúc tổng thể](overview.md) · [Baseline ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md) · [CI/CD](../engineering/devsecops/ci-cd-design.md) · [Kế hoạch nhóm](../project/execution-plan.md).
