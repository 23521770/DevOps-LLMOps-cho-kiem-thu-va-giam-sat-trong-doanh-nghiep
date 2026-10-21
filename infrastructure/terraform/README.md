# Terraform của đồ án

**Toolchain:** Terraform 1.16.6, AWS Provider 6.69.1. **Trạng thái:** đã có buổi chạy tay bootstrap/migrate S3 với kết quả `No changes` do người vận hành cung cấp; có script PowerShell để chạy lại các bước. Script được kiểm tra bằng CLI mô phỏng, chưa chạy lại quy trình tạo mới trên AWS.

**Network, 21/10/2026:** VPC/subnet đã tạo; output AWS CLI xác nhận IGW/default route active và subnet association. Người vận hành đã cung cấp validate/plan/apply SG thành công (`6 added`), sau đó xác nhận kiểm tra rules/no-change đạt; raw output hai phép kiểm tra cuối chưa đính kèm. [Bằng chứng](../../docs/evidence/reports/network-apply-2026-10-21.md).

**Đợt tiếp theo — compute:** code ba `m7i-flex.large`, Ubuntu 24.04 LTS amd64, encrypted gp3 30 GiB/máy và public key mới; chưa apply. Người dùng chọn 4 giờ/ngày, stop sau lab, dự toán ~53.53 USD/30 ngày cho EC2/EBS/IPv4. Đọc [walkthrough compute](enviroment/shared/compute.md), [shared/network](enviroment/shared/README.md) và [discovery AWS](../../docs/evidence/reports/compute-discovery-2026-10-21.md).

```text
infrastructure/terraform/
  bootstrap/       # Tạo và bảo vệ nơi lưu state; bắt đầu ở README trong thư mục này
  module/          # Giữ tên người dùng đã chọn
    network/       # VPC, subnet, Internet Gateway, routing và Security Group
    compute/       # Ba EC2 Ubuntu và đăng ký public SSH key; chưa cài Kubernetes
  enviroment/      # Giữ tên người dùng đã chọn
    shared/        # Root quản lý foundation dùng chung, có state S3 riêng
      scripts/     # Tạo key local và điều phối Terraform foundation
      tests/       # Kiểm tra wrapper bằng CLI mô phỏng
    dev/
    staging/
    production/
```

Đọc [bootstrap walkthrough](bootstrap/README.md) trước. Lượt đầu local state tạo bucket, sau đó migrate vào key bootstrap riêng với native S3 locking. Foundation VPC/ba EC2 dùng một key shared; ba app environments thuộc GitOps theo [environment contract](../../docs/architecture/environments.md). Không tạo ba cluster hoặc để nhiều states cùng quản lý một tài nguyên AWS chỉ vì có ba thư mục môi trường.

Để giảm thao tác lặp, dùng [script bootstrap](bootstrap/scripts/README.md): `Create` cho lần tạo mới, `Migrate` cho state local đã có, `Connect` cho người clone repo dùng state S3 hiện có và `Verify` để kiểm tra lại. `Prepare` tạo mẫu inputs; các file đã điền được giữ nguyên.

Từ network/compute dùng [script shared](enviroment/shared/scripts/README.md): tạo key một lần, `Plan` để init/validate/lập kế hoạch, `Apply` riêng sau review, `Verify` yêu cầu no-change. Có 30 case CLI mô phỏng đạt, chưa chạy wrapper lên AWS thật. Chạy tay theo walkthrough vẫn dùng được; hai cách quản lý cùng root/state.

`.terraform-version` ghi version convention; `required_version` trong mỗi root mới được Terraform enforce. Root `bootstrap` có provider lock file sau init; commit lock/code/examples, giữ state/plan/inputs thật/backend config/credentials ngoài Git theo `.gitignore`.

Code thực thi nằm ở đây; thiết kế chung ở [docs hạ tầng](../../docs/engineering/infrastucture/README.md), kết quả kiểm tra có ngày ở [evidence](../../docs/evidence/README.md). Tên `infra/...` trong tài liệu học là ví dụ trước khi người dùng chọn đường dẫn thực `infrastructure/terraform/...`.
