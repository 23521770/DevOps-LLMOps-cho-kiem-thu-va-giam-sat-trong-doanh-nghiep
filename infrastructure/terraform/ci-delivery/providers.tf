# Thông tin xác thực lấy từ phiên AWS đã đăng nhập; account guard chặn apply nhầm tài khoản.
provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.aws_account_id]

  default_tags {
    tags = {
      Project     = "nt548-llmops"
      Component   = "ci-delivery"
      Environment = "delivery"
      Owner       = var.owner
      ManagedBy   = "Terraform"
    }
  }
}
