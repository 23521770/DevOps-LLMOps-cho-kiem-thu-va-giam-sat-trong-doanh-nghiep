# Kiến trúc script và automation

**Ngày:** 21/10/2026. **Owner quy ước:** Tường Vân; owner chuyên môn review script thuộc phần mình. **Trạng thái:** checker, bootstrap và foundation shared đã có script; các đường dẫn Kubernetes/GitOps/LLMOps bên dưới là hướng tổ chức tương lai. Chưa triển khai cluster hoặc nối checker vào GitHub Actions trong thay đổi này.

Mục tiêu là giúp thành viên tìm đúng lệnh, hiểu tác động, chạy lại được và bàn giao được. Automation giảm việc lặp bằng quy trình có thể kiểm chứng; số lượng script không phải thước đo tiến độ. Điểm bắt đầu vận hành là [danh mục script](../../scripts/README.md).

Yêu cầu của người dùng ngày 21/10 được ghi thành quy ước trong [AGENTS.md](../../AGENTS.md): triển khai có bước tay lặp lại phải đi kèm script, hướng dẫn và kiểm tra ngay trong cùng đợt. Tài liệu thiết kế này mô tả tổ chức; AGENTS.md nhắc trợ lý thực hiện và rà soát trước khi kết thúc task.

## 1. Ba lớp và nơi đặt code

| Lớp | Nơi đặt | Trách nhiệm | Owner |
|---|---|---|---|
| Công cụ chung | `scripts/` ở gốc | Danh mục, kiểm tra toolchain; công cụ có nhiều phần cùng dùng | Vân, phối hợp các owner |
| Quy trình chuyên môn | `scripts/` cạnh code/config của phần đó | Kiểm đầu vào, gọi công cụ, kiểm exit code, xác minh đầu ra và hướng dẫn tiếp tục khi lỗi | Owner domain |
| Logic tái sử dụng | Package Python hoặc module PowerShell của domain | Xử lý dữ liệu/evaluation/policy, hoặc hàm chuyên môn dùng lại trong cùng quy trình | Phú với LLMOps; owner tương ứng với domain khác |

GitHub Actions điều phối job và gọi cùng entrypoint/CLI đã dùng local. Phần tính điểm, so sánh baseline, kiểm report thuộc code Python có kiểm thử; script chỉ điều phối. Phú quyết định package và giao diện thực tế khi triển khai RAG/evaluator.

```text
scripts/                                      # Có: danh mục và checker dùng chung
  README.md
  Test-Toolchain.ps1
  tests/Test-ToolchainScript.ps1
infrastructure/terraform/bootstrap/           # Có: automation S3 state
  scripts/Invoke-StateBootstrap.ps1
  scripts/StateBootstrap.Common.ps1
  scripts/README.md
  tests/Test-StateBootstrapScripts.ps1
infrastructure/terraform/enviroment/shared/  # Có: điều phối network/compute cùng root/state
  scripts/New-AdminSshKey.ps1
  scripts/Invoke-SharedInfrastructure.ps1
  scripts/SharedInfrastructure.Common.ps1
  scripts/README.md
  tests/Test-SharedInfrastructureScripts.ps1

# Chỉ tạo khi bắt đầu triển khai phần tương ứng:
infrastructure/kubernetes/scripts/            # Bootstrap/chẩn đoán nền Kubernetes trên EC2
  Invoke-ClusterBootstrap.ps1                  # Entry điều phối; tên minh họa
  Test-ClusterHealth.ps1
  linux/install-kubernetes.sh                  # Bước thực thi trực tiếp trên Linux
deployment/gitops/scripts/                    # Kiểm manifests và hỗ trợ quy trình GitOps
  Test-GitOpsConfig.ps1
src/llmops/                                   # Gợi ý package Python; Phú chốt layout/API
tests/                                       # Tests Python ở gốc theo pyproject hiện có
.github/workflows/                            # Có workflows; tích hợp automation còn phải làm
```

Giữ nguyên `infrastructure/terraform/module`, `enviroment` và `docs/engineering/infrastucture`. `docs/` tiếp tục có đúng sáu thư mục cấp đầu. Cấu trúc script không đổi thiết kế [một foundation/ba môi trường ứng dụng](environments.md).

## 2. Ngôn ngữ và tên

- **PowerShell 7.2+:** thao tác máy thành viên, điều phối, kiểm điều kiện/đầu ra. CI chạy bằng `pwsh` và runner có tool tương ứng.
- **Bash:** các bước thực thi trực tiếp trên Linux EC2/node. Entry điều phối gọi bước này qua cơ chế truy cập được chốt trong thiết kế hạ tầng.
- **Python:** app, dữ liệu, evaluator và policy có logic tái sử dụng. Cung cấp CLI từ package khi cần chạy local/CI/job; không nhân bản logic đó trong PowerShell.

