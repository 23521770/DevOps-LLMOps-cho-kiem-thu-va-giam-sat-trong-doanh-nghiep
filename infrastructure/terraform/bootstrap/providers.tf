# Dùng thông tin xác thực từ phiên đăng nhập AWS; kiểm tra account ID để tránh nhầm tài khoản.
provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.aws_account_id]

  # Gắn nhãn để nhận diện dự án, người phụ trách và mục đích của bucket khi kiểm kê.
  default_tags {
    tags = {
      Project     = "nt548-llmops"
      Component   = "terraform-state"
      Environment = "bootstrap"
      Owner       = var.owner
      ManagedBy   = "Terraform"
    }
  }
}
