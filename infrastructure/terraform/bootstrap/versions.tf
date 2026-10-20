# Giới hạn phiên bản Terraform và ghim AWS provider để cả nhóm dùng cùng bộ công cụ.
terraform {
  required_version = "~> 1.16.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.69.1"
    }
  }
}
