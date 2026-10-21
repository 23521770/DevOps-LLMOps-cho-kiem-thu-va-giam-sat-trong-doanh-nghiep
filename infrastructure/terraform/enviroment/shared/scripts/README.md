# Script vận hành foundation shared

**Ngày:** 21/10/2026. **Owner:** Lân; Vân review automation, Phúc review bàn giao Kubernetes, Kiệt review chi phí. Các ví dụ chạy từ gốc repo, PowerShell **7.2+**. Script dùng `$PSScriptRoot` nên có thể gọi bằng đường dẫn tuyệt đối từ thư mục khác.

Network và compute cùng root/state `shared`: script gọi Terraform cho cấu hình hiện tại, không gọi AWS CLI để tạo lại VPC/EC2. Bài học từng bước vẫn ở [network walkthrough](../README.md) và [compute walkthrough](../compute.md). Tên file dưới đây là entrypoint thực đã có code.

## 1. Tạo key một lần, giữ khi chạy lại

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\New-AdminSshKey.ps1
```

- Tạo `~/.ssh/nt548-g5-k8s-2026` và file `.pub` tương ứng, ngoài repo. Dùng Ed25519; `ssh-keygen` hỏi passphrase trong terminal, không nhận secret qua tham số script.
- Đã có cả hai file và public key đúng định dạng: giữ nguyên, exit 0, không chạy keygen. Đây là kiểm tra tồn tại/định dạng, chưa kiểm chứng cặp key tương ứng về mật mã; SSH sẽ cần private key tương ứng.
- Chỉ có một file: exit 1, giữ nguyên file. Nếu còn private key thì có thể khôi phục public key bằng `ssh-keygen -y -f DUONG_DAN_PRIVATE_KEY` theo runbook local; không tạo đè private key. Nếu mất private key, xử lý access/recovery riêng.
- Tạo mới thành công: exit 0 và hai file tồn tại. CLI lỗi/thiếu file/đường dẫn nằm trong repo: exit 1. Khi thất bại có file dở dang, script giữ lại để đối chiếu.
- Xem trước bằng `-WhatIf`: không tạo key/thư mục mới. Không tự đăng ký key lên AWS, đổi `authorized_keys` hoặc xoay key của EC2 đã chạy.

Muốn dùng tên/đường dẫn khác, truyền `-KeyPath` là đường dẫn **private key** không có `.pub`; đồng thời sửa `ssh_public_key_path` trong `terraform.tfvars` local để trỏ đúng file `.pub`. Ví dụ:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\New-AdminSshKey.ps1 -KeyPath "$env:USERPROFILE\.ssh\nt548-g5-k8s-demo"
```

Thành viên clone repo cần public key đang được foundation sử dụng; không tự tạo key khác rồi apply đè key pair chung. Quyền SSH riêng cho người mới bổ sung theo quy trình OS/access được review.

## 2. Plan là đường chạy mặc định

Điều kiện: Terraform theo `versions.tf`, phiên AWS đúng account, các file `backend.hcl`/`terraform.tfvars` local đã điền, public key đúng đường dẫn. Nếu thiếu public key, chạy mục 1 hoặc sửa đường dẫn input trước. Backend phải có `allowed_account_ids`, `encrypt = true`, `use_lockfile = true`, key `nt548/shared/infrastructure.tfstate`.

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Plan
```

Trình tự:

```text
Kiểm root/workspace/env
  -> terraform init -input=false -backend-config=backend.hcl
  -> kiểm backend đã kết nối đúng key shared
  -> terraform fmt -check + validate
  -> terraform plan -input=false -detailed-exitcode -out=shared.tfplan
  -> đọc JSON plan trong bộ nhớ, chặn delete/replacement
  -> lưu receipt local và dừng để review
```

`Plan` exit Terraform 0 (không đổi) hoặc 2 (có đổi) đều là chạy thành công; entrypoint trả exit 0. CLI lỗi hoặc guard không đạt trả exit 1. Format check không tự sửa file. Plan không tự apply.

Với network đã khớp và compute chưa tạo, vẫn kỳ vọng **4 to add, 0 to change, 0 to destroy** như chạy tay. Số lượng thực tế do Terraform hiện tại tính, script không ghi cứng số lượng hoặc tự dùng `-target`.

## 3. Apply kế hoạch đã đọc

Sau khi review plan đúng phạm vi:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Apply
```

Đây là lệnh **có tác động AWS**: saved plan thực thi ngay, không hỏi `yes`; EC2 bắt đầu tiêu credit khi được tạo. Script không chạy lại init/plan bên trong Apply.

