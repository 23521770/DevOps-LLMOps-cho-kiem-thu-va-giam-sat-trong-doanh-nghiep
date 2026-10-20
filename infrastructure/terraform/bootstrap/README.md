# Bootstrap S3 backend: code và hướng dẫn triển khai

**Cập nhật:** 20/10/2026. **Owner:** Lân; Vân review IAM/credentials, Phúc review state/recovery, Kiệt review retention/chi phí. **Trạng thái:** người vận hành đã chạy tay tạo bucket, migrate sang S3 và cung cấp kết quả `No changes`; script tự động hóa được kiểm tra riêng bằng CLI mô phỏng. Chưa kết luận đủ các tiêu chí nghiệm thu IAM/locking/recovery/audit.

Mục tiêu là tạo nơi lưu state dùng chung có kiểm soát thay đổi, phân quyền và đường phục hồi. Những thực hành này hướng tới vận hành production; chỉ được ghi “đã nghiệm thu” khi có bằng chứng trên account thật. S3 encryption/versioning hoặc một lần `apply` thành công riêng lẻ chưa chứng minh toàn bộ quy trình an toàn.

## 0. Chạy lại bằng script

Xem [hướng dẫn PowerShell](scripts/README.md) cho các chế độ `Prepare`, `Create`, `Migrate`, `Connect`, `Verify`. Script chính là [Invoke-StateBootstrap.ps1](scripts/Invoke-StateBootstrap.ps1), tự tìm root bootstrap nên có thể gọi từ gốc repo.

Máy đang kết nối bucket đã bootstrap dùng:

```powershell
pwsh -File .\infrastructure\terraform\bootstrap\scripts\Invoke-StateBootstrap.ps1 -Action Verify
```

Người clone repo dùng `Prepare` → điền inputs nhóm bàn giao → `Connect`; không chạy `Create` để tạo lại bucket hiện có. Các bước chạy tay bên dưới được giữ để học và đối chiếu khi xử lý lỗi.

## 1. Bootstrap giải quyết vấn đề gì?

Terraform state ghi quan hệ giữa địa chỉ resource trong code và object thật trên AWS. Để nhóm cùng dùng một state, ta lưu nó trong S3; lock tránh các thao tác Terraform cùng ghi state đó. Bootstrap là root tạo bucket và các lớp bảo vệ trước khi các root khác dùng backend này.

```mermaid
flowchart LR
    A["Kiểm tra account / region / quyền"] --> B["Bootstrap chưa có S3 backend: local state"]
    B --> C["Plan được review → tạo bucket và bảo vệ"]
    C --> D["Kiểm tra cấu hình bucket + lưu backup local state"]
    D --> E["Thêm backend config → init migrate-state"]
    E --> F["State bootstrap ở S3, key riêng và lock riêng"]
    F --> G["Foundation dùng bucket đó với key shared riêng"]
```

