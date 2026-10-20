# Kiểm tra ví dụ trong tài liệu Terraform — 20/10/2026

**Artifact:** [Terraform practical guide](../../engineering/infrastucture/terraform-practical-guide.md), trả lời 10 phần của prompt học Terraform cho hạ tầng ba EC2 tự quản lý Kubernetes. Phạm vi code chỉ là AWS infrastructure provisioning.

## Kiểm tra thực chạy

- Dựng 27 file mẫu trong thư mục tạm, gồm 24 `.tf`, 3 `.example`; chỉ nhúng nội dung vào Markdown, chưa tạo `infra/` trong repo.
- Terraform 1.16.6 Windows/Linux amd64 tải từ HashiCorp Releases, checksum khớp SHA256SUMS công bố. AWS Provider 6.69.1 được xác minh qua Registry và cài đặt có chữ ký HashiCorp.
- `terraform fmt -recursive` và format check trên bộ `.tf` mẫu.
- Windows: backend-disabled init thành công; validate bị chặn bởi local Terraform–provider TLS handshake: `x509: certificate signed by unknown authority`. Không đổi policy TLS để vượt lỗi.
- Ubuntu/WSL: ROOT A `infra/bootstrap` và ROOT B `infra/environments/lab` đều chạy `init -backend=false -input=false`, sau đó `validate -json`: exit 0, valid true, 0 errors, 0 warnings.
- HCL trong Markdown được đối chiếu với đúng file mẫu đã kiểm tra để tránh code được sửa trong tài liệu nhưng chưa validate.

## Giới hạn

Không dùng AWS credentials hoặc truy cập remote backend; không chạy plan/apply/destroy, bootstrap cloud, migration state thật, lock-concurrency test, SSH hoặc cài Kubernetes. Provider schema validation không xác minh account permissions, AMI availability, quota/capacity, mạng thực hoặc dự toán chi phí.

Ví dụ chọn public lab một AZ để giải thích code hoàn chỉnh; private subnet chưa có workload/NAT. Đây là phương án học, chưa thay lựa chọn public/private/AZ/egress còn review trong [network design](../../engineering/infrastucture/network-design.md). Instance types và dữ liệu account vẫn là placeholder cần người triển khai điền sau review.

Tài liệu và kết quả kiểm tra không chứng minh ba EC2 đã được tạo. Source/runtime/config hiện có không bị thay đổi trong tác vụ viết guide; các thay đổi platform từ tác vụ trước được giữ nguyên.
