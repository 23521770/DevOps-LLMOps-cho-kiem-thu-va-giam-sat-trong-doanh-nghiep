# Terraform của đồ án

**Toolchain:** Terraform 1.16.6, AWS Provider 6.69.1. **Trạng thái:** đã có buổi chạy tay bootstrap/migrate S3 với kết quả `No changes` do người vận hành cung cấp; có script PowerShell để chạy lại các bước. Script được kiểm tra bằng CLI mô phỏng, chưa chạy lại quy trình tạo mới trên AWS.

```text
infrastructure/terraform/
  bootstrap/       # Tạo và bảo vệ nơi lưu state; bắt đầu ở README trong thư mục này
  module/          # Giữ tên người dùng đã chọn; child modules bổ sung khi triển khai
  enviroment/      # Giữ tên người dùng đã chọn; hiện chưa có root AWS triển khai
    dev/
    staging/
    production/
```

Đọc [bootstrap walkthrough](bootstrap/README.md) trước. Lượt đầu local state tạo bucket, sau đó migrate vào key bootstrap riêng với native S3 locking. Foundation VPC/ba EC2 dùng một key shared; ba app environments thuộc GitOps theo [environment contract](../../docs/architecture/environments.md). Không tạo ba cluster hoặc để nhiều states cùng quản lý một tài nguyên AWS chỉ vì có ba thư mục môi trường.

Để giảm thao tác lặp, dùng [script bootstrap](bootstrap/scripts/README.md): `Create` cho lần tạo mới, `Migrate` cho state local đã có, `Connect` cho người clone repo dùng state S3 hiện có và `Verify` để kiểm tra lại. `Prepare` tạo mẫu inputs; các file đã điền được giữ nguyên.

`.terraform-version` ghi version convention; `required_version` trong mỗi root mới được Terraform enforce. Root `bootstrap` có provider lock file sau init; commit lock/code/examples, giữ state/plan/inputs thật/backend config/credentials ngoài Git theo `.gitignore`.

Code thực thi nằm ở đây; thiết kế chung ở [docs hạ tầng](../../docs/engineering/infrastucture/README.md), kết quả kiểm tra có ngày ở [evidence](../../docs/evidence/README.md). Tên `infra/...` trong tài liệu học là ví dụ trước khi người dùng chọn đường dẫn thực `infrastructure/terraform/...`.