`shared.tfplan.receipt.json` là file ghi nhận trạng thái và SHA256 của saved plan, file code/inputs local lúc plan. Apply yêu cầu đúng root, receipt `ready`, plan và hash file nguồn còn khớp; kiểm lại plan không có delete/replacement. Receipt không chứa nội dung tfvars/state/private key. Hash file nguồn bao gồm `.tf`, `.tfvars`, `.tfvars.json`, backend.hcl, lock file của shared và `.tf` dưới module. Không coi hash này là kiểm soát mọi đầu vào bên ngoài như public-key file, TF_VAR hoặc dịch vụ remote; nội dung saved plan đã review mới là thứ được áp dụng, Terraform vẫn kiểm state/provider khi thực thi.

Nếu plan mới lỗi, receipt bị đánh dấu chưa sẵn sàng, nên không dùng nhầm file plan cũ còn trên đĩa. Sau apply thành công receipt chuyển `applied`; nếu apply lỗi hoặc bị ngắt sau khi bắt đầu thì giữ `applying`. Cả hai trạng thái đều yêu cầu **Plan lại**, đọc kết quả mới trước khi Apply tiếp; không tự xóa tài nguyên để thử lại.

Script baseline từ chối plan có delete/replacement. Nếu chủ động thay AMI/key/node, cần review backup/dữ liệu và runbook thao tác riêng. Không thêm `-auto-approve`, `-destroy` hoặc bỏ lock để vượt guard.

## 4. Verify và outputs

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Verify
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Outputs
```

Verify init/format/validate rồi plan không ghi saved plan mới: exit 0 chỉ khi no-change, exit 1 nếu còn thay đổi/drift hoặc CLI lỗi. Có thể tạo/xóa object S3 lock theo cơ chế backend; không apply tài nguyên AWS. Verify không ghi đè plan đang chờ review.

Outputs chỉ gọi `terraform output nodes`; root cần init từ trước. Giá trị lấy từ state, có thể cũ sau stop/start đến khi refresh; tra IP live khi SSH. No-change không chứng minh SSH/egress, ba node Ready, ứng dụng, HA hay backup hoạt động; các bài kiểm tra đó vẫn theo walkthrough.

Các action hẹp khác:

| Action/tham số | Ý nghĩa |
|---|---|
| `Init` | Kết nối backend + kiểm key shared, không migrate state |
| `Validate` | Kiểm backend đã init, format/schema; không gọi plan/apply |
| `-Profile ten-profile` | Đặt AWS_PROFILE trong thời gian script chạy rồi khôi phục; không đăng nhập/cấp quyền |
| `-PlanName ten.tfplan` | Đổi basename plan trong root; dùng cùng tên cho Plan/Apply, không nhận đường dẫn `../` |
| `-RootPath ...` | Root shared khác có cùng hợp đồng files/backend; không dùng cho bootstrap hoặc ba app env |

Script từ chối workspace khác default, `TF_DATA_DIR` và `TF_CLI_ARGS*` đang có giá trị để tránh ngầm đổi target/tham số. Account guard vẫn do backend/provider Terraform thực thi. Script không tạo credentials, thay plan tài khoản, login, cài Kubernetes hoặc stop/start EC2.

## 5. Chạy tay và script dùng chung hạ tầng

| Cách | Saved plan | Áp dụng |
|---|---|---|
| Chạy tay theo compute walkthrough | `compute.tfplan` | Lệnh Terraform apply tương ứng sau review |
| Chạy script | `shared.tfplan` + receipt | `-Action Apply`, cần Plan thành công bằng chính script |

Không tự đưa saved plan cũ từ cách chạy tay vào Apply của script; chạy Plan bằng script để có cặp plan/receipt mới. Hai cách cùng dùng code, backend và state; không tạo thêm một foundation. Tất cả plan/receipt/inputs thật vẫn được Git ignore.

## 6. Kiểm tra không dùng AWS/key thật

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\tests\Test-SharedInfrastructureScripts.ps1
```

Fixtures tạo trong thư mục temp riêng, CLI Terraform/keygen mô phỏng trong process con. Bộ test kiểm exit codes, backend/workspace/env, saved plan cũ/tamper, code/inputs đổi, apply lỗi, no-change/drift và key không ghi đè/WhatIf. Không gọi Terraform/AWS/keygen thật và không đọc private key thật. Kết quả trong [báo cáo automation shared](../../../../../docs/evidence/reports/shared-automation-validation-2026-10-21.md).

Đối chiếu hành vi CLI: [Terraform plan](https://developer.hashicorp.com/terraform/cli/commands/plan), [saved-plan apply](https://developer.hashicorp.com/terraform/cli/commands/apply), [OpenSSH ssh-keygen](https://man.openbsd.org/ssh-keygen).
