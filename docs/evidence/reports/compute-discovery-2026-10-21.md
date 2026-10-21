# Kiểm tra điều kiện tạo ba EC2 — 21/10/2026

## 1. Phạm vi và nguồn

Trợ lý thực hiện các AWS CLI/API **chỉ đọc** trong phiên ngày 21/10/2026. STS identity được so với Account ID trong input local trước discovery; không đưa credentials, Account ID thực, private key hoặc state vào báo cáo. Kết nối dùng kiểm tra TLS; CA bundle tạm chỉ chứa chứng thư CA công khai từ Windows trust store và đã được xóa sau truy vấn.

Code liên quan: [shared/main.tf](../../../infrastructure/terraform/enviroment/shared/main.tf), [module compute](../../../infrastructure/terraform/module/compute/main.tf), [walkthrough](../../../infrastructure/terraform/enviroment/shared/compute.md). Code đang local chưa commit tại thời điểm ghi nhận, chưa gắn với một commit triển khai.

Đây là **discovery, chuẩn bị code và kiểm tra schema cô lập**, chưa phải bằng chứng tạo máy. Không chạy `RunInstances`, init backend S3 thật, plan/apply hoặc sửa account plan. Có chạy `init -backend=false` trên bản sao tạm chỉ để kiểm tra schema như mục 5.

## 2. Kết quả AWS chỉ đọc

| Nội dung | Kết quả quan sát |
|---|---|
| Account plan | `FREE`, `ACTIVE`, từ `freetier get-account-plan-state` |
| Remaining credits | `199.27 USD`, số dư tại thời điểm truy vấn |
| Free plan expiration | `2027-03-09T02:17:15.444000+00:00`, tức 09/03/2027 09:17 giờ Việt Nam |
| Region / AZ chọn | `ap-southeast-1` / `ap-southeast-1a` |
| Standard On-Demand vCPU quota | `16.0`, code `L-1216C47A`; ba máy chọn dùng tổng 6 vCPU |
| EC2 trong Singapore | Không có instance ở các trạng thái pending/running/stopping/stopped tại thời điểm đọc; chưa kiểm kê toàn bộ region hoặc dịch vụ khác |
| Instance type | `m7i-flex.large`, 2 vCPU, 8192 MiB RAM, `x86_64`, `FreeTierEligible=true` |
| Offering | Có loại máy này tại `ap-southeast-1a`; chưa phải bảo đảm có capacity hoặc đủ quyền launch |
| AMI chọn | `ami-0080f2c6aa4e378b7`, owner Canonical `099720109477`, Ubuntu Server 24.04 LTS amd64 |
| Tên AMI | `ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-20261017` |
| AMI metadata | Created `2026-10-17T10:46:23Z`, HVM, EBS, `x86_64`, `FreeTierEligible=true` |

Quota/eligibility/AMI là các điều kiện cần. Plan/apply thực tế vẫn cần quyền EC2/KMS phù hợp, capacity và trạng thái tài khoản tại thời điểm chạy. Chưa kiểm tra `RunInstances --dry-run` hoặc toàn bộ IAM permissions.

## 3. Giá và lịch sử dụng

Giá EC2/EBS đọc qua AWS Price List API (`pricing get-products`, endpoint `us-east-1`), lọc region Singapore. Đây là giá usage để dự toán trước khi credit/benefit được áp dụng; không dùng số dư credit để suy dịch vụ miễn phí.

| Khoản | Điều kiện | Đơn giá USD |
|---|---|---:|
| EC2, SKU `YT6URNNK7PK3VC3Y` | `m7i-flex.large`, Linux, Shared, On-Demand, không phần mềm cài sẵn | 0.1197 / giờ / máy |
| gp3, SKU `X8SY8CJFS8WV7VQN` | Dung lượng gp3 tại Singapore, baseline IOPS/throughput | 0.096 / GiB-tháng |
| Public IPv4 | Theo trang AWS VPC pricing | 0.005 / IP-giờ |

Người dùng xác nhận **4 giờ/ngày, chủ động tắt sau buổi lab**; mỗi máy một ổ root gp3 30 GiB giữ đủ tháng. Với 30 ngày: EC2 `43.092`, IPv4 `1.800`, EBS `8.640`, tổng **53.532 USD ≈ 53.53 USD**. Chạy 8 giờ/ngày tương ứng 98.424 USD; 24/7 tương ứng 277.992 USD. Chưa tính S3 state, ECR/snapshots, model/judge, traffic hoặc phí khác.

Không tạo EIP/NAT/managed Kubernetes/scheduler. Sau stop, ổ EBS vẫn được giữ và tính phí; IP tự cấp được giải phóng. Nếu account cấu hình khóa KMS riêng làm EBS default key, cần đối chiếu phí/quyền của khóa đó riêng; code chỉ yêu cầu encryption, không tạo khóa mới.

## 4. Truy vấn có thể tái kiểm tra

Các lệnh PowerShell dưới đây chỉ đọc. Trước khi chạy, tự đối chiếu `aws sts get-caller-identity` với account dự định; không đưa output có thông tin không cần thiết lên Git.

