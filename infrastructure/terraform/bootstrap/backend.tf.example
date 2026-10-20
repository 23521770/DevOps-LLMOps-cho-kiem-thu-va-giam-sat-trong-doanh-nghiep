# Chỉ sao chép thành backend.tf sau khi tạo bucket thành công để tránh init vào bucket chưa tồn tại.
# Sau đó dùng init -migrate-state để chuyển state local hiện có; xem trình tự trong README.md.
terraform {
  backend "s3" {}
}
