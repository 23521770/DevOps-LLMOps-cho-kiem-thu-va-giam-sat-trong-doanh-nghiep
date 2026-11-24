# Kiến trúc script và automation

**Đối chiếu source:** 18/11/2026. **Owner quy ước:** Tường Vân; owner chuyên môn review automation thuộc phần mình. **Trạng thái:** [ops.ps1](../../ops.ps1) gọi checker, S3 state, foundation shared, SSH key, tests và lint PowerShell. Checker ở `scripts/setup/`; các thư viện bootstrap/shared đã tách theo trách nhiệm trong `scripts/lib/` của từng domain. [Ansible](../../infrastructure/kubernetes/README.md#5-ansible-cụm-a-controller-inventory-và-kết-nối) có playbook OS/runtime/cluster tới bước Metrics API; kết quả local/remote và phần chưa nghiệm thu ở [checklist](../evidence/README.md). [Workflow automation quality](../../.github/workflows/automation.yml) đã có trong source; cần run CI đúng commit trước khi kết luận đạt. Bổ sung collector tài nguyên Jenkins chạy trên WSL, chỉ đọc Kubernetes/SSH và giữ artifact ngoài Git; chưa chạy trên cluster thật. Xem [audit đợt 1](../archive/reports/automation-history.md#cli) và [refactor đợt 2](../archive/reports/automation-history.md#refactor).

Mục tiêu là giúp thành viên tìm đúng lệnh, hiểu tác động, chạy lại được và bàn giao được. Automation giảm việc lặp bằng quy trình có thể kiểm chứng; số lượng script không phải thước đo tiến độ. Điểm bắt đầu vận hành là [danh mục script](../../scripts/README.md). Bổ sung ngày 03/11/2026: `ops.ps1 ci` định tuyến tới script Terraform CI và script power của EC2 agent; kiểm thử route bằng CLI giả, chưa chạy AWS trong đợt này.

Yêu cầu của người dùng ngày 21/10 được ghi thành quy ước trong [AGENTS.md](../../AGENTS.md): triển khai có bước tay lặp lại phải đi kèm script, hướng dẫn và kiểm tra ngay trong cùng đợt. Tài liệu thiết kế này mô tả tổ chức; AGENTS.md nhắc trợ lý thực hiện và rà soát trước khi kết thúc task.

## 1. Điểm gọi và các lớp thực thi

Reader ESO Sydney có runner Plan/Apply/Verify riêng trong `infrastructure/terraform/enviroment/eso-reader-sydney/scripts/`; key provisioning/verify và bootstrap Secret thuộc Ansible Kubernetes. Chưa có route `ops.ps1` cho workflow WSL/plan-dir này, không coi mã nguồn là bằng chứng triển khai; chi tiết và giới hạn ở README domain.

EBS CSI Sydney có runner IAM Plan/Apply/Verify, mô phỏng policy, preview chart và playbook Secret/bootstrap Argo trong domain tương ứng; [runbook](../../infrastructure/terraform/enviroment/ebs-csi-sydney/README.md) mô tả inputs và giới hạn. Chưa có route `ops.ps1` cho WSL/plan-dir; preview không Sync và không chứng minh EBS hoạt động. Các wrapper đặc thù phiên thử cần được tích hợp/test trước khi xem là automation dùng chung.

Qdrant dev có `preview_qdrant_chart.py` dùng Helm render offline và kiểm AppProject/Application, single-node/PVC/security context, ServiceAccount và NetworkPolicy; [hướng dẫn](../engineering/gitops/README.md#env-config-secret) nêu inputs và giới hạn. Chưa có automation bootstrap, Sync, restore hoặc smoke/cleanup trên cluster; không coi preview là triển khai.

`scan_qdrant_image.py` và workflow `qdrant-image-scan.yml` quét image linux/amd64 theo digest bằng Trivy không cần Docker; báo cáo JSON lưu artifact, lỗi/thiếu bằng chứng không trở thành PASS. Run image 1.19.2 ngày 24/11 FAIL vì có finding; xem [checklist](../evidence/README.md). Image runtime chart đang dùng tag nên kết quả scan digest chưa ràng buộc runtime; cần xử lý trước khi Sync.

Workflow quét candidate nghiên cứu `1.20.2` bằng cùng DB và đối chiếu SHA DB giữa hai lần; candidate không thay điều kiện gate của image đang chọn. Fixture chạy shell thật với scanner giả để kiểm lỗi, DB đổi và gate không bị bỏ qua. Run CI thật và giới hạn được ghi tại [checklist](../evidence/README.md).

Candidate Qdrant API-only có Dockerfile, smoke container với dữ liệu giả và scanner theo local image ID trong `infrastructure/kubernetes/qdrant-candidate/`; workflow `qdrant-hardened-candidate.yml` build/smoke/scan trên runner, không publish. Run CI đã đạt; lưu artifact image đang được bổ sung và chưa kiểm trên CI. `inspect_bundle.py` kiểm checksum và identity archive KB ngoài Git, không restore. Cách chạy và giới hạn ở [GitOps](../engineering/gitops/README.md#env-config-secret).

Trong cùng domain, `smoke_secret_value.py` quản lý riêng phiên bản Secret **giả** để thử ESO: người vận hành WSL xem Plan, tự Apply và Verify; Terraform vẫn sở hữu metadata Secret. Script không nhận key thật và dừng khi nguồn đã có version. Kết quả mock không thay thế kiểm tra trên AWS hoặc đồng bộ ESO.

| Lớp | Nơi đặt | Trách nhiệm | Owner |
|---|---|---|---|
| Điểm gọi theo công việc | `ops.ps1` ở gốc | Help, chọn đúng entrypoint, chuyển tham số và giữ exit code; không chứa logic tạo tài nguyên | Vân, Lân review cloud/state/key |
| Công cụ chung | `scripts/` ở gốc | Danh mục, kiểm tra toolchain; công cụ có nhiều phần cùng dùng | Vân, phối hợp các owner |
| Quy trình chuyên môn | `scripts/` cạnh code/config của phần đó | Kiểm đầu vào, gọi công cụ, kiểm exit code, xác minh đầu ra và hướng dẫn tiếp tục khi lỗi | Owner domain |
| Logic tái sử dụng | Package Python hoặc module PowerShell của domain | Xử lý dữ liệu/evaluation/policy, hoặc hàm chuyên môn dùng lại trong cùng quy trình | Phú với LLMOps; owner tương ứng với domain khác |

GitHub Actions điều phối job và gọi cùng entrypoint/CLI đã dùng local. Phần tính điểm, so sánh baseline, kiểm report thuộc code Python có kiểm thử; script chỉ điều phối. Phú quyết định package và giao diện thực tế khi triển khai RAG/evaluator.

```text
ops.ps1                                      # Điểm gọi ngắn: help/check/state/infra/ci/key/test/lint
scripts/                                      # Có: danh mục và checker dùng chung
  README.md
  setup/Test-Toolchain.ps1                     # Source checker chính
  Test-Toolchain.ps1                           # Shim đường dẫn cũ
  quality/Test-PowerShell.ps1                  # Syntax + policy analyzer
  quality/PSScriptAnalyzerSettings.psd1        # 10 rules có phạm vi rõ
  quality/check-bash.sh                        # Bash syntax/lint/format
  tests/Test-ToolchainScript.ps1
  tests/Test-OpsEntrypoint.ps1                  # Test routing; dùng script domain giả
infrastructure/terraform/bootstrap/           # Có: automation S3 state
  scripts/Invoke-StateBootstrap.ps1
  scripts/StateBootstrap.Common.ps1            # Loader tương thích
  scripts/lib/Bootstrap.Commands.ps1
  scripts/lib/Bootstrap.Inputs.ps1
  scripts/lib/Bootstrap.S3.ps1
  scripts/lib/Bootstrap.Backend.ps1
  scripts/lib/Bootstrap.State.ps1
  scripts/lib/Bootstrap.Workflows.ps1
  scripts/README.md
  tests/Test-StateBootstrapScripts.ps1
infrastructure/terraform/enviroment/shared/  # Có: điều phối network/compute cùng root/state
  scripts/New-AdminSshKey.ps1
  scripts/Invoke-SharedInfrastructure.ps1
  scripts/SharedInfrastructure.Common.ps1      # Loader tương thích
  scripts/lib/Shared.Commands.ps1
  scripts/lib/Shared.Backend.ps1
  scripts/lib/Shared.Plans.ps1
  scripts/lib/Shared.Ec2Status.ps1
  scripts/README.md
  tests/Test-SharedInfrastructureScripts.ps1
infrastructure/terraform/enviroment/ci/      # Terraform state riêng cho EC2 CI agent
  scripts/Invoke-CiInfrastructure.ps1       # Plan/Apply/Verify/Outputs; xoay SSH /32 có cờ riêng
  scripts/Set-CiAgentPower.ps1               # Status/Start/Stop; WhatIf chỉ đọc
  tests/Test-CiInfrastructure.ps1
  tests/Test-CiPower.ps1
infrastructure/kubernetes/                   # Probe node, Ansible bootstrap và lab học
  scripts/linux/check-node-prerequisites.sh
  README.md                                  # Một hướng dẫn vận hành cho domain
  tests/test_node_prerequisites.py
  tests/test_ansible_preflight.py
  tests/Test-ClusterInventory.ps1
  tests/test_inventory_update.py
  tests/test_node_os.py
  tests/test_container_runtime.py
  tests/test_kubernetes_packages.py
  tests/test_control_plane.py
  ansible/ansible.cfg
  ansible/requirements-controller.txt
  ansible/scripts/setup-controller.sh
  ansible/scripts/Update-ClusterInventory.ps1  # AWS session Windows -> IP live
  ansible/scripts/update_inventory.py         # Helper YAML trong venv WSL
  ansible/scripts/rag_oidc_public.py          # Plan/Export/Verify public docs OIDC ngoài Git; không private key
  ansible/playbooks/73-prepare-rag-oidc-public.yml # Chỉ metadata/local export, chưa Apply issuer/AWS
  ansible/playbooks/74-configure-rag-oidc.yml   # Plan/Apply/Verify issuer; SHA guard và backup/recovery
  ansible/scripts/configure_rag_oidc.py        # Giữ signing key/API audience, chờ issuer runtime đúng
  tests/test_configure_rag_oidc.py            # 11 fixtures, không cluster/AWS
  ansible/scripts/preview_eso_chart.py         # Pin/download/checksum + Helm lint/render local, không cài ESO
  tests/test_eso_chart_preview.py             # 14 fixture guards RBAC/binding/cache/GitOps; không Internet
  ansible/playbooks/75-bootstrap-eso-applications.yml # Ba cặp Project/Application; không Sync
  ansible/scripts/manage_eso_bootstrap.py       # Git main/content guard, Plan SHA, owner và chống ghi đè
  tests/test_eso_bootstrap.py                  # 12 fixtures; không Git network/cluster/AWS
  ansible/inventories/shared/hosts.yml.example
  ansible/playbooks/00-preflight.yml
  ansible/playbooks/10-prepare-nodes.yml
  ansible/roles/node_os/tasks/main.yml
  ansible/roles/node_os/handlers/main.yml
  ansible/playbooks/20-install-containerd.yml
  ansible/roles/container_runtime/tasks/main.yml
  ansible/roles/container_runtime/handlers/main.yml
  ansible/roles/container_runtime/templates/config.toml.j2
  ansible/playbooks/30-install-kubernetes-tools.yml
  ansible/roles/kubernetes_packages/tasks/main.yml
  ansible/roles/kubernetes_packages/templates/kubernetes.sources.j2
  ansible/roles/kubernetes_packages/templates/crictl.yaml.j2
  ansible/vars/bootstrap-versions.yml           # Một nguồn pin cho 20/30/40
  ansible/vars/cluster.yml                      # CIDR, tên cluster, kế hoạch CNI
  ansible/filter_plugins/cluster_network.py
  ansible/playbooks/40-init-control-plane.yml
  ansible/roles/control_plane/tasks/main.yml
  ansible/roles/control_plane/templates/kubeadm-init.yaml.j2
  ansible/playbooks/50-prepare-calico.yml    # Bắt đầu cụm CNI/join
  ansible/playbooks/68-verify-metrics-server.yml # Kết thúc cụm Argo/Metrics; danh sách ở README
  ansible/playbooks/69-configure-ecr-image-pull.yml # Kubelet worker kéo image ECR; role ecr_credential_provider
  tests/test_ecr_image_pull.py              # Plan/Apply/Verify/Rollback 69 với modules giả
  ansible/requirements-collections.yml      # Pin community.crypto để đọc CSR
  ansible/scripts/metrics_server_tls.py      # Helper TLS của bước 65/66
  labs/resource-budget/                     # YAML thực hành, tách khỏi Argo CD

# Chỉ tạo khi bắt đầu triển khai phần tương ứng:
deployment/gitops/scripts/                    # Kiểm manifests và hỗ trợ quy trình GitOps
  Test-GitOpsConfig.ps1
src/llmops/                                   # Gợi ý package Python; Phú chốt layout/API
tests/                                       # Tests Python ở gốc theo pyproject hiện có
.github/workflows/                            # Có workflows; tích hợp automation còn phải làm
  automation.yml                              # Đã nối kiểm source + mock, chưa có run CI trong đợt này
gitops/bootstrap/                             # AppProject/Application đầu tiên; Ansible apply
gitops/platform/                              # Namespace/Helm values; Argo CD đọc GitHub main
```

Giữ nguyên `infrastructure/terraform/module`, `enviroment` và `docs/engineering/infrastucture`. `docs/` tiếp tục có đúng sáu thư mục cấp đầu. Cấu trúc script không đổi thiết kế [một foundation/ba môi trường ứng dụng](environments.md).

### 1.1. Tên ngắn cho người chạy, source cạnh domain

Thành viên bắt đầu bằng `pwsh -NoProfile -File ./ops.ps1 help`. Những tên `state verify`, `infra plan`, `infra status`, `ci plan`, `ci status`, `key create` diễn tả công việc; người dùng không cần nhớ đường dẫn sâu. `ops.ps1` là tiện ích dùng chung, không sở hữu tài nguyên hoặc thay thế validation của script domain.

Ví dụ luồng gọi: `ops.ps1 infra plan -PlanName shared.tfplan` → `Invoke-SharedInfrastructure.ps1 -Action Plan -PlanName shared.tfplan` → loader `SharedInfrastructure.Common.ps1` → `lib/Shared.*.ps1` → Terraform. Một tác vụ có đúng một implementation; điểm gọi ngắn không sao chép account guard, logic state, saved plan hoặc receipt.

Không có tham số hoặc thiếu action ở state/infra/ci/key/test chỉ hiện help. `check` không có action chạy checker local với mặc định của checker. `infra apply` và `ci apply` bắt buộc ghi `-PlanName`; script domain kiểm receipt/hash và không tự Plan rồi Apply. Tùy chọn không thuộc task bị từ chối thay vì bỏ qua. `-WhatIf` chỉ chuyển cho `key create` hoặc `ci status/start/stop`; nó không đại diện dry-run của Terraform. Các lệnh nâng cao như `-BootstrapPath`, `-RootPath`, `-BackupDirectory` tiếp tục dùng entrypoint domain theo README.

Đợt 2 chuyển checker vào `scripts/setup/`, giữ shim đường dẫn cũ và tách thư viện vào `lib/` cạnh domain. Hai file Common trở thành loader; entrypoint `Invoke-*` và cách chép probe lên EC2 giữ nguyên. Đường tính repo root của backup được cập nhật theo vị trí mới và có test chặn backup trong repo. Không di chuyển state, backend, inputs, key, Terraform root hoặc module.

Tên chính của tham số profile AWS là `-AwsProfile`, giữ alias `-Profile` để các lệnh cũ hoạt động. Việc này tránh gán vào biến tự động `$PROFILE` của PowerShell. Dispatcher, bootstrap và shared đều nhận cả hai cách gọi; scripts phải khôi phục `AWS_PROFILE` của phiên sau khi kết thúc.

### 1.2. Tìm và đặt automation mới theo tác động

| Công việc | Chạy ở đâu? | Nơi triển khai |
|---|---|---|
| Kiểm công cụ của thành viên | Windows/PowerShell | `scripts/`; gọi ngắn `ops.ps1 check` |
| S3 state và AWS network/compute | Windows/PowerShell, đúng root/backend | `infrastructure/terraform/.../scripts/`; gọi ngắn `state` hoặc `infra` |
| Kiểm nền tảng một node trước cài đặt | Ubuntu trên chính EC2 cần kiểm | Probe hiện có trong `infrastructure/kubernetes/scripts/linux/`; không chạy probe trên laptop để kết luận EC2 đạt |
| Cấu hình OS/runtime, init/join cluster | Controller Ubuntu WSL qua SSH | Ansible trong `infrastructure/kubernetes/ansible/` khi được triển khai |
| Đo Jenkins, worker-2 và CI agent | WSL có kubeconfig/context và SSH host keys đã xác minh | Collector `infrastructure/jenkins/scripts/capture-resource-snapshot.sh`; artifact CSV ngoài repo, chỉ đọc metrics/host stats |
| Dự toán giá EC2/EBS/IP theo giả định | Windows/PowerShell local | `infrastructure/terraform/scripts/Get-LabCostEstimate.ps1`; chỉ giá user-supplied, không đọc AWS account/bill |
| Chuẩn bị phiên WSL, agent và kiểm SSH ba máy | Source trong Bash của controller, sau collector IP | `ansible/scripts/prepare-session.sh` giữ venv/config/socket trong terminal rồi gọi preflight hiện có; không thêm wrapper PowerShell vì process con không đổi được môi trường WSL cha |
| Kiểm cluster hoặc rollout sau khi đã có workload | Máy có kubeconfig/context được xác minh | Script domain Kubernetes/GitOps theo tác vụ `check-*`, `verify-*`; chưa có code ở thời điểm audit |
| Thay đổi release của workload | Git/CI → Argo CD | Desired state GitOps và gate/promotion; không tạo đường `kubectl apply` thứ hai |
| Chạy RAG, kiểm model hoặc đối soát corpus | Runtime Python của phần RAG | Giữ CLI trong package/domain do Phú quản lý; không dời vào thư mục script vận hành |

Với Bash mới, chọn tên theo mục đích, ví dụ `node/check-prerequisites.sh`, `cluster/check-health.sh`, thay vì tạo thêm thư mục theo ngôn ngữ hoặc theo người viết. Probe `scripts/linux/check-node-prerequisites.sh` hiện được giữ để tương thích; tên vẫn nói rõ đây là kiểm prerequisites, không đổi thành `deploy.sh`. Chỉ tạo các thư mục mới khi có tác vụ và code dùng được.

### 1.3. Áp dụng tài liệu tham khảo vào repo này

Tài liệu người dùng cung cấp ngày 22/10 là gợi ý thiết kế, không phải tiêu chuẩn thư mục bắt buộc. Nhóm áp dụng tổ chức theo task, thư viện domain, CLI ngắn, kiểm input/exit code và test hành vi. Hiện thành viên dùng Windows/PowerShell; chọn một file `ops.ps1` không thêm runtime Make/Task hoặc sao chép logic sang Bash.

- [Google Shell Style Guide](https://google.github.io/styleguide/shellguide.html) giới hạn Bash cho utility/wrapper nhỏ và yêu cầu cân nhắc độ phức tạp; ngưỡng 100 dòng của hướng dẫn shell không phải quy tắc buộc đổi mọi script PowerShell/Python trong repo.
- [GitLab shell guide](https://docs.gitlab.com/development/shell_scripting_guide/) khuyến nghị ShellCheck/shfmt. Repo đã có checker Bash và workflow pin tool; probe tiếp tục dùng Python unittest, không đổi sang Bats chỉ để giống ví dụ. Kết quả local/CI thực tế phải ghi riêng trong evidence.
- [Microsoft PowerShell naming](https://learn.microsoft.com/en-us/powershell/scripting/developer/cmdlet/approved-verbs-for-windows-powershell-commands) giải thích Verb-Noun cho implementation `.ps1`; tên task ngắn là giao diện người dùng của repo.
- [AWS Terraform structure](https://docs.aws.amazon.com/prescriptive-guidance/latest/terraform-aws-provider-best-practices/structure.html) được áp dụng về modularity, README và inputs/outputs. Nhóm giữ các tên `module`, `enviroment` và một foundation shared theo quyết định hiện hành.

Repo đang dùng GitHub Actions, chưa chuyển sang Jenkins theo ví dụ tham khảo. Không tạo thư mục/script deploy, backup hoặc health giả khi cluster, workload và contract tương ứng chưa có.

### 1.4. Quyết định khi áp dụng Improvement Guide

Hướng dẫn người dùng gửi ngày 22/10 được áp dụng sau kiểm source, không coi từng checklist trong tài liệu tham khảo là lệnh chạy cloud/Git. Không tạo branch/commit/PR hoặc dùng một task `doctor` chưa tồn tại theo ví dụ.

| Đề xuất trong guide | Quyết định thực tế |
|---|---|
| Giữ CLI chung và source cạnh Terraform root | Áp dụng; `ops.ps1` chỉ điều phối |
| Checker trong `scripts/setup/` | Áp dụng, có shim và regression tests |
| Tách Common khi rõ trách nhiệm | Áp dụng: bootstrap 6 nhóm, shared 4 nhóm; dùng dot-source private, chưa cần module public |
| Đổi bootstrap thành `Initialize-TerraformBackend.ps1` | Giữ `Invoke-StateBootstrap.ps1`: source có Create/Migrate/Connect/Verify, là workflow nhiều action |
| Đổi tests sang `*.Tests.ps1` nếu dùng Pester | Chưa áp dụng: hiện là runner PowerShell thuần. Cài sẵn Pester không biến runner thành Pester test |
| Đổi `enviroment` thành `environments` | Giữ theo AGENTS.md và root/state/inputs hiện hành; không trộn với refactor thư viện |
| Quality gates | Thêm parser + policy PSScriptAnalyzer, ShellCheck/shfmt, mock suites và workflow riêng; không gọi AWS trong CI |

Chỉ những file thực sự dùng cho workflow hiện tại được thêm; không tạo placeholder Ansible/GitOps. Rule PSScriptAnalyzer được chọn và ghi rõ tại [quality README](../../scripts/quality/README.md), không tuyên bố đạt mọi rule hoặc đã chuyển sang Pester.

## 2. Ngôn ngữ và tên

- **PowerShell 7.2+:** thao tác máy thành viên, điều phối, kiểm điều kiện/đầu ra. CI chạy bằng `pwsh` và runner có tool tương ứng.
- **Ansible YAML:** cấu hình Ubuntu/runtime và bootstrap Kubernetes từ WSL qua SSH; modules/templates/handlers và guard init/join có kiểm chứng. [Thiết kế và các cụm triển khai](../engineering/infrastucture/ansible-bootstrap.md).
- **Bash:** kiểm/chẩn đoán độc lập trên Linux, như preflight hiện có. Không viết thêm bộ cài OS song song với các cấu hình đã giao Ansible; playbook có thể tái dùng probe chỉ đọc.
- **Python:** app, dữ liệu, evaluator và policy có logic tái sử dụng. Cung cấp CLI từ package khi cần chạy local/CI/job; không nhân bản logic đó trong PowerShell.

PowerShell dùng `Verb-Noun`, như `Test-Toolchain`, `Invoke-StateBootstrap`. Tham số chọn scope/action/environment; tên diễn tả nhiệm vụ thay vì tên người. Bash dùng tên động từ rõ nghĩa như `check-node-prerequisites.sh`; playbooks đặt tên theo giai đoạn/trách nhiệm. Tránh shell command ghép từ chuỗi đầu vào; truyền executable và argument riêng. [Quy ước Verb-Noun của Microsoft](https://learn.microsoft.com/en-us/powershell/scripting/developer/cmdlet/approved-verbs-for-windows-powershell-commands?view=powershell-7.5).

`ops.ps1` là ngoại lệ tên cho điểm gọi chung; nó ánh xạ task sang những script Verb-Noun cố định. Không nhận command string tùy ý, không dùng `Invoke-Expression`, không tự phát hiện/chạy mọi file trong thư mục.

Một entrypoint phục vụ một quy trình, có thể có các action liên quan. Khi logic lớn lên, tách theo trách nhiệm và kiểm thử phù hợp; không bắt mọi task đi qua một script điều phối cả cloud/cluster/app.

Playbook là entrypoint hợp lệ của domain, không cần wrapper chỉ để giữ đuôi `.ps1`. README/inputs/tác động/chạy lại/kiểm tra vẫn phải có. A chuẩn bị controller/preflight; B có `node_os`; C1 có `container_runtime`; C2 có `kubernetes_packages` và kiểm CRI/image pull. Mỗi cụm import các kiểm tra trước; cluster/verify thêm khi tới D/E, không cài song song bằng Bash.

`Update-ClusterInventory.ps1` không bọc playbook: nó dùng AWS session trên Windows để đối soát IDs/account/network và lấy IP live. Helper Python trong venv WSL chỉ sửa các scalar IP/ID, giữ phần khác của YAML. Đây là cầu nối dữ liệu đầu vào cho Ansible, không tạo tài nguyên AWS hoặc cấu hình OS. [Cách chạy và lỗi](../../infrastructure/kubernetes/README.md#53-bước-2--chuẩn-bị-key-và-điền-đúng-ba-máy).

`StateBootstrap.Common.ps1` và `SharedInfrastructure.Common.ps1` là loader nội bộ, không chứa implementation thứ hai. Các nhóm hàm nằm trong `lib/` của domain, xem [bootstrap lib](../../infrastructure/terraform/bootstrap/scripts/README.md#internal-library) và [shared lib](../../infrastructure/terraform/enviroment/shared/scripts/README.md#internal-library). Chưa có consumer/API public cần `.psm1`; không chuyển logic S3 state thành thư viện dùng chung toàn repo.

## 3. Hợp đồng của một lệnh

README cạnh entrypoint cần trả lời:

| Mục | Nội dung cần ghi |
|---|---|
| Owner và mục đích | Ai bảo trì; ai nên chạy; dùng trong tình huống nào |
| Điều kiện | Runtime/tool version, quyền, phiên đăng nhập, context và cấu hình cần có |
| Inputs | Tham số bắt buộc/mặc định, schema config; chỉ dùng ví dụ giả hoặc template |
| Tác động | Đọc gì, ghi gì, tài nguyên/state nào có thể thay đổi; chi phí nếu có |
| Thực thi | Lệnh từ gốc repo, có chạy được từ thư mục khác không, interactive hay CI |
| Kết quả | Exit code, đầu ra/report và phép kiểm chứng thành công |
| Lỗi và chạy lại | Dừng ở đâu, phần đã hoàn thành có được giữ không, bước tiếp tục an toàn |
| Bằng chứng | Lệnh/môi trường/ngày/commit hoặc working tree; phân biệt mock, local và cloud thật |

Entrypoint PowerShell mới dùng `$PSScriptRoot` để định vị nguồn; nếu thay working directory/env thì khôi phục trong `finally`. Gọi bằng `pwsh -NoProfile -File ...` để exit khỏi process riêng. Exit 0 khi đạt, exit 1 khi lỗi; mã nghiệp vụ khác chỉ dùng khi đã ghi rõ và caller xử lý. Phân biệt Terraform plan exit 2 với lỗi CLI và kết quả `No changes`.

Lệnh kiểm tra có thể trả `-OutputFormat Json` khi có caller cần đọc máy; schema phải có trạng thái tổng và kết quả từng mục. JSON hợp lệ không tự có nghĩa PASS. Không bắt mọi script phải có mọi tham số nếu chưa cần.

## 4. Môi trường, identity và ranh giới quản lý

| Phần | Quyền quản lý của automation | Phần phải bàn giao |
|---|---|---|
| Terraform — Lân | VPC, EC2, IAM, S3 và tài nguyên AWS được khai báo trong root/state tương ứng | Outputs/config nguồn cho bootstrap cluster và runtime |
| Ansible bootstrap — Lân, Phúc review | Cấu hình OS/runtime và cài nền Kubernetes trên ba EC2; cài Argo ban đầu theo phạm vi handoff | Health, inventory, quyền truy cập, version, kết quả rerun và tài liệu recovery |
| GitOps — Phúc | Kiểm cấu hình, đề xuất thay đổi Git; Argo CD reconcile workload đã được duyệt | Revision/release thực chạy và kiểm tra sau rollout |
| LLMOps — Phú + Vân | Chuẩn bị/chạy evaluator, kiểm report/gate theo contract | Report gắn dataset/candidate/baseline; PASS/FAIL/ERROR có lý do |
| Observability — Kiệt | Kiểm telemetry, cấu hình/dashboard có version, hỗ trợ chẩn đoán | Tín hiệu thật, giới hạn phép kiểm và runbook |

Workload đã do Argo CD quản lý cần thay desired state qua Git. Thao tác khẩn cấp trực tiếp phải theo runbook có owner và bước đưa trạng thái trở lại Git. Script không cùng Terraform/Argo quản lý chồng một tài nguyên.

Terraform không `remote-exec` cùng cấu hình OS do Ansible quản lý. Bootstrap CNI/Argo chỉ bàn giao sang GitOps khi có danh sách object/revision và tắt task ghi cũ. Inventory Ansible là `shared`, không nhân ba theo namespaces dev/staging/production.

Dev/staging/production dùng cùng code quy trình với cấu hình riêng. Lệnh tác động môi trường ứng dụng phải xác nhận target/context và nhận environment rõ ràng; production không là mặc định. Bootstrap S3 và foundation dùng chung không được nhân ba chỉ vì ứng dụng có ba namespaces. State key theo [environment contract](environments.md).

AWS local dùng session/profile đã đăng nhập; CI dùng identity tạm theo thiết kế IAM/OIDC khi được triển khai. Không đặt access key, token, state hoặc plan trong source/log/report công khai. Các artifact chứa dữ liệu nhạy cảm phải theo chính sách lưu/quyền riêng của domain. Không bật dump toàn bộ environment hoặc log toàn bộ config để chẩn đoán.

## 5. An toàn khi chạy lại và tích hợp CI

Với lệnh thay đổi tài nguyên, tách rõ chuẩn bị/plan, áp dụng và xác minh. Quy trình phải nhận biết phần đã có, dừng khi target không khớp và mô tả cách tiếp tục sau lỗi; không tự xóa/ghi đè để vượt qua lỗi. Thao tác destroy/force/recovery cần entrypoint/runbook riêng, target cụ thể và cơ chế review phù hợp.

**Ngoại lệ hẹp 24/10 — đổi CIDR quản trị:** `infra plan/apply -RotateAdminCidr` chỉ nhận đúng hai cặp rule `admin_ssh`/`admin_kubernetes_api`, đổi cùng một IPv4 /32, giữ nguyên SG và port 22/6443. Mọi thay đổi tài nguyên khác hoặc delete/replacement ngoài hai rule vẫn bị chặn. Receipt ràng buộc mode cùng root/hash; Apply phải chọn rõ cùng cờ. [Runbook và kiểm lại SSH](../../infrastructure/terraform/enviroment/shared/scripts/README.md#9-đổi-ip-quản-trị-khi-ssh-timeout). Không có cờ AllowDelete/Force chung; user vẫn tự review và chạy cloud.

Với Ansible, syntax/lint/list-hosts và `--check --diff` hỗ trợ review nhưng không phải saved plan bảo đảm init/join thành công. Task ghi không được ép chạy thật trong check mode; task init/join cần đối soát trạng thái, bảo vệ token và có phép kiểm chạy lại. Xem [contract Ansible](../engineering/infrastucture/ansible-bootstrap.md).

Lệnh chạy CI phải có đường đi không tương tác, input/identity rõ và exit code phản ánh kết quả. Bootstrap `Create`/`Migrate` hiện giữ prompt migration của Terraform; `-Approve` không biến chúng thành CI unattended. Chỉ đưa action vào workflow sau khi đã xác minh contract của action đó.

Workflow gọi entrypoint rồi lưu evidence cần thiết; logic nghiệp vụ nằm trong source. Checker CLI local chỉ xác nhận công cụ, không thay kiểm IAM/daemon/cluster/app. Các lệnh version được dùng theo [Terraform](https://developer.hashicorp.com/terraform/cli/commands/version), [Docker Compose](https://docs.docker.com/reference/cli/docker/compose/version/) và [kubectl client](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_version/).

## 6. Bổ sung dần theo tiến độ

1. **Đã có code:** điểm gọi `ops.ps1`, checker setup, thư viện domain đã tách, checker quality và workflow automation; kết quả local và giới hạn trong [refactor 22/10](../archive/reports/automation-history.md#refactor). [Audit đợt 1](../archive/reports/automation-history.md#cli) là snapshot trước khi tách thư viện; không dùng nó thay kết quả đợt 2 hoặc CI thật.
2. **Foundation — đã có code 21/10:** [key và Plan/Apply/Verify/Status shared](../../infrastructure/terraform/enviroment/shared/scripts/README.md), 43 case CLI mô phỏng đạt. Người vận hành đã [tạo lại ba EC2](../archive/reports/infrastructure-history.md#recovery) và ngày 23/10 gửi wrapper Status/Verify: ba máy healthy, Terraform no-change; [INF-04](../evidence/README.md#1-aws-foundation--lân-phúc-review) ghi phạm vi và giới hạn. Cùng root/state network/compute, không có root AWS chồng state.
3. **Cluster:** Bash probe và Ansible từ controller WSL quản lý OS/runtime, kubeadm, Calico/join, chứng chỉ kubelet và chuẩn bị Metrics API. Người vận hành đã xác nhận ba node Ready; recovery sau stop/start và workload RAG còn cần kiểm riêng. Kết quả theo ngày ở checklist K8S; source và cách chạy tại [README Kubernetes](../../infrastructure/kubernetes/README.md).
4. **GitOps:** đã có nguồn Namespace và Metrics Server trong `gitops/platform/`; bootstrap AppProject/Application ở `gitops/bootstrap/` do Ansible gọi. Argo CD đọc Git sau khi push đúng revision; bài lab tại `infrastructure/kubernetes/labs/` không thuộc đường sync này. Phải kiểm manifest, rollout và trạng thái ứng dụng theo đúng phạm vi từng bước.
5. **LLMOps/observability:** Phú/Kiệt chốt giao diện; bổ sung CLI evaluation, report/gate, smoke và telemetry theo từng contract.

Mỗi script mới cập nhật [danh mục](../../scripts/README.md), README gần code và phép kiểm cần thiết cho tác động của nó. Thiết kế nằm ở đây; kết quả đo/thử thật và giới hạn lưu tại [evidence](../evidence/README.md).
