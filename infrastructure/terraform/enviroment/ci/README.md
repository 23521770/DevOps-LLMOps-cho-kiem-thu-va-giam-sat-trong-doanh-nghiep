# EC2 CI agent — Terraform state riêng

**Owner:** Lân; Vân review quyền/agent, Kiệt review chi phí. Root này chỉ tạo **EC2 thứ tư** 2 vCPU/4 GiB (`c7i-flex.large`), 40 GiB gp3 và SG. Máy này **không** là Kubernetes worker. Controller Jenkins nằm trong cluster; xem [runbook Jenkins](../../../jenkins/README.md).

## Đầu vào và tác động

- `backend.hcl` và `terraform.tfvars` thật nằm cạnh `.tf` nhưng bị Git ignore. Copy các file `.example` khi clone mới. Dùng bucket state bootstrap hiện có, **key riêng** `nt548/ci/infrastructure.tfstate`, account `682849160611` và từng public IPv4 **/32** đang dùng để SSH. Validation từ chối CIDR rộng như `0.0.0.0/0`. Ngày 28/10 máy tác giả có `1.54.206.66/32`; sau khi bật/tắt Cloudflare hoặc đổi mạng, phải kiểm lại bằng `(Invoke-RestMethod 'https://checkip.amazonaws.com').Trim()` và cập nhật trước Plan.
- `shared_state_bucket` chỉ vào S3 state của foundation; root này **đọc** output VPC/subnet/node SG. `ssh_key_name` là key pair hiện có; private key không vào Terraform.
- Plan dự kiến tạo `aws_instance.agent`, SG CI, rule SSH theo CIDR, egress và rule **32080 chỉ từ SG CI agent** vào SG các node. Không cấp IAM instance profile; job pilot không có quyền ECR. Root volume giữ khi **Stop**, mất khi instance bị terminate/replace. Terraform đọc `aws_ec2_instance_type` và chặn ngay tại Plan nếu type không Free Tier eligible, khác 2 vCPU/4 GiB hoặc không hỗ trợ amd64. `c7i-flex` không dùng cấu hình CPU credits của họ T; kiểm giá/credit/quota hiện hành trước Apply.

## Chạy từ PowerShell ở gốc repo

```powershell
pwsh -NoProfile -File .\ops.ps1 ci plan -PlanName ci-agent.tfplan
```

Đọc plan: chỉ resource CI kể trên được **create** hoặc **no-op**, không có update/delete/replace. Plan lưu `ci-agent.tfplan` và receipt local (đều bị ignore). Exit 0 là Plan được lưu, **chưa tạo máy**; exit 1 là lỗi hoặc plan vượt phạm vi. Runner tự `init -reconfigure`, `fmt -check`, `validate`, `plan -detailed-exitcode` và đọc JSON plan. Terraform vẫn kiểm provider/account/state khi Apply.

Sau khi review đúng plan, người vận hành chủ động chạy:

```powershell
pwsh -NoProfile -File .\ops.ps1 ci apply -PlanName ci-agent.tfplan
pwsh -NoProfile -File .\ops.ps1 ci verify
pwsh -NoProfile -File .\ops.ps1 ci outputs
```

Apply chỉ nhận saved plan khớp SHA256 của source/inputs và receipt `ready`; lỗi hoặc ngắt giữa chừng thì **Plan lại**, không chạy lại plan cũ. Verify yêu cầu Terraform no-change; chưa chứng minh SSH hoặc Jenkins online. `outputs` in instance ID và private/public IP để điền inventory Ansible. Public IPv4 có thể đổi sau Stop/Start; private IP thường giữ khi cùng EC2, nhưng luôn đối chiếu output và AWS.

