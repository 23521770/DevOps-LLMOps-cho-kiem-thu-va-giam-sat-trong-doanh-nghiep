# Chạy bootstrap bằng PowerShell

Script chính: [Invoke-StateBootstrap.ps1](Invoke-StateBootstrap.ps1). Nó gom các lệnh đã thực hành vào quy trình có kiểm tra lỗi và kết quả cuối. [StateBootstrap.Common.ps1](StateBootstrap.Common.ps1) là loader, các hàm đã tách thành [6 nhóm trong lib](README.md#internal-library); không chạy riêng file nội bộ.

Từ gốc repo có thể gọi ngắn: `pwsh -NoProfile -File ./ops.ps1 state verify` hoặc `state prepare/connect/migrate/create`. Điểm gọi ngắn chuyển action sang chính script này, không thay logic state. `create` vẫn gồm plan/review/apply rồi migrate với prompt; đây không phải một lệnh chỉ xem plan. Các tùy chọn nâng cao và bài học chạy tay bên dưới tiếp tục dùng entrypoint đầy đủ.

[Danh mục script toàn đồ án](../../../../scripts/README.md) có lệnh kiểm tra toolchain local theo scope `Bootstrap`; [kiến trúc automation](../../../../docs/architecture/automation.md) quy định cách mở rộng script. Entry và các hàm bootstrap vẫn giữ vị trí/cách chạy hiện tại.

Yêu cầu PowerShell **7.2 trở lên**, Terraform **1.16.x** (nhóm chọn 1.16.6), AWS CLI **v2** và phiên AWS/profile đã đăng nhập. Script kiểm tra phiên bản và đối chiếu STS Account với inputs trước khi thao tác. Không tự cài công cụ, tạo credentials hoặc cấp IAM.

Tên chính của tham số chọn AWS profile là `-AwsProfile`; các ví dụ `-Profile` cũ vẫn được hỗ trợ bằng alias. Profile được áp dụng tạm qua `AWS_PROFILE` rồi khôi phục, không gán vào biến tự động `$PROFILE` của PowerShell.

Ví dụ bên dưới chạy từ gốc repo. Script tự tìm root bootstrap theo vị trí của nó và tự khôi phục working directory/profile sau khi kết thúc. Không cần `cd` vào bootstrap khi gọi script bằng đường dẫn đầy đủ.

## 1. Chọn đúng chế độ

| Chế độ | Dùng khi nào? | Script thực hiện |
|---|---|---|
| `Prepare` | Lần đầu trên máy mới | Tạo mẫu `bootstrap.tfvars` nếu chưa có; giữ file cũ |
| `Create` | Tạo bootstrap mới, hoặc tiếp tục lần tạo dở còn state local | Kiểm tra account → init local → fmt/validate → plan/review/apply → kiểm bucket → backup → migrate → verify |
| `Migrate` | Đã tạo đủ bucket/cấu hình bằng tay, còn state local | Kiểm bucket và state → backup → tạo cấu hình backend nếu thiếu → migrate → kiểm lineage/mapping → verify |
| `Connect` | Clone repo để dùng bootstrap đã có remote state | Kiểm object state → chuẩn bị backend → init vào S3 → verify; không apply |
| `Verify` | Máy đã kết nối S3, cần kiểm tra lại | Kiểm backend/bucket/object/sáu resources và yêu cầu plan `No changes`; đây là mặc định |

**Bucket của nhóm đã bootstrap và migrate:** người đang dùng máy hiện tại chọn `Verify`; người clone repo trên máy mới chọn `Prepare`, điền inputs, rồi `Connect`. Mỗi người không tạo một bucket khác cho cùng bootstrap.

## 2. Kiểm tra lại hệ thống hiện có

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Verify
```

`Verify` kiểm bucket owner/region, versioning, AES256, bốn cờ chặn public, BucketOwnerEnforced và HTTPS deny policy. Nó kiểm object state có dữ liệu/version/AES256, đúng sáu địa chỉ resources, rồi chạy `plan -detailed-exitcode`.

Script trả exit **0** khi tất cả đạt và plan không có thay đổi; exit **1** khi có lỗi hoặc drift. Terraform plan exit 2 được báo là còn thay đổi, không bị coi là PASS. Verify không apply tài nguyên; plan vẫn tạo/xóa lock S3 theo cơ chế backend.

## 3. Người clone repo dùng bucket đã có

Tạo mẫu inputs:

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Prepare
```

Điền `bootstrap/bootstrap.tfvars` bằng thông tin nhóm bàn giao:

```hcl
aws_region        = "ap-southeast-1"
aws_account_id    = "THAY_BANG_ACCOUNT_ID_12_CHU_SO"
state_bucket_name = "uit-nt548-g5-llmops-tfstate-2026-a7c9"
owner             = "THAY_BANG_OWNER_HIEN_TAI_CUA_BUCKET"
```

`owner` là người/vai trò chịu trách nhiệm bucket đã được nhóm chốt, không tự đổi thành tên người vừa clone. Nếu đổi owner, plan có thể báo thay đổi tags. Lấy `Account` gồm 12 chữ số từ STS; không lấy `UserId`, ARN hoặc access key. Bộ đọc inputs nhận đúng bốn chuỗi một dòng như mẫu, có thể có comment `#`; không nhận biểu thức HCL hoặc biến thừa.

Kết nối bằng session hiện tại:

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Connect
```

Nếu nhóm dùng named profile đã đăng nhập, thêm `-Profile`:

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Connect -Profile nhom5
```

Script tạo `backend.hcl` từ inputs nếu chưa có. File có sẵn phải khớp bucket/region/account, key `nt548/bootstrap/terraform.tfstate`, `encrypt=true`, `use_lockfile=true`; script không ghi đè cấu hình khác để tự đổi nơi lưu state. Backend bootstrap và foundation shared vẫn dùng hai key riêng.

Connect không copy state từ máy khác, không migrate, không import và không apply. Nếu máy đang có state local chứa resources nhưng chưa init S3, script dừng và hướng dẫn dùng Migrate. Principal cần quyền đọc cấu hình bucket và quyền Terraform refresh/lock/state; chỉ policy đọc/ghi state object chưa đủ kiểm chứng cả root bootstrap. Xem [phân quyền](../README.md#4-identity-và-quyền-phân-biệt-ba-việc).

## 4. Tạo bootstrap mới

Dùng Prepare như trên, điền account/region/owner của môi trường mới và **tên bucket mới** hợp lệ, chưa bị sử dụng. Sau đó:

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Create
```

Luồng chạy:

1. Kiểm toolchain, account và workspace default; kiểm bucket đã có hay chưa. `403`/AccessDenied làm dừng, không được hiểu thành tên bucket còn trống.
2. Nếu repo đã có `backend.tf`, tạm cất thành `backend.tf.bootstrap-disabled` để lượt tạo bucket dùng local backend. `finally` khôi phục file cả khi init/plan/apply lỗi; state và plan được giữ để đối chiếu.
3. Chạy init theo lock file, fmt check, validate và saved plan có tên riêng. Chỉ nhận đúng sáu resources bootstrap với hành động create/no-op; từ chối update, replace, delete hoặc resource lạ.
4. Hiển thị plan và yêu cầu nhập đúng tên bucket để apply. Nếu code/inputs/lock thay đổi trong lúc review, script dừng trước apply. Saved plan được lưu local và ignore bởi Git.
5. Kiểm cấu hình bucket trên AWS; backup state ngoài repo với tên thời gian + hậu tố riêng và đối chiếu SHA-256.
6. Chuẩn bị backend config, bảo đảm state đích chưa tồn tại và chạy `init -migrate-state`. Terraform vẫn hỏi xác nhận copy local → S3; đọc prompt và nhập `yes` khi đúng đích.
7. Đối chiếu lineage, serial và resource IDs sau migration, rồi chạy Verify.

`Create` dừng nếu root đã dùng S3, nếu bucket có sẵn nhưng thiếu local state tương ứng, hoặc nếu remote state đã tồn tại. Không tự import hay ghi đè. Apply dở vẫn giữ local state và khôi phục backend file; sửa nguyên nhân rồi có thể chạy lại Create để hoàn thành phần còn thiếu. Không dùng Create để cập nhật một bootstrap đang vận hành.

`-Approve` chỉ dành cho người đã review và muốn bỏ prompt nhập tên bucket ở bước apply. Nó **không** tự trả lời prompt migration; script không phải pipeline CI hoàn toàn không tương tác. Mặc định không thêm cờ này.

## 5. Tiếp tục từ bước đã chạy tay

Nếu đã apply đủ sáu resources nhưng chưa chuyển state:

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Migrate
```

Migrate kiểm bucket, backup rồi chuyển state và kiểm chứng. Nếu đã kết nối đúng S3 backend thì chỉ Verify, không migrate lại. Nếu key đích đã có state, nó dừng để đối chiếu lineage/serial; không tự ghi đè hoặc khôi phục state cũ.

Backup mặc định ở `%LOCALAPPDATA%\Terraform\state-backups` trên Windows. Có thể chọn thư mục được bảo vệ khác bằng `-BackupDirectory`; script không nhận thư mục nằm trong repo/root bootstrap. State không được in ra log; backup không tự thành bản sao độc lập khỏi mất máy, cần chính sách lưu và quyền đọc phù hợp của nhóm.

## 6. Các lỗi thường gặp

| Thông báo | Cách xử lý |
|---|---|
| Account không khớp hoặc nhập UserId | Sửa `aws_account_id` hoặc chọn đúng session/profile; không đổi guard chỉ để hết lỗi |
| Chưa init S3 trên máy mới | Chạy Connect sau khi điền đúng bốn inputs |
| Backend metadata/config trỏ đích khác | Giữ state/config và đối chiếu; script không tự `-reconfigure` |
| Root đã dùng S3 khi chạy Create | Chạy Verify, hoặc Connect trên máy mới |
| Còn `backend.tf.bootstrap-disabled` | Lần trước có thể bị kill/mất điện; đối chiếu file rồi khôi phục tên `backend.tf` trước khi chạy lại; giữ state |
| `TF_WORKSPACE`, `.terraform/environment` khác default | Kiểm tra root/state đang dùng; không áp bootstrap vào workspace app |
| Có `TF_DATA_DIR` hoặc `TF_CLI_ARGS*` | Bỏ override trong phiên chạy này để dùng đúng metadata và tham số của script |
| Plan exit 2 trong Verify | Review thay đổi thật; script không tự sửa drift |
| Provider schema / TLS handshake | Dừng tại lỗi, giữ state/plan; xử lý môi trường hoặc dùng toolchain Linux/WSL đã chuẩn bị; không tắt TLS |
| Migration thiếu quyền state/lock | Người quản lý IAM cấp đúng phạm vi state key và `.tflock`; không thêm quyền admin để chạy cho xong |

Script hiện chỉ hỗ trợ standard AWS partition và default workspace, cùng baseline SSE-S3 của root này. Nó không cấp IAM, kiểm account credit/expiry, tạo CloudTrail, kiểm concurrency thật hoặc diễn tập recovery; các mục đó vẫn theo [BS-01–BS-08](../README.md#10-tiêu-chí-để-gọi-bootstrap-đã-nghiệm-thu).

## 7. Kiểm tra script mà không dùng AWS

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\bootstrap\tests\Test-StateBootstrapScripts.ps1
```

Bộ kiểm tra thay toàn bộ `aws`/`terraform` bằng command giả lập, bỏ credentials/env overrides của process test và tạo fixtures dưới thư mục Temp riêng. Nó kiểm luồng thành công lẫn lỗi, bảo toàn state/config và phân biệt mã thoát; không tạo bucket hay gọi Terraform/AWS thật. Fixture chỉ chứa dữ liệu mô phỏng. Kết quả local nằm ở [lịch sử automation](../../../../docs/archive/reports/automation-history.md#refactor); kết quả chạy tay AWS ở [lịch sử bootstrap](../../../../docs/archive/reports/infrastructure-history.md#bootstrap).

Nguồn hành vi CLI: [Terraform init/migrate](https://developer.hashicorp.com/terraform/cli/commands/init), [plan và detailed exit code](https://developer.hashicorp.com/terraform/cli/commands/plan), [S3 backend/locking/quyền](https://developer.hashicorp.com/terraform/language/backend/s3), [AWS HeadBucket](https://docs.aws.amazon.com/cli/latest/reference/s3api/head-bucket.html).


<a id="internal-library"></a>
## 8. Thư viện nội bộ

Common chỉ nạp các file lib dưới đây; không chạy riêng từng file. Người dùng chạy entrypoint ở trên, người sửa code mở nhóm hàm tương ứng.

| File | Khi nào cần mở? |
|---|---|
| [Bootstrap.Commands.ps1](lib/Bootstrap.Commands.ps1) | CLI runner, exit code, stdout và JSON |
| [Bootstrap.Inputs.ps1](lib/Bootstrap.Inputs.ps1) | Bốn inputs, version tool, AWS account/profile/workspace guard |
| [Bootstrap.S3.ps1](lib/Bootstrap.S3.ps1) | Bucket owner/region, versioning/encryption/public policy và đọc object state |
| [Bootstrap.Backend.ps1](lib/Bootstrap.Backend.ps1) | Metadata backend, target key/account, tạo/kiểm backend.hcl và workspace |
| [Bootstrap.State.ps1](lib/Bootstrap.State.ps1) | Danh sách sáu resources, lineage/serial/mapping và backup ngoài repo |
| [Bootstrap.Workflows.ps1](lib/Bootstrap.Workflows.ps1) | Các bước Create, Migrate, Connect, Verify phối hợp với nhau |
