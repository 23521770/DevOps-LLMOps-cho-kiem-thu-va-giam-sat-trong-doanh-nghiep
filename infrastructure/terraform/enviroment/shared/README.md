# Hạ tầng dùng chung — network và compute

**Mới nhất, tối 21/10:** người vận hành đã chạy shared Plan/Apply [dựng lại ba EC2, 3 add/0 change/0 destroy](../../../../docs/archive/reports/infrastructure-history.md#recovery). API lúc 21:55 giờ Việt Nam xác nhận running/System/Instance/EBS ok; còn Verify no-change và SSH/preflight trên máy mới. Dùng IDs/IP mới trong report; xác nhận SSH/preflight cũ là trước incident. [Ansible từ WSL](../../../../docs/engineering/infrastucture/ansible-bootstrap.md) chưa có playbooks; [hướng dẫn nghiệm thu](compute.md#6-nghiệm-thu-và-tắt-máy-cuối-buổi).

**Đường chạy bằng script:** [tạo key và điều phối shared](scripts/README.md) có 43 case mô phỏng đạt; Plan/Apply recovery đã có log chạy AWS từ người vận hành. Script dùng cùng Terraform/root/state, tách Plan/Apply/Verify; hướng dẫn tay giữ để học. Chưa có log wrapper Status/Verify trên các máy mới, khác với phép đọc AWS health trực tiếp của trợ lý.

Theo kết quả CLI người vận hành cung cấp, VPC/subnet đã tạo và routing đã hiện diện trên AWS: bảng `rtb-0e3c4fa34eaac9fb5`, IGW `igw-0bd362ad83b2f69d5`, default route `active`, association với subnet ở trạng thái `associated`. SG đã validate/plan/apply thành công: `6 added, 0 changed, 0 destroyed`. SG nodes là `sg-07b1bfc408d8fc28e`, SG control plane là `sg-0600d447735e66ee3`. Người vận hành xác nhận đã đối chiếu rules/no-change đạt; raw output hai kiểm tra cuối chưa đính kèm. [Báo cáo bằng chứng](../../../../docs/archive/reports/infrastructure-history.md#network).

**Kiểm tra ngày 21/10:** định dạng Terraform và liên kết local đã kiểm; guard CIDR đạt 6/6 trường hợp trong workspace local riêng, không AWS provider/backend. Người vận hành đã cung cấp validate/plan/apply SG, compute apply và xác nhận SSH/preflight sau đó. Trợ lý chưa đối chiếu ENI/SG live, Kubernetes API/CNI hoặc toàn bộ registry/image pull. Xem [preflight report](../../../../docs/archive/reports/infrastructure-history.md#preflight) để phân biệt ảnh control plane, xác nhận PASS và tests mô phỏng.

## 1. Cấu hình đã chốt

| Mục | Giá trị |
|---|---|
| Region | `ap-southeast-1` |
| VPC | `nt548-g5-vpc`, `10.50.0.0/16` |
| Subnet | `nt548-g5-public-a`, `10.50.0.0/24` |
| AZ | `ap-southeast-1a` |
| Bố trí dự kiến | Một control plane và hai worker trong cùng subnet |
| Public IPv4 | Subnet bật tự cấp khi khởi chạy EC2; giao tiếp giữa node dùng private IP |
| Môi trường ứng dụng | Dev/staging/production dùng chung foundation, tách namespace và chính sách Kubernetes |

Đây là topology lab phụ thuộc một AZ và một control plane. Xem [thiết kế mạng](../../../../docs/engineering/infrastucture/network-design.md) và [ràng buộc AWS](../../../../docs/architecture/aws-account-constraints.md).

## 2. Mỗi file dùng để làm gì?

Terraform đọc chung các file `.tf` trong một thư mục. Tách file để dễ tìm, còn thứ tự tạo dựa trên tham chiếu giữa các tài nguyên.

| File | Vai trò |
|---|---|
| [versions.tf](versions.tf) | Chọn phiên bản Terraform và AWS provider. |
| [backend.tf](backend.tf) | Khai báo backend S3; `backend.hcl` local chỉ nơi lưu state shared. |
| [variables.tf](variables.tf) | Khai báo region, Account ID, owner và CIDR quản trị; `terraform.tfvars` local điền giá trị. |
| [providers.tf](providers.tf) | Chọn account/region được phép thao tác và tags chung. |
| [main.tf](main.tf) | Gọi network và compute; nối subnet/SG vào ba EC2, chọn loại máy/AMI/disk. |
| [ecr.tf](ecr.tf) | Khai báo kho ECR `nt548-g5-rag-api` đã có trong shared state; giữ tag bất biến, scan khi push và chặn Terraform xóa kho. |
| [outputs.tf](outputs.tf) | Xuất network và danh sách nodes gồm instance ID/private IP/public IP/user SSH. |
| [module/network/variables.tf](../../module/network/variables.tf) | Khai báo các đầu vào mà module nhận từ `shared`. |
| [module/network/main.tf](../../module/network/main.tf) | Khai báo VPC và DNS. |
| [module/network/subnet.tf](../../module/network/subnet.tf) | Khai báo subnet và tùy chọn cấp public IPv4 khi khởi chạy EC2. |
| [module/network/internet-gateway.tf](../../module/network/internet-gateway.tf) | Tạo IGW và gắn vào VPC qua `vpc_id`. |
| [module/network/routes.tf](../../module/network/routes.tf) | Tạo bảng định tuyến, route Internet và liên kết với subnet. |
| [module/network/security-groups.tf](../../module/network/security-groups.tf) | Tạo hai SG, rule nội bộ/outbound và SSH/API quản trị. |
| [module/network/outputs.tf](../../module/network/outputs.tf) | Bàn giao ID; giúp phần tạo EC2 đợi routing/rules liên quan hoàn tất. |

State shared dùng key `nt548/shared/infrastructure.tfstate`, tách với state bootstrap. Các thư mục `dev`, `staging`, `production` không được cùng khai báo lại VPC/subnet này.

ECR `nt548-g5-rag-api` đã có trong AWS và shared state trước khi file `ecr.tf` được đưa lên Git. Vì thế đây là **khôi phục source quản lý tài nguyên đã tồn tại**, không tạo repository thứ hai hay chạy `terraform import`. Trước Apply quyền pull ECR cho worker, chạy Plan từ source đã có `ecr.tf` và xác nhận **không có delete/replace đối với repository**. `prevent_destroy` là lớp chặn bổ sung; vẫn phải đọc toàn bộ Plan. Image runtime hiện có ở `llmops-model-eval-db-design/rag_prototype/Dockerfile` trên `main`; file `Dockerfile.runtime` pilot local chưa được coi là bản phát hành.

## 3. Bốn tài nguyên được bổ sung

| Địa chỉ trong module | Công dụng |
|---|---|
| `aws_internet_gateway.this` | Cổng nối VPC với Internet; gắn ở cấp VPC. |
| `aws_route_table.public` | Chứa quy tắc chọn đường đi cho subnet. |
| `aws_route.public_internet` | Route `0.0.0.0/0` tới IGW cho traffic IPv4 không khớp route cụ thể hơn. |
| `aws_route_table_association.public` | Gắn subnet hiện có với bảng mới, thay cho việc dùng main route table mặc định. |

Sau apply, bảng riêng dự kiến có hai route chính:

| Đích | Target | Ý nghĩa |
|---|---|---|
| `10.50.0.0/16` | `local` | AWS tự tạo; traffic nội bộ VPC đi theo route này. |
| `0.0.0.0/0` | IGW | Đường mặc định ra Internet. |

Ví dụ: worker truy cập private IP của control plane trong `10.50.0.0/16` sẽ chọn route local vì route này cụ thể hơn `/0`. Khi tải image từ địa chỉ IPv4 Internet không khớp route khác, máy chọn default route tới IGW. EC2 còn cần public IPv4 và Security Group/NACL cho phép traffic phù hợp.

Route `0.0.0.0/0` không phải quy tắc mở toàn bộ cổng inbound. Quyền truy cập được khai báo bằng Security Group ở mục 5. Route table là bảng tra đường đi, không phải một máy chủ trung gian chạy trên EC2.

## 4. Quy trình đợt routing đã thực hiện

Mục này ghi lại đợt routing trước khi thêm SG. Mục 5 ghi đợt SG; sau khi thêm code compute, dùng số lượng/lệnh trong [walkthrough compute](compute.md), không chạy lại các saved plan network cũ.

Chạy từ thư mục gốc repo bằng PowerShell. Root `shared` đã init và module local đã được nhận; các thay đổi lần này không cần thêm provider hay init lại.

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" validate
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" plan "-input=false" "-out=network.tfplan"
```

Với VPC/subnet đã apply và chưa tạo IGW/routes, dự kiến `Plan: 4 to add, 0 to change, 0 to destroy`. Kiểm tra bốn địa chỉ ở mục 3. VPC và subnet không được bị thay thế. Association sẽ đổi bảng định tuyến mà subnet sử dụng; Terraform thể hiện association là tài nguyên mới.

Plan mới ghi vào `shared/network.tfplan`. Sau khi xem đúng kế hoạch, người vận hành thực hiện:

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" apply "network.tfplan"
```

Áp dụng saved plan thực thi ngay, không hỏi `yes`. Kết quả dự kiến là `Apply complete! Resources: 4 added, 0 changed, 0 destroyed.`

Để xem bảng và association trên AWS sau apply:

```powershell
aws ec2 describe-route-tables --region ap-southeast-1 --filters "Name=tag:Name,Values=nt548-g5-public-rt" "Name=tag:Project,Values=nt548-llmops" --query "RouteTables[].{VpcId:VpcId,RouteTableId:RouteTableId,Routes:Routes,Associations:Associations}" --output json --no-cli-pager
```

Cần thấy route local, route `0.0.0.0/0` tới `igw-...` ở trạng thái `active`, và association trỏ tới subnet đã tạo. Đây là xác minh routing; kiểm tra tải image/HTTPS thực tế cần thực hiện sau khi có EC2 và Security Group.

Các file `backend.hcl`, `terraform.tfvars`, `.terraform/`, state và saved plan được Git ignore; chỉ commit code, tài liệu và provider lock file.

## 5. Security Group cho ba node — đợt hiện tại

Đây là diễn giải đợt SG đã triển khai. Các con số 6 tài nguyên bên dưới thuộc lượt đó, trước khi root có module compute. Hướng dẫn hiện tại để tạo máy ở [compute.md](compute.md).

Security Group kiểm soát kết nối vào/ra network interface của EC2. Tạo SG chưa tự gắn nó vào một EC2; bước compute phải sử dụng các ID được xuất ra.

### 5.1. Hai nhóm và cách gắn

| SG | Máy sử dụng | Chức năng |
|---|---|---|
| `nt548-g5-nodes` | Cả ba EC2 | Giao tiếp nội bộ bằng private IP, SSH từ CIDR quản trị và outbound IPv4. |
| `nt548-g5-control-plane` | Gắn thêm cho control plane | Kubernetes API TCP 6443 từ CIDR quản trị. |

Control plane nhận cả hai SG; mỗi worker chỉ nhận SG nodes. AWS cộng các allow rules khi một interface nhận nhiều SG. Vì vậy control plane dùng rule outbound của SG nodes, đồng thời nhận API quản trị qua SG bổ sung.

### 5.2. Các luồng được phép

| Nguồn → đích | Protocol/port | Rule |
|---|---|---|
| CIDR quản trị → cả ba node | TCP 22 | SSH để cài đặt, kiểm tra và xử lý sự cố. |
| CIDR quản trị → control plane | TCP 6443 | `kubectl` gọi Kubernetes API; vẫn cần TLS và quyền RBAC sau bootstrap. |
| Node cùng SG → node cùng SG qua private IP | Tất cả protocol/port | Baseline lab tin cậy các node; khi chốt CNI/runtime sẽ thu gọn port matrix. |
| Node → đích IPv4 | Tất cả protocol/port | Baseline outbound để tải package/image và gọi API/provider. |

Rule nội bộ tham chiếu chính SG nodes, không lấy toàn bộ CIDR VPC làm nguồn. Khi tạo máy sau này, chỉ gắn SG nodes cho các node thuộc cluster. Đây là ranh giới tin cậy ở cấp máy, chưa phải cách ly Pod hoặc môi trường; ba namespace vẫn cần CNI có NetworkPolicy enforcement.

CNI, OS và Kubernetes version chưa được chốt, nên chưa gọi đây là port matrix tối thiểu. Sau khi chọn, cần review lại rule nội bộ và outbound. Code hiện chưa thêm rule Internet cho NodePort, database hoặc admin UI.

### 5.3. CIDR quản trị là input bắt buộc

Thêm dòng sau vào `shared/terraform.tfvars` local, thay IP ví dụ bằng IP quản trị thực:

```hcl
admin_ipv4_cidrs = ["198.51.100.10/32"]
```

`/32` cho phép đúng một IPv4. Có thể thêm nhiều CIDR trong danh sách cho các thành viên cần truy cập trực tiếp. Code kiểm tra danh sách không rỗng, là IPv4 CIDR chuẩn và prefix trong `/24`–`/32`; `0.0.0.0/0` bị từ chối cho nguồn quản trị. Với `/24`, phải điền network address như `198.51.100.0/24`.

Địa chỉ public có thể đổi khi đổi mạng hoặc VPN. Khi cần cập nhật, sửa danh sách này rồi plan/apply; không sửa rule trực tiếp trên Console. Có thể xem IP egress từ terminal quản trị:

```powershell
(Invoke-RestMethod -Uri 'https://checkip.amazonaws.com').Trim()
```

`for_each` tạo một rule SSH và một rule API cho mỗi CIDR; CIDR là khóa trong state. `0.0.0.0/0` chỉ được dùng cho **outbound**, có hướng đi và mục đích riêng với các rule inbound quản trị.

### 5.4. Plan và apply cả phần SG

Sau khi điền input, chạy từ gốc repo:

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" validate
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" plan "-input=false" "-out=network.tfplan"
```

Với `N` CIDR quản trị khác nhau, số tài nguyên bổ sung dự kiến là **`4 + 2 × N`**: hai SG, một rule nội bộ, một rule outbound, và hai rule quản trị cho mỗi CIDR. Với một `/32`, dự kiến `Plan: 6 to add, 0 to change, 0 to destroy`. Outputs mới không được tính là tài nguyên AWS. Các resource VPC/subnet/IGW/routing đã có cần giữ nguyên.

Sau khi review đúng số lượng, nguồn và port trong plan:

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" apply "network.tfplan"
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" output network
```

Saved plan thực thi ngay, không hỏi `yes`. Output `network` chứa `vpc_id`, `public_subnet_id`, `control_plane_security_group_ids` và `worker_security_group_ids`; phần tạo EC2 phải sử dụng đúng danh sách theo vai trò.

Kiểm tra SG thực tế sau apply:

```powershell
aws ec2 describe-security-groups --region ap-southeast-1 --filters "Name=tag:Project,Values=nt548-llmops" "Name=group-name,Values=nt548-g5-nodes,nt548-g5-control-plane" --query "SecurityGroups[].{GroupId:GroupId,GroupName:GroupName,VpcId:VpcId,Inbound:IpPermissions,Outbound:IpPermissionsEgress}" --output json --no-cli-pager
```

Cần thấy SSH/API chỉ nhận các CIDR đã điền, rule nội bộ tham chiếu SG nodes, outbound IPv4 ở SG nodes. Phép kiểm SG này chỉ xác nhận rules; SSH/preflight đã có xác nhận riêng từ người vận hành, Ansible WSL và Kubernetes API/CNI còn cần nghiệm thu theo từng bước.

Để chốt đợt SG sau apply, chạy thêm:

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" plan "-input=false"
```

Kết quả cần là `No changes. Your infrastructure matches the configuration.` Đây là kiểm tra cấu hình khớp với các tài nguyên Terraform quản lý; kết nối thực tế vẫn cần thử trên EC2 sau này.

## 6. Tài liệu đối chiếu

- [Internet Gateway và điều kiện truy cập Internet](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_Internet_Gateway.html).
- [Ưu tiên route theo prefix](https://docs.aws.amazon.com/vpc/latest/userguide/route-tables-priority.html).
- AWS provider 6.69.1: [IGW](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/internet_gateway.html.markdown), [route table](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/route_table.html.markdown), [route](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/route.html.markdown), [association](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/route_table_association.html.markdown).
- [Cách AWS áp dụng SG và tham chiếu SG](https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html).
- [Port mặc định của Kubernetes](https://kubernetes.io/docs/reference/networking/ports-and-protocols/).
- AWS provider 6.69.1: [SG](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/security_group.html.markdown), [ingress rule](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/vpc_security_group_ingress_rule.html.markdown), [egress rule](https://github.com/hashicorp/terraform-provider-aws/blob/v6.69.1/website/docs/r/vpc_security_group_egress_rule.html.markdown).