**Khôi phục Apply dở ngày 28/10:** AWS Free plan từ chối `t3.medium` (`InvalidParameterCombination: not eligible for Free Tier`). Terraform đã lưu SG và ba rule vào CI state. AWS API xác nhận `c7i-flex.large` eligible, 2 vCPU/4096 MiB/x86_64 và được offer ở `ap-southeast-1a`; source đã đổi sang type này và thêm guard tại Plan. Saved plan cũ cùng receipt trạng thái `applying` không dùng lại. Người vận hành đã chạy Plan khôi phục **1 create EC2, 4 no-op** và Apply thành công; sau đó `ci verify` đạt no-change, `ci status` thấy máy running. `ci outputs` in địa chỉ để điền inventory; vẫn phải kiểm SSH và Jenkins agent riêng. Không chạy `destroy`, `-target` hoặc tạo máy bằng AWS CLI để chữa lỗi này.

## Tiết kiệm tiền cuối buổi

```powershell
pwsh -NoProfile -File .\ops.ps1 ci status
pwsh -NoProfile -File .\ops.ps1 ci stop -WhatIf
pwsh -NoProfile -File .\ops.ps1 ci stop
pwsh -NoProfile -File .\ops.ps1 ci start
```

Power script đọc đúng instance ID từ CI state, kiểm account và hai tag trước khi đổi trạng thái. `Status`/`-WhatIf` chỉ đọc, Start/Stop không terminate; chạy lại khi đã ở trạng thái đích là no-op. Khi máy đã `stopped`, `ci status` in `public=<none>` vì EC2 đã nhả public IP tự cấp. Stop máy agent làm Jenkins job chờ agent nhưng controller trong ba-node cluster vẫn tồn tại. Sau Start, chạy `ci status` để lấy public IP **live** (Terraform `ci outputs` có thể còn snapshot cũ), sửa `infrastructure/jenkins/ansible/inventories/ci/hosts.yml`, SSH kiểm fingerprint rồi Verify Ansible. Ổ EBS tiếp tục tính phí khi EC2 dừng; không có timer tự tắt sau 4 giờ.

**Kiểm offline:** `terraform -chdir=./infrastructure/terraform/enviroment/ci init -backend=false` và `validate`; `pwsh -NoProfile -File ./ops.ps1 test ci`, `test ci-power`, `test entrypoint`. Các fixture dùng CLI giả; không thay bằng chứng Plan/Apply/AWS thật.

## Quyền ECR cho agent Sydney

**Owner:** Lân (IAM), Vân (CI); Phúc review. `enable_ecr_push` mặc định `false`. Chỉ bật sau khi đánh giá job trên agent đáng tin cậy: instance profile cấp credential cho máy, không chỉ cho một job Jenkins. Policy cho phép login ECR và push/đọc image trên repository hiện có `nt548-g5-rag-api`; không cho xóa image. Repository này cũng chứa RAG và Qdrant: IAM không tách được quyền push riêng theo tag frontend. Không dùng agent này chạy code PR chưa tin cậy cùng với quyền publish.

Thao tác **tại PowerShell**, dùng CI root đã đối chiếu account `685623625363`, region `ap-southeast-2`, state và instance `i-083a5ca8475996e20`. Chạy Plan và Apply trong cùng root/source, cùng profile và chế độ Terraform. Saved plan/receipt nằm trong root local ngoài Git. Nếu dùng `-RootPath` riêng, gọi script domain; `ops.ps1` dùng root trong repo và chỉ dùng được khi inputs local đã thiết lập ở đó.

```powershell
pwsh -NoProfile -File ./ops.ps1 ci plan -PlanName ci-ecr-push.tfplan -EnableEcrPush -UseWslTerraform -AwsProfile nt548-new
# Đọc plan đầy đủ: ba IAM create, một update profile của đúng EC2, không thay resource khác.
pwsh -NoProfile -File ./ops.ps1 ci apply -PlanName ci-ecr-push.tfplan -EnableEcrPush -UseWslTerraform -AwsProfile nt548-new
pwsh -NoProfile -File ./ops.ps1 ci verify -EnableEcrPush -UseWslTerraform -AwsProfile nt548-new
```

Plan không tạo quyền; Apply do người vận hành chủ động chạy sau review. Receipt ràng buộc source, plan và chế độ; lỗi hoặc timeout phải đối soát, không force/replay. Verify no-change chưa chứng minh agent nhận credential hay push thành công: kiểm IAM/profile thực tế và test read-only IAM riêng. Chưa có runner publish trong bước này; không gọi Bedrock hoặc deploy. Chạy lại Plan cần giữ `-EnableEcrPush` sau khi quyền được bật, tránh Terraform đề xuất gỡ profile theo default `false`.

