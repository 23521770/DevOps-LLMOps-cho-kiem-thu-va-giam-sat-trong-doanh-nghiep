# GitOps, SRE và phục hồi

**Phụ trách:** Phan Đình Phúc; Lân sở hữu foundation/cluster/storage, Phú API/KB, Kiệt telemetry và Vân CI/gate/promotion. Trạng thái ENV/REL/OBS theo [checklist chung](../../evidence/README.md).

<a id="reliability-contract"></a>
## Ranh giới và hợp đồng cần giữ

- Ưu tiên journey hỏi đáp /ask; ingestion có kiểm soát, queue/worker chỉ thêm khi cần. Một khối logic không bắt buộc là một microservice.
- Tách process health, khả năng phục vụ request, chất lượng câu trả lời và GitOps sync; một tín hiệu đạt không thay các tín hiệu còn lại.
- Terraform quản lý AWS; Ansible bootstrap OS/cluster; Argo CD nhận desired state workload sau handoff. Rollback qua Git về bộ image/config/KB tương thích, không chỉ đổi image.
- Quy tắc chọn Helm/Kustomize và ngoại lệ bootstrap được chốt ở [bảng bên dưới](#helm-kustomize-decision); đường dẫn RAG `base`/ba overlay vẫn là thiết kế, chưa có workload RAG trong GitOps.
- Ba app env dùng chung cluster ba EC2; labels, RBAC/data/network/quota và approval phải được kiểm. Lỗi node/CNI/etcd ảnh hưởng cả cluster, cần maintenance drill riêng.
- Phúc định nghĩa health/SLO/recovery và nghiệm thu end-to-end; Phú tích hợp health trong app; Kiệt cung cấp metrics/alert datasource. SLO là mục tiêu đề xuất cho đến khi nhóm chốt và có phép đo.

<a id="helm-kustomize-decision"></a>
## Quyết định Helm, Kustomize và quyền quản lý

| Phần của đồ án | Nguồn manifest đã chọn | Ai đưa vào cluster | Trạng thái source |
|---|---|---|---|
| RAG do nhóm viết | **Kustomize**: YAML chung ở `gitops/apps/rag/base/`, khác biệt dev/staging/production ở `gitops/environments/{dev,staging,production}/` | Argo CD đọc từng overlay sau review; cùng một image digest được promote qua ba môi trường | Đường dẫn đích, **chưa tạo** |
| Namespace, PV/PVC và YAML platform do nhóm tự viết | **Kustomize** gom các object thành một nguồn có thể render/kiểm riêng | Argo CD sau bootstrap | Namespace và storage Jenkins đã có; các object khác chỉ thêm khi cần |
| Add-on bên thứ ba có chart phù hợp | **Helm chart pin phiên bản** và `values.yaml` trong Git; hiện là Jenkins và Metrics Server | Argo CD render chart và đồng bộ; không chạy `helm install/upgrade` song song | Hai Application và values đã có |
| Calico, cài đặt ban đầu của Argo CD | **Manifest pin phiên bản + Ansible bootstrap** theo playbook hiện có | Ansible trong giai đoạn dựng cluster | Đã có playbook; không chuyển sang Helm chỉ để đồng nhất tên công cụ |

**Ranh giới:** Helm và Kustomize tạo ra Kubernetes YAML; Argo CD là bên đối chiếu Git với cluster và quản lý vòng đời sau handoff. Jenkins Application hiện ghép Helm chart với Kustomize storage thành hai nguồn, nhưng mỗi object chỉ có **một nguồn sinh ra và một owner**. AppProject/Application đầu tiên do Ansible bootstrap; Namespace, Jenkins, Metrics Server sau đó do Argo CD quản lý. Không `kubectl apply -k` hoặc `helm install/upgrade` trực tiếp lên cùng object đang do Argo quản lý. Khi thêm add-on không có chart phù hợp, review manifest và owner trước khi chọn cách render; không ép thành Helm hay tạo chart riêng cho RAG. Secret value/private key không nằm trong values hoặc overlay của Git.

Để học và kiểm trước khi Sync, dùng `kubectl kustomize <thư-mục>` với nguồn Kustomize hoặc render chart Helm theo phiên bản đã pin; render thành công **chưa chứng minh đã cài**. Xem [Kustomize của Kubernetes](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/), [Argo CD Kustomize](https://argo-cd.readthedocs.io/en/stable/user-guide/kustomize/) và [Argo CD Helm](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/).

<a id="env-config-secret"></a>
## Từ `.env` local tới ConfigMap và Secret trên cluster

**Quyết định thiết kế 15/11/2026:** ConfigMap dùng **Kustomize `configMapGenerator` có hậu tố hash**; Secret đích dùng **AWS Secrets Manager → External Secrets Operator (ESO) → Kubernetes Secret**, kết hợp Reloader để Pod dùng biến môi trường nhận giá trị mới. Bắt đầu với `rag-dev`, chưa nhân sang staging/production khi chưa kiểm quyền và đổi key. Đây là **thiết kế đích, chưa triển khai**; trạng thái thực chỉ ghi tại [SEC-02 trong checklist](../../evidence/README.md).

Overlay dev có nguồn cấu hình công khai tại [`gitops/environments/dev/.env.config`](../../../gitops/environments/dev/.env.config). File này chỉ dùng giá trị không bí mật và mặc định `LLM_PROVIDER=mock`; `.gitignore` chỉ cho phép đúng đường dẫn này, không cho phép các `.env.*` khác. Từ gốc repo chạy `kubectl kustomize gitops/environments/dev` để xem ConfigMap được sinh ra. Render không tạo tài nguyên trong cluster. Deployment, Qdrant, storage và restore KB cần được bổ sung/kiểm trước khi dùng cấu hình này; không đưa credential từ `.env` thật vào file.

Địa chỉ `http://qdrant:6333` dự kiến trỏ tới Service Qdrant cùng namespace `rag-dev`; Service chưa được tạo. Đường dẫn `KB_MANIFEST_PATH` là file do bước restore đã kiểm publish, không phải chỉ cần khai báo biến là có dữ liệu. Endpoint `phoenix.observability.svc.cluster.local:6006` chỉ là tên Service dự kiến, chưa xác minh namespace/tên/cổng hay cài Phoenix; smoke để `OTEL_TRACES_SAMPLER_ARG=0` và không coi trace đã hoạt động. ParentBased sampler vẫn có thể theo quyết định của parent trace. Trước khi bật trace phải chốt Service thật và kiểm kết nối.

Các biến `CORPUS_PATH`, phiên bản BKAI, `USE_PYVI` và Qdrant collection cần khớp image và recipe của bundle. `RELEASE_ID` hiện nhận diện candidate dự kiến, phải cập nhật khi chọn image/digest khác. `SAMPLE_DOC_LIMIT`/`SAMPLE_ARTICLE_LIMIT` là tham số ingest mẫu, không thay dữ liệu đã restore; `QDRANT_LOCAL_PATH` dành cho local mode, không dùng với Qdrant qua Service. Không cấu hình Ollama/OpenAI khi chưa dùng; nếu bật sau phải thiết kế endpoint Service và Secret riêng.

Source chuẩn bị EBS CSI Sydney dùng chart upstream 2.68.1 và values trong Git; StorageClass Kustomize thuộc cùng Application. Xem [runbook identity và preview](../../../infrastructure/terraform/enviroment/ebs-csi-sydney/README.md). CSI node plugin cần host network/đặc quyền; controller dùng identity riêng, không dùng key admin. Đây là source để review, không chứng minh driver, PVC hay EBS đã được tạo.

Qdrant dev dự kiến dùng chart upstream 1.19.2 và [values đã chuẩn bị](../../../gitops/platform/qdrant/values.yaml), một replica, single-node để khớp công cụ restore bundle; PVC gp3 `5Gi` chỉ là mức dự kiến cần kiểm ngân sách và tài nguyên. Source `chart-source.json` ghi checksum chart và digest image đã quan sát; chart hiện render image theo tag, **chưa pin digest runtime**. Chart tạo Service nội bộ, StatefulSet và ConfigMap; Kustomize riêng tạo ServiceAccount không tự mount token và NetworkPolicy ingress. NetworkPolicy chỉ cho Pod cùng namespace có label `app.kubernetes.io/part-of=nt548-rag` vào TCP 6333; Deployment API và Job restore tương lai cần đúng label. ClusterIP không tự chặn Pod khác; policy có thể cộng dồn với policy khác và không chặn traffic từ node. Cần kiểm allow/deny thật với CNI và RBAC ai được gắn label; NetworkPolicy không thay auth hoặc TLS, hai phần này chưa cấu hình. AppProject/Application Qdrant mới là source dự kiến, chưa bootstrap/Sync hay tạo PVC.

Kiểm offline trên Ubuntu WSL bằng chart đã tải từ upstream và Helm v3 (chỉ render, exit khác 0 khi lỗi):

```bash
python3 infrastructure/kubernetes/ansible/scripts/preview_qdrant_chart.py \
  --helm "$HOME/.local/share/nt548/eso-chart-preview/helm" \
  --chart /mnt/c/Users/MSi/AppData/Local/nt548/qdrant-chart-review/qdrant-1.19.2.tgz
```

Script kiểm checksum chart, AppProject/Application, cấu hình single-node, PVC, Service, non-root/read-only, ServiceAccount, NetworkPolicy và bỏ test hook. Nó không chứng minh chart Argo tải về có checksum đó, image không có CVE, mount EBS hoạt động hay policy được CNI thực thi. Image scan, pin digest, auth/TLS, bootstrap/Sync, kiểm allow/deny và restore/Verify/cleanup còn phải hoàn thiện.

Workflow `qdrant-image-scan.yml` gọi `scan_qdrant_image.py` trên GitHub Actions: tải Trivy 0.76.2 có kiểm checksum, quét image linux/amd64 trực tiếp từ registry theo digest đã quan sát, cập nhật vulnerability DB và lưu report 7 ngày. Trả 1 khi phát hiện HIGH/CRITICAL, 2 khi lỗi hoặc báo cáo thiếu bằng chứng. Run ngày 24/11 của image 1.19.2 có finding và FAIL; xem [checklist](../../evidence/README.md). Bản scan theo digest không bảo đảm chart runtime dùng đúng digest vì chart hiện render theo tag; phải xử lý mối nối này trước Sync. Image scan không thay secret scan, SAST, NetworkPolicy hay kiểm restore.

Workflow được bổ sung bản khảo sát `1.20.2` với digest riêng: quét hai image liên tiếp dùng cùng cache vulnerability DB, đối chiếu SHA của DB giữa hai lần; nếu DB thay đổi hoặc scan lỗi thì dừng. Gate hiện tại vẫn chặn theo image `1.19.2`; kết quả `1.20.2` chỉ để tham khảo và không thay image runtime. Qdrant cho phép snapshot sang minor kế tiếp, nhưng `kb_transfer.py` hiện yêu cầu Qdrant khớp version của bundle; muốn dùng 1.20 cần Phú review contract và thử restore có kiểm chứng. Không sửa metadata bundle để bỏ qua guard.

#### Image Qdrant API-only thử nghiệm

Source [candidate](../../../infrastructure/kubernetes/qdrant-candidate/Dockerfile) thử giữ binary, config, entrypoint và SBOM Rust của Qdrant `1.19.2` từ upstream theo digest, chuyển base sang Wolfi đã pin digest và cài bash/libunwind theo phiên bản. Không copy `/qdrant/static` và tắt static content: **dashboard Qdrant không có**, nhưng frontend ứng dụng RAG là thành phần khác. Đây là lựa chọn cắt chức năng dashboard khỏi candidate để giảm bề mặt tấn công, không xóa SBOM của binary Qdrant để làm đẹp kết quả scan. Không suy 0 CVE chỉ từ việc đổi base.

Workflow `qdrant-hardened-candidate.yml` build image local trên runner, smoke API với dữ liệu giả dưới non-root/read-only, xác minh SHA binary/SBOM, rồi quét image ID bằng Trivy và lưu report. [Run 45386538465](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/actions/runs/45386538465) đã đạt với 0 HIGH/CRITICAL; kết quả theo DB lúc quét. Thay đổi đang chuẩn bị bổ sung lưu image tar sau khi smoke và scan đạt, kèm checksum và identity; **chưa có run kiểm thay đổi này**. Artifact chỉ tồn tại 7 ngày và có thể phát sinh chi phí lưu trữ GitHub tùy gói. Container smoke được dọn sau chạy; không publish image, gọi Bedrock hay thay chart. Nếu chạy tay trên máy có Docker Linux và đủ RAM:

```bash
docker build --pull --platform linux/amd64 --tag nt548-qdrant-candidate:manual infrastructure/kubernetes/qdrant-candidate
bash infrastructure/kubernetes/qdrant-candidate/smoke.sh nt548-qdrant-candidate:manual
python3 infrastructure/kubernetes/qdrant-candidate/scan.py \
  --trivy "$HOME/.local/share/nt548/qdrant-image-review/trivy" \
  --image nt548-qdrant-candidate:manual --cache-dir "$HOME/.cache/nt548-qdrant-candidate" \
  --output "$HOME/qdrant-candidate-report.json"
```

Report phải là đường dẫn mới ngoài repo; scan trả 1 nếu HIGH/CRITICAL và 2 nếu lỗi/thiếu evidence. Run đã đạt chưa chứng minh restore bundle thật hay RBAC/network trên Kubernetes. Image run cũ không được lưu, chưa publish ECR và chưa được chart sử dụng.

Để kiểm archive KB do Phú phát hành mà không giải nén hoặc chạy server, đối chiếu SHA-256 với nguồn Release tin cậy rồi chạy (đường dẫn/SHA bên dưới là ví dụ cụ thể cho release `kb-handoff` ngày 22/11):

```bash
python3 infrastructure/kubernetes/qdrant-candidate/inspect_bundle.py \
  --archive /duong-dan/nt548-kb-ec48164d5b2508de0aad.zip \
  --sha256 03545348fdd3c6ea68f03559e526dd3035dbc834aeaba9610b3928d26fabff5c
```

Script đối chiếu hash archive, danh sách ba file, hash/kích thước và identity từ descriptor/manifest, đồng thời ghi nhận version Qdrant trong descriptor. Đây **không phải** xác nhận runtime recipe hay restore; phải dùng công cụ của Phú để verify vectors và payload sau restore. Checksum chỉ chứng minh file khớp giá trị được đưa vào, cần kiểm nguồn của giá trị ấy.

Quyết định này thay hướng Ansible cấp Secret trực tiếp ngày 03/11 làm đích lâu dài. [Playbook 72](../../../infrastructure/kubernetes/README.md#22-bootstrap-secret-provider-cho-rag) vẫn là công cụ cũ có source/fixture; không tự chạy lại hoặc chuyển owner. Vault, Sealed Secrets, SOPS, Doppler và CSI không được thêm song song vào phạm vi này. ESO tạo Secret tại cluster, đúng mô hình [Argo CD khuyến nghị](https://argo-cd.readthedocs.io/en/stable/operator-manual/secret-management/).

### 1. Developer viết gì, giá trị nằm ở đâu?

Phú vẫn chạy local bằng `.env` riêng dựa trên [`.env.example`](../../../llmops-model-eval-db-design/rag_prototype/.env.example), không commit file thật. Không chép nguyên `.env` lên EC2. Khi triển khai, nhóm phân loại từng tên biến theo [code đọc cấu hình](../../../llmops-model-eval-db-design/rag_prototype/config.py); không tự động đoán biến nào là bí mật. Code hiện nạp `.env` với `override=False`, nên biến do Kubernetes cấp được ưu tiên.

| Biến/khai báo | Nguồn giá trị đích | Ai thay đổi? |
|---|---|---|
| `LLM_PROVIDER`, `AWS_REGION`, `BEDROCK_MODEL_ID`, `QDRANT_URL`, `KB_MANIFEST_PATH` | File `.env.config` không bí mật trong overlay; Kustomize sinh ConfigMap | Phú chốt giá trị/model/provider; developer gửi PR, người vận hành review |
| `AWS_BEARER_TOKEN_BEDROCK` | AWS Secrets Manager; ESO ánh xạ vào Secret `rag-provider-credentials` | Người vận hành cập nhật ngoài Git; Phú phối hợp cấp/thu hồi key |
| Tên Secret, tên key, ARN/đường dẫn nguồn, region, chu kỳ refresh | `SecretStore`, `ExternalSecret` và Deployment trong Git; không có giá trị key | Platform owner review PR |
| Credential database/Qdrant hoặc provider khác | Chỉ thêm khi code thật cần và có thiết kế quyền/vòng đời | Không tạo biến, DB hoặc Secret giả để lấp sơ đồ |

Tên đề xuất cho nguồn AWS là `nt548/rag/dev/provider`, `nt548/rag/staging/provider`, `nt548/rag/production/provider`; tên Secret Kubernetes có thể giống nhau vì khác namespace. Đây là **tên đích**, chưa phải tài nguyên đã tạo. Cùng tên biến không có nghĩa dùng chung credential hoặc đã tách được quota nhà cung cấp.

### 2. Luồng từ Git và AWS tới ứng dụng

```mermaid
flowchart TD
    Git["Git: .env.config + Deployment"] --> Argo["Argo CD render Kustomize"]
    Argo --> CM["ConfigMap có hậu tố hash"]
    Argo --> Deploy["Deployment tham chiếu ConfigMap và Secret"]
    Policy["Git platform: SecretStore + ExternalSecret"] --> Argo
    Argo --> ES["Khai báo ExternalSecret trong rag-dev"]
    Admin["Người vận hành cập nhật key ngoài Git"] --> AWS["AWS Secrets Manager"]
    ES --> ESO["ESO xác thực bằng IAM riêng"]
    AWS -->|"HTTPS; đọc theo chu kỳ"| ESO
    ESO --> Secret["Secret rag-provider-credentials"]
    Secret --> Reloader["Reloader phát hiện giá trị đổi"]
    Reloader -->|"Đánh dấu rollout"| Deploy
    CM --> Pod["Pod mới: Kubernetes cấp biến môi trường"]
    Secret --> Pod
    Deploy --> Pod
    Pod --> App["RAG/AWS SDK đọc đúng tên biến"]
```

1. Developer sửa cấu hình thường, mở PR. Argo CD render overlay đã merge, tạo ConfigMap và Deployment; không cần lấy API key từ AWS trong bước render.
2. Platform owner khai báo `SecretStore` chỉ cách kết nối AWS; `ExternalSecret` chỉ key nguồn cần đọc, key đích và chu kỳ refresh, dự kiến ban đầu `5m` rồi kiểm thực tế.
3. ESO dùng identity được cấp riêng để đọc giá trị trên AWS và ghi Secret đúng namespace. Có YAML `SecretStore` chưa đồng nghĩa đã có IAM hợp lệ.
4. Deployment hướng dẫn Kubernetes lấy trường nào từ ConfigMap/Secret. Kubelet cấp biến trước khi khởi động container; ứng dụng chỉ đọc tên biến, không cần biết giá trị đến từ object nào.
5. RAG không cần quyền `get/list/watch Secrets` qua Kubernetes API để nhận biến đã khai báo. Không mount ServiceAccount token vào app nếu app không cần Kubernetes API. AWS SDK dùng `AWS_BEARER_TOKEN_BEDROCK`; đây là key gọi Bedrock, **không phải** quyền AWS của ESO.

Đoạn sau chỉ minh họa phần container, **không phải manifest đã triển khai**. `rag-config` là tên logic; Kustomize sẽ sửa tham chiếu sang tên có hash:

```yaml
env:
  - name: LLM_PROVIDER
    valueFrom:
      configMapKeyRef:
        name: rag-config
        key: LLM_PROVIDER
  - name: AWS_BEARER_TOKEN_BEDROCK
    valueFrom:
      secretKeyRef:
        name: rag-provider-credentials
        key: AWS_BEARER_TOKEN_BEDROCK
```

`name` ngoài cùng là tên biến trong tiến trình; `name` trong ref là tên resource; `key` là trường cần lấy. Object phải cùng namespace với Pod. `envFrom` là cách nạp hàng loạt key nhưng không tự phân loại hay đổi tên biến. [Kubernetes Secret](https://kubernetes.io/docs/concepts/configuration/secret/), [AWS Bedrock API keys](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-use.html).

### 3. Phân quyền tối giản: hai nhóm người, identity riêng cho công cụ

**IAM** kiểm soát quyền trên AWS; **RBAC** kiểm soát Kubernetes; review/branch protection kiểm soát code mà Argo sẽ triển khai. Không có một role chung thay được cả ba lớp.

| Chủ thể | Quyền cần cấp | Giới hạn cần kiểm |
|---|---|---|
| Người vận hành: trước mắt Phúc; người dự phòng phải được chỉ định riêng | Cập nhật giá trị trên AWS, review platform/production, quản lý quyền bằng tài khoản cá nhân | Không chia sẻ kubeconfig admin, SSH key hoặc tài khoản AWS quản trị cho cả nhóm; quyền đổi IAM tách khỏi thao tác đổi key thường ngày |
| Developer | Sửa code/config qua PR; khi cần, identity quan sát Pod/event/log ở `rag-dev` | Không đọc Secret; không exec/tạo workload/đổi RoleBinding ở production; log ứng dụng phải che credential |
| Jenkins PR/source | Đọc SCM cần thiết, test/scan không có runtime key | Không quyền AWS model, Secrets Manager, deploy hoặc promotion; nhánh/label agent không phải ranh giới bảo mật |
| Jenkins trusted release/promotion | Push đúng ECR repo; bot mở PR đúng paths | Không đọc runtime key; không bypass reviewer hoặc tự apply workload |
| Argo CD | Đồng bộ kinds/source/namespace được AppProject cho phép | Không cần IAM đọc Secrets Manager; không tạo YAML Secret chứa giá trị provider; AppProject không thay thế Kubernetes RBAC |
| ESO cho `rag-dev` | IAM `GetSecretValue`/`DescribeSecret` trên đúng ARN dev; đồng bộ Secret trong `rag-dev` | Dùng namespace-scoped RBAC; không quyền ghi/xóa nguồn AWS, không đọc nguồn production. Chỉ thêm `kms:Decrypt` đúng key khi cấu hình KMS thực tế yêu cầu |
| Reloader | Đọc/watch Secret được theo dõi và patch workload liên quan trong namespace được giao | Không quyền đọc AWS; không cluster-admin. Controller này có thể thấy giá trị Secret, nên cũng là thành phần tin cậy cần giới hạn phạm vi |
| RAG API | Nhận đúng biến runtime đã tham chiếu; quyền dữ liệu riêng nếu cần | Không cấp RBAC đọc Secret hay IAM quản trị; env dev không dùng credential production |

`get`, `list` và `watch` Secrets đều có thể lộ dữ liệu. Người sửa được Deployment/image hoặc tạo Pod cũng có thể đưa Secret vào Pod để lấy giá trị. Vì vậy, PR đổi code production, `SecretStore`, `ExternalSecret`, ServiceAccount và RBAC phải được review; cần kiểm enforcement/bypass trên GitHub thật, không chỉ thêm CODEOWNERS rồi tuyên bố đã bảo vệ. Quyền quản trị cluster/node vẫn là quyền tin cậy cao có thể tiếp cận credential. [RBAC good practices](https://kubernetes.io/docs/concepts/security/rbac-good-practices/).

Bắt đầu bằng ESO scoped vào `rag-dev`; không bật `ClusterSecretStore`, `ClusterExternalSecret` hay `PushSecret` nếu không dùng. Khi mở rộng, thiết kế IAM/store và phạm vi controller theo môi trường rồi kiểm từ chối truy cập chéo; tên role/namespace khác nhau tự nó không bảo đảm isolation. [ESO security](https://external-secrets.io/latest/guides/security-best-practices/).

Source dev tách controller chính và cert controller: Role của controller chính ở `rag-dev`; cert controller chỉ đọc/sửa Secret TLS của nó tại `external-secrets`, còn ClusterRole chỉ có metadata CRD/webhook. `scopedNamespace` không tự sửa RBAC của cert controller. [Nguồn values/RBAC và preview](../../../infrastructure/kubernetes/README.md#24-xem-trước-chart-eso-và-cấu-hình-dev-trên-laptop) phải đi cùng nhau; local render chưa chứng minh quyền/handshake trên cluster.

**Identity đã chốt hướng ngày 16/11/2026:** người vận hành chọn OIDC qua bucket S3 riêng để ESO dùng credential tạm trên Kubernetes tự dựng. Lân/Vân review phạm vi IAM/control plane trước Apply; phải kiểm hết hạn và đọc chéo trước nghiệm thu. Không mặc định có EKS Pod Identity/IRSA, không đưa access key dài hạn vào Git, không mở rộng role ECR của worker để mọi Pod đọc secrets. [ESO AWS authentication](https://external-secrets.io/latest/provider/aws-access/).

Phương án dùng bucket S3 riêng `nt548-g5-oidc-public-682849160611-a7c9` chỉ cho public GET hai object `.well-known/openid-configuration` và `openid/v1/jwks`. Đây là tài liệu xác minh chữ ký, không chứa API key, token hoặc private key; bucket state giữ kín. [Root identity](../../../infrastructure/terraform/enviroment/secrets/README.md) gọi module đã có mock tests, dùng state key riêng `nt548/secrets/infrastructure.tfstate` và runner Plan/Apply/Verify. Module tạo metadata Secret dev, IAM role/policy và OIDC/S3; **không** có `aws_secretsmanager_secret_version`, access key hoặc instance profile. Trạng thái saved Plan/Apply nằm ở [SEC-02 và nhật ký](../../evidence/README.md), không sao chép tiến độ vào thiết kế.

[Playbook 73](../../../infrastructure/kubernetes/README.md#23-chuẩn-bị-public-oidc-cho-eso-dev) đọc discovery/JWKS và argv API server; Plan không ghi, Export chỉ tạo public documents trong Linux home ngoài Git, Verify so lại. [Playbook 74](../../../infrastructure/kubernetes/README.md#25-cấu-hình-issuer-oidc-trên-control-plane) có Plan/Apply/Verify riêng: giữ signing key tại cluster, thêm issuer public đứng đầu và giữ issuer cũ để nhận token cũ, đồng thời giữ API audience nội bộ; `sts.amazonaws.com` chỉ dành cho TokenRequest AWS. Role trust dùng `StringEquals` đúng `system:serviceaccount:rag-dev:eso-aws-reader` và audience STS. Root AWS không tự sửa API server. Script 74 backup ngoài thư mục static Pod và phục hồi bản gốc khi migration không đạt readiness; source automation chưa thay thế kết quả Apply/STS thật ở SEC-02. [AWS self-hosted OIDC](https://github.com/aws/amazon-eks-pod-identity-webhook/blob/master/SELF_HOSTED_SETUP.md), [Kubernetes ServiceAccount tokens](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/).

### 4. Base64, mã hóa và nơi vẫn có thể đọc giá trị

| Lớp | Bảo vệ cần có | Không được suy diễn |
|---|---|---|
| AWS Secrets Manager | Mã hóa giá trị bằng cơ chế AWS KMS; IAM giới hạn người cập nhật/đọc, audit | ESO không tự cấp hoặc gia hạn key Bedrock |
| Đường truyền | HTTPS/TLS được xác minh; không tắt kiểm chứng để chạy qua lỗi | Base64 không bảo vệ dữ liệu trên mạng |
| Kubernetes API/etcd | RBAC và cấu hình encryption at rest; quản lý/backup khóa giải mã ngoài Git | `data` Base64 không chứng minh etcd được mã hóa; EBS encryption không thay quyền API |
| Container/log/backup | Giới hạn exec/node admin; không dump env/Secret; backup có mã hóa và kiểm restore | App phải dùng được giá trị thật; người có quyền API hợp lệ vẫn đọc được dù etcd đã mã hóa |

Khi triển khai encryption at rest phải kiểm API server thật, bảo vệ khóa và ghi lại các Secret cũ để chúng được mã hóa; chỉ thêm cấu hình không tự viết lại dữ liệu cũ. Đây là thay đổi control plane cần Plan/Apply/Verify và phương án phục hồi riêng, chưa thực hiện trong đợt tài liệu này. [Kubernetes encryption](https://kubernetes.io/docs/tasks/administer-cluster/encrypt-data/), [Secrets Manager encryption](https://docs.aws.amazon.com/secretsmanager/latest/userguide/security-encryption.html).

### 5. Thay đổi ConfigMap và Secret sau khi hệ thống đã dựng

**ConfigMap — cách C:** sửa `.env.config` không bí mật → PR/review/merge → Argo render Kustomize → ConfigMap có hash mới → tham chiếu trong Pod template đổi → rolling update. Giữ `disableNameSuffixHash` mặc định `false`; không tự ghép hash. Đây là tự động kích hoạt rolling update, không phải hot reload. Không để Reloader xử lý lại ConfigMap đã có cơ chế này. [Kustomize generators](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/).

**Secret:** người vận hành và Phú chuẩn bị key mới hợp lệ → cập nhật giá trị trên AWS ngoài Git → ESO tới chu kỳ đọc, cập nhật Secret → Reloader đánh dấu rollout → Pod mới nhận env mới → kiểm readiness và ứng dụng → mới thu hồi key cũ. Không rebuild image hoặc commit giá trị vì chỉ đổi runtime key. Nếu ESO sync lỗi, dừng thao tác thu hồi key; không coi Secret còn tồn tại là đã nhận bản mới. Nếu key mới không dùng được, phục hồi phiên bản nguồn còn hợp lệ theo runbook rồi đợi sync/rollout và xác minh lại; key đã bị thu hồi ở provider không thể sống lại chỉ bằng rollback AWS version.

ESO đồng bộ dữ liệu, không tự đổi mật khẩu ở DB/provider. Biến env trong Pod đang chạy không tự đổi; mount file chỉ có ích khi app hỗ trợ đọc lại, và `subPath` không nhận cập nhật tự động. Trước khi gọi model thật phải phối hợp Phú và kiểm ngân sách: giới hạn 50 USD là ràng buộc vận hành cần cơ chế theo dõi/chặn riêng, không phải chức năng của ESO. Secrets Manager còn có phí lưu/API kể cả khi tắt EC2; review [giá AWS](https://aws.amazon.com/secrets-manager/pricing/) trước khi tạo tài nguyên.

Argo giữ nguồn desired state của Deployment; Reloader chỉ được giao trường annotation runtime để rollout. Khi triển khai, chọn `annotations` strategy của phiên bản đã pin, xác định đúng field và cấu hình Argo ignore khác biệt hẹp/`RespectIgnoreDifferences` khi cần. Không ignore toàn bộ `spec.template` hoặc dùng cờ `restart` dành cho Argo Rollouts lên Deployment thường. RBAC `patch` không giới hạn được từng field; giới hạn annotation là hợp đồng controller/GitOps phải kiểm, không phải RBAC đã cưỡng chế. Phải thử Argo self-heal để không có vòng lặp rollout/sync. [Reloader](https://github.com/stakater/Reloader), [Argo diffing](https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/).

### 6. Đặt source ở đâu, ai sở hữu và chuyển từ Ansible ra sao?

| Phần | Nguồn/owner đích |
|---|---|
| Secret container AWS, IAM và identity AWS đã được review | Terraform ở root/module phù hợp vòng đời đã chốt; không tạo private key hoặc đưa giá trị provider vào state/saved plan |
| Giá trị bí mật thật | Người vận hành cập nhật AWS qua cơ chế nhập riêng đã kiểm, không truyền key trong command args/history, Git hoặc CI logs |
| ESO, CRDs, values và RBAC phụ trợ | `gitops/platform/external-secrets/`: chart upstream pin 2.15.0 + values, RBAC tự viết qua Kustomize trong `rbac/`; Application/AppProject có source trong `gitops/bootstrap/`, bootstrap/Sync xem SEC-02; Argo quản lý sau handoff |
| Reloader | `gitops/platform/reloader/` **[đích chưa tạo]**; chart pin version/values trong Git, Argo quản lý; bootstrap Application theo quy trình hiện có |
| IAM/store binding, ExternalSecret và quyền platform | `gitops/platform/environments/dev/` đã có source Kustomize; staging/production **[đích chưa tạo]**. Application/AppProject dev riêng; giới hạn quyền sửa nguồn platform này |
| App chung và cấu hình thường từng môi trường | `gitops/apps/rag/base/`, `gitops/environments/{dev,staging,production}/` **[đích chưa tạo]**; Kustomize qua Argo |
| Secret `rag-provider-credentials` sau handoff | ESO; không Ansible/Helm/Kustomize/kubectl cùng ghi giá trị |
| Mã hóa API server/etcd | Ansible domain bootstrap/control plane; khóa thật ngoài Git; Argo không quản lý static Pod API server |

#### 6.1. Manifest nhóm tự viết để kết nối AWS và lấy key cho RAG dev

**Owner:** Phúc chuẩn bị; Lân/Vân review IAM/RBAC, Phú xác nhận biến provider. Năm file dưới đây **đã có source local** tại `gitops/platform/environments/dev/`; kết quả publish/bootstrap/Sync theo SEC-02. Nguồn dùng Kustomize và được Argo CD quản lý sau review/bootstrap; đây không phải các template phải tự viết lại trong chart ESO.

| Object khai báo | Dùng để làm gì? | File nguồn |
|---|---|---|
| **ServiceAccount `eso-aws-reader`** trong `rag-dev` | Danh tính được IAM role dev tin cậy; `SecretStore` tham chiếu tài khoản này để xác thực AWS bằng token ngắn hạn | `eso-aws-reader.yaml` |
| **Role + RoleBinding cho TokenRequest** trong `rag-dev` | Cho controller `external-secrets/nt548-eso-dev` xin token của **đúng ServiceAccount `eso-aws-reader`**; chỉ cấp `create` trên `serviceaccounts/token` với `resourceNames: [eso-aws-reader]`, không cấp quyền xin token tùy ý | `eso-token-request-rbac.yaml` |
| **SecretStore** trong `rag-dev` | Khai báo AWS Secrets Manager, region `ap-southeast-1` và tham chiếu `eso-aws-reader` để xác thực | `rag-secret-store.yaml` |
| **ExternalSecret** trong `rag-dev` | Đọc nguồn AWS `nt548/rag/dev/provider`, lấy trường `AWS_BEARER_TOKEN_BEDROCK`, đồng bộ thành Kubernetes Secret đích `rag-provider-credentials` | `rag-provider-external-secret.yaml` |
| **Kustomization** | Gom bốn file trên thành một nguồn để Argo CD render và triển khai | `kustomization.yaml` |

`external-secrets/nt548-eso-dev` là ServiceAccount của Pod controller do chart tạo; `rag-dev/eso-aws-reader` là danh tính AWS được `SecretStore` tham chiếu, không cần Pod riêng. Không đồng nhất hai tài khoản hoặc tự đổi subject IAM đã chốt khi triển khai.

Git chỉ lưu cấu hình và tham chiếu; giá trị API key thật vẫn ở AWS Secrets Manager. Không thêm manifest chứa giá trị của Secret đích: ESO tạo/cập nhật `rag-provider-credentials`, Deployment RAG chỉ tham chiếu Secret đó để nhận biến môi trường. Có danh mục này chưa đồng nghĩa đã cấu hình issuer/STS, cài ESO hoặc nghiệm thu đồng bộ Secret; các cổng triển khai ở mục 7 vẫn áp dụng.

`platform-external-secrets` cài controller và RBAC đi kèm; `platform-rag-dev-secrets` áp dụng identity/`SecretStore`/`ExternalSecret` tại `rag-dev`, với AppProject chỉ cho các kinds này, không Deployment/Secret chứa giá trị hoặc tài nguyên cấp cluster. Application chart dùng server-side apply cho CRD lớn; ignore chỉ data của Secret TLS và caBundle của hai validating webhook do cert controller quản lý. Namespace `external-secrets` thuộc nguồn `platform-namespaces` hiện có, không để chart tạo thêm cùng object. CRD live chỉ hỗ trợ lọc tên ở cluster whitelist; namespace whitelist theo kind, nên vẫn phải review source và kiểm RBAC thực.

Platform Application áp dụng `SecretStore`/`ExternalSecret` đúng namespace trước khi app cần Secret; kiểm CRDs/controller rồi Store/ExternalSecret Ready và Secret tồn tại. Không suy sync-wave giữa hai Application là đã bảo đảm thứ tự/sẵn sàng.

Nếu Secret chưa có, ESO tạo mới sau khi quyền đạt. Nếu đã do playbook 72 quản lý, phải đối soát metadata/owner, backup mã hóa và thử phục hồi, dừng đường ghi Ansible, lập kế hoạch bàn giao owner có review rồi mới bật ESO reconcile. Không tự force nhận object hoặc xóa Secret đang phục vụ. Không để auto-prune/xóa ExternalSecret hoặc gỡ chart làm mất Secret mà chưa review ownerReferences/garbage collection; `deletionPolicy: Retain` không tự bảo vệ mọi trường hợp xóa ExternalSecret.

### 7. Triển khai theo từng cổng và bằng chứng phải có

1. **Chốt đầu vào:** Phú xác nhận tên biến/model/provider; Lân/Vân chốt identity, quyền đọc đúng ARN và chi phí. Chưa giải quyết identity thì chưa cài kết nối AWS thật.
2. **Chuẩn bị source và automation:** Terraform cho AWS, Helm values/Applications cho add-on, Kustomize cho khai báo và RBAC; tự động hóa nhập/cập nhật giá trị, preflight, Plan/Apply/Verify bằng entrypoint domain đã kiểm. Fixtures phải chặn sai account/env/owner, key trong log/state và chạy lại sai. Entry point chỉ ghi nhận khi thực sự đã có; phần chưa triển khai phải giữ rõ trạng thái, không in lệnh placeholder như thể đã dùng được.
3. **Plan → Apply → Verify riêng ở `rag-dev`:** kiểm IAM/RBAC bằng identity thực; developer không đọc Secret/exec production/sửa store; ESO dev không đọc nguồn production; app không đọc Secret qua API. Không dump Secret hoặc dùng quyền admin để thay bằng chứng identity bị giới hạn.
4. **Thử giá trị giả không gọi model:** kiểm ESO Ready, lỗi IAM bị báo rõ, Secret đổi qua chỉ dấu không chứa giá trị, rollout Pod, readiness và Argo còn Synced/Healthy. Đổi ConfigMap tạo hash mới; đổi Secret không rebuild image; không sinh vòng lặp restart.
5. **Thử phục hồi và vận hành:** kiểm giữ phiên bản nguồn, lỗi sync/rollback/handoff/prune, backup encryption key và kế hoạch khôi phục etcd. Chỉ sau đó cấp key thật, phối hợp Phú trước một smoke model có ngân sách; không tự gọi Bedrock vì kiểm Secret thành công.
6. **Mở rộng môi trường:** dùng role/store/credential riêng và kiểm chặn đọc chéo lại ở staging/production; ghi identity, commit, resource version/run và kết quả đã che dữ liệu vào SEC-02, không tick chỉ vì YAML render được.

## Chọn một nguồn cho từng phần

| Cần thiết kế gì? | Nguồn chính |
|---|---|
| Flow tích hợp, rollout và rollback | [Overview §11](../../architecture/overview.md#11-gitops-rollout-và-rollback), [CI/CD](../devsecops/ci-cd-design.md) |
| Ba môi trường và approval/isolation | [Environments](../../architecture/environments.md) |
| Bootstrap AppProject/Application đầu tiên, review diff và sync ba Namespace | [Cụm 60 cạnh code](../../../infrastructure/kubernetes/README.md#12-argo-cd-quản-lý-ba-namespace-đầu-tiên); Ansible giữ object bootstrap, Argo nhận ba Namespace |
| RAG và ba môi trường | [Thiết kế môi trường](../../architecture/environments.md#4-cấu-trúc-repository-và-ownership): Kustomize `base` + ba overlay là **đích chưa triển khai**; mỗi overlay render/validate riêng trước PR và Argo Sync |
| `.env`, ConfigMapGenerator, ESO, quyền và đổi key | [Thiết kế cấu hình/Secret](#env-config-secret); bảng quyền, ownership, điều kiện identity và các cổng triển khai ở cùng một nguồn |
| Add-on bên thứ ba | Jenkins và Metrics Server là Helm chart với `values.yaml` trong Git; [Application Jenkins](../../../gitops/bootstrap/jenkins-application.yaml) còn ghép storage Kustomize trong cùng Application nhưng mỗi object chỉ có một owner |
| Metrics Server và TLS hai chiều | [Bước 65–67 cạnh code](../../../infrastructure/kubernetes/README.md#18-bootstrap-application-metrics-server-trong-argo-cd); chart pin version, values chứa CA công khai, Secret TLS ở bootstrap, workload/APIService do Argo quản lý sau sync |
| HTTP live/ready/startup, diagnostics, probe tests | [Health checks](health-checks.md) |
| SLI/SLO, error budget, alerts, incident, chaos/recovery | [Reliability strategy](reliability-strategy.md) |
| OS/cluster, etcd/PKI và tài nguyên lab | [Baseline](../infrastucture/kubernetes-on-ec2.md), [Ansible](../infrastucture/ansible-bootstrap.md), [AWS constraints](../../architecture/aws-account-constraints.md) |

Bản SRE architecture tổng hợp trước đây được gộp vào trang này và các nguồn trên để tránh lặp cùng sơ đồ, health contract, SLO và timeline. Lịch/người bàn giao dùng [execution plan](../../project/execution-plan.md); tiêu chí thiết kế không tự chứng minh đã triển khai.
