locals {
  # Ba môi trường ứng dụng dùng chung một nền AWS; bootstrap và nền hạ tầng có state riêng.
  state_keys = {
    bootstrap = "nt548/bootstrap/terraform.tfstate"
    shared    = "nt548/shared/infrastructure.tfstate"
  }

  # Chỉ tạo nội dung JSON để review, chưa tạo IAM user/role hoặc gắn quyền trên AWS.
  # Người quản lý IAM gắn đúng policy cho danh tính sử dụng state tương ứng.
  backend_access_policies = {
    for name, key in local.state_keys : name => jsonencode({
      Version = "2012-10-17"
      Statement = [
        # Cho phép liệt kê tên objects trong bucket state riêng; quyền đọc nội dung vẫn giới hạn theo key.
        {
          Sid      = "ListDedicatedStateBucket"
          Effect   = "Allow"
          Action   = ["s3:ListBucket", "s3:GetBucketLocation"]
          Resource = aws_s3_bucket.state.arn
        },
        # Chỉ đọc/ghi state của client này, không cấp quyền xóa state hoặc truy cập key khác.
        {
          Sid      = "ReadWriteSelectedState"
          Effect   = "Allow"
          Action   = ["s3:GetObject", "s3:PutObject"]
          Resource = "${aws_s3_bucket.state.arn}/${key}"
        },
        # Terraform cần tạo và xóa lock tạm; DeleteObject chỉ áp dụng cho file .tflock tương ứng.
        {
          Sid      = "ManageSelectedStateLock"
          Effect   = "Allow"
          Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
          Resource = "${aws_s3_bucket.state.arn}/${key}.tflock"
        }
      ]
    })
  }
}
