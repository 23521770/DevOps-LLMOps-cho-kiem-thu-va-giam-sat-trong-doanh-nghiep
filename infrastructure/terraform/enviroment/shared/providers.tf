# Chọn region và giới hạn account được phép triển khai.
provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.aws_account_id]

  # Tags chung để nhận diện và quản lý tài nguyên.
  default_tags {
    tags = {
      Project     = "nt548-llmops"
      Component   = "foundation"
      Environment = "shared"
      Owner       = var.owner
      ManagedBy   = "Terraform"
    }
  }
}