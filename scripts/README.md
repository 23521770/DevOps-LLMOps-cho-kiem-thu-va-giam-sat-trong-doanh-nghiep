# Danh mục script của đồ án

**Cập nhật:** 21/10/2026. **Đầu mối danh mục/quy ước:** Tường Vân; owner từng phần ở bảng dưới. Thiết kế chung: [kiến trúc automation](../docs/architecture/automation.md). Quy ước cho trợ lý trong repo: [AGENTS.md](../AGENTS.md).

Đây là điểm tìm lệnh cho cả nhóm. Script chuyên môn nằm cạnh code mà nó quản lý; `scripts/` ở gốc chỉ chứa công cụ dùng chung. Tất cả ví dụ bên dưới chạy từ gốc repo bằng PowerShell **7.2+**.

## 1. Người mới bắt đầu ở đâu?

Kiểm tra công cụ cho phần bootstrap trước:

```powershell
pwsh -NoProfile -File .\scripts\Test-Toolchain.ps1 -Scope Bootstrap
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
pwsh -NoProfile -File .\scripts\Test-Toolchain.ps1 -Scope Python
pwsh -NoProfile -File .\scripts\Test-Toolchain.ps1 -Scope Bootstrap -OutputFormat Json
```

JSON có `schema_version`, `scope`, `passed` và `checks`; từng check gồm tool/version/requirement/status/message/path. Đọc exit code ngay sau lệnh nếu gọi từ script khác; không suy PASS từ việc xuất được JSON. Lỗi cấu hình checker có thêm `error` và exit 1. Checker không tự cài/cập nhật tool, đăng nhập hoặc sửa PATH/cấu hình.

## 2. Những lệnh đã có

| Lệnh/quy trình | Owner | Đầu vào chính | Tác động | Hướng dẫn |
|---|---|---|---|---|
| `Test-Toolchain.ps1` | Vân; Lân/Phú review yêu cầu tool | `-Scope`, `-OutputFormat` | Đọc version local | Phần 1 ở trên |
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
| `... -Action Init/Validate/Verify/Outputs` | Lân | Root shared và phiên AWS tương ứng | Các action hẹp; Verify yêu cầu no-change, không xác minh SSH/Kubernetes | [Verify và outputs](../infrastructure/terraform/enviroment/shared/scripts/README.md#4-verify-và-outputs) |
| `Test-SharedInfrastructureScripts.ps1` | Lân; Vân review test | CLI/inputs/key fixtures | 30 case mô phỏng trong process/temp riêng, không AWS/key thật | [Kiểm tra shared](../infrastructure/terraform/enviroment/shared/scripts/README.md#6-kiểm-tra-không-dùng-awskey-thật) |

Bucket nhóm đã tạo và migrate trong buổi chạy tay. Người đang kết nối dùng `Verify`; người clone repo mới theo `Prepare` → điền inputs → `Connect`. Lệnh kiểm tra lại:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Verify
```

File `StateBootstrap.Common.ps1` là hàm nội bộ, không phải entrypoint. Chi tiết quyền, prompts, state và xử lý lỗi giữ trong README bootstrap thay vì sao chép vào danh mục này.

## 3. Kiểm tra checker

```powershell
pwsh -NoProfile -File .\scripts\tests\Test-ToolchainScript.ps1
```

Bộ test chạy checker trong PowerShell con với command discovery/CLI mô phỏng, kiểm scope, thiếu tool, version sai, command lỗi, WARN, JSON/exit code và cách chạy từ ngoài repo. Không gọi AWS/Terraform/Docker/kubectl thật. Kết quả mô phỏng không thay việc kiểm tra công cụ thật trên máy thành viên.

[Kết quả kiểm tra ngày 20/10/2026](../docs/evidence/reports/automation-validation-2026-10-20.md): 14 case mô phỏng đạt; checker `All` chạy với CLI thật trên máy hiện tại đạt 8 mục. Đây là snapshot local, chưa kiểm AWS/cluster hoặc chạy trên CI.

## 4. Khi thêm script mới

Đọc [quy ước và ranh giới quản lý](../docs/architecture/automation.md), đặt file đúng domain và thêm một dòng vào bảng mục 2. README cạnh script cần ghi owner, điều kiện chạy, inputs, tác động, câu lệnh mẫu, kết quả thành công, xử lý lỗi/chạy lại và bằng chứng kiểm tra.

Chỉ thêm entrypoint thực sự dùng được. Cluster/GitOps/evaluation chưa có script tích hợp thì giữ trong roadmap của tài liệu kiến trúc; chưa tạo thư mục/file placeholder để thể hiện hoàn thành. Cập nhật yêu cầu checker khi baseline của phần đó được chốt, cùng thay đổi ở code/config nguồn.

Theo [AGENTS.md](../AGENTS.md), task triển khai/vận hành có bước tay lặp lại phải cập nhật script + README + danh mục + kiểm tra trong cùng đợt, không chờ người dùng nhắc. Task chỉ giải thích khái niệm không cần script mới.
