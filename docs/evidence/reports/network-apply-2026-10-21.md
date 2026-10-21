# Bằng chứng triển khai network ngày 21/10/2026

## 1. Nguồn và phạm vi

Nguồn là output CLI người vận hành gửi trong hội thoại: kết quả tạo VPC/subnet, truy vấn route table trên AWS và file log gồm validate/plan/apply SG. Người vận hành thực thi các thao tác AWS; trợ lý đọc log, kiểm tra code và ghi nhận kết quả.

Môi trường: AWS `ap-southeast-1`, AZ `ap-southeast-1a`, Terraform root `infrastructure/terraform/enviroment/shared`, module `network`. Code shared/network đang có thay đổi local chưa commit tại thời điểm ghi nhận; log không cung cấp commit triển khai nên báo cáo chưa gắn kết quả với một commit cố định. Log không ghi exit code số; các dòng kết quả và trạng thái dưới đây là bằng chứng được cung cấp.

## 2. VPC, subnet và routing

| Thành phần | Giá trị/bằng chứng |
|---|---|
| VPC | `vpc-03b0160a7c3d8e930`, CIDR `10.50.0.0/16`, trạng thái `available` trong output AWS CLI |
| Subnet | `subnet-03e8d5cf4ddd4df95`, CIDR `10.50.0.0/24`, AZ `ap-southeast-1a` theo plan/apply |
| Internet Gateway | `igw-0bd362ad83b2f69d5` |
| Route table | `rtb-0e3c4fa34eaac9fb5` |
| Local route | `10.50.0.0/16 -> local`, trạng thái `active` |
| Default route | `0.0.0.0/0 -> igw-0bd362ad83b2f69d5`, trạng thái `active` |
| Association | `rtbassoc-0f04cfedc4a90db74`, đúng subnet nêu trên, trạng thái `associated` |

Output truy vấn routing là đọc trực tiếp AWS CLI do người vận hành thực hiện; plan SG tiếp theo cũng refresh sáu resource VPC/subnet/IGW/routing trong state.

## 3. Security Group

Các lệnh người vận hành đã chạy:

```powershell
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" validate
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" plan "-input=false" "-out=network.tfplan"
terraform "-chdir=.\infrastructure\terraform\enviroment\shared" apply "network.tfplan"
```

Kết quả trong log:

```text
Success! The configuration is valid.
Plan: 6 to add, 0 to change, 0 to destroy.
Apply complete! Resources: 6 added, 0 changed, 0 destroyed.
```

| Tài nguyên | ID sau apply |
|---|---|
| `aws_security_group.nodes` | `sg-07b1bfc408d8fc28e` |
| `aws_security_group.control_plane` | `sg-0600d447735e66ee3` |
| `aws_vpc_security_group_ingress_rule.admin_ssh` | `sgr-063a408310602982d` |
| `aws_vpc_security_group_ingress_rule.admin_kubernetes_api` | `sgr-0d1fca3cd8e8fb8d6` |
| `aws_vpc_security_group_ingress_rule.nodes_internal` | `sgr-0a8849f5a8d7ff329` |
| `aws_vpc_security_group_egress_rule.nodes_ipv4` | `sgr-0fdcf33ef0a21bedb` |

Plan cho thấy một CIDR quản trị `/32` cho TCP 22 và TCP 6443; outbound IPv4 tới `0.0.0.0/0`; rule nội bộ dùng SG reference. Địa chỉ quản trị cụ thể nằm trong input local được Git ignore, không cần lặp lại trong báo cáo.

Output `network` bàn giao control plane hai SG (nodes + control-plane), worker một SG nodes, cùng VPC/subnet ID. Đây là cấu hình để phần compute sử dụng; chưa phải bằng chứng SG đã được gắn vào EC2.

## 4. Xác nhận bổ sung và giới hạn

- Người vận hành xác nhận đã kiểm tra rules/no-change plan sau apply và kết quả đúng kỳ vọng. Chưa đính kèm raw output `describe-security-groups`/no-change plan, nên báo cáo ghi đây là xác nhận của người vận hành, không phải trợ lý đã trực tiếp đối chiếu hai output này.
- Chưa có bằng chứng tạo EC2, đăng nhập SSH, tải image/HTTPS hoặc Kubernetes API/CNI trong luồng này.
- Chưa kiểm tra deny từ IP không được phép, NetworkPolicy, phục hồi hoặc HA.

Các lệnh đối soát tiếp theo nằm trong [shared README, mục 5](../../../infrastructure/terraform/enviroment/shared/README.md#5-security-group-cho-ba-node--đợt-hiện-tại). Thiết kế và giới hạn ở [network-design.md](../../engineering/infrastucture/network-design.md). Báo cáo ghi nhận kết quả được cung cấp tại thời điểm này, không xác nhận trạng thái AWS ở các lần đọc sau.
