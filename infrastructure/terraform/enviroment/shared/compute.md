# Tạo ba máy Ubuntu cho Kubernetes — đợt compute

**Mới nhất, tối 21/10/2026:** người vận hành đã [dựng lại ba EC2 bằng shared Plan/Apply](../../../../docs/archive/reports/infrastructure-history.md#recovery), **3 added, 0 changed, 0 destroyed**, giữ network/key pair. API lúc 21:55 giờ Việt Nam xác nhận cả ba running/System/Instance/EBS ok; còn Verify, SSH/preflight trên máy mới. [Apply ban đầu 4 resources](../../../../docs/archive/reports/infrastructure-history.md#compute) và SSH/preflight trước incident là lịch sử. [Ansible](../../../../docs/engineering/infrastucture/ansible-bootstrap.md) chưa có playbooks/cluster Ready. Các lệnh Terraform bên dưới chạy từ **gốc repo bằng PowerShell**.

Đã có [script key và foundation](scripts/README.md), 43 case mô phỏng đạt; người vận hành đã chạy Plan/Apply recovery lên AWS thật. Script dùng cùng root/state; giữ lệnh tay để học. Chưa có log wrapper Status/Verify sau recovery.

## 1. Đợt này tạo những gì?

| Máy / khóa trong Terraform | Vai trò sau bootstrap | Cấu hình |
|---|---|---|
| `control-plane` | API server, scheduler, controller manager, etcd | `m7i-flex.large`, 2 vCPU, 8 GiB RAM |
| `worker-1` | Pod ứng dụng/platform theo requests/limits | `m7i-flex.large`, 2 vCPU, 8 GiB RAM |
| `worker-2` | Chia sẻ workload, thử rollout/recovery | `m7i-flex.large`, 2 vCPU, 8 GiB RAM |

Cả ba dùng Ubuntu Server **24.04 LTS amd64**, ổ root **gp3 mã hóa 30 GiB/máy**, public IPv4 tự cấp và subnet hiện có tại `ap-southeast-1a`. Tên chính xác là `m7i-flex.large`, có dấu chấm trước `large`.

Control plane gắn SG nodes + SG control-plane; worker chỉ gắn SG nodes. Private IP do AWS cấp trong subnet, dùng cho giao tiếp nội bộ. Máy quản trị SSH qua public IP với user `ubuntu` và private key mới; SG vẫn giới hạn CIDR quản trị đã điền.

Đợt này thêm **4 Terraform resources**: ba `aws_instance` và một `aws_key_pair`. Ba ổ root được quản lý bên trong ba resource EC2. Chưa tạo IAM role/ECR/SSM, data volume, Kubernetes, containerd, CNI hoặc ứng dụng; đây là bàn giao ba máy hệ điều hành. AWS identity và image pull sẽ là đợt riêng theo quyền thực tế cần dùng.

## 2. Những file phối hợp như thế nào?

```text
shared/main.tf
  ├─ module.network -> subnet và Security Group đã có
  └─ module.compute -> đọc Ubuntu AMI + nhận public key -> tạo 3 EC2
       └─ outputs -> instance ID, private/public IP và user SSH

~/.ssh/nt548-g5-k8s-2026       -> private key, chỉ dùng trên máy quản trị
~/.ssh/nt548-g5-k8s-2026.pub   -> public key, Terraform đọc để đăng ký lên AWS
```

| File | Tác dụng và lý do đặt ở đây |
|---|---|
| [shared/main.tf](main.tf) | Root chọn cấu hình cụ thể của nhóm: loại máy, AMI đã pin, disk, subnet và SG từ network. |
| [shared/variables.tf](variables.tf) | Thêm đường dẫn public key; người khác có thể ghi đường dẫn riêng trong `terraform.tfvars` local. |
| [module/compute/versions.tf](../../module/compute/versions.tf) | Khai báo module cần AWS provider; cấu hình account/region và version 6.69.1 do root cung cấp. |
| [module/compute/variables.tf](../../module/compute/variables.tf) | Hợp đồng đầu vào, kiểm tra AMI ID, disk và định dạng public key. |
| [module/compute/main.tf](../../module/compute/main.tf) | Kiểm tra AMI Canonical, đăng ký public key và tạo máy bằng `for_each`. |
| [module/compute/outputs.tf](../../module/compute/outputs.tf) | Gom thông tin kết nối theo khóa `control-plane`, `worker-1`, `worker-2`. |
| [shared/outputs.tf](outputs.tf) | Đưa kết quả module ra lệnh `terraform output nodes`. |

`for_each` dùng tên node làm khóa. Địa chỉ như `module.compute.aws_instance.nodes["worker-1"]` nhận diện đúng máy trong state; sửa thứ tự khai báo không làm worker đổi danh tính. Terraform đọc chung các file `.tf`; tên file không quyết định thứ tự thực thi. Tham chiếu subnet/SG/AMI/key tạo dependency phù hợp.

### Vì sao pin AMI?

AMI `ami-0080f2c6aa4e378b7` được đối chiếu trực tiếp ngày 21/10 tại Singapore, owner Canonical `099720109477`, tên `ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-20261017`. Module lọc đúng ID, owner, Ubuntu 24.04, `x86_64`, HVM/EBS, trạng thái available và Free Tier eligibility.

Không dùng `most_recent = true`: một Ubuntu image mới xuất hiện không tự trở thành thay đổi thay máy ở lần plan sau. Cập nhật AMI cần review ID và replacement plan. AMI này thuộc Singapore; nếu đổi region phải discovery lại. Owner/pattern theo [Canonical](https://ubuntu.com/aws/docs/aws-how-to/instances/find-ubuntu-images/), eligibility theo [AWS](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html).

### Vì sao dùng ổ mã hóa và IMDSv2?

`encrypted = true` yêu cầu EBS mã hóa ổ đĩa bằng KMS; đây là lớp mã hóa ổ, khác SSE-S3 `AES256` của bucket state. Code không tạo customer managed KMS key; khóa EBS mặc định của account/region được dùng. Nếu account đã chọn khóa riêng thì quyền và chi phí của khóa đó cần tính riêng.

`http_tokens = "required"` bắt buộc token khi gọi metadata service; hop limit 1 giảm khả năng truy cập qua mạng container. Cấu hình này chưa phải bằng chứng cách ly metadata giữa mọi Pod. Mặc định máy chưa có instance profile nên chưa được cấp quyền AWS cho ECR/S3/model.

### Danh tính kéo image ECR cho worker (source chờ review)

[worker-ecr-pull.tf](../../module/compute/worker-ecr-pull.tf) tạo role, inline policy và instance profile `nt548-g5-worker-ecr-pull` **chỉ khi** `enable_worker_ecr_pull = true` trong `terraform.tfvars` local; mặc định `false` nên Plan không đổi. Profile chỉ gắn cho worker-1/2, quyền là `ecr:GetAuthorizationToken` cộng pull (`BatchGetImage`, `GetDownloadUrlForLayer`) trên đúng ARN repository `nt548-g5-rag-api`. Gắn hoặc gỡ profile là cập nhật tại chỗ (provider gọi Associate/Replace/Disassociate), không thay máy. Instance đặt `iam_instance_profile = ""` khi không bật, nên một profile gắn tay ngoài Terraform sẽ hiện thành `-> ""` trong Plan: dừng và đối soát thay vì Apply. Người Apply cần quyền tạo/tag IAM role và instance profile, `iam:PassRole` và các quyền EC2 associate/describe/disassociate instance profile (danh sách ở README Kubernetes). Kubelet dùng profile qua playbook 69; lý do chọn, bảng quyền, rủi ro và thứ tự Plan → Apply → Verify ở [README Kubernetes](../../../kubernetes/README.md#21-kubelet-trên-worker-kéo-image-private-từ-ecr). Kiểm offline: `terraform init -backend=false && terraform test` trong thư mục này (mock provider, không gọi AWS).

## 3. Ngân sách và năng lực đã chốt

Người dùng chốt **4 giờ/ngày, chủ động stop sau buổi lab**. Với 30 ngày, ba máy chạy cùng giờ, EC2 `$0.1197/máy/giờ`, public IPv4 `$0.005/IP/giờ`, gp3 `$0.096/GiB-tháng`:

| Khoản | Công thức | USD / 30 ngày |
|---|---|---:|
| EC2 | `3 × 4 × 30 × 0.1197` | 43.092 |
| Public IPv4 | `3 × 4 × 30 × 0.005` | 1.800 |
| EBS giữ đủ tháng | `3 × 30 × 0.096` | 8.640 |
| **Tổng ước tính** | | **53.532 ≈ 53.53** |

Chưa gồm S3 state, ECR/snapshots, traffic, model/judge và dịch vụ khác. Credit kiểm tra ngày 21/10 là **199.27 USD**, Free plan ACTIVE, expiry **09/03/2027 09:17 giờ Việt Nam**. Đây là số dư tại thời điểm đọc, không phải cam kết đủ ngân sách. Giá/quota và nguồn truy vấn ở [báo cáo discovery](../../../../docs/archive/reports/infrastructure-history.md#discovery).

Free Tier eligible có nghĩa được hỗ trợ trong chương trình tài khoản này, **vẫn tiêu credit theo usage**. Lịch 4 giờ/ngày là quy ước vận hành; code chưa có scheduler hoặc hard spending cap.

Tổng RAM danh nghĩa 24 GiB; hai worker có tổng 16 GiB trước phần OS/Kubernetes/platform. Chưa thể khẳng định đủ chạy đồng thời ba RAG đầy đủ: cần requests/limits, đo RAM/CPU/disk và rollout headroom. M7i-flex có baseline CPU 40%, phù hợp làm baseline lab có tải biến động; phải đo khi chạy tải nặng liên tục. [AWS về Flex](https://docs.aws.amazon.com/ec2/latest/instancetypes/). Phú tiếp tục quyết định model/provider; chưa suy ra cần chạy LLM trên các máy này.

## 4. Tạo SSH key mới ngoài repo

Chạy entrypoint local để tạo key mới nếu chưa có; cặp đã có được giữ nguyên:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\New-AdminSshKey.ps1
```

Script không gọi AWS/Terraform; `ssh-keygen` hỏi passphrase trong terminal. Không dùng lại key cũ đã lộ. Phần chạy tay tương đương dưới đây giúp hiểu script đang làm gì; chọn một cách, không cần tạo key hai lần:

```powershell
$labKeyPath = Join-Path $env:USERPROFILE '.ssh\nt548-g5-k8s-2026'
New-Item -ItemType Directory -Path (Split-Path -Parent $labKeyPath) -Force | Out-Null
if ((Test-Path -LiteralPath $labKeyPath) -or (Test-Path -LiteralPath "$labKeyPath.pub")) {
    throw 'Đường dẫn key đã tồn tại. Kiểm tra key hiện có hoặc chọn tên mới; không ghi đè.'
}
ssh-keygen -t ed25519 -a 64 -f "$labKeyPath" -C 'nt548-g5-k8s-2026'
```

`ssh-keygen` hỏi passphrase trong terminal; có thể đặt để bảo vệ private key. Không gửi passphrase/private key vào chat. File không đuôi là private key; file `.pub` là public key có thể đăng ký lên AWS. `file(pathexpand(...))` chỉ đọc `.pub`; private key không đi vào Terraform state.

Nếu dùng đường dẫn khác, thêm vào `shared/terraform.tfvars` local, ví dụ:

```hcl
ssh_public_key_path = "~/.ssh/ten-key-moi.pub"
```

Thành viên clone repo không tự tạo cặp key khác rồi apply đè public key chung. Quyền SSH cho người mới cần quy trình cấp public key vào OS được review. Thay EC2 key pair trên AWS không tự cập nhật `authorized_keys` trên các máy đã chạy.

## 5. Tự init, validate và plan

Đường chạy bằng script, sau khi có key và inputs:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Plan
```

Lệnh gom init/format check/validate/plan, lưu `shared.tfplan` + receipt và dừng; không tự apply. Khi chọn cách này, Apply/Verify theo [script README](scripts/README.md), không đưa `compute.tfplan` chạy tay vào Apply của script. Các lệnh tay tương đương vẫn ở bên dưới.

Sau khi tạo key thành công:

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" init "-backend-config=backend.hcl"
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" validate
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" plan "-input=false" "-out=compute.tfplan"
```

Lần này cần `init` vì có **module local mới** `compute`; vẫn dùng backend/key S3 shared hiện tại, không migrate state và không tạo lại bucket. Chạy từng lệnh khi lệnh trước thành công. Giữ dấu nháy cho toàn bộ đối số như `"-out=compute.tfplan"` trong PowerShell.

Nếu network đã khớp state và chưa có EC2 của đợt này, kỳ vọng:

```text
module.compute.aws_key_pair.admin
module.compute.aws_instance.nodes["control-plane"]
module.compute.aws_instance.nodes["worker-1"]
module.compute.aws_instance.nodes["worker-2"]
Plan: 4 to add, 0 to change, 0 to destroy.
```

Data source AMI là thao tác đọc, không tính thêm AWS resource. Plan cần hiện đúng ba máy, AMI, disk gp3 30 GiB encrypted, public IP và SG theo vai trò. Network không được bị xóa/thay thế. Nếu khác kỳ vọng, đọc nguyên nhân trước apply; không dùng `-target` để bỏ qua phần plan chưa hiểu.

Khi plan được xác nhận đúng, lệnh áp dụng saved plan là (lượt 21/10 người vận hành đã hoàn tất bước này):

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" apply "compute.tfplan"
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" output nodes
```

`apply` saved plan thực thi ngay, không hỏi `yes`; các máy bắt đầu tiêu credit. Không dùng lại `network.tfplan` cũ cho đợt compute.

## 6. Nghiệm thu và tắt máy cuối buổi

Sau apply, kiểm tra EC2 và cấu hình Terraform bằng script có sẵn; không cần chạy lại Apply:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Status
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Verify
```

`Status` cần ba dòng running, System/OS ok; EBS ok nếu được API trả về. Nếu initializing, chờ rồi chạy lại. `Verify` cần no-change; hai phép kiểm tra có mục tiêu khác nhau và chưa chứng minh SSH/Kubernetes. Chạy riêng từng lệnh để đọc kết quả.

Sau apply, kiểm tra từng máy trên EC2 Console: `running`, status checks đạt, đúng loại/AMI/SG/root disk mã hóa. Thử SSH theo public IP thực từ output:

```powershell
# Thay PUBLIC_IP_THUC bằng public IP của từng máy.
ssh -i "$env:USERPROFILE\.ssh\nt548-g5-k8s-2026" ubuntu@PUBLIC_IP_THUC
```

Lần đầu SSH, đối chiếu fingerprint hiện trong terminal với EC2 Console → chọn đúng instance → Actions → Monitor and troubleshoot → Get system log, mục SSH HOST KEY FINGERPRINTS; khớp rồi xác nhận. Đây là host key của máy chủ, khác cặp key quản trị dùng đăng nhập. Chưa tự động hóa việc chấp nhận host key khi chưa có quy ước trust; script Status không SSH hoặc bỏ kiểm tra host key. [AWS hướng dẫn fingerprint](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connection-prereqs-general.html#connection-prereqs-fingerprint).

Trong phiên SSH kiểm tra `cat /etc/os-release`, `nproc`, `free -h`, `lsblk` và `curl -I https://github.com`. Đối chiếu cả ba máy; user `ubuntu`, nguồn SSH phải còn khớp CIDR quản trị. Lấy plan sau apply để kiểm tra no-change. Lưu kết quả/commit/ngày/region trong evidence; không lưu private key hoặc state.

Hết phiên lab, dùng EC2 Console chọn **đúng ba instance ID trong output `nodes`**, chọn **Stop instance**, chờ cả ba về `stopped`. Dùng Stop, không Terminate: EBS giữ OS/data khi stop, còn `delete_on_termination = true` sẽ xóa ổ root khi terminate/thay máy. Không dùng `terraform destroy` làm nút tắt hằng ngày.

Sau khi có Kubernetes/stateful workloads, cần quy trình dừng/khởi động có kiểm soát và kiểm tra phục hồi; dừng EC2 không phải backup. EBS còn giữ vẫn phát sinh phí. Public IPv4 tự cấp có thể đổi khi start lại; private IPv4 được giữ qua stop/start. Phải tra lại IP hiện tại từ Console/CLI; `terraform output` đọc state cũ cho đến khi refresh. API endpoint/SAN và đường quản trị ổn định phải được giải quyết ở bước bootstrap, trước khi phụ thuộc địa chỉ public trong kubeconfig. [AWS stop/start](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/Stop_Start.html).

## 7. Ranh giới kiểm chứng

Schema và discovery 21/10 được ghi ở [báo cáo riêng](../../../../docs/archive/reports/infrastructure-history.md#discovery). Apply ban đầu, SSH/preflight trước incident là lịch sử. [Recovery report](../../../../docs/archive/reports/infrastructure-history.md#recovery) có shared Plan/Apply thành công từ người vận hành và API health trực tiếp cho ba IDs mới; còn Verify no-change/SSH/preflight mới, chưa có Ansible/cluster Ready. Wrapper có 43 case mô phỏng trước đó; không chạy lại tests trong đợt chỉ ghi nhận apply này. Mỗi loại bằng chứng chỉ xác nhận đúng phạm vi của nó.

Đối chiếu schema AWS provider đã khóa: [aws_instance](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/instance.html.markdown), [aws_key_pair](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/key_pair.html.markdown), [aws_ami](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/d/ami.html.markdown). [Quay lại shared](README.md).
