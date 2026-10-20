# Kiểm tra code bootstrap S3 backend — 20/10/2026

**Phạm vi:** ghi riêng kiểm tra code ban đầu không credentials, buổi chạy tay AWS do người vận hành cung cấp output và kiểm tra script tự động hóa bằng CLI mô phỏng. Source root: [`infrastructure/terraform/bootstrap`](../../../infrastructure/terraform/bootstrap/README.md). Các mục ban đầu bên dưới thuộc lượt chuẩn bị code; hai mục bổ sung cuối ghi kết quả buổi thực hành và automation, không gộp mock thành bằng chứng AWS.

## Code và hướng dẫn được chuẩn bị

- Sáu managed resources: S3 bucket, ownership BucketOwnerEnforced, bốn public-access flags, versioning, SSE-S3 AES256 và bucket policy deny insecure transport với AWS service-principal exception.
- `prevent_destroy=true`, `force_destroy=false`; provider expected account, input validation, owner/project tags, versions và provider lock file đã chọn.
- Hai state keys riêng cho bootstrap và foundation shared; IAM policy documents giới hạn state/lock theo key. Chỉ render JSON, không tạo role/user/policy attachment.
- Backend templates giữ đuôi `.example` để lượt tạo bucket đầu tiên dùng local state. README hướng dẫn plan/apply có review, kiểm bucket, backup local state, migration, verify và BS-01–BS-08 cho IAM/locking/recovery/audit.
- Giữ thư mục `module`/`enviroment` do người dùng chọn. Chưa thêm root foundation hoặc resources VPC/EC2/EKS/NAT/KMS/CloudTrail.

## Kiểm tra thực chạy

CLI Terraform **1.16.6**, AWS Provider **6.69.1**. Các lệnh init/validate/test chạy trên bản sao source trong thư mục tạm; bỏ các biến `AWS_*`/`TF_*` của môi trường, tắt EC2 metadata, trỏ AWS config/credentials vào đường dẫn không tồn tại. Init dùng `-backend=false`; chỉ tải provider, không kết nối AWS backend.

| Kiểm tra | Kết quả |
|---|---|
| Windows amd64 `terraform fmt -recursive` trên source bootstrap | Exit 0; code/tests đúng format |
| Windows amd64 `init -backend=false -input=false` trên bản sao | Exit 0, provider 6.69.1 được kiểm chữ ký HashiCorp |
| Windows `validate -json` | Exit 1 khi load plugin schemas, chưa xác nhận HCL bằng provider trên Windows |
| Windows diagnostic log | Local gRPC TLS handshake: `x509: certificate signed by unknown authority`; không thay TLS verification hoặc trust settings để vượt lỗi |
| Linux CLI archive | Đối chiếu SHA256 với manifest HashiCorp đã lấy khi nâng CLI cùng ngày |
| Ubuntu/WSL `fmt -check -recursive` | Exit 0 |
| Ubuntu/WSL `init -backend=false -input=false -no-color` | Exit 0, AWS 6.69.1 có chữ ký HashiCorp |
| Ubuntu/WSL `validate -json` | Exit 0, `valid=true`, **0 errors, 0 warnings** |
| Ubuntu/WSL `test -filter=tests/guardrails.tftest.hcl -no-color` | Exit 0, **6 passed, 0 failed** |
| `.terraform.lock.hcl` | Provider 6.69.1, kết hợp checksums từ Windows init và Linux init; đưa lock đã kiểm tra vào source |
| Kiểm tra tài liệu | 55 Markdown, 484 local links và 55 anchors hợp lệ; code fences cân bằng; sơ đồ bootstrap mới parse/render được |
| Bảo toàn và Git ignore | 10 file code/test/example trùng bản đã validate; 11 probes xác nhận state/plan/inputs thật được ignore và code/examples/lock được giữ; các ignore người dùng đã thêm được bảo toàn |

Sáu runs đều dùng `mock_provider "aws"`, `command = plan`:

