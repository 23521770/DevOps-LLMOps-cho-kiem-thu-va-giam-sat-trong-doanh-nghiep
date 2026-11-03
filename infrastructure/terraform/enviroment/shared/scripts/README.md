# Script vận hành foundation shared

**Cập nhật:** 24/10/2026. **Owner:** Lân; Vân review automation, Phúc review bàn giao Kubernetes, Kiệt review chi phí. Các ví dụ chạy từ gốc repo, PowerShell **7.2+**. Script dùng `$PSScriptRoot` nên có thể gọi bằng đường dẫn tuyệt đối từ thư mục khác.

Network và compute cùng root/state `shared`: script gọi Terraform cho cấu hình hiện tại, không gọi AWS CLI để tạo lại VPC/EC2. Bài học từng bước vẫn ở [network walkthrough](../README.md) và [compute walkthrough](../compute.md). Tên file dưới đây là entrypoint thực đã có code.

Từ gốc repo, dùng [điểm gọi ngắn](../../../../../scripts/README.md#0-chọn-việc-cần-làm): `pwsh -NoProfile -File ./ops.ps1 infra plan -PlanName shared.tfplan`, sau khi review dùng `infra apply -PlanName shared.tfplan`. `infra verify/status/outputs` và `key create` cũng gọi đúng các script bên dưới. Apply qua tên ngắn bắt buộc `-PlanName`; các kiểm receipt/hash/account vẫn do implementation domain thực hiện. File `SharedInfrastructure.Common.ps1` chứa hàm nội bộ, không chạy riêng.

Nếu máy Windows dùng Avast HTTPS inspection và cần AWS CA bundle cho Terraform WSL, chạy `pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Export-AwsCliCaBundle.ps1`. Script chỉ đọc bộ CA công khai từ Ubuntu WSL và Avast root còn hạn trong Windows, rồi ghi `%LOCALAPPDATA%/nt548-aws-ca-bundle.pem` ngoài Git; không gọi AWS hay tắt TLS. Chạy lại với cùng chứng chỉ là no-op, trả exit 0; thiếu đúng một Avast root hoặc WSL CA thì dừng lỗi trước khi ghi. [Cách dùng trong Terraform CI](../../ci/README.md#đổi-ip-ssh-quản-trị-sau-khi-mạng-laptop-thay-đổi).

**Refactor 22/10:** Common nay chỉ là loader; logic đã tách thành [4 nhóm trong lib](README.md#internal-library): Commands, Backend, Plans, Ec2Status. Tên chính chọn profile là `-AwsProfile`, giữ alias `-Profile` và khôi phục `AWS_PROFILE` sau chạy. Các actions và root/backend/plan/receipt không đổi.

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

`shared.tfplan.receipt.json` ghi trạng thái, SHA256 của saved plan/code/inputs local và chế độ thao tác. Apply yêu cầu đúng root, receipt `ready`, plan/hash nguồn còn khớp và đúng chế độ đã chọn khi Plan. Mặc định chặn delete/replacement; ngoại lệ xoay CIDR ở mục 9 chỉ nhận hai cặp rule quản trị. Receipt không chứa nội dung tfvars/state/private key. Hash nguồn bao gồm `.tf`, `.tfvars`, `.tfvars.json`, backend.hcl, lock file của shared và `.tf` dưới module. Không coi hash này là kiểm soát mọi đầu vào bên ngoài như public-key file, TF_VAR hoặc dịch vụ remote; saved plan đã review quyết định thứ được áp dụng, Terraform vẫn kiểm state/provider khi thực thi.

Nếu plan mới lỗi, receipt bị đánh dấu chưa sẵn sàng, nên không dùng nhầm file plan cũ còn trên đĩa. Sau apply thành công receipt chuyển `applied`; nếu apply lỗi hoặc bị ngắt sau khi bắt đầu thì giữ `applying`. Cả hai trạng thái đều yêu cầu **Plan lại**, đọc kết quả mới trước khi Apply tiếp; không tự xóa tài nguyên để thử lại.

Script baseline từ chối plan có delete/replacement. Chỉ `-RotateAdminCidr` ở mục 9 có ngoại lệ cho rule SSH/API /32, không cho xóa hoặc thay EC2/VPC/SG. Nếu chủ động thay AMI/key/node, cần review backup/dữ liệu và runbook thao tác riêng. Không thêm `-auto-approve`, `-destroy` hoặc bỏ lock để vượt guard.

## 4. Status, Verify và outputs

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Status
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Verify
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Outputs
```

Status dùng Terraform output JSON lấy đúng ba instance ID, đối chiếu STS account với backend guard rồi gọi `ec2 describe-instance-status --include-all-instances`. Cần AWS CLI v2 và quyền STS/GetCallerIdentity + EC2/DescribeInstanceStatus. Mặc định region Singapore, đổi bằng `-Region` nếu đã chuyển deployment. Status không init/plan/apply hoặc SSH; dùng được sau apply chạy tay và không cần receipt.

Exit 0 khi cả ba running, system/instance ok và attached EBS ok nếu API có báo. API không báo EBS hiển thị not-reported, không xác nhận EBS health. Exit 1 nếu thiếu node/status, account sai, CLI lỗi hoặc check chưa đạt; nếu initializing thì chờ rồi chạy lại. Kết quả là tình trạng EC2 tại thời điểm đọc, không phải phép kiểm ứng dụng hoặc Kubernetes. [AWS status checks](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/monitoring-system-instance-status-check.html).

Verify init/format/validate rồi plan không ghi saved plan mới: exit 0 chỉ khi no-change, exit 1 nếu còn thay đổi/drift hoặc CLI lỗi. Có thể tạo/xóa object S3 lock theo cơ chế backend; không apply tài nguyên AWS. Verify không ghi đè plan đang chờ review.

Outputs chỉ gọi `terraform output nodes`; root cần init từ trước. Giá trị lấy từ state, có thể cũ sau stop/start đến khi refresh; tra IP live khi SSH. No-change không chứng minh SSH/egress, ba node Ready, ứng dụng, HA hay backup hoạt động; các bài kiểm tra đó vẫn theo walkthrough.

Các action hẹp khác:

| Action/tham số | Ý nghĩa |
|---|---|
| `Init` | Kết nối backend + kiểm key shared, không migrate state |
| `Validate` | Kiểm backend đã init, format/schema; không gọi plan/apply |
| `Status`, `-Region` | Đọc EC2 status của ba ID từ state, region mặc định ap-southeast-1; không SSH hoặc sửa máy |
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

Fixtures tạo trong thư mục temp riêng, CLI Terraform/AWS/keygen mô phỏng trong process con. Cập nhật 24/10: **60 case đạt** gồm 43 case trước và 17 case xoay CIDR về scope rule, /32/port/SG, EC2/delete bị chặn, mode receipt, Apply riêng và no-op. Không gọi Terraform/AWS/keygen thật hoặc đọc private key thật. Các mốc trước: [30 case gốc](../../../../../docs/archive/reports/automation-history.md#shared) và [13 case Status](../../../../../docs/archive/reports/infrastructure-history.md#compute). Bộ routing ops có 48 case đạt; kết quả chi tiết ở [checklist](../../../../../docs/evidence/README.md).

Đối chiếu hành vi CLI: [Terraform plan](https://developer.hashicorp.com/terraform/cli/commands/plan), [saved-plan apply](https://developer.hashicorp.com/terraform/cli/commands/apply), [OpenSSH ssh-keygen](https://man.openbsd.org/ssh-keygen).

## 7. Tạo lại EC2 bị xóa ngoài Terraform

Áp dụng khi đã xác nhận cần dựng lại máy terminated, như [incident 21/10](../../../../../docs/archive/reports/infrastructure-history.md#incident). Dùng entrypoint hiện có với cùng root/backend/key pair; không thêm script dựng AWS bằng CLI. Giữ cặp SSH key local nếu còn đúng cặp đang dùng.

Từ gốc repo trong PowerShell, **chạy Plan trước**:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Plan -PlanName recreate-compute.tfplan
```

Script init/validate rồi plan với refresh mặc định; Terraform phát hiện instance thực tế đã mất và đề xuất tạo lại. Nếu chỉ ba EC2 bị xóa, network/key pair còn và code/inputs không đổi, kỳ vọng **3 to add, 0 to change, 0 to destroy**, cả ba action create ở `module.compute.aws_instance.nodes`. Plan thực tế mới quyết định phạm vi; thay đổi ngoài dự kiến phải review, script vẫn chặn delete/replacement. Không dùng `-target`, `-refresh=false`, `state rm` hoặc saved plan cũ để ép số lượng mong muốn.

Sau khi review saved plan mới đúng phạm vi, người vận hành chủ động chạy bước có tác động AWS:

```powershell
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Invoke-SharedInfrastructure.ps1 -Action Apply -PlanName recreate-compute.tfplan
```

Apply thực thi ngay, không hỏi yes; tạo EC2/ổ root mới và tiêu credit. Sau đó chạy `Status`, `Verify`, `Outputs` theo mục 4, lấy IDs/public/private IP mới, cập nhật Termius/inventory, xác minh host fingerprint mới và chạy lại [node preflight](../../../../kubernetes/README.md). SG vẫn giới hạn CIDR quản trị; nếu đổi mạng thì đối chiếu IP trước khi sửa input có review.

Đây là dựng máy mới từ IaC, không phục hồi nội dung root disk cũ; dữ liệu cần backup/restore riêng. Cuối buổi dùng Stop theo lịch 4 giờ, không dùng Terminate để tạm dừng. Chưa thực thi recovery trong lúc viết runbook; 43 case kiểm wrapper ở mục 6 là bằng chứng mô phỏng đã có, không phải plan/apply dựng lại thật.


<a id="internal-library"></a>
## 8. Thư viện nội bộ

Common chỉ nạp các file lib dưới đây; không chạy riêng từng file. Người dùng chạy entrypoint ở trên, người sửa code mở nhóm hàm tương ứng.

| File | Trách nhiệm |
|---|---|
| [Shared.Commands.ps1](lib/Shared.Commands.ps1) | Gọi Terraform/AWS CLI, giữ mã thoát và tránh in JSON nhạy cảm |
| [Shared.Backend.ps1](lib/Shared.Backend.ps1) | Kiểm đúng shared state key, encryption, account guard và lockfile |
| [Shared.Plans.ps1](lib/Shared.Plans.ps1) | Source hash, receipt và kiểm JSON plan; mặc định chặn delete/replacement, kiểm ngoại lệ hẹp xoay CIDR |
| [Shared.Ec2Status.ps1](lib/Shared.Ec2Status.ps1) | Lấy đúng ba IDs từ state, kiểm account và EC2 health |

## 9. Đổi IP quản trị khi SSH timeout

**Owner:** Lân; Vân review policy, Phúc kiểm SSH/cluster. Chỉ dùng khi đã xác nhận EC2/IP/health đúng nhưng public IP nguồn không còn nằm trong allowlist, như chẩn đoán 24/10 tại [checklist](../../../../../docs/evidence/README.md). Terraform sở hữu SG; không thêm rule bằng AWS CLI hoặc mở `0.0.0.0/0` để chữa tạm.

### 9.1. Đối chiếu và sửa input local

Trong PowerShell trên laptop, kiểm public IP hiện tại:

```powershell
(Invoke-RestMethod -Uri 'https://checkip.amazonaws.com').Trim()
```

Nếu Ansible chạy từ WSL qua VPN/đường mạng khác, đối chiếu thêm public IP từ WSL. Người vận hành chọn đúng IP cần cho phép; script không tự chọn nguồn Internet hoặc ghi đè inputs của cả nhóm. Trong `terraform.tfvars` local, thay đúng CIDR quản trị cũ bằng IP hiện tại cộng `/32`; giữ nguyên các CIDR khác đang được nhóm phê duyệt. `/32` là đúng một IPv4. Không sửa backend, key path, AMI hoặc kích thước máy để khắc phục lỗi này.

Ví dụ snapshot 24/10: `58.186.55.98/32` đổi thành `1.54.206.66/32`. IP có thể đổi lần sau; không copy số cũ mà bỏ bước đối chiếu. Chỉnh local tfvars chưa thay đổi rule AWS; chỉ Apply mới thay đổi tài nguyên.

### 9.2. Plan riêng và đọc đúng tài nguyên

Từ gốc repo trong **PowerShell**:

```powershell
pwsh -NoProfile -File .\ops.ps1 infra plan -PlanName admin-ip.tfplan -RotateAdminCidr
```

Vì `for_each` của hai rule dùng CIDR làm key, đổi một IP sẽ bỏ hai instance rule cũ và tạo hai instance rule mới. Dự kiến **2 to add, 0 to change, 2 to destroy**; bốn địa chỉ phải chỉ thuộc:

- `module.network.aws_vpc_security_group_ingress_rule.admin_ssh["IP/32"]`: TCP 22, cùng SG nodes.
- `module.network.aws_vpc_security_group_ingress_rule.admin_kubernetes_api["IP/32"]`: TCP 6443, cùng SG control plane.

`destroy` trong trường hợp này là xóa **rule**, không xóa máy hoặc SG. Cờ xoay CIDR yêu cầu đủ hai cặp create/delete, cùng một IP cũ/mới, IPv4 canonical /32 và đúng port/SG. Có EC2/VPC/SG hoặc thay đổi khác đi kèm, đổi rộng CIDR/nguồn IPv6, thiếu một cặp hoặc SG chưa biết thì dừng; không dùng cờ để vượt lỗi thay AMI/máy. Không tự Apply sau Plan. No-op vẫn hợp lệ khi cấu hình đã khớp; không dùng lại plan đã Apply.

### 9.3. Apply saved plan đã review

Sau khi đọc và xác nhận chỉ bốn rule đúng phạm vi, người vận hành chạy:

```powershell
pwsh -NoProfile -File .\ops.ps1 infra apply -PlanName admin-ip.tfplan -RotateAdminCidr
```

Cờ phải được chọn rõ ở cả Plan và Apply; receipt ràng buộc chế độ `admin-cidr-rotation` cùng root/hash. Script không đổi mode một saved plan cũ, không tự plan lại và không gọi AWS CLI để sửa rule. Nếu Apply lỗi, giữ output, Plan mới để đọc lại drift; không lặp saved plan cũ hoặc force. Exit 0 khi action đạt; khác 0 khi CLI/policy/receipt lỗi.

### 9.4. Verify và quay lại Ansible

Trong PowerShell:

```powershell
pwsh -NoProfile -File .\ops.ps1 infra verify
```

Cần No changes. Sau đó trong **Ubuntu WSL**, tại gốc repo, activate venv/export ANSIBLE_CONFIG và nạp SSH key vào agent như [hướng dẫn controller](../../../../kubernetes/README.md#5-ansible-cụm-a-controller-inventory-và-kết-nối), rồi chạy:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml
```

Cả ba cần failed/unreachable=0. Nếu timeout tiếp, đọc IP/SG live và route/VPN; nếu đã tới host nhưng lỗi key/known_hosts, xử lý đúng nhánh lỗi, không tắt host-key checking. Chưa coi Terraform no-change là SSH/Kubernetes đã hoạt động. Khi SSH đạt, tiếp tục rerun D1/40 theo [README Kubernetes](../../../../kubernetes/README.md#9-ansible-cụm-d1-khởi-tạo-control-plane); không chạy lại 10/20/30 sau init.

Automation của luồng này là Plan/Apply/Verify hiện có với cờ hẹp và Ansible preflight; bước sửa tfvars là lựa chọn input của người vận hành. Tests dùng plan/CLI fixture để kiểm policy, mode receipt và chạy lại; không thử bằng AWS thật. Kết quả từng đợt giữ tại checklist.

**Mốc chạy thật 24/10/2026:** đã review/Apply đúng hai cặp rule, Verify no-change, Ansible A và D1 rerun đều không đổi và không lỗi; xem [nhật ký kiểm chứng](../../../../../docs/evidence/README.md#7-nhật-ký-kiểm-chứng-gọn). Lần này entrypoint chạy bằng PowerShell portable trong WSL vì Terraform Windows gặp lỗi TLS giữa CLI và provider. Vẫn dùng Terraform 1.16.6, AWS provider 6.69.1, cùng S3 state và guard/receipt; không sửa rule bằng AWS CLI. Lock file bổ sung checksum Linux, không đổi version. Lỗi TLS Windows chưa được sửa; kết quả chạy qua WSL không chứng minh toolchain Windows đã hoạt động lại.