Lượt đầu chưa có `backend.tf`: bucket chưa tồn tại để backend init kết nối. File `backend.tf.example` không được Terraform tự nạp; chỉ copy thành `backend.tf` sau khi bucket đã tạo. Backend không tham chiếu `aws_s3_bucket.state.id` hoặc `var.*` để giải quyết vòng lặp này. [Backend configuration](https://developer.hashicorp.com/terraform/language/backend).

Bucket này chỉ dành cho Terraform state. Corpus, evaluation reports, model artifacts, Qdrant snapshots và backup ứng dụng có nơi lưu/quyền riêng; không cho API RAG đọc state để tiện lấy cấu hình.

## 2. Code hiện có và trách nhiệm từng file

| File | Vai trò | Vì sao cần |
|---|---|---|
| [versions.tf](versions.tf) | CLI constraint `~> 1.16.0`, AWS Provider pin `6.69.1` | Giảm trôi phiên bản; toolchain đã chọn CLI 1.16.6 |
| [providers.tf](providers.tf) | Region, expected account, tags | Tránh chạy nhầm account; biết owner của bucket |
| [variables.tf](variables.tf) | Bốn inputs có type/validation | Chặn placeholder/sai format sớm; không chứa credentials |
| [main.tf](main.tf) | Sáu managed resources bảo vệ backend | Desired state của bucket và các cấu hình S3 |
| [state-access.tf](state-access.tf) | Hai key và hai IAM policy documents | Backend bootstrap/shared có quyền đọc/ghi object riêng |
| [outputs.tf](outputs.tf) | Bucket, keys, JSON policy để review | Bàn giao location/quyền; output không tự cấp quyền |
| [bootstrap.tfvars.example](bootstrap.tfvars.example) | Mẫu account/region/name/owner | Copy thành file local rồi điền thông tin đã xác minh |
| [backend.tf.example](backend.tf.example) | Block backend S3 chưa kích hoạt | Giữ lượt tạo bucket đầu tiên dùng local state |
| [backend.hcl.example](backend.hcl.example) | Location/guard/lock của backend bootstrap | Cấu hình riêng với provider và tfvars |
| [tests/guardrails.tftest.hcl](tests/guardrails.tftest.hcl) | Mock plans kiểm input và phạm vi IAM | Thử lỗi cấu hình/quyền mà không tạo AWS resources |
| `.terraform.lock.hcl` | Provider selections/checksums sau init | Commit lock file đã kiểm tra; không phải khóa ghi state |

Tên `state` trong `aws_s3_bucket.state` là tên logic của resource Terraform. Nó không tự tạo file state trong S3; backend configuration ở lượt migration mới xác định object key.

## 3. Các lớp bảo vệ trong main.tf

| Cấu hình | Ý nghĩa | Giới hạn phải hiểu |
|---|---|---|
| `prevent_destroy = true` | Chặn plan destroy/replace bucket khi resource còn trong cấu hình | Không chặn người có quyền xóa trực tiếp trên AWS; bỏ resource khỏi code làm mất guard này |
| `force_destroy = false` | Không cho provider tự dọn object để xóa bucket | Không thay retention, IAM hoặc recovery |
| `BucketOwnerEnforced` | Bucket owner sở hữu objects, tắt ACL | Cần IAM/bucket policy đúng; không cấp quyền cho cả nhóm tự động |
| Bốn Block Public Access flags | Chặn các đường public qua ACL/policy | Vẫn phải review danh tính có quyền đọc state |
| Versioning `Enabled` | Giữ các object versions để phục hồi | Không tự chọn version tốt hay backup tài nguyên EC2 |
| SSE-S3 `AES256` | Mã hóa dữ liệu lưu trữ bằng S3 managed keys | Người có `GetObject` hợp lệ vẫn có thể đọc state |
| Deny insecure transport | Từ chối client gọi S3 bằng HTTP | Không phải Allow policy; có exception AWS service principal theo khuyến nghị AWS |

Policy `Principal = "*"` ở đây thuộc statement **Deny** insecure transport, không phải public read grant. Điều kiện `aws:PrincipalIsAWSService=false` tránh chặn nhầm service-to-service calls có network context bị AWS che bớt. [AWS S3 policy condition keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/amazon-s3-policy-keys.html).

SSE-S3 là baseline đã chọn cho account/budget của đồ án. Yêu cầu customer-managed KMS, rotation hoặc kiểm soát decrypt riêng cần quyết định về key, IAM/backend `kms_key_id`, dịch vụ được account cho phép và chi phí; code hiện tại chưa tạo CMK. [AWS default encryption](https://docs.aws.amazon.com/AmazonS3/latest/userguide/default-bucket-encryption.html).

Chưa đặt rule tự xóa state versions hoặc expire `.tflock`: không tự xóa dữ liệu phục hồi hay lock của thao tác đang chạy. Kiệt/Lân review số versions, dung lượng, thời hạn giữ và audit trước khi thêm lifecycle có xóa dữ liệu.

## 4. Identity và quyền: phân biệt ba việc

| Danh tính | Cần quyền gì? | Không tự có từ đâu? |
|---|---|---|
| Bootstrap provisioner | Tạo/đọc/cấu hình đúng bucket, tags/versioning/encryption/public-access/ownership/policy | Policy backend state không có quyền provision bucket |
| Bootstrap backend client | Đọc/ghi đúng state bootstrap và tạo/xóa lock của key đó | Provider `allowed_account_ids` không tự grant IAM |
| Shared foundation backend client | Đọc/ghi state shared và lock riêng | Ba app namespaces không tự cấp AWS quyền đọc state |

Đăng nhập bằng profile/session đã được cấp đúng quyền, không dùng root access key hoặc hardcode access keys trong HCL/tfvars/backend. `AWS_PROFILE` chỉ chọn profile; credentials vẫn theo AWS credential chain. Provider và backend có account guard riêng vì chúng được khởi tạo độc lập.

`backend_access_policies` chỉ xuất hai JSON documents để người quản lý IAM review/attach vào principal tương ứng. Nó không tạo role/user/policy attachment trong AWS. Backend policies cấp:

- `ListBucket` và `GetBucketLocation` trên dedicated state bucket. Listing thấy tên object trong bucket; chưa giới hạn metadata listing theo prefix để tránh phá workspace discovery của backend. Chỉ `default` workspace được thiết kế ở đây.
- `GetObject`/`PutObject` trên **một state key chính xác**.
- `GetObject`/`PutObject`/`DeleteObject` trên **lock object `.tflock` tương ứng**.

Không cấp `DeleteObject` trên state, `DeleteObjectVersion`, xóa bucket hoặc sửa bucket policy trong backend-client document. Policy này là Allow policy giới hạn; nếu principal đồng thời có policy rộng khác thì effective permissions có thể rộng hơn. Cần kiểm tra bằng identity thật, không chỉ đọc JSON. [S3 backend permissions](https://developer.hashicorp.com/terraform/language/backend/s3).

Người provision bucket cần một policy riêng. Review cả các quyền đọc mà AWS Provider phiên bản đã pin cần để refresh; dùng log lỗi/CloudTrail phù hợp để bổ sung quyền thiếu có phạm vi, không thay bằng `AdministratorAccess` chỉ để hết lỗi. Chưa xác minh policy/account hiện tại của bạn.

## 5. Chuẩn bị trước lệnh đầu tiên

Các lệnh dưới đây chạy từ **gốc repository trong PowerShell**, dùng đúng root `infrastructure/terraform/bootstrap`. Những thư mục `module`/`enviroment` hiện có được giữ nguyên; bootstrap chưa dựng VPC/EC2/Kubernetes hoặc ba app environments.

1. Kiểm tra account plan/credit/expiry, region, quyền tạo bucket và owner. Chọn tên bucket đáp ứng [S3 naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html). Chưa có region/name/account thật được điền trong code.
2. Nếu đã có bucket/state/backend từ lần chạy trước, kiểm kê và resume đúng state trước khi làm tiếp; không tạo state rỗng hoặc import một bucket chưa xác minh ownership.
3. Xác nhận `terraform version` trả 1.16.6 `windows_amd64`, AWS CLI đã cài. `.terraform-version` là convention cho version manager, không tự nâng CLI.
4. Xác minh `.terraform/`, `*.tfstate*`, `*.tfplan`, tfvars thật và `backend.hcl` được ignore; giữ examples, `.tf`, tests và `.terraform.lock.hcl` trong Git. State/plan có thể chứa dữ liệu nhạy cảm ngay cả khi output dùng `sensitive=true`.

Nếu dùng named profile đã có, thay tên bên dưới bằng tên của bạn; không gửi credentials cho người khác:

```powershell
$env:AWS_PROFILE = "REPLACE_WITH_YOUR_EXISTING_PROFILE"
aws sts get-caller-identity
terraform version
```

Đối chiếu Account/Arn với tài khoản được phép vận hành; lỗi credentials thì xử lý login/session trước. Không cần gửi access key/token/state file vào chat.

## 6. Lượt một: local state tạo bucket

### Bước 1 — Điền inputs

```powershell
Copy-Item -LiteralPath infrastructure/terraform/bootstrap/bootstrap.tfvars.example -Destination infrastructure/terraform/bootstrap/bootstrap.tfvars
```

**Khi chạy tay ngay trong thư mục `bootstrap`**, dùng lệnh ngắn sau thay cho lệnh trên:

```powershell
Copy-Item -LiteralPath .\bootstrap.tfvars.example -Destination .\bootstrap.tfvars
```

`-LiteralPath` chỉ file mẫu cần sao chép; `-Destination` chỉ file mới sẽ tạo. Dấu `.` là thư mục hiện tại, nên lệnh ngắn này được chạy sau khi bạn đã `cd` vào `infrastructure/terraform/bootstrap`.

Lệnh chỉ tạo file inputs local để điền region, account ID, tên bucket và người phụ trách; chưa tạo tài nguyên AWS. Khi thành công, PowerShell thường không in thông báo, nhưng bạn sẽ thấy file `bootstrap.tfvars` cạnh file mẫu.

Chỉ copy khi chưa có file đích; giữ file inputs đã điền của lần trước. Mở `bootstrap.tfvars` trong trình soạn thảo và thay đủ bốn giá trị mẫu bên dưới bằng thông tin thật của bạn:

```hcl
# Minh họa định dạng, KHÔNG phải account/region được chọn cho bạn.
aws_region        = "ap-southeast-1"
aws_account_id    = "123456789012"
state_bucket_name = "nt548-example-team-unique-tfstate"
owner             = "lan"
```

Region ví dụ phải được thay theo kiểm kê. Bucket name cần globally unique trong AWS partition; state keys không cần mỗi key một bucket. Các validation trong code chỉ kiểm syntax và một số reserved patterns, không gọi AWS để chứng minh tên còn trống/quyền hợp lệ.

Bạn có thể đã chạy `init` và `validate` trước bước điền inputs. Khi đó tiếp tục điền file này; cần hoàn tất inputs trước khi chạy `plan` ở Bước 3.

### Bước 2 — Init, format, validate

Ở lượt này chưa có file `backend.tf` đang hoạt động:

```powershell
terraform "-chdir=infrastructure/terraform/bootstrap" init
terraform "-chdir=infrastructure/terraform/bootstrap" fmt -check -recursive
terraform "-chdir=infrastructure/terraform/bootstrap" validate
```

`init` tải provider theo version/lock, chưa tạo bucket. `validate` kiểm schema/type/reference, chưa chứng minh AWS permissions/account/bucket access. Commit lock file sau review; các thành viên thường dùng `init -lockfile=readonly` sau khi lock đã có để phát hiện version drift.

Có thể chạy bộ kiểm tra không dùng AWS bằng **đúng file mock đã review**:

```powershell
terraform "-chdir=infrastructure/terraform/bootstrap" test -filter=tests/guardrails.tftest.hcl
```

File này dùng `mock_provider` và mọi run là `command = plan`; không gọi real AWS apply. Không suy mọi file `.tftest.hcl` đều an toàn để chạy: Terraform test khác có thể dùng real provider/apply.

### Bước 3 — Plan và review

```powershell
terraform "-chdir=infrastructure/terraform/bootstrap" plan -var-file=bootstrap.tfvars -out=bootstrap.tfplan
terraform "-chdir=infrastructure/terraform/bootstrap" show bootstrap.tfplan
```

Lần đầu, nếu không có tài nguyên/state cũ, mong đợi **6 managed resources thêm, 0 thay đổi, 0 xóa**. Review account/region/name, tags, bucket ownership, bốn public flags, versioning, AES256 và HTTPS policy. Root này không có EC2/EKS/NAT/KMS/CloudTrail resources. Thay HCL/inputs/lock sau khi review thì tạo và review plan mới.

Saved plan là file nhạy cảm, có thể chứa credentials/config/state values; không upload raw plan hoặc `show -json` vào artifact public. Người có quyền sửa/chọn plan được apply có quyền ảnh hưởng hạ tầng, cần kiểm soát artifact/approval trong CI sau này.

### Bước 4 — Apply đúng saved plan

Sau khi người vận hành và reviewer thống nhất đúng plan:

```powershell
terraform "-chdir=infrastructure/terraform/bootstrap" apply bootstrap.tfplan
terraform "-chdir=infrastructure/terraform/bootstrap" output state_bucket_name
terraform "-chdir=infrastructure/terraform/bootstrap" output state_keys
```

`apply` saved plan thực hiện các thay đổi đã plan; **không có thêm prompt yes/no thông thường** như `terraform apply` không truyền plan. Trong buổi học này các lệnh apply chỉ được viết để bạn thực hiện có chủ đích, chưa được assistant chạy.

Nếu apply thất bại giữa chừng, giữ nguyên state và kiểm kê phần đã tạo, sửa nguyên nhân rồi plan lại. Không xóa local state để “chạy lại từ đầu”.

## 7. Kiểm tra bucket và lưu backup local state

Điền biến từ thông tin đã xác minh hoặc lấy tên bucket bằng `terraform output -raw state_bucket_name`:

```powershell
$stateBucketName = "REPLACE_WITH_CREATED_STATE_BUCKET"
$stateRegionName = "REPLACE_WITH_REGION"
$stateAccountId = "REPLACE_WITH_12_DIGIT_ACCOUNT_ID"
aws s3api head-bucket --bucket $stateBucketName --expected-bucket-owner $stateAccountId --region $stateRegionName
aws s3api get-bucket-versioning --bucket $stateBucketName --expected-bucket-owner $stateAccountId --region $stateRegionName
aws s3api get-public-access-block --bucket $stateBucketName --expected-bucket-owner $stateAccountId --region $stateRegionName
aws s3api get-bucket-ownership-controls --bucket $stateBucketName --expected-bucket-owner $stateAccountId --region $stateRegionName
aws s3api get-bucket-encryption --bucket $stateBucketName --expected-bucket-owner $stateAccountId --region $stateRegionName
aws s3api get-bucket-policy --bucket $stateBucketName --expected-bucket-owner $stateAccountId --region $stateRegionName
```

Mong đợi: versioning Enabled, public flags đều true, BucketOwnerEnforced, AES256, HTTPS deny policy đúng. `head-bucket` thành công thường không in nội dung; ghi exit code. AccessDenied không tự chứng minh bucket không tồn tại; kiểm region/identity/IAM/ownership trước khi đổi tên hoặc import.

Lưu backup local state ra ngoài repo vào nơi owner bảo vệ quyền đọc; ví dụ một tên duy nhất trong user directory:

```powershell
$stateBackupDirectory = Join-Path $env:LOCALAPPDATA "Terraform\state-backups"
New-Item -ItemType Directory -Path $stateBackupDirectory -Force | Out-Null
$stateBackupPath = Join-Path $stateBackupDirectory ("nt548-bootstrap-" + (Get-Date -Format "yyyyMMdd-HHmmssfff") + ".tfstate")
Copy-Item -LiteralPath infrastructure/terraform/bootstrap/terraform.tfstate -Destination $stateBackupPath
```

Đây là file state chứa dữ liệu cần bảo vệ, không gửi qua chat/email/Git. Review NTFS permissions và cách owner lưu/khôi phục bản backup; thư mục trong user profile chưa tự là backup độc lập khỏi mất máy.

## 8. Lượt hai: đưa state bootstrap lên S3

### Bước 5 — Chuẩn bị quyền backend client

Người quản lý IAM review policy JSON được xuất trong `backend_access_policies.bootstrap`, attach vào principal chạy backend và kiểm effective permissions. Principal provision bucket có thể vẫn cần quyền quản lý bucket cho những lần bootstrap apply tiếp theo; không thay các quyền đó bằng policy backend rồi kết luận đủ vận hành root bootstrap.

State của foundation dùng document `.shared`; các principal RAG/app không cần document nào trong hai document này. Không dùng việc đọc remote state như giao diện chia sẻ tất cả outputs giữa các vai trò.

### Bước 6 — Kích hoạt backend sau khi bucket đã tồn tại

Chỉ khi các file đích chưa có, copy templates:

```powershell
Copy-Item -LiteralPath infrastructure/terraform/bootstrap/backend.tf.example -Destination infrastructure/terraform/bootstrap/backend.tf
Copy-Item -LiteralPath infrastructure/terraform/bootstrap/backend.hcl.example -Destination infrastructure/terraform/bootstrap/backend.hcl
```

Điền `backend.hcl`: bucket/region/account ID thật; giữ key **`nt548/bootstrap/terraform.tfstate`**, `encrypt=true`, `use_lockfile=true`. Key foundation là **`nt548/shared/infrastructure.tfstate`**, không dùng lẫn. `.tflock` được Terraform tạo theo thao tác khóa, không phải resource bạn tạo sẵn và không nhất thiết tồn tại khi không có writer.

`backend.tf` không chứa secret và được commit sau migration thành công. `backend.hcl` thật được ignore theo convention của repo; `.terraform/` lưu backend metadata cần bảo vệ. Không ghi credentials vào một trong hai file.

### Bước 7 — Migrate, không tạo state rỗng

```powershell
terraform "-chdir=infrastructure/terraform/bootstrap" init -migrate-state -backend-config=backend.hcl
```

Đọc prompt kiểm tra đúng source local state và bucket/key đích; xác nhận migration khi đúng. Không dùng `-force-copy` hoặc `-reconfigure` để bỏ qua bước copy state. Nếu key đích đã có state, dừng để đối chiếu lineage/serial/owner trước khi ghi đè. [Terraform init](https://developer.hashicorp.com/terraform/cli/commands/init).

### Bước 8 — Xác minh sau migration

```powershell
terraform "-chdir=infrastructure/terraform/bootstrap" workspace show
terraform "-chdir=infrastructure/terraform/bootstrap" state list
terraform "-chdir=infrastructure/terraform/bootstrap" plan -var-file=bootstrap.tfvars -detailed-exitcode
aws s3api head-object --bucket $stateBucketName --key nt548/bootstrap/terraform.tfstate --expected-bucket-owner $stateAccountId --region $stateRegionName --query '{VersionId:VersionId,Encryption:ServerSideEncryption,Bytes:ContentLength}'
```

Mong đợi workspace `default`, sáu địa chỉ resource đúng như trước, remote object có encryption/version metadata, plan **No changes** exit 0. Exit 2 nghĩa là plan còn thay đổi, exit 1 là lỗi; không gọi cả hai là migration thành công. Kiểm tra path qua backend config và remote object; không dựa riêng vào local state file còn hay mất.

Sau khi đã có remote backend, máy mới cần `backend.tf`, backend location config, đúng identity và `terraform init -backend-config=backend.hcl`; không copy một state local cũ để tạo bucket lại. Backend bucket tồn tại ngoài lifecycle của cluster; không destroy bootstrap khi dừng lab hoặc teardown foundation.

## 9. Tách ba môi trường và tách hai state

```text
Dedicated state bucket
  nt548/bootstrap/terraform.tfstate          # bucket và cấu hình bảo vệ
  nt548/bootstrap/terraform.tfstate.tflock   # lock tạm của key bootstrap
  nt548/shared/infrastructure.tfstate       # một VPC/ba EC2, triển khai ở bước sau
  nt548/shared/infrastructure.tfstate.tflock # lock tạm của key shared
```

Dev/staging/production là ba app environments trên một cluster đề xuất; không apply root ba EC2 ba lần hoặc dùng ba keys quản lý cùng VPC/EC2. Xem [environment contract](../../../docs/architecture/environments.md). Trong source hiện tại chưa tạo root foundation `shared`; không chạy Terraform vào các directory rỗng rồi coi đã có môi trường.

Một bucket/tài khoản và operator quản trị vẫn là ranh giới tin cậy chung. Tách object policies không làm account/cluster thành độc lập. Khi có yêu cầu compliance hoặc môi trường thật độc lập, review account/role/bucket/state boundaries trước khi mở rộng.

## 10. Tiêu chí để gọi bootstrap đã nghiệm thu

Các mục sau cần chạy trên account thật và lưu evidence; mock tests không thay thế:

| ID | Kết quả cần chứng minh | Owner |
|---|---|---|
| BS-01 | Account/region/bucket owner đúng; IAM của provisioner/backend được review, không dựa admin wildcard | Lân + Vân |
| BS-02 | Sáu resources được apply và cấu hình S3 thực tế khớp code | Lân |
| BS-03 | Migration giữ resource mapping; đúng key/lineage; plan No changes | Lân + Phúc |
| BS-04 | Hai writers thực sự chồng thời gian: writer thứ hai chờ/bị từ chối lock; không tắt lock | Phúc + Vân |
| BS-05 | Bootstrap client/shared client không GetObject/PutObject key của nhau; app principal không đọc state | Vân + Lân |
| BS-06 | Recovery drill có kiểm soát ở state/key thử riêng; chọn đúng version/lineage, plan được review sau recovery | Phúc + Lân |
| BS-07 | Có audit phương án theo dõi đọc/ghi state objects và thay đổi bucket policy, retention và cost được duyệt | Vân + Kiệt |
| BS-08 | Người khác dùng docs + đúng identity init/plan được từ máy mới, không cần gửi state/credentials | Cả nhóm |

BS-04 chỉ đạt khi chứng minh overlap thật; hai plan chạy lần lượt và đều thành công không chứng minh concurrency lock. Không xóa `.tflock` hoặc `force-unlock` khi chưa xác minh writer đã kết thúc.

Recovery: dừng writers, giữ bản hiện tại làm evidence/backup, chọn object version cùng lineage được review, đối chiếu tài nguyên AWS hiện tại, diễn tập ở phạm vi thử và review plan trước khi quay lại vận hành. State versioning không tự đảo ngược hạ tầng hoặc khôi phục app data; khôi phục state cũ sai có thể làm plan tạo trùng/xóa nhầm.

Audit đọc/ghi state cần đánh giá S3 object data events; lịch sử management events không tự đủ cho `GetObject`/`PutObject`. CloudTrail/log storage/retention và quyền xem log cần kiểm account/budget trước khi bật. Code bootstrap chưa tạo audit trail hoặc báo đã có logging cho state. [AWS S3 CloudTrail events](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cloudtrail-logging-s3-info.html).

## 11. Hiện trạng kiểm tra và tài liệu đọc tiếp

Kết quả kiểm tra code, buổi chạy tay và kiểm tra script được tách riêng tại [báo cáo bootstrap](../../../docs/evidence/reports/bootstrap-validation-2026-10-20.md). Ngày 20/10/2026, người vận hành đã cung cấp output AWS xác nhận bucket có versioning, AES256, bốn public flags, BucketOwnerEnforced và HTTPS deny policy; state object ở key bootstrap dài 11.808 byte, có VersionId. Terraform đọc đủ sáu resources và plan sau migration báo `No changes`. Đây là bằng chứng do người vận hành cung cấp trong buổi thực hành, chưa phải script đã được chạy thật trên AWS hoặc đầy đủ BS-01–BS-08.

Trong phiên công cụ của trợ lý trên Windows, nạp provider schema vẫn từng gặp lỗi local plugin TLS handshake `x509: certificate signed by unknown authority`; người vận hành đã chạy Terraform thành công trong terminal riêng. Cùng bộ code đã validate và chạy sáu mock-plan tests thành công trên Ubuntu/WSL. Nếu gặp lỗi đó, xử lý môi trường hoặc dùng toolchain WSL/Linux đã chuẩn bị; không tắt TLS verification để vượt lỗi. Đăng nhập AWS cho WSL/Linux là cấu hình riêng; mock tests không dùng credentials.

Đọc [Terraform practical guide](../../../docs/engineering/infrastucture/terraform-practical-guide.md) để học root/module/state; ví dụ `infra/...` trong guide là cấu trúc tham khảo. Root triển khai thực của lượt này là **`infrastructure/terraform/bootstrap`**, code cạnh README này là nguồn vận hành hiện hành và có thêm ownership/input/IAM guardrails so với ví dụ cơ bản.

Nguồn chính thức: [S3 backend và locking](https://developer.hashicorp.com/terraform/language/backend/s3), [mock provider tests](https://developer.hashicorp.com/terraform/language/tests/mocking), [sensitive state/plan](https://developer.hashicorp.com/terraform/language/manage-sensitive-data), [S3 security](https://docs.aws.amazon.com/AmazonS3/latest/userguide/security-best-practices.html).