1. Chặn account ID placeholder toàn số 0.
2. Chặn tên bucket có ký tự không hợp lệ.
3. Chặn reserved bucket prefix `amzn-s3-demo-`.
4. Chặn owner trống.
5. Chặn region placeholder.
6. Kiểm phạm vi IAM: mỗi client chỉ có Get/Put state của mình; DeleteObject chỉ trên `.tflock`, không wildcard resource; state keys khác nhau.

Tests xác nhận các guardrails của cấu hình và policy document, không xác nhận IAM đã attach/effective permissions, AWS account thực hay S3 locking thực tế. Provider account guard và quyền đều cần được kiểm lại với danh tính thật trước cloud plan.

## Những gì chưa chạy trong lượt chuẩn bị code ban đầu

Không gọi STS/account inventory bằng credentials của người dùng; không AWS backend init, real cloud plan/apply, IAM attachment, state migration, lock concurrency, data-event logging hoặc restore. Không tạo bucket, tạo EC2, thay Kubernetes hay đổi state hiện có. Chưa chọn thay người dùng account/region/bucket name/budget.

Các bước triển khai thật và tiêu chí BS-01–BS-08 ở [walkthrough](../../../infrastructure/terraform/bootstrap/README.md#10-tiêu-chí-để-gọi-bootstrap-đã-nghiệm-thu). Windows provider TLS vẫn là giới hạn môi trường đang tồn tại; kết quả WSL không được mô tả thành Windows đã hết lỗi.

## Phạm vi thay đổi và bảo toàn

Trước lượt này, người dùng đã sửa `.gitignore`, tạo các file `.tf`/example rỗng và README Terraform rỗng. Điền các file đã chuẩn bị, thêm `state-access.tf`, templates, tests, README và provider lock. Chỉ bổ sung ignore cho `.tfvars.json` và crash logs; giữ các ignore người dùng đã thêm. Chỉnh các mục lục/README hiện hành để phân biệt source bootstrap mới với ví dụ trong guide và hạ tầng chưa triển khai.

Giữ nguyên RAG source/datasets, GitHub workflows, module/network và cấu trúc enviroment/dev/staging/production. Không commit/push trong lượt chuẩn bị code này.

## Bổ sung: người vận hành chạy tay trên AWS — 20/10/2026

Nguồn: output do người dùng gửi trong buổi hướng dẫn, cộng đối chiếu file/metadata local của trợ lý. Trợ lý không chạy apply/migrate thay người vận hành. Không lưu raw state, raw plan hoặc credentials vào báo cáo.

| Bước | Kết quả được cung cấp/đối chiếu |
|---|---|
| Toolchain/session | Người dùng xác nhận STS thành công; Terraform 1.16.6 windows_amd64 |
| Tạo bucket | Người dùng xác nhận apply xong; state local ghi nhận sáu resources |
| Bucket/region | `uit-nt548-g5-llmops-tfstate-2026-a7c9`, `ap-southeast-1` |
| Kiểm cấu hình AWS | Versioning Enabled, AES256, bốn public flags true, BucketOwnerEnforced; policy Deny HTTP có ngoại lệ AWS service và đúng bucket/object ARNs |
| Backup | `nt548-bootstrap-20261020-171859240.tfstate`, 11.808 byte, ngoài repo; trợ lý đối chiếu SHA-256 khớp state local trước migration |
| Migration | Người dùng cung cấp output init S3 thành công; metadata local trỏ đúng bucket/key, account guard, encrypt và use_lockfile |
| Remote object | Key `nt548/bootstrap/terraform.tfstate`, ContentLength 11808, ServerSideEncryption AES256, VersionId `YaVpofZR0vP9h.bjcsoHY30WABUrxJ92` |
| Resource mapping | Output `terraform state list` có đúng sáu địa chỉ bootstrap |
| Plan sau migration | Người dùng cung cấp `No changes. Your infrastructure matches the configuration.` |

Các kết quả này xác nhận luồng chạy tay tạo bucket và chuyển state. Chưa có bài kiểm tra concurrency thật, quyền IAM đối kháng theo từng principal, recovery drill, audit data events hoặc người khác thực chạy từ máy mới; không đánh dấu toàn bộ BS-01–BS-08 PASS. Buổi chạy tay chưa đối chiếu lineage/serial bằng state pull; script bổ sung kiểm tra đó trong luồng Migrate.

## Bổ sung: script PowerShell — 20/10/2026

Source: [script chính](../../../infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1), [hàm dùng chung](../../../infrastructure/terraform/bootstrap/scripts/StateBootstrap.Common.ps1), [hướng dẫn](../../../infrastructure/terraform/bootstrap/scripts/README.md), [bộ kiểm tra](../../../infrastructure/terraform/bootstrap/tests/Test-StateBootstrapScripts.ps1).

Script có năm chế độ Prepare/Create/Migrate/Connect/Verify. Không tự cấp IAM, import, destroy, force-copy, reconfigure hoặc bỏ khóa state. Create xử lý repo đã có backend.tf bằng tạm cất/khôi phục file trong finally; giữ state khi lỗi. Backup có tên riêng và kiểm SHA-256. Migrate chặn state đích đã có, đối chiếu lineage/serial/resource IDs sau copy. Connect không apply; Verify yêu cầu đủ kiểm tra AWS và plan exit 0.

Lệnh kiểm tra:

```powershell
pwsh -NoProfile -File infrastructure/terraform/bootstrap/tests/Test-StateBootstrapScripts.ps1
```

Kết quả thực chạy trên PowerShell **7.6.5**: **34 passed, 0 failed**. Các test dùng global functions mô phỏng toàn bộ `aws`/`terraform`, dữ liệu AWS giả và fixtures riêng dưới Temp, bao gồm đường dẫn có dấu cách. Bộ test tự tạo process PowerShell riêng, bỏ AWS/TF environment trong process đó và trỏ credential/config file tới đường dẫn không tồn tại; không đổi session AWS của process gọi. Một test gọi executable `pwsh` thật với lệnh in chuỗi giả/exit 2 để kiểm runner giữ đúng stdout/mã thoát khi capture và khi hiển thị trực tiếp; không gọi AWS hoặc Terraform thật.

Các nhóm tình huống đã kiểm:

- Prepare giữ inputs có sẵn; chặn UserId, sai account và workspace app trước khi thao tác.
- Verify baseline đạt, public/encryption/policy sai, provider lỗi và plan exit 2; không apply khi Verify.
- Clone mới Connect đúng remote state, named profile được dùng và khôi phục; dừng khi state đích 403/404 hoặc đang có local state cần migrate.
- Create với backend.tf đã có trong repo; từ chối root đang dùng S3/bucket có sẵn thiếu state/403, plan replace-delete và source thay đổi sau plan.
- Lỗi schema hoặc apply dở vẫn khôi phục backend.tf và giữ state; chạy lại hoàn thành được phần tạo dở.
- Migrate không ghi đè remote state; backup ngoài repo có checksum; phát hiện lệch lineage hoặc resource IDs, và init thành công nhưng chưa copy state không được coi là PASS.
- File backend còn lại sau lần bị kill được giữ để đối chiếu; backend block ngoài dự kiến và backend.hcl sai key bị chặn.
- Output state thô không bị đưa vào thông báo lỗi khi state pull thất bại.

Kiểm tra bổ sung trên bản source cuối: cả ba file PowerShell parse AST không lỗi; bảy Markdown cập nhật có 71 local links và bốn anchors hợp lệ, code fences cân bằng; 11 Git-ignore probes đạt (state/plan/inputs/backend config/file backend tạm được ignore, code/examples/lock vẫn track được). SHA-256 của các file inputs/backend config/backend metadata/state local có mặt trên máy thật được chụp trước và sau kiểm thử, kết quả không đổi.

Giới hạn: các script chưa được chạy end-to-end trên AWS thật trong lượt viết automation này. Kết quả mock không chứng minh quyền effective IAM, dịch vụ/account plan/credit hiện có, lock concurrency hoặc recovery. Các Terraform resources không thay đổi trong lượt này; kết quả sáu Terraform mock tests ở phần đầu không được coi là đã chạy lại chỉ vì có thêm test PowerShell.
