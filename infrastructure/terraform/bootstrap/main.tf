# Lượt đầu dùng state local để tạo bucket; chỉ bật S3 backend sau khi bucket đã tồn tại.
resource "aws_s3_bucket" "state" {
  bucket = var.state_bucket_name
  # Không tự dọn dữ liệu để xóa bucket; bucket còn dữ liệu sẽ không xóa được.
  force_destroy = false

  # Chặn kế hoạch xóa hoặc thay thế bucket khi resource còn trong cấu hình.
  # Quyền xóa trực tiếp trên AWS vẫn phải được kiểm soát bằng IAM.
  lifecycle {
    prevent_destroy = true
  }
}

# Chủ bucket sở hữu dữ liệu; tắt ACL để quản lý quyền thống nhất qua IAM/bucket policy.
resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# Bật cả bốn lớp chặn public để giảm nguy cơ lộ state qua ACL hoặc bucket policy.
resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Giữ các phiên bản dữ liệu trong bucket để hỗ trợ khôi phục state khi ghi nhầm hoặc xóa nhầm.
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Mã hóa bằng khóa do S3 quản lý. Nếu dùng KMS riêng, cần thiết kế thêm khóa, quyền và chi phí.
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Từ chối truy cập HTTP để bảo vệ state khi truyền; statement Deny này không cấp quyền public.
# Ngoại lệ cho danh tính dịch vụ AWS vì ngữ cảnh mạng có thể bị ẩn khi các dịch vụ gọi nhau.
resource "aws_s3_bucket_policy" "tls" {
  bucket = aws_s3_bucket.state.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = {
        Bool = {
          "aws:SecureTransport"       = "false"
          "aws:PrincipalIsAWSService" = "false"
        }
      }
    }]
  })
}
