# Kiểm tra script foundation shared — 21/10/2026

## 1. Phạm vi và thay đổi

Theo yêu cầu giảm thao tác tay và chủ động cập nhật script, đã thêm [AGENTS.md](../../../AGENTS.md), [script key/foundation](../../../infrastructure/terraform/enviroment/shared/scripts/README.md) và [bộ kiểm tra](../../../infrastructure/terraform/enviroment/shared/tests/Test-SharedInfrastructureScripts.ps1). Code đang working tree chưa commit tại thời điểm kiểm tra.

- `New-AdminSshKey.ps1`: tạo cặp key local ngoài repo, giữ cặp đã có, chặn ghi đè khi chỉ có một file và hỗ trợ WhatIf.
- `Invoke-SharedInfrastructure.ps1`: Init/Validate/Plan/Apply/Verify/Outputs cho cùng root/state shared; Plan không tự Apply.
- `SharedInfrastructure.Common.ps1`: gọi CLI/giữ exit code, đối chiếu backend key, hash file nguồn và kiểm saved plan.
- Plan/receipt/inputs/key thật tiếp tục nằm ngoài Git; bổ sung ignore cho receipt và tên key lab. Không sửa tài nguyên Terraform, không chạm state/key/inputs thật hoặc hai PNG người dùng đã xóa trước đó.

## 2. Kiểm tra thực chạy

Chạy bằng PowerShell 7 trong thư mục repo:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\tests\Test-SharedInfrastructureScripts.ps1
```

Kết quả cuối: **30 đạt, 0 lỗi; exit 0**. Mỗi lượt gọi script trong PowerShell con với CLI giả và thư mục fixture có khoảng trắng, không gọi Terraform/AWS/keygen thật. Fixture private key chỉ là chuỗi `NOT_A_REAL_PRIVATE_KEY`, không phải khóa có thể sử dụng.

| Nhóm kiểm tra | Kết quả |
|---|---|
| Plan | Exit 0/2 được chấp nhận, không tự apply; init/validate/plan/show lỗi thì dừng và không để receipt ready |
| Target | Chặn key bootstrap, workspace khác default, TF_CLI_ARGS và tên plan thoát root |
| Saved plan | Chặn JSON hỏng, delete/replacement; Apply đúng saved plan không tự init/plan |
| Chạy lại | Chặn plan/code/file inputs/receipt đổi, plan mới lỗi còn file plan cũ; không replay plan đã apply |
| Apply lỗi | Giữ trạng thái applying, yêu cầu plan/review lại |
| Verify | Exit 0 khi no-change, exit 1 khi còn thay đổi; không ghi đè saved plan |
| SSH key | Tạo fixture đủ hai file; giữ cặp có sẵn; chặn chỉ có một file/public key sai; WhatIf không tạo; native CLI lỗi; chặn key trong repo |
| Process | Truyền path có khoảng trắng đúng một đối số, profile có hiệu lực trong lúc gọi CLI và được khôi phục |

Lượt đầu có một lỗi ở harness xử lý parameter-binding error của PowerShell con; đã sửa harness để ghi nhận exit thất bại đúng như cách gọi entrypoint, rồi chạy lại đủ 30 case. Không phải lỗi tạo tài nguyên cloud.

Kiểm tra bổ sung: PowerShell AST parse cả 4 file `.ps1` mới không lỗi; `git diff --check` qua (có cảnh báo LF/CRLF); 203 local path links trong 19 Markdown có thay đổi đều tồn tại và không có trailing whitespace. `git check-ignore` xác nhận receipt và tên key lab được bỏ qua. `docs/` vẫn đúng sáu thư mục cấp đầu. Chưa commit/push trong đợt này.

## 3. Giới hạn

- Chưa chạy wrapper với backend/AWS thật, chưa tạo key thật bằng script, chưa apply EC2, SSH, kiểm tra egress hoặc bootstrap Kubernetes.
- Backend/provider Terraform vẫn thực thi account guard và quyền AWS. Kiểm backend cache local/receipt không thay thế việc xem đúng account/region và đọc plan.
- Receipt là guard chống nhầm plan, không phải chữ ký bảo mật. Hash kiểm file root/module/inputs local đã nêu trong README; không xác nhận mọi đầu vào ngoài file hoặc danh tính người đã đọc plan.
- Script key kiểm tồn tại/định dạng public key, chưa tự đối chiếu private/public về mật mã hoặc tự xoay khóa của máy đang chạy.
- Chưa nối script vào CI; chưa tạo workflow stop/start hoặc spending cap. Lịch 4 giờ/ngày vẫn do người vận hành thực hiện.

## 4. Trạng thái walkthrough compute

Log người vận hành trong hội thoại xác nhận init và validate compute thành công. Lượt plan đầu refresh network và đọc Ubuntu AMI nhưng dừng tại `file(pathexpand(var.ssh_public_key_path))` do không có file public key ở đường dẫn input. Đây là lỗi chuẩn bị input; chưa có compute saved plan thành công hoặc apply được cung cấp. Script key và tài liệu mới gom bước chuẩn bị đó để chạy lại thuận tiện.

Việc kiểm tra mô phỏng không cập nhật trạng thái cloud; [network apply report](network-apply-2026-10-21.md) và [compute discovery](compute-discovery-2026-10-21.md) vẫn ghi riêng nguồn/bối cảnh tương ứng.