PowerShell dùng `Verb-Noun`, như `Test-Toolchain`, `Invoke-StateBootstrap`. Tham số chọn scope/action/environment; tên diễn tả nhiệm vụ thay vì tên người. Bash dùng tên động từ rõ nghĩa như `install-kubernetes.sh`. Tránh shell command ghép từ chuỗi đầu vào; truyền executable và argument riêng. [Quy ước Verb-Noun của Microsoft](https://learn.microsoft.com/en-us/powershell/scripting/developer/cmdlet/approved-verbs-for-windows-powershell-commands?view=powershell-7.5).

Một entrypoint phục vụ một quy trình, có thể có các action liên quan. Khi logic lớn lên, tách theo trách nhiệm và kiểm thử phù hợp; không bắt mọi task đi qua một script điều phối cả cloud/cluster/app.

`StateBootstrap.Common.ps1` hiện vẫn là implementation nội bộ của bootstrap. Khi thực sự phải sửa/mở rộng phần này, có thể tách nhóm inputs/backend/S3/verification thành module domain với API rõ ràng. Module chung ở gốc chỉ xuất hiện khi có ít nhất hai phần cùng dùng và có người bảo trì; không chuyển logic riêng của S3 state sang thư viện chung.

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
| Cluster bootstrap — Lân + Phúc | Cài/configure nền Kubernetes trên ba EC2, theo công cụ bootstrap được chốt | Health, quyền truy cập, version và tài liệu recovery |
| GitOps — Phúc | Kiểm cấu hình, đề xuất thay đổi Git; Argo CD reconcile workload đã được duyệt | Revision/release thực chạy và kiểm tra sau rollout |
| LLMOps — Phú + Vân | Chuẩn bị/chạy evaluator, kiểm report/gate theo contract | Report gắn dataset/candidate/baseline; PASS/FAIL/ERROR có lý do |
| Observability — Kiệt | Kiểm telemetry, cấu hình/dashboard có version, hỗ trợ chẩn đoán | Tín hiệu thật, giới hạn phép kiểm và runbook |

Workload đã do Argo CD quản lý cần thay desired state qua Git. Thao tác khẩn cấp trực tiếp phải theo runbook có owner và bước đưa trạng thái trở lại Git. Script không cùng Terraform/Argo quản lý chồng một tài nguyên.

Dev/staging/production dùng cùng code quy trình với cấu hình riêng. Lệnh tác động môi trường ứng dụng phải xác nhận target/context và nhận environment rõ ràng; production không là mặc định. Bootstrap S3 và foundation dùng chung không được nhân ba chỉ vì ứng dụng có ba namespaces. State key theo [environment contract](environments.md).

AWS local dùng session/profile đã đăng nhập; CI dùng identity tạm theo thiết kế IAM/OIDC khi được triển khai. Không đặt access key, token, state hoặc plan trong source/log/report công khai. Các artifact chứa dữ liệu nhạy cảm phải theo chính sách lưu/quyền riêng của domain. Không bật dump toàn bộ environment hoặc log toàn bộ config để chẩn đoán.

## 5. An toàn khi chạy lại và tích hợp CI

Với lệnh thay đổi tài nguyên, tách rõ chuẩn bị/plan, áp dụng và xác minh. Quy trình phải nhận biết phần đã có, dừng khi target không khớp và mô tả cách tiếp tục sau lỗi; không tự xóa/ghi đè để vượt qua lỗi. Thao tác destroy/force/recovery cần entrypoint/runbook riêng, target cụ thể và cơ chế review phù hợp.

Lệnh chạy CI phải có đường đi không tương tác, input/identity rõ và exit code phản ánh kết quả. Bootstrap `Create`/`Migrate` hiện giữ prompt migration của Terraform; `-Approve` không biến chúng thành CI unattended. Chỉ đưa action vào workflow sau khi đã xác minh contract của action đó.

Workflow gọi entrypoint rồi lưu evidence cần thiết; logic nghiệp vụ nằm trong source. Checker CLI local chỉ xác nhận công cụ, không thay kiểm IAM/daemon/cluster/app. Các lệnh version được dùng theo [Terraform](https://developer.hashicorp.com/terraform/cli/commands/version), [Docker Compose](https://docs.docker.com/reference/cli/docker/compose/version/) và [kubectl client](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_version/).

## 6. Bổ sung dần theo tiến độ

1. **Đã có code:** danh mục, toolchain checker và automation bootstrap; kết quả chạy tay bootstrap xem [báo cáo riêng](../evidence/reports/bootstrap-validation-2026-10-20.md).
2. **Foundation — đã có code 21/10:** [key và Plan/Apply/Verify shared](../../infrastructure/terraform/enviroment/shared/scripts/README.md), 30 case CLI mô phỏng đạt; chưa chạy wrapper lên AWS thật. Cùng root/state network/compute, không có root AWS chồng state. [Bằng chứng](../evidence/reports/shared-automation-validation-2026-10-21.md).
3. **Cluster:** khi chốt công cụ cài Kubernetes, tạo script cài/kiểm/backup theo baseline ba EC2; kiểm trên lab trước khi bàn giao.
4. **GitOps:** khi có manifests, tạo kiểm tra cấu hình và xác minh rollout; CI gọi lại cùng lệnh.
5. **LLMOps/observability:** Phú/Kiệt chốt giao diện; bổ sung CLI evaluation, report/gate, smoke và telemetry theo từng contract.

Mỗi script mới cập nhật [danh mục](../../scripts/README.md), README gần code và phép kiểm cần thiết cho tác động của nó. Thiết kế nằm ở đây; kết quả đo/thử thật và giới hạn lưu tại [evidence](../evidence/README.md).
