# Module dùng AWS provider do root shared cấu hình và khóa phiên bản.
terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}