### Bổ sung quyền đọc cấu hình repository

Source đề xuất thêm riêng `ecr:DescribeRepositories` trên ARN repository chung để agent tự kiểm `IMMUTABLE` trước Plan publish. Không thêm quyền ghi hoặc xóa. Guard chấp nhận Plan update đúng một inline policy, nội dung trước/sau chỉ thêm action này; Plan khác phạm vi bị chặn. Đây là source chuẩn bị, không tự thay IAM thực tế.

Sau khi source được review và có root/state Sydney đúng, người vận hành tạo saved Plan mới với `-EnableEcrPush`, đọc đầy đủ trước/sau và chỉ Apply riêng nếu Plan đúng một policy update; sau đó Verify Terraform và kiểm quyền thật bằng agent. Không dùng lại saved plan tạo profile ban đầu. Quyền vẫn thuộc cả EC2 và repository dùng chung; quyền đọc mới không cô lập job.

## Đổi IP SSH quản trị sau khi mạng laptop thay đổi

Máy CI giữ private IP khi Stop/Start cùng EC2, nhưng rule SSH trong SG có thể còn public IP cũ của người quản trị. Trước khi sửa, tắt/bật VPN theo đường mạng sẽ dùng trong buổi lab; kiểm public IP bằng `(Invoke-RestMethod 'https://checkip.amazonaws.com').Trim()` và đối chiếu với rule SSH TCP/22 của SG `nt548-g5-ci-agent`. Sửa **chỉ** `admin_ipv4_cidrs` trong `terraform.tfvars` local thành IP mới `/32`, không commit file này.

```powershell
pwsh -NoProfile -File ./ops.ps1 ci plan -PlanName ci-admin-ip.tfplan -RotateAdminCidr
# Đọc plan: đúng một rule SSH /32 cũ bị xóa, một rule /32 mới được tạo;
# EC2, SG và rule Jenkins 32080 đều không đổi. Apply là bước riêng sau review.
pwsh -NoProfile -File ./ops.ps1 ci apply -PlanName ci-admin-ip.tfplan -RotateAdminCidr
pwsh -NoProfile -File ./ops.ps1 ci verify
```

Cờ `-RotateAdminCidr` chỉ chấp nhận đúng một cặp xóa/tạo rule SSH TCP/22 trên **cùng SG CI**, không nhận đổi EC2, rule 32080 hoặc CIDR rộng. Receipt ràng buộc cờ này ở cả Plan và Apply cùng hash source/inputs; đổi IP sau Plan thì phải Plan lại. Exit `0` của Verify chỉ chứng minh Terraform no-change; sau đó lấy IP public CI live từ `ci status`, kiểm ED25519 host key rồi SSH/Ansible Verify riêng. Nếu Plan có thêm tài nguyên, dừng và đối chiếu state trước; không dùng AWS CLI sửa rule Terraform quản lý.

Nếu Terraform Windows lỗi TLS nội bộ với AWS provider, có thể thêm `-UseWslTerraform` vào **cả** `ci plan` và `ci apply` (và `ci verify` nếu cần). Chế độ này dùng Terraform Linux 1.16.6 tại `~/.local/share/nt548/terraform/1.16.6/terraform` trong Ubuntu WSL và CA bundle công khai tại `%LOCALAPPDATA%/nt548-aws-ca-bundle.pem`. Trên máy tác giả có Avast HTTPS inspection, tạo hoặc kiểm lại bundle bằng `pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Export-AwsCliCaBundle.ps1` trước Plan; script chỉ ghép CA công khai Ubuntu với Avast root đã được Windows tin cậy, không gọi AWS. Nếu máy không dùng Avast hoặc chưa có Terraform Linux ở đường dẫn trên, không bật cờ này cho đến khi chuẩn bị đúng môi trường. Saved plan/receipt vẫn ở thư mục CI local, vẫn kiểm đúng hai rule trước Apply; không đổi chế độ thực thi giữa Plan và Apply.
