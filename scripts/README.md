# Danh mục script của đồ án

**Cập nhật:** 18/11/2026. **Đầu mối danh mục/quy ước:** Tường Vân; owner từng phần ở bảng dưới. Thiết kế chung: [kiến trúc automation](../docs/architecture/automation.md). Quy ước cho trợ lý trong repo: [AGENTS.md](../AGENTS.md).

Đây là điểm tìm lệnh cho cả nhóm. Dùng [ops.ps1](../ops.ps1) ở gốc để gọi task ngắn; script chuyên môn vẫn nằm cạnh code mà nó quản lý. `scripts/setup/` chứa checker laptop, `scripts/quality/` chứa kiểm source, `scripts/tests/` chứa runners. Các lệnh vận hành `ops.ps1` chạy bằng PowerShell **7.2+**; lint PowerShell cần **7.2.11+**. Probe Bash chạy trên EC2 được ghi riêng.

PVC ledger Bedrock dev dùng playbook domain `88-bootstrap-rag-budget.yml` và `89-sync-rag-budget.yml`, tách Plan/Apply/Verify; xem [hướng dẫn Kubernetes](../infrastructure/kubernetes/README.md#chuẩn-bị-pvc-riêng-cho-ledger-rag-dev). Gắn PVC vào RAG mock qua [playbook 85](../infrastructure/kubernetes/README.md#gắn-pvc-ledger-vào-rag-dev-vẫn-dùng-mock), với Plan/Apply/Verify riêng; bước gắn có thể cấp EBS tính phí. Các playbook chưa khởi tạo ledger hay bật Bedrock.

Khởi tạo ledger dùng `manage_rag_budget_init.py` theo [hướng dẫn Kubernetes](../infrastructure/kubernetes/README.md#khởi-tạo-một-lần-ledger-cho-rag-dev); Plan/Apply/Verify riêng, không ghi đè ledger và không gọi Bedrock.

## 0. Chọn việc cần làm

Từ gốc repo, bắt đầu bằng lệnh chỉ hiện hướng dẫn, không gọi AWS/Terraform:

```powershell
pwsh -NoProfile -File .\ops.ps1 help
```

Trong terminal PowerShell 7 có thể viết ngắn `./ops.ps1 help`. Các ví dụ dùng `pwsh -NoProfile -File` để chạy trong process riêng và nhận exit code rõ ràng. Từ thư mục khác, gọi đường dẫn tuyệt đối tới `ops.ps1`; không cần đổi working directory.

| Bạn muốn làm gì? | Lệnh từ gốc repo | Chạy ở đâu / tác động |
|---|---|---|
| Chuẩn bị Reloader dev | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-reloader-dev.yml` | WSL sau preflight; mặc định Plan hai object Argo, chưa cài controller hay đổi Secret. Chart pin/hash + namespace/RBAC được kiểm local; [runbook](../infrastructure/kubernetes/README.md#reloader-dev-bootstrap-trước-khi-thử-xoay-secret). |
| Quét/Sync Reloader dev | `python3 infrastructure/kubernetes/ansible/scripts/reloader_image.py --help`; `ansible-playbook infrastructure/kubernetes/ansible/playbooks/89-sync-reloader-dev.yml -e "reloader_sync_scan_bundle=$RELOADER_SCAN_BUNDLE"` | Scan trên CI user jenkins; Plan/Apply/Verify qua Argo từ WSL, năm object, không đổi Secret/RAG. Cần artifact ngoài Git, review source/state SHA; [runbook](../infrastructure/kubernetes/README.md#sync-reloader-dev-image-gate-và-quyền-hiệu-lực). |
| Pilot image RAG Sydney | `python llmops-model-eval-db-design/rag_prototype/scripts/publish_sydney_candidate.py --help` | PowerShell; Plan build/scan từ commit sạch, Apply push ECR, Verify đọc digest; input và giới hạn tại [runbook](../llmops-model-eval-db-design/rag_prototype/README.md#pilot-image-ecr-sydney). Không thay Jenkins CI. |
| Quyền ECR cho CI agent | `pwsh -NoProfile -File ./ops.ps1 ci plan -EnableEcrPush -PlanName ci-ecr-push.tfplan -UseWslTerraform -AwsProfile nt548-new` | PowerShell; Plan IAM/profile qua Terraform CI, Apply saved plan và Verify là bước riêng. Quyền trên repository dùng chung bao phủ mọi image; [runbook](../infrastructure/terraform/enviroment/ci/README.md#quyền-ecr-cho-agent-sydney). |
| EBS CSI Sydney | `python3 infrastructure/kubernetes/ansible/scripts/scan_ebs_csi_images.py --help` | WSL; quét sáu digest, cùng DB, không đổi cluster; bootstrap/Sync và điều kiện tại [runbook CSI](../infrastructure/terraform/enviroment/ebs-csi-sydney/README.md). |
| Thử PVC EBS Sydney | `python3 infrastructure/kubernetes/ansible/scripts/manage_ebs_smoke.py --help` | WSL; Plan, thử ghi/đọc và dọn ổ thử tách riêng; có chi phí, [runbook CSI](../infrastructure/terraform/enviroment/ebs-csi-sydney/README.md#bài-thử-pvcebs-wsl-sau-khi-csi-verify-đạt). |
| Preview/bootstrap/Sync Qdrant dev | `python3 infrastructure/kubernetes/ansible/scripts/preview_qdrant_chart.py --help` | WSL; render chart, bootstrap và Sync bằng Ansible Plan/Apply/Verify riêng; Sync có thể tạo EBS tính phí. Source Sync đang review, [hướng dẫn](../docs/engineering/gitops/README.md#chuẩn-bị-qdrant-dev-trên-sydney). |
| Kiểm gói tri thức RAG | `python infrastructure/kubernetes/ansible/scripts/inspect_kb_handoff.py --help` | Windows/WSL; chỉ đọc archive và corpus, không giải nén hay kết nối Qdrant. [Hướng dẫn](../infrastructure/kubernetes/README.md#kiểm-bundle-kb-trước-khi-restore). |
| Nhận bundle vào Job restore RAG | `python3 infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py --help` | WSL; Plan, gửi bundle (sẽ ghi Qdrant), Verify tách biệt qua SSH; trạng thái tại checklist. [Runbook](../infrastructure/kubernetes/README.md#kiểm-bundle-kb-trước-khi-restore). |
| Bootstrap/Sync Argo Job KB dev | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/84-manage-kb-restore.yml` | WSL, sau preflight; mặc định chỉ Plan bootstrap. Apply bootstrap/Sync và Verify tách riêng; [runbook](../infrastructure/kubernetes/README.md#kiểm-bundle-kb-trước-khi-restore). |
| Quét image RAG trên worker | `python3 infrastructure/kubernetes/ansible/scripts/scan_rag_worker.py --help` | WSL; kiểm digest ECR, quét image cache trên worker với giới hạn tài nguyên, lưu report và dọn riêng cache đã kiểm; [runbook](../infrastructure/kubernetes/README.md#quét-image-rag-bằng-worker-1). |
| Chuẩn bị manifest runtime KB | `python3 infrastructure/kubernetes/ansible/scripts/prepare_rag_runtime_manifest.py --help` | WSL; kiểm bundle/receipt/log Verify rồi ghi manifest không bí mật, không đổi cluster. [Runbook](../infrastructure/kubernetes/README.md#rag-api-dev-qua-argo-cd). |
| Preview RAG API dev | `python3 infrastructure/kubernetes/ansible/scripts/preview_rag_api.py --help` | WSL; render và kiểm Kustomize cục bộ, không đổi cluster. [Runbook](../infrastructure/kubernetes/README.md#rag-api-dev-qua-argo-cd). |
| Quét lại image RAG đã publish | `python3 ci/refresh-rag-image-scan.py --help` | CI agent, user Jenkins. Đọc receipt và archive gốc, tải DB riêng, quét và tạo bộ evidence mới ngoài Git. [Runbook](../infrastructure/kubernetes/README.md#nạp-secret-giả-vào-rag-dev). |
| Bootstrap/Sync RAG API dev | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml` | WSL sau preflight; Plan/Apply/Verify riêng, bootstrap update dùng UID/spec/resourceVersion, không force. Helper kubectl chung đặt timeout trước args để exec không truyền nhầm timeout vào chương trình trong Pod. Sync cần publication/report/DB/ECR; thêm mode chỉ nối Secret giả với guard ESO/Reloader/value/version, không đổi image/config/PVC. [Runbook](../infrastructure/kubernetes/README.md#nạp-secret-giả-vào-rag-dev). |
| Smoke RAG API mock | `python3 infrastructure/kubernetes/ansible/scripts/smoke_rag_api.py --help` | WSL sau Sync; readiness/version/retrieval. `--require-fake-secret` yêu cầu ref và so kín env fixture trong Pod trước HTTP; không in Secret hoặc gọi Bedrock. [Runbook](../infrastructure/kubernetes/README.md#nạp-secret-giả-vào-rag-dev). |
| Tunnel RAG API cho frontend local | `bash infrastructure/kubernetes/scripts/rag/open-api-tunnel.sh <PUBLIC_IP_CONTROL_PLANE> <KNOWN_HOSTS_FILE>` | WSL; kiểm UID cluster/Service và SSH host key, chỉ mở `127.0.0.1:18000`, Ctrl+C dừng; không đổi cluster. [Hướng dẫn](../frontend/README.md#thử-frontend-local-với-rag-dev-trên-cluster). |
| Smoke frontend với cluster dev | `pwsh -NoProfile -File ./frontend/scripts/Test-ClusterDemo.ps1` | Windows; sau khi mở tunnel và Vite localhost, chỉ gửi câu hỏi thử khi version báo dev/mock. [Hướng dẫn](../frontend/README.md#thử-frontend-local-với-rag-dev-trên-cluster). |
| Plan IAM reader ESO dev | `python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/manage_reader.py --action plan --aws-cli /usr/local/bin/aws` | Ubuntu WSL; STS và Terraform plan, có S3 lock; xem [hướng dẫn](../infrastructure/terraform/enviroment/eso-reader-sydney/README.md) |
| Thử giá trị giả cho ESO dev | `python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/smoke_secret_value.py --action plan --aws-cli /usr/local/bin/aws` | Ubuntu WSL; Plan chỉ đọc, Apply tạo một version giả trên AWS; xem [hướng dẫn](../infrastructure/terraform/enviroment/eso-reader-sydney/README.md#thử-phiên-bản-secret-giả-cho-eso) |
| Kiểm công cụ cho Terraform | `pwsh -File ./ops.ps1 check -Scope Bootstrap` | Laptop; chỉ lệnh version |
| Tạo mẫu inputs S3 state | `pwsh -File ./ops.ps1 state prepare` | Laptop; tạo file local nếu thiếu |
| Kết nối state đã có trên máy mới | `pwsh -File ./ops.ps1 state connect` | Laptop; init backend và kiểm AWS/plan |
| Kiểm S3 state hiện có | `pwsh -File ./ops.ps1 state verify` | Laptop; đọc AWS/state và plan, có S3 lock |
| Tạo bootstrap mới | `pwsh -File ./ops.ps1 state create` | Tạo bucket rồi backup/migrate/verify; có prompt và chi phí nếu có |
| Chuyển state local có sẵn lên S3 | `pwsh -File ./ops.ps1 state migrate` | Backup ngoài repo, migration có prompt |
| Tạo/kiểm cặp SSH key ngoài repo | `pwsh -File ./ops.ps1 key create` | Laptop; keygen có prompt, giữ cặp đã có |
| Xem kế hoạch network/compute | `pwsh -File ./ops.ps1 infra plan -PlanName shared.tfplan` | Laptop; init/validate/plan, lưu plan/receipt; chưa apply |
| Áp dụng đúng plan đã review | `pwsh -File ./ops.ps1 infra apply -PlanName shared.tfplan` | Thay đổi AWS, có thể bắt đầu tính phí EC2 |
| Kiểm Terraform không còn drift | `pwsh -File ./ops.ps1 infra verify` | Refresh/plan; phải no-change; có S3 lock |
| Đổi IP quản trị /32 | `pwsh -File ./ops.ps1 infra plan -PlanName admin-ip.tfplan -RotateAdminCidr` | Chỉ plan hai cặp rule SSH/API; review rồi Apply riêng với cùng cờ; [hướng dẫn](../infrastructure/terraform/enviroment/shared/scripts/README.md#9-đổi-ip-quản-trị-khi-ssh-timeout) |
| Xem EC2 health | `pwsh -File ./ops.ps1 infra status` | Đọc AWS cho đúng IDs từ state; chưa kiểm SSH/Kubernetes |
| Xem output nodes trong state | `pwsh -File ./ops.ps1 infra outputs` | IP có thể là snapshot cũ sau stop/start |
| Lập kế hoạch EC2 CI agent | `pwsh -File ./ops.ps1 ci plan -PlanName ci-agent.tfplan` | Terraform CI state riêng; lưu plan để review, chưa Apply |
| Áp dụng kế hoạch EC2 CI đã review | `pwsh -File ./ops.ps1 ci apply -PlanName ci-agent.tfplan` | Có thể tạo máy CI và tính phí; không tự Plan |
| Kiểm state hoặc xem output CI | `pwsh -File ./ops.ps1 ci verify` / `ci outputs` | Verify đọc AWS/Terraform; outputs đọc Terraform state |
| Xem, bật hoặc dừng máy CI | `pwsh -File ./ops.ps1 ci status` / `ci start -WhatIf` / `ci stop -WhatIf` | Status/WhatIf chỉ đọc; bỏ WhatIf ở start/stop sẽ đổi trạng thái EC2 |
| Plan Helm controller cho GitHub webhook | `python3 infrastructure/jenkins/scripts/plan-github-webhook.py --help` | WSL. Render chart đã pin từ commit Argo hiện tại và image từ ECR Verify. [Runbook](../infrastructure/jenkins/README.md#nhận-github-webhook-cho-ci-main) |
| Kiểm trigger webhook Jenkins main | `python3 infrastructure/jenkins/scripts/check-main-webhook.py --help` | WSL, tunnel HTTPS localhost; Plan/Verify đọc cấu hình job, không kích hoạt build. |
| Publish image Cloudflare Tunnel | `python infrastructure/jenkins/scripts/publish-cloudflared-ecr.py --action plan` | Windows PowerShell; Plan/Apply/Verify riêng, người vận hành tự Apply; không deploy. [Runbook](../infrastructure/jenkins/README.md#token-cho-cloudflare-tunnel-jenkins-chuẩn-bị-chưa-triển-khai) |
| Lấy public cert TLS cho Jenkins Tunnel | `python3 infrastructure/jenkins/scripts/capture_jenkins_origin_ca.py --control-host <IP>` | WSL sau SSH preflight; chỉ đọc cert công khai qua SSH forward và ghi `.crt` để review, không sửa cluster/Secret. [Runbook](../infrastructure/jenkins/README.md#chứng-chỉ-tls-công-khai-cho-jenkins-origin) |
| Lưu token Cloudflare Tunnel Jenkins | `python3 infrastructure/jenkins/scripts/capture-cloudflare-tunnel-token.py` | WSL; prompt ẩn, lưu ngoài Git mode 0600, không kết nối Cloudflare. [Runbook](../infrastructure/jenkins/README.md#token-cho-cloudflare-tunnel-jenkins-chuẩn-bị-chưa-triển-khai) |
| Lưu token và kiểm HTTPS cho giao diện quản trị | `capture-cloudflare-tunnel-token.py --admin-tunnel-id TUNNEL_UUID` và `verify-admin-ui-access.py --team TEAM_NAME` trong `infrastructure/jenkins/scripts/` | Lưu riêng token trong WSL. Lệnh Verify chỉ kiểm Cloudflare Access từ phiên chưa đăng nhập và baseline webhook. [Runbook](../infrastructure/jenkins/README.md#giao-diện-jenkins-và-argo-cd-qua-cloudflare-access) |
| Bootstrap Secret Cloudflare Tunnel | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/90-bootstrap-jenkins-tunnel-secret.yml` | WSL; mặc định Plan. Apply/Verify riêng, chỉ tạo Secret, chưa cài connector; xem runbook Jenkins. |
| Bootstrap Argo cho Cloudflare Tunnel | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml` | WSL; mặc định Plan cho tunnel webhook. Thêm `-e tunnel_bootstrap_target=admin-ui` để Plan cho Jenkins/Argo CD UI. Apply/Verify riêng. [Runbook](../infrastructure/jenkins/README.md#bootstrap-connector-cloudflare-tunnel-qua-argo-cd) |
| Đo Jenkins/worker-2/agent khi job chạy | `bash infrastructure/jenkins/scripts/capture-resource-snapshot.sh --help` | WSL; kubectl Metrics API + SSH strict host key; CSV chỉ lưu ngoài repo, không gọi AWS hoặc sửa cluster; [runbook](../infrastructure/jenkins/README.md#7-đo-controller-worker-2-và-agent-trong-một-job) |
| Dự toán lab theo giá/giờ đã xác minh | `pwsh -File ./infrastructure/terraform/scripts/Get-LabCostEstimate.ps1 -InputPath <JSON>` | Laptop; chỉ đọc JSON giá người dùng nhập, không gọi AWS; [hướng dẫn](../infrastructure/terraform/scripts/README.md) |
| Kiểm bộ script PowerShell | `pwsh -File ./ops.ps1 test powershell` | Sáu bộ mô phỏng local, dừng khi bộ đầu lỗi |
| Kiểm riêng điểm gọi ngắn | `pwsh -File ./ops.ps1 test entrypoint` | Dùng script domain giả; không gọi cloud hoặc tạo key thật |
| Kiểm syntax và policy PowerShell | `pwsh -File ./ops.ps1 lint powershell` | Laptop/CI; cần analyzer 1.25.0, chỉ đọc source |
| Kiểm syntax/lint/format Bash | `bash scripts/quality/check-bash.sh` | WSL/Linux; cần ShellCheck/shfmt đúng pin, không chạy probe |
| Kiểm Ubuntu trước cài Kubernetes | `bash /home/ubuntu/check-node-prerequisites.sh` | Trên **từng EC2**, sau khi chép file; [hướng dẫn](../infrastructure/kubernetes/README.md) |
| Chuẩn bị Ansible controller | `bash infrastructure/kubernetes/ansible/scripts/setup-controller.sh` | Ubuntu WSL; venv ngoài repo + inventory mẫu, không SSH; [điều kiện](../infrastructure/kubernetes/README.md#52-bước-1--chuẩn-bị-controller-local) |
| Lấy IP live và cập nhật inventory | `pwsh -File ./infrastructure/kubernetes/ansible/scripts/Update-ClusterInventory.ps1` | Windows AWS session + WSL venv; chỉ đọc AWS/state, sửa chín giá trị local; [contract](../infrastructure/kubernetes/README.md#53-bước-2--chuẩn-bị-key-và-điền-đúng-ba-máy) |
| Lấy host fingerprint trước SSH | Thêm `-ShowHostFingerprints` vào lệnh cập nhật inventory | Đọc console output đúng ba EC2, in đầy đủ ED25519; người vận hành đối chiếu khi SSH, không tự sửa known_hosts |
| Chuẩn bị phiên WSL và kiểm SSH ba máy | `source infrastructure/kubernetes/ansible/scripts/prepare-session.sh` | Ubuntu WSL/Bash; dùng inventory đã cập nhật, giữ venv/config/agent và chạy preflight; host mới hỏi xác nhận. [Hướng dẫn](../infrastructure/kubernetes/README.md#55-bước-4--chạy-preflight-từ-wsl) |
| Kiểm inputs Ansible không SSH | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml --tags inventory` | WSL đã activate/export config; kiểm topology, inputs và metadata key local |
| Kiểm Ansible tới ba EC2 | `ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml` | WSL qua SSH; ping/facts/sudo chỉ đọc sau đối soát inputs và host fingerprint; [hướng dẫn](../infrastructure/kubernetes/README.md#55-bước-4--chạy-preflight-từ-wsl) |

`infra init`/`infra validate` cũng được hỗ trợ. Thiếu action ở `state`, `infra`, `ci`, `key`, `test`, `lint` chỉ hiện help; không tự chọn thao tác cloud. `check` mặc định kiểm Bootstrap theo checker gốc. `infra apply` và `ci apply` yêu cầu ghi rõ `-PlanName`; lựa chọn file không thay việc đọc/review plan. Có thể dùng cùng tên `recreate-compute.tfplan` cho Plan rồi Apply theo runbook recovery.

`-AwsProfile` dùng cho `state`/`infra`/`ci`; tên cũ `-Profile` là alias tương thích. `-Region` dùng cho `infra`; `-PlanName` dùng với `infra plan/apply` hoặc `ci plan/apply`; `-RotateAdminCidr` dùng với `infra plan/apply` hoặc `ci plan/apply` để giới hạn thay đổi rule quản trị /32. Plan/Apply phải cùng mode trong receipt. `-UseWslTerraform` dùng cho Terraform CI khi Windows provider lỗi TLS nội bộ; phải có ở cả CI Plan/Apply. `-KeyPath` dùng với `key create`; `-WhatIf` dùng với `key create` hoặc `ci status/start/stop`, không phải dry-run cho Terraform Plan/Apply. `-AnalyzerPath` chỉ dùng với `lint powershell`. Tùy chọn đặt nhầm task bị báo lỗi. Help và `-Help` không gọi script domain. Exit code của script con được giữ nguyên, không đổi lỗi thành thành công.

Chưa có lệnh deploy ứng dụng, cluster health hoặc rollout verify. Các file `.github/workflows/deploy.yml`, `evaluation.yml`, `security.yml` còn bước placeholder; tên workflow không chứng minh đã triển khai chức năng. Test PowerShell ở trên không bao gồm test Linux/Bash; xem mục 3.

### Tên ngắn gọi vào đâu?

| Nhóm task | Implementation / nơi đọc khi cần sửa |
|---|---|
| `check` | [setup/Test-Toolchain.ps1](setup/Test-Toolchain.ps1); [đường dẫn cũ](Test-Toolchain.ps1) chỉ là shim |
| `state` | [Invoke-StateBootstrap.ps1](../infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1), Common nạp [6 nhóm hàm](../infrastructure/terraform/bootstrap/scripts/README.md#internal-library) |
| `infra` | [Invoke-SharedInfrastructure.ps1](../infrastructure/terraform/enviroment/shared/scripts/Invoke-SharedInfrastructure.ps1), Common nạp [4 nhóm hàm](../infrastructure/terraform/enviroment/shared/scripts/README.md#internal-library) |
| `ci plan/apply/verify/outputs` | [Invoke-CiInfrastructure.ps1](../infrastructure/terraform/enviroment/ci/scripts/Invoke-CiInfrastructure.ps1) trong Terraform state CI riêng |
| `ci status/start/stop` | [Set-CiAgentPower.ps1](../infrastructure/terraform/enviroment/ci/scripts/Set-CiAgentPower.ps1) lấy đúng instance ID từ CI state |
| `key` | [New-AdminSshKey.ps1](../infrastructure/terraform/enviroment/shared/scripts/New-AdminSshKey.ps1) |
| `test` | Tests cạnh domain và [Test-OpsEntrypoint.ps1](tests/Test-OpsEntrypoint.ps1) |
| `lint powershell` | [quality/Test-PowerShell.ps1](quality/Test-PowerShell.ps1); [điều kiện và policy](quality/README.md) |

Các file `*.Common.ps1` là thư viện nội bộ, không chạy riêng. Không sao chép chúng hoặc logic Terraform vào `ops.ps1`. Các tùy chọn nâng cao chưa có trên tên ngắn như `-BootstrapPath`, `-RootPath`, `-BackupDirectory`, `-Approve`, `-Comment` tiếp tục dùng script gốc và README domain.

Common hiện là loader nhỏ cho `lib/`; mở file theo trách nhiệm trong lib khi cần sửa logic. Test `.ps1` hiện là runner độc lập, không dùng Pester hoặc đổi sang đuôi `.Tests.ps1`. Bảng đổi vị trí/tương thích và lý do giữ các tên `Invoke-*`, `enviroment` nằm trong [báo cáo refactor](../docs/archive/reports/automation-history.md#refactor).

Các CLI Python trong `llmops-model-eval-db-design/` phục vụ RAG/corpus/provider, giữ cạnh code và theo hướng dẫn của Phú: [prototype](../llmops-model-eval-db-design/rag_prototype/README.md), [verify evidence](../llmops-model-eval-db-design/verify/verify_evidence_README.md). Runtime project `rag-runtime` dùng `rag_prototype/compose.runtime.yaml`, dependencies image khóa tại `requirements.cpu.lock`; smoke bằng `python -m rag_prototype.smoke_runtime` theo [guide bàn giao](../llmops-model-eval-db-design/rag_prototype/GUIDE_HANDOFF.md). `check_bedrock.py` gọi model thật và có thể tính phí; không nằm trong `ops check` hoặc test offline.

## 1. Người mới bắt đầu ở đâu?

Kiểm tra công cụ cho phần bootstrap trước:

```powershell
pwsh -NoProfile -File .\ops.ps1 check -Scope Bootstrap
```

Script chỉ chạy lệnh version của công cụ local. Exit **0** khi đạt; exit **1** khi thiếu công cụ, version không phù hợp hoặc lệnh lỗi. `WARN` vẫn exit 0: Terraform cùng major/minor nhưng khác patch được chấp nhận, nhóm ưu tiên pin trong [.terraform-version](../infrastructure/terraform/.terraform-version). Root bootstrap vẫn tự enforce yêu cầu riêng khi chạy.

| Scope | Công cụ được kiểm tra | Giới hạn |
|---|---|---|
| `Bootstrap` — mặc định | PowerShell, Git, Terraform theo pin, AWS CLI v2 | Không gọi STS, đọc state hoặc kiểm IAM |
| `Python` | PowerShell, Git, `python >= 3.11` | Theo root pyproject; không kiểm dependencies của prototype hoặc chạy tests |
| `Containers` | PowerShell, Git, Docker CLI, Compose plugin >= 2 | Không gọi daemon/build/up; chưa xác nhận Compose của app chạy được |
| `Kubernetes` | PowerShell, Git, kubectl client | Không gọi API server; version cluster chưa chốt |
| `All` | Tổng các scope trên | Các kiểm tra local, không xác nhận hệ thống tích hợp |

Checker chọn executable đầu tiên trong PATH; với Python hãy kích hoạt virtualenv cần dùng trước. Xem cột `Path` trong JSON để biết binary thực tế. Git/Docker/kubectl hiện chỉ được xác nhận version đọc được; chưa có baseline version triển khai cho ba công cụ này. Helm/Argo CLI chưa là yêu cầu của checker.

Ví dụ cho người làm ứng dụng, hoặc lấy dữ liệu cho CI:

```powershell
pwsh -NoProfile -File .\ops.ps1 check -Scope Python
pwsh -NoProfile -File .\ops.ps1 check -Scope Bootstrap -OutputFormat Json
```

JSON có `schema_version`, `scope`, `passed` và `checks`; từng check gồm tool/version/requirement/status/message/path. Đọc exit code ngay sau lệnh nếu gọi từ script khác; không suy PASS từ việc xuất được JSON. Lỗi cấu hình checker có thêm `error` và exit 1. Checker không tự cài/cập nhật tool, đăng nhập hoặc sửa PATH/cấu hình.

## 2. Những lệnh đã có

| Lệnh/quy trình | Owner | Đầu vào chính | Tác động | Hướng dẫn |
|---|---|---|---|---|
| `ops.ps1` | Vân; Lân review state/infra/key | Task/action và tùy chọn trong mục 0 | Chỉ gọi entrypoint cố định; tác động theo domain | Mục 0; [audit](../docs/archive/reports/automation-history.md#cli) |
| `Test-OpsEntrypoint.ps1` | Vân; Lân review routing | Scripts giả/fixtures trong temp riêng | Kiểm help, tham số, action, exit code, fail-fast; không cloud | Mục 3 |
| `Test-Toolchain.ps1` | Vân; Lân/Phú review yêu cầu tool | `-Scope`, `-OutputFormat` | Đọc version local | Phần 1 ở trên |
| `quality/Test-PowerShell.ps1` | Vân | PSScriptAnalyzer 1.25.0, policy, source local | Parse và phân tích tĩnh, không thực thi script được kiểm | [Quality](quality/README.md) |
| `quality/check-bash.sh` | Vân; Phúc review | Bash, ShellCheck 0.11.0, shfmt v3.12.0 | Kiểm syntax/lint/format, không chạy source | [Quality](quality/README.md) |
| `quality/scan-secrets.py` | Vân; Phúc review | Python 3.11+, Git checkout, Gitleaks 8.24.2; `--repo/--gitleaks/--report` | Quét tracked HEAD trong temp; report ngoài Git, exit 0/1/2; không cloud | [Secret scan](quality/README.md#secret-scan-cho-jenkins-prsource) |
| `quality/install-gitleaks.py` | Vân; Phúc cài agent sau review | Linux/Windows x64; `--destination` mới ngoài Git | Tải release 8.24.2, kiểm SHA-256 trước khi lấy binary; exit 0/2; không cài trong job | [Bộ cài và fixture](quality/README.md#cài-scanner-một-lần-ngoài-repository) |
| `Invoke-StateBootstrap.ps1 -Action Prepare` | Lân | Templates trong bootstrap | Tạo inputs mẫu nếu chưa có | [Bootstrap scripts](../infrastructure/terraform/bootstrap/scripts/README.md) |
| `... -Action Create` | Lân | Inputs đã review, phiên AWS đúng account | Plan/apply bucket mới, backup và migrate state; có prompt | [Tạo bootstrap](../infrastructure/terraform/bootstrap/scripts/README.md#4-tạo-bootstrap-mới) |
| `... -Action Migrate` | Lân | State local tương ứng, bucket đã tạo | Backup và chuyển local state sang S3; có prompt | [Tiếp tục từ buổi chạy tay](../infrastructure/terraform/bootstrap/scripts/README.md#5-tiếp-tục-từ-bước-đã-chạy-tay) |
| `... -Action Connect` | Lân | Inputs của bootstrap hiện có, phiên AWS | Tạo cấu hình local nếu thiếu, init S3 và kiểm chứng | [Máy mới](../infrastructure/terraform/bootstrap/scripts/README.md#3-người-clone-repo-dùng-bucket-đã-có) |
| `... -Action Verify` | Lân | Backend đã kết nối, phiên AWS | Đọc AWS/refresh/plan; plan có tạo/xóa S3 lock | [Kiểm bootstrap](../infrastructure/terraform/bootstrap/scripts/README.md#2-kiểm-tra-lại-hệ-thống-hiện-có) |
| `Test-StateBootstrapScripts.ps1` | Lân; Vân review test | Fixtures và CLI mô phỏng | Test trong process/temp riêng, không AWS thật | [Kiểm thử bootstrap](../infrastructure/terraform/bootstrap/scripts/README.md#7-kiểm-tra-script-mà-không-dùng-aws) |
| `Test-ToolchainScript.ps1` | Vân | Fixtures và CLI mô phỏng | Test checker trong process/temp riêng | Phần 3 bên dưới |
| `New-AdminSshKey.ps1` | Lân | Đường dẫn key ngoài repo; passphrase nhập trong terminal | Tạo key mới hoặc giữ cặp đã có; không gọi AWS | [Shared scripts](../infrastructure/terraform/enviroment/shared/scripts/README.md#1-tạo-key-một-lần-giữ-khi-chạy-lại) |
| `Invoke-SharedInfrastructure.ps1 -Action Plan` | Lân; Vân review | Shared inputs/backend, phiên AWS, public key | Init/format/validate/plan, tạo S3 lock và saved plan/receipt; không tự apply | [Plan foundation](../infrastructure/terraform/enviroment/shared/scripts/README.md#2-plan-là-đường-chạy-mặc-định) |
| `... -Action Apply` | Lân | Saved plan/receipt từ script đã review, cùng code/file inputs | Terraform apply, có thể tạo EC2 và tiêu credit | [Apply foundation](../infrastructure/terraform/enviroment/shared/scripts/README.md#3-apply-kế-hoạch-đã-đọc) |
| `... -Action Init/Validate/Status/Verify/Outputs` | Lân | Root shared và phiên AWS tương ứng | Status đọc EC2 health; Verify yêu cầu no-change; chưa xác minh SSH/Kubernetes | [Status, Verify và outputs](../infrastructure/terraform/enviroment/shared/scripts/README.md#4-status-verify-và-outputs) |
| `Test-SharedInfrastructureScripts.ps1` | Lân; Vân review test | CLI/inputs/key fixtures | 43 case mô phỏng trong process/temp riêng, không AWS/key thật | [Kiểm tra shared](../infrastructure/terraform/enviroment/shared/scripts/README.md#6-kiểm-tra-không-dùng-awskey-thật) |
| `Export-AwsCliCaBundle.ps1` | Lân; Phúc review | Windows có Avast Web/Mail Shield Root còn hạn và Ubuntu WSL | Ghép CA công khai vào LOCALAPPDATA cho AWS CLI/Terraform WSL; không gọi AWS, không ghi key/secret | [Terraform CI WSL](../infrastructure/terraform/enviroment/ci/README.md#đổi-ip-ssh-quản-trị-sau-khi-mạng-laptop-thay-đổi) |
| `Invoke-CiInfrastructure.ps1` | Lân; Vân review | CI backend/inputs và phiên AWS đúng account | Plan/Apply/Verify/Outputs cho state CI riêng; cờ `-RotateAdminCidr` chỉ đổi một rule SSH /32 sau review plan | [Terraform CI](../infrastructure/terraform/enviroment/ci/README.md) |
| `Set-CiAgentPower.ps1` | Lân; Vân review | CI state và phiên AWS đúng account | Status/WhatIf chỉ đọc; Start/Stop đổi trạng thái đúng EC2 CI agent | [Terraform CI](../infrastructure/terraform/enviroment/ci/README.md) |
| `ci/prepare-frontend-oci.py` | Phúc/Vân | Artifact frontend đã scan, Skopeo pin, thư mục output riêng trên agent | Chuyển sang OCI local và kiểm config/layers/hash; không AWS/push | [Chuẩn bị OCI frontend](../infrastructure/jenkins/README.md#97-chuẩn-bị-oci-để-đối-chiếu-trước-publish) |
| `ci/publish-frontend-ecr.py` | Vân/Lân; Phúc review | Checkout main sạch đã review, artifact/OCI đạt policy, EC2 role CI | Plan/Apply/Verify theo receipt/hash; chỉ Apply mới copy lên ECR, đối chiếu manifest và không tự replay khi lỗi | [Publish frontend OCI](../infrastructure/jenkins/README.md#98-planapplyverify-publish-frontend-bằng-oci) |
| `ci/jenkins-frontend-publish.py` | Vân; Phúc/Lân review | Job `ci-root-tests` main, metadata build PASS, EC2 role CI, Plan SHA đã duyệt | Nối Plan/input/Apply/Verify trong Jenkins; receipt ngoài Git, không deploy; chưa coi source hoặc DSL validate là runtime | [Publish trong Jenkins](../infrastructure/jenkins/README.md#99-publish-frontend-trong-job-jenkins) |
| `ci/build-scan-rag.py` | Vân; Phú/Phúc review | Commit, BuildKit/Trivy trên agent, RAM/disk khả dụng | Plan chỉ đọc; Run build/quét đúng archive RAG Wolfi/Python, không publish/deploy/model calls | [RAG CI](../infrastructure/jenkins/README.md#910-buildquét-rag-và-thử-quality-gate-không-gọi-model) |
| `ci/verify-rag-candidate.py` | Vân/Phúc; Phú review | Archive, source manifest, summary/report/DB của RAG build | Kiểm revision/command/layer/hash, Wolfi và Python; không AWS/push hoặc chứng minh quality | [Plan RAG ECR](../infrastructure/jenkins/README.md#911-chuẩn-bị-oci-và-plan-ecr-rag-chỉ-đọc) |
| `ci/plan-rag-ecr.py` | Vân/Lân; Phúc vận hành | Checkout main sạch, RAG artifact + OCI, EC2 role CI | Plan chỉ đọc source/artifact/OCI/STS/ECR; tag `rag-<SHA>`, không có Apply/push | [Plan RAG ECR](../infrastructure/jenkins/README.md#911-chuẩn-bị-oci-và-plan-ecr-rag-chỉ-đọc) |
| `ci/publish-rag-ecr.py` | Vân/Lân; Phúc vận hành | Checkout main đã review, artifact/OCI RAG đã kiểm, EC2 role CI, receipt/SHA được duyệt | Plan lưu receipt; Apply mới copy OCI `rag` lên ECR; Verify đọc tag/manifest. Chưa tự chứng minh job/quality hoặc deploy | [Publish RAG OCI](../infrastructure/jenkins/README.md#912-planapplyverify-publish-candidate-rag) |
| `ci/check-rag-quality.py` | Vân + Phú | Policy thử, baseline được ghim và score report/projection | Assess exit 0/1/2; replay kiểm cả ba nhánh, không gọi model và luôn non-promotable | [Gate replay](../infrastructure/jenkins/README.md#910-buildquét-rag-và-thử-quality-gate-không-gọi-model) |
| `ci/cleanup-ci-artifacts.py` | Phúc; Vân review | Jenkins agent chạy user `jenkins`, các thư mục review artifact ngoài workspace | Plan/Apply/Verify xóa `run-*` và `oci-*` cũ hơn 10 phút trong đúng ba root đã allowlist; không đụng workspace, Jenkins home, BuildKit cache hay Kubernetes | [Dọn artifact trước build RAG](../infrastructure/jenkins/README.md#913-dọn-artifact-review-trước-build-rag) |
| `ci/plan-frontend-ecr.py` | Phúc/Vân | Checkout sạch, artifact CI, boto3 và EC2 role CI | Plan chỉ đọc Git/artifact/STS/ECR immutable/tag; không xác nhận remote main/job hoặc publish | [Plan frontend ECR](../infrastructure/jenkins/README.md#96-plan-chỉ-đọc-frontend-lên-ecr) |
| `ci/verify-frontend-candidate.py` | Phúc/Vân | Archive, summary và report Trivy của run CI | Chỉ đọc, đối chiếu image/layer/scan và hash; không xác thực job hay push | [Kiểm artifact frontend](../infrastructure/jenkins/README.md#95-đối-chiếu-artifact-frontend-trước-publish) |
| `kubernetes/ansible/scripts/fetch_frontend_publication.py` | Phúc; Vân review | SSH agent, host key CI đã pin, receipt và Plan SHA đã review | Lấy ba JSON publication/Trivy/DB ra thư mục mới ngoài Git, kiểm hash; mặc định frontend, `--image-kind rag` cho RAG, hỗ trợ receipt Jenkins theo BUILD_NUMBER. Không lấy credential hay sửa cluster | [Cập nhật image frontend](../infrastructure/kubernetes/README.md#cập-nhật-image-frontend-dev-qua-argo-cd) |
| `kubernetes/ansible/scripts/rag_api_candidate.py` | Phúc; Vân/Phú review | Module nội bộ của playbook 85 và renderer/smoke; receipt/report/DB ngoài Git | Ghim candidate/digest; kiểm publication, Trivy Wolfi + Python và ECR hiện tại. Không là entrypoint Apply độc lập, không chứng minh quality/production | [RAG dev](../infrastructure/kubernetes/README.md#rag-api-dev-qua-argo-cd) |
| `kubernetes/ansible/scripts/rag_corpus_compat.py` | Phúc; Phú review KB | `python3 infrastructure/kubernetes/ansible/scripts/rag_corpus_compat.py SOURCE_JSONL READY_MANIFEST OUTPUT_JSONL`; output ở volume tạm/ngoài Git | Materialize original/LF/CRLF chỉ khi khớp checksum manifest; initContainer chạy cùng chương trình, API đọc corpus read-only. Exit 0 đạt, khác 0 dừng, không ghi đè file khác | [RAG dev](../infrastructure/kubernetes/README.md#rag-api-dev-qua-argo-cd) |
| `jenkins/scripts/verify-ecr-identity.py` | Vân; Lân review | boto3 trên agent, SSH host key đã xác minh, user Jenkins và EC2 role | Kiểm role, repository immutable, đọc ECR và token trong bộ nhớ; không in token, không push | [Jenkins ECR](../infrastructure/jenkins/README.md#93-stage-frontend-image-trong-jenkinsfile) |
| `jenkins/ansible/playbooks/23-skopeo.yml`, `jenkins/scripts/check-skopeo-apt.py` | Vân/Lân; Phúc review | Agent Sydney, SSH host key và inventory, APT metadata | Plan chỉ đọc; Apply/Verify riêng pin Skopeo + dependency, giữ hash source; không push | [Skopeo agent](../infrastructure/jenkins/README.md#94-chuẩn-bị-skopeo-trên-agent-sydney) |
| `Test-CiInfrastructure.ps1` và `Test-CiPower.ps1` | Lân; Vân review test | CLI/inputs fixtures | Kiểm guard và rerun bằng CLI giả; không AWS thật | [Terraform CI](../infrastructure/terraform/enviroment/ci/README.md) |
| `jenkins/scripts/capture-resource-snapshot.sh` | Kiệt; Phúc/Lân review | WSL kubectl context, worker-2/agent public IP live, node name, SSH host keys đã xác minh | Chỉ đọc pod/node metrics và host stats; strict SSH; bắt buộc lưu artifact ngoài repo; queue count ghi riêng từ Jenkins UI | [Đo tài nguyên Jenkins](../infrastructure/jenkins/README.md#7-đo-controller-worker-2-và-agent-trong-một-job) |
| `jenkins/ansible/playbooks/20-image-tools.yml` | Phúc; Lân/Vân review | Inventory Sydney ngoài Git, WSL SSH, đúng identity EC2 và AppArmor | Plan chỉ đọc; Apply riêng cài BuildKit rootless/Trivy pin SHA-256; Verify CLI/socket, chưa build hoặc push | [Builder và scanner](../infrastructure/jenkins/README.md#9-chuẩn-bị-builder-và-scanner-trên-agent-sydney) |
| `jenkins/ansible/playbooks/21-smoke-image-tools.yml`, `jenkins/scripts/test-image-tools.py` | Phúc; Lân/Vân review | Agent Sydney đúng identity, builder Verify, BusyBox static, agent idle | Plan chỉ đọc; Run build image thử và quét archive, không push/model | [Smoke image thử](../infrastructure/jenkins/README.md#91-smoke-build-và-quét-image-thử) |
| `jenkins/ansible/playbooks/22-build-scan-frontend.yml`, `ci/build-scan-frontend.py` | Vân/Phúc | Agent Sydney, Jenkins checkout và commit rõ ràng, builder Verify | Plan đọc Git HEAD; Run build frontend rồi Trivy quét đúng archive, không push/deploy | [Build và quét frontend](../infrastructure/jenkins/README.md#92-build-và-quét-image-frontend-thật) |
| `frontend/scripts/fetch_ci_image.py`, `frontend/scripts/smoke_kubernetes_frontend.py` | Phúc; Vân review | SSH host key, archive/hash từ CI, Docker Desktop, RAM và GitOps config đúng commit | Tải archive mới ngoài Git; kiểm hash, chạy hai container mock tạm trên localhost, không push/deploy/model | [Kiểm runtime frontend](../frontend/README.md#triển-khai-frontend-dev-qua-argo-cd) |
| `terraform/scripts/Get-LabCostEstimate.ps1` | Kiệt; Phúc review | JSON người dùng nhập, nguồn/ngày giá và giả định giờ | Tính offline, tách EC2/EBS/IP; phân bổ controller theo request/limit nhưng không cộng trùng; không đọc credit/quota/bill | [Dự toán offline](../infrastructure/terraform/scripts/README.md) |
| `check-node-prerequisites.sh` | Lân + Phúc | Chạy trực tiếp trên từng EC2 Ubuntu 24.04, không tham số | Đọc OS/tài nguyên/cloud-init/swap/NTP/cgroup/IP/route; kiểm HTTPS và phân loại challenge Registry V2 HTTP 401; không cài Kubernetes | [Node preflight](../infrastructure/kubernetes/README.md) |
| `kubernetes/scripts/argocd/open-ui.sh` | Lân/Phúc | Ubuntu WSL, public IPv4 control plane, SSH key/known_hosts đã chuẩn bị | Đọc chứng chỉ công khai, mở SSH tunnel và port-forward tới Argo CD; giữ terminal mở, Ctrl+C để dừng | [Mở giao diện Argo CD](../infrastructure/kubernetes/README.md#10-mở-giao-diện-argo-cd-từ-laptop) |
| `ansible/playbooks/59-connect-github-repository.yml` | Phúc; Lân/Vân review | WSL/venv/inventory, Python/cryptography đi cùng Ansible, deploy private key ngoài repo không có passphrase; public key đăng ký read-only trên GitHub | Chuẩn hóa CRLF/newline trong bộ nhớ cho cả probe/Secret, kiểm mở key và phân loại lỗi trước kubectl; diff/apply với `no_log`. Kết nối GitHub cần xác minh trong UI | [Repo private](../infrastructure/kubernetes/README.md#11-kết-nối-repo-github-private-cho-argo-cd), [BUG-GIT-01](../infrastructure/kubernetes/README.md#bug-git-01) |
| `ansible/playbooks/60-bootstrap-namespace-application.yml` | Phúc; Lân/Vân review | WSL/venv/inventory/agent, repo Successful, Argo CRD 3.5.6 hỗ trợ lọc tên; `argocd_bootstrap_action=plan/apply/verify` | Mặc định Plan; Apply riêng chỉ cấu hình AppProject/Application; Sync thủ công, Verify read-only ba Namespace. Không triển khai RAG/Jenkins | [Cụm 60](../infrastructure/kubernetes/README.md#12-argo-cd-quản-lý-ba-namespace-đầu-tiên) |
| `ansible/scripts/setup-controller.sh` | Lân; Vân review | WSL Python 3.12–3.14, SSH, venv; tùy chọn `--venv`, `--key-source` ngoài repo | Cài core và collection `community.crypto` theo pin, tùy chọn copy key Linux 0600, tạo mẫu khi thiếu; giữ inputs/key cũ | [Controller](../infrastructure/kubernetes/README.md#52-bước-1--chuẩn-bị-controller-local) |
| `ansible/scripts/prepare-session.sh` | Phúc; Lân review | Source trong Bash WSL; controller venv mặc định, inventory đã đối soát và key EC2 ngoài repo | Chuẩn bị venv/config/agent, kiểm đúng danh tính key đã nạp, SSH ED25519 ba máy rồi gọi preflight. Chưa biết host vẫn hỏi xác nhận, không sửa/xóa key hoặc cấu hình cluster. Return 0 khi toàn bộ đạt; lỗi dừng và có thể source lại | [Session WSL](../infrastructure/kubernetes/README.md#55-bước-4--chạy-preflight-từ-wsl) |
| `ansible/scripts/Update-ClusterInventory.ps1` | Lân; Phúc/Vân review | Phiên AWS Windows, backend shared, Ubuntu WSL/venv mặc định; `-AwsProfile`, `-CaBundle`, `-ShowHostFingerprints` tùy chọn | Đối soát account/IDs/network rồi đọc IP live; tùy chọn đọc ED25519 từ console. Helper sửa inventory, không SSH/apply/key/known_hosts | [Inventory và kiểm lại](../infrastructure/kubernetes/README.md#53-bước-2--chuẩn-bị-key-và-điền-đúng-ba-máy) |
| `ansible/playbooks/73-prepare-rag-oidc-public.yml` + `ansible/scripts/rag_oidc_public.py` | Phúc; Lân/Vân review | WSL/venv/inventory/SSH; issuer baseline hoặc migration đầy đủ | Plan chỉ đọc; Export/Verify public docs ngoài Git trên WSL; không private key/token, AWS write hoặc đổi API server. Chặn private fields/issuer/audience/path sai; 7 fixture tests | [Chuẩn bị OIDC](../infrastructure/kubernetes/README.md#23-chuẩn-bị-public-oidc-cho-eso-dev) |
| `ansible/playbooks/74-configure-rag-oidc.yml` + `ansible/scripts/configure_rag_oidc.py` | Phúc; Lân/Vân review | WSL/venv/SSH, ba Node Ready, PyYAML/kubectl trên control plane, public OIDC/JWKS đúng; Apply cần hai SHA từ Plan | Plan/Apply/Verify riêng; Apply backup/đổi issuer static Pod, giữ key/API audience và có phục hồi khi lỗi; không tạo token/Secret, cài ESO hoặc gọi Bedrock. 11 fixtures; lỗi/recovery exit 1, không force | [Issuer OIDC](../infrastructure/kubernetes/README.md#25-cấu-hình-issuer-oidc-trên-control-plane) |
| `ansible/scripts/preview_eso_chart.py` | Phúc; Lân/Vân review | Ubuntu WSL amd64, Python Ansible venv/PyYAML, pin/values/RBAC/binding/AppProject/Application trong Git, Internet/CA lần tải đầu | Chỉ cache công cụ/chart đã kiểm SHA-256 và lint/render local; không Kubernetes/AWS API. Kiểm chart + RBAC + năm objects dev + hai Applications; exit 0/1, cache đúng hash; 14 fixtures không Internet | [ESO chart preview](../infrastructure/kubernetes/README.md#24-xem-trước-chart-eso-và-cấu-hình-dev-trên-laptop) |
| `ansible/playbooks/75-bootstrap-eso-applications.yml` + `ansible/scripts/manage_eso_bootstrap.py` | Phúc; Lân/Vân review | WSL/venv/SSH, issuer đã Verify; Git đọc origin/main; preview nguồn đạt | Plan server dry-run sáu Project/Application, không Sync. Apply riêng cần 17 file GitOps khớp main và hai SHA Plan; chặn owner khác, race/conflict/nguồn đổi. Verify chỉ bootstrap; chưa nghiệm thu ESO/STS. 12 fixtures CLI giả; lỗi/Apply một phần trả 1, không force/rollback | [Bootstrap ESO](../infrastructure/kubernetes/README.md#26-bootstrap-argo-applications-cho-eso-dev) |
| `ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml` + `ansible/scripts/manage_jenkins_tunnel_bootstrap.py` | Phúc; Lân/Vân review | WSL/venv/inventory/SSH, namespace Jenkins, repo Secret và tunnel Secret đã tồn tại; source so với `origin/main` | Plan server dry-run đúng 1 AppProject + 1 Application, không Sync. Apply cần toàn bộ source khớp `main` và hai SHA mới; chặn owner/collision/race. Verify chỉ bootstrap; chưa chứng minh connector hoặc webhook online. 12 fixture tests, không Git/Kubernetes/Cloudflare thật | [Bootstrap Tunnel](../infrastructure/jenkins/README.md#bootstrap-connector-cloudflare-tunnel-qua-argo-cd) |
| `terraform/enviroment/secrets/scripts/manage_identity.py` | Phúc; Lân/Vân review | Ubuntu WSL, Terraform 1.16.6, AWS profile/CA, Ansible/SSH và 73 Export/Verify | Plan/Apply/Verify riêng; state key identity riêng, allowlist 11 create/no-op; mode TLS chỉ sửa một điều kiện policy, receipt/hash/24h/replay guards. Không quản lý Secret value hoặc API server. 13 fixtures giả; lỗi trả exit 1, giữ artifact để đối soát | [Identity ESO dev](../infrastructure/terraform/enviroment/secrets/README.md) |
| `ansible/playbooks/00-preflight.yml` | Lân; Phúc review | WSL controller đã chuẩn bị, đúng ba node live, key/fingerprint; key EC2 có passphrase cần nạp ssh-agent trong cùng terminal; `--tags inventory` kiểm local | SSH/Python/Ubuntu/private IP/sudo; không cấu hình OS hoặc bootstrap cluster | [Preflight Ansible](../infrastructure/kubernetes/README.md#55-bước-4--chạy-preflight-từ-wsl) |
| `ansible/playbooks/10-prepare-nodes.yml` | Lân; Phúc/Vân review | Cụm A đạt, đúng ba máy mới; không check/limit/tags | Kiểm probe/danh tính/cluster cũ trước role `node_os`; fstab swap, overlay, IPv4 forwarding và kiểm lại; không runtime/reboot | [Chuẩn bị OS](../infrastructure/kubernetes/README.md#6-ansible-cụm-b-chuẩn-bị-hệ-điều-hành) |
| `ansible/playbooks/20-install-containerd.yml` | Lân; Phúc/Vân review | Cụm B đạt, Ubuntu 24.04 amd64 mới; pin version/URL/SHA-256 trong vars/bootstrap-versions.yml | Import A/B, guard package, cài/hold containerd.io, TOML v3 và service/socket/plugin; không Kubernetes/init/join | [Containerd C1](../infrastructure/kubernetes/README.md#7-ansible-cụm-c1-cài-và-kiểm-containerd) |
| `ansible/playbooks/30-install-kubernetes-tools.yml` | Lân; Phúc/Vân review | C1 đạt, chưa bootstrap; pins trong vars/bootstrap-versions.yml | Import A/B/C1; cài/hold Kubernetes tools và CNI binaries, giữ kubelet dừng, CRI v1/SYSTEMD/RuntimeReady và cache/pull pause; không init/join | [Công cụ C2](../infrastructure/kubernetes/README.md#8-ansible-cụm-c2-công-cụ-kubernetes-và-kiểm-cri) |
| `ansible/playbooks/40-init-control-plane.yml` | Lân; Phúc/Vân review | C2 đạt, đúng ba node; vars/cluster.yml và pins dùng chung | Import A rồi kiểm chỉ đọc cả ba máy; init riêng control plane, verify API/Pod/config/node và receipt; rerun không init lại. Không CNI/join/reset; exit 0 khi D1 đạt, khác 0 khi guard/task/API lỗi | [Control plane D1](../infrastructure/kubernetes/README.md#9-ansible-cụm-d1-khởi-tạo-control-plane) |
| `ansible/playbooks/61-configure-kubelet-serving-certificates.yml` | Lân; Phúc/Vân review | Ba node đã join, WSL/venv/inventory/agent đúng, `kube-system/kubelet-config` hiện có | Mặc định Plan; Apply riêng cập nhật kubelet ConfigMap/file rồi restart từng node; Verify cấu hình/service/Node Ready. Chưa duyệt CSR hoặc cài Metrics Server | [Chứng chỉ kubelet](../infrastructure/kubernetes/README.md#15-chuẩn-bị-chứng-chỉ-kubelet-cho-metrics-server) |
| `ansible/playbooks/62-review-kubelet-serving-csrs.yml` | Lân; Phúc review | Ba node Ready, WSL/venv/inventory/agent, collection `community.crypto` | Chỉ đọc Node và CSR; kiểm signer, danh tính, usages, chữ ký và DNS/IP; in CSR Pending mới nhất mỗi node. Không duyệt | [Kiểm CSR](../infrastructure/kubernetes/README.md#15-chuẩn-bị-chứng-chỉ-kubelet-cho-metrics-server) |
| `ansible/playbooks/63-approve-kubelet-serving-csrs.yml` | Lân; Phúc review | Cùng điều kiện cụm 62; có ba CSR Pending | Mặc định Plan chỉ đọc. Apply chạy lại kiểm tra, chặn thiếu/trùng hoặc đã có CSR được duyệt, xác nhận đơn còn Pending và mới nhất trước khi duyệt từng node, đợi `Approved` và chứng chỉ. Chưa kiểm kubelet dùng chứng chỉ | [Duyệt CSR](../infrastructure/kubernetes/README.md#15-chuẩn-bị-chứng-chỉ-kubelet-cho-metrics-server) |
| `ansible/playbooks/64-verify-kubelet-serving-tls.yml` | Lân; Phúc review | Apply 63 đã cấp chứng chỉ; ba EC2/SSH/Node Ready, CA cluster trên control plane | Chỉ đọc: đối chiếu Node/IP rồi bắt tay TLS tới cổng 10250 của ba kubelet; chỉ tin CA cluster và kiểm IP SAN. Không cài Metrics Server | [Verify TLS kubelet](../infrastructure/kubernetes/README.md#15-chuẩn-bị-chứng-chỉ-kubelet-cho-metrics-server) |
| `ansible/playbooks/65-prepare-metrics-server-tls.yml` + `ansible/scripts/metrics_server_tls.py` | Lân; Phúc/Vân review | 64 đạt; control plane có Python/OpenSSL/kubectl và quyền admin | Mặc định Plan chỉ đọc; Apply tạo Secret TLS riêng trong `kube-system`, Verify kiểm chain, DNS, key và owner. Rerun không tạo lại; exit khác 0 khi guard lỗi. Chưa cài chart/APIService | [TLS Metrics Server](../infrastructure/kubernetes/README.md#16-chuẩn-bị-https-cho-metrics-server) |
| `ansible/playbooks/66-prepare-metrics-server-gitops.yml` | Phúc; Lân/Vân review | Secret 65 đã Verify; ba node/SSH/API, CA cluster và WSL repo local | Mặc định Plan chỉ đọc; Apply chỉ sinh `gitops/platform/metrics-server/values.yaml` chứa CA công khai trên WSL; Verify so file với Secret. Rerun không đổi; exit khác 0 khi guard lỗi. Không tự commit/push hoặc cài Metrics Server | [Nguồn GitOps Metrics Server](../infrastructure/kubernetes/README.md#17-chuẩn-bị-nguồn-gitops-để-cài-metrics-server) |
| `ansible/playbooks/67-bootstrap-metrics-server-application.yml` | Phúc; Lân/Vân review | Bước 65/66 đạt, values trên remote `main`, repo Argo Successful, WSL/venv/inventory/agent | Mặc định Plan chỉ diff; Apply riêng tạo/cập nhật AppProject và Application, không Sync; Verify chỉ so nguồn/quyền/manual policy. Chặn owner khác hoặc workload cũ trước bootstrap; không chứng minh Metrics API | [Bootstrap Metrics Server](../infrastructure/kubernetes/README.md#18-bootstrap-application-metrics-server-trong-argo-cd) |
| `ansible/playbooks/68-verify-metrics-server.yml` | Lân; Phúc review | Argo CD đã Sync; WSL/venv/inventory/agent và ba EC2 đang chạy | Chỉ đọc, chạy lại được: kiểm rollout, APIService/TLS, CPU/RAM ba node, Pod metrics và Argo Synced/Healthy; exit khác 0 nếu một điều kiện chưa đạt | [Verify Metrics Server](../infrastructure/kubernetes/README.md#19-verify-metrics-server-sau-khi-argo-cd-sync) |
| `ansible/playbooks/69-configure-ecr-image-pull.yml` | Lân; Phúc review/chạy | Terraform đã gắn instance profile `nt548-g5-worker-ecr-pull` cho hai worker; `ecr_account_id`/`ecr_region` trong inventory; WSL/venv/agent | `ecr_image_pull_action=plan` (mặc định, chỉ đọc), `apply`, `verify`, `rollback`. Apply cài `ecr-credential-provider` đã pin SHA-256, config chỉ khớp repo ECR của nhóm, hai cờ kubelet, restart từng worker; Verify thử lấy ECR token không in token. Chưa chứng minh pull image thật | [ECR pull](../infrastructure/kubernetes/README.md#21-kubelet-trên-worker-kéo-image-private-từ-ecr) |
| `ansible/playbooks/69-smoke-ecr-image-pull.yml` | Phúc; Lân/Vân review | Playbook 69 Verify đạt, digest image ECR đã đối chiếu, WSL/venv/inventory/agent | Mặc định Plan chỉ đọc; `ecr_image_pull_smoke_action=run` tạo namespace/NetworkPolicy/2 Pod tạm, kiểm hai worker kéo đúng digest rồi dọn namespace. Không nghiệm thu release RAG; kết quả thật theo checklist | [Smoke pull ECR](../infrastructure/kubernetes/README.md#21-kubelet-trên-worker-kéo-image-private-từ-ecr) |

Bucket nhóm đã tạo và migrate trong buổi chạy tay. Người đang kết nối dùng `Verify`; người clone repo mới theo `Prepare` → điền inputs → `Connect`. Lệnh kiểm tra lại:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Verify
```

File `StateBootstrap.Common.ps1` là hàm nội bộ, không phải entrypoint. Chi tiết quyền, prompts, state và xử lý lỗi giữ trong README bootstrap thay vì sao chép vào danh mục này.

Nếu EC2 bị xóa ngoài Terraform, dùng cùng entrypoint với `-PlanName recreate-compute.tfplan` theo [runbook tạo lại máy](../infrastructure/terraform/enviroment/shared/scripts/README.md#7-tạo-lại-ec2-bị-xóa-ngoài-terraform). Plan mới rồi review trước Apply; không thêm script tạo EC2 bằng AWS CLI hoặc tự dùng saved plan cũ.

## 3. Kiểm tra checker

Kiểm riêng một bộ bằng `ops.ps1 test toolchain`, `test state`, `test infra`, `test ci`, `test ci-power`, `test entrypoint`; chạy cả sáu bộ PowerShell bằng `test powershell`. Bộ entrypoint sao chép `ops.ps1` vào temp và thay mọi script đích bằng fixture; kiểm cả đường dẫn có khoảng trắng, JSON, lỗi, Apply không tự Plan và task không được hỗ trợ.

Test Linux chạy riêng từ gốc repo trong WSL; suite inventory cần venv Ansible từ [bước chuẩn bị controller](../infrastructure/kubernetes/README.md#52-bước-1--chuẩn-bị-controller-local), thiếu core sẽ SKIP phần đó:

```bash
bash -n infrastructure/kubernetes/scripts/linux/check-node-prerequisites.sh
python -m unittest discover -s infrastructure/kubernetes/tests -v
```

[Refactor đợt 2 ngày 22/10](../docs/archive/reports/automation-history.md#refactor) ghi kết quả gần nhất. [automation.yml](../.github/workflows/automation.yml) đã gọi runners và checker quality đúng paths; kết quả chạy local tách riêng với một run GitHub Actions thực.

Collector IP/inventory có suite riêng `pwsh -File ./infrastructure/kubernetes/tests/Test-ClusterInventory.ps1`; chưa nằm trong sáu suites của `ops.ps1 test powershell`. CI Windows gọi suite này riêng; writer Python nằm trong unittest discovery của domain Kubernetes.

```powershell
pwsh -NoProfile -File .\scripts\tests\Test-ToolchainScript.ps1
```

Bộ test chạy checker trong PowerShell con với command discovery/CLI mô phỏng, kiểm scope, thiếu tool, version sai, command lỗi, WARN, JSON/exit code và cách chạy từ ngoài repo. Không gọi AWS/Terraform/Docker/kubectl thật. Kết quả mô phỏng không thay việc kiểm tra công cụ thật trên máy thành viên.

[Kết quả kiểm tra ngày 20/10/2026](../docs/archive/reports/automation-history.md#toolchain): 14 case mô phỏng đạt; checker `All` chạy với CLI thật trên máy hiện tại đạt 8 mục. Đây là snapshot local, chưa kiểm AWS/cluster hoặc chạy trên CI.

## 4. Khi thêm script mới

Frontend dev: `python frontend/scripts/smoke_kubernetes_frontend.py` kiểm HTML, health và proxy qua Docker local với backend giả. Bootstrap Argo qua `86-bootstrap-frontend.yml`; `87-sync-frontend.yml` dùng publication/scan evidence để Sync lần đầu hoặc chỉ cập nhật image Deployment từ bản trước đã review, mỗi phần tách Plan/Apply/Verify. [Hướng dẫn cập nhật image](../infrastructure/kubernetes/README.md#cập-nhật-image-frontend-dev-qua-argo-cd) là nguồn chạy bước này; hướng dẫn local/bootstrap ban đầu ở [README frontend](../frontend/README.md#chuẩn-bị-frontend-trong-kubernetes-dev). `smoke_frontend_dev.py` kiểm proxy nội bộ với RAG mock. Tunnel `open-api-tunnel.sh ... frontend` mở cổng localhost 18080.

Đọc [quy ước và ranh giới quản lý](../docs/architecture/automation.md), đặt file đúng domain và thêm một dòng vào bảng mục 2. README cạnh script cần ghi owner, điều kiện chạy, inputs, tác động, câu lệnh mẫu, kết quả thành công, xử lý lỗi/chạy lại và bằng chứng kiểm tra.

Chỉ thêm entrypoint thực sự dùng được. Cluster/GitOps/evaluation chưa có script tích hợp thì giữ trong roadmap của tài liệu kiến trúc; chưa tạo thư mục/file placeholder để thể hiện hoàn thành. Cập nhật yêu cầu checker khi baseline của phần đó được chốt, cùng thay đổi ở code/config nguồn.

Khi tác vụ đã đủ điều kiện đưa vào giao diện chung, thêm route cố định trong `ops.ps1`, help, bảng mục 0, README domain và fixture test cùng đợt. Chọn tên theo ý định: `check`, `verify`, `plan`, `apply`; tên `deploy` chỉ dùng khi đã có quy trình triển khai cụ thể với target và ownership rõ. Điểm gọi chung không tự thêm một đường deploy cạnh Argo CD.

Theo [AGENTS.md](../AGENTS.md), task triển khai/vận hành có bước tay lặp lại phải cập nhật script + README + danh mục + kiểm tra trong cùng đợt, không chờ người dùng nhắc. Task chỉ giải thích khái niệm không cần script mới.

**OS/Kubernetes:** code A–D1 ở domain [infrastructure/kubernetes](../infrastructure/kubernetes/README.md); thiết kế tại [Ansible từ Ubuntu WSL](../docs/engineering/infrastucture/ansible-bootstrap.md). Playbook là entrypoint, không thêm wrapper chỉ để gọi nó. Có roles `node_os`/`container_runtime`/`kubernetes_packages`/`control_plane` và fixtures được discovery bởi Linux/CI; CNI/join/verify toàn cluster chưa có. Sau init không dùng 10/20/30 làm bảo trì. Phân biệt người vận hành báo, output remote đầy đủ và kiểm local tại [checklist](../docs/evidence/README.md).

| Công cụ | Owner | Inputs | Tác động | Hướng dẫn |
|---|---|---|---|---|
| `ci/verify-jenkins-rag-publication.py` | Vân; Phúc review | WSL, tunnel Jenkins TLS, CA, file mật khẩu riêng, build number | Chỉ đọc build/artifact Jenkins; exit 0 khi đối chiếu metadata thành công; không xác minh ECR hiện tại hay deploy | [Jenkins RAG publication](../infrastructure/jenkins/README.md#đối-chiếu-publication-rag-sau-khi-jenkins-kết-thúc) |

| Công cụ | Owner | Inputs | Tác động | Hướng dẫn |
|---|---|---|---|---|
| `ci/verify-rag-promotion-evidence.py` | Vân; Phúc review | Jenkins TLS/tunnel, evidence ngoài Git, AWS CLI profile/CA, manifest KB checkout | Chỉ đọc Jenkins/STS/ECR và file; không tạo PR, Sync hay gọi model | [Đối chiếu candidate](../infrastructure/jenkins/README.md#đối-chiếu-candidate-rag-với-ecr-và-kb) |

| Công cụ | Owner | Inputs | Tác động | Hướng dẫn |
|---|---|---|---|---|
| `ci/plan-rag-dev-gitops.py` | Vân; Phúc review | Checkout main sạch, Jenkins, ECR evidence, AWS CLI/CA, kubectl | Chỉ đọc và render tạm, trả diff; không tạo PR hay Sync | [Plan GitOps RAG](../infrastructure/jenkins/README.md#plan-diff-cập-nhật-image-rag-dev) |

| Công cụ | Owner | Inputs | Tác động | Hướng dẫn |
|---|---|---|---|---|
| `ci/publish-rag-dev-gitops-pr.py` | Vân; Phúc review | Inputs Plan, hai token riêng chỉ khi Apply | Plan chỉ đọc; Apply tạo branch trên fork và PR nháp repo gốc, không merge/Sync | [Tạo PR qua fork](../infrastructure/jenkins/README.md#tạo-pr-gitops-dev-qua-fork-riêng) |