```powershell
aws freetier get-account-plan-state --region us-east-1 --no-cli-pager
aws ec2 describe-instance-types --region ap-southeast-1 --instance-types m7i-flex.large --query "InstanceTypes[].{Type:InstanceType,vCPU:VCpuInfo.DefaultVCpus,RAMMiB:MemoryInfo.SizeInMiB,Arch:ProcessorInfo.SupportedArchitectures,Eligible:FreeTierEligible}" --output json --no-cli-pager
aws ec2 describe-instance-type-offerings --region ap-southeast-1 --location-type availability-zone --filters "Name=location,Values=ap-southeast-1a" "Name=instance-type,Values=m7i-flex.large" --no-cli-pager
aws service-quotas get-service-quota --region ap-southeast-1 --service-code ec2 --quota-code L-1216C47A --query "Quota.{Name:QuotaName,Value:Value}" --no-cli-pager
aws ec2 describe-images --region ap-southeast-1 --owners 099720109477 --image-ids ami-0080f2c6aa4e378b7 --query "Images[].{Id:ImageId,Name:Name,Owner:OwnerId,Arch:Architecture,Eligible:FreeTierEligible,State:State}" --no-cli-pager
```

Giá có thể đổi; có thể tái kiểm tra bằng `pricing get-products` với bộ lọc `regionCode=ap-southeast-1`, `instanceType=m7i-flex.large`, `operatingSystem=Linux`, `tenancy=Shared`, `preInstalledSw=NA`, `capacitystatus=Used`. Gp3 dùng `regionCode=ap-southeast-1`, `volumeApiName=gp3`, `productFamily=Storage`. Xem term OnDemand và đơn vị của price dimension trước tính.

## 5. Code và kiểm tra local

- Cấu hình ba EC2 + public key import; SG/subnet từ module network; pin AMI, encrypted gp3 30 GiB, IMDSv2 required, stop khi shutdown trong OS.
- `terraform fmt -check` qua trên các module/root shared; `git diff --check` qua, có cảnh báo line ending LF/CRLF của Git. Đã kiểm tra 161 local path links trong 14 Markdown liên quan, tất cả tồn tại; không coi đây là kiểm tra toàn bộ nội dung/URL ngoài repo.
- **Full schema validation qua trên WSL:** Terraform 1.16.6, AWS provider 6.69.1 có chữ ký HashiCorp, `validate -json` exit 0, valid true, 0 errors, 0 warnings.
- Workspace kiểm tra chỉ sao chép `.tf` của shared/network/compute và lock file; loại `backend.tf`, không sao chép tfvars/backend config/state hoặc key thật. Dùng override đường dẫn tới public-key fixture không có private key. Xóa AWS/TF env khỏi tiến trình kiểm tra, trỏ config/credentials tới đường dẫn không tồn tại và tắt metadata lookup. `init -backend=false -input=false` chỉ cài module/provider cho bản sao; lock file tạm bổ sung checksum Linux, lock trong repo không thay đổi. Không gọi AWS trong phần schema validation.
- Windows CLI–provider từng lỗi mTLS ở phiên trước; kiểm tra WSL giúp xác thực schema mà không hạ kiểm tra TLS. Log người vận hành bổ sung: init/validate backend thật thành công; plan đầu dừng vì thiếu public key tại đường dẫn input, chưa có compute plan thành công để review.
- Trợ lý chưa tạo hoặc đọc private key thật. Khi discovery, đường dẫn key mặc định chưa tồn tại; log plan đầu của người vận hành cũng báo thiếu `.pub`. Không suy trạng thái key sau đó khi chưa có bằng chứng mới.
- Chưa có EC2 apply, status checks/SSH/egress, no-change plan compute hoặc Kubernetes Ready.
- Lịch 4 giờ/ngày là thỏa thuận vận hành, chưa được tự động cưỡng chế.

Đã bổ sung [script chuẩn bị key và điều phối foundation](../../../infrastructure/terraform/enviroment/shared/scripts/README.md), [30 case CLI mô phỏng đạt](shared-automation-validation-2026-10-21.md); chưa chạy wrapper lên AWS thật. Các kết quả này không phải compute apply evidence.

Output `validate -json` thực chạy trong workspace cô lập:

```json
{
  "format_version": "1.0",
  "valid": true,
  "error_count": 0,
  "warning_count": 0,
  "diagnostics": []
}
```

## 6. Nguồn đối chiếu

- [AWS Free Tier cho EC2 và AMI eligibility](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html).
- [GetAccountPlanState API](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_freetier_GetAccountPlanState.html).
- [EC2 specifications](https://docs.aws.amazon.com/ec2/latest/instancetypes/gp.html), [On-Demand pricing](https://aws.amazon.com/ec2/pricing/on-demand/), [AWS Price List API](https://docs.aws.amazon.com/cli/latest/reference/pricing/get-products.html).
- [EBS pricing](https://aws.amazon.com/ebs/pricing/), [VPC IPv4 pricing](https://aws.amazon.com/vpc/pricing/).
- [Canonical AMI ownership và cách tìm image](https://ubuntu.com/aws/docs/aws-how-to/instances/find-ubuntu-images/).
- [Stop/start lifecycle](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/Stop_Start.html).

Số liệu là snapshot ngày 21/10/2026; trước buổi apply hoặc khi đổi region/type/AMI cần đối chiếu lại phần liên quan. Báo cáo không xác nhận account/dịch vụ khác đã sạch tài nguyên.
