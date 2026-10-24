# Cùng bộ công cụ với root bootstrap để cả nhóm dùng một Terraform CLI và một provider lock.
terraform {
  required_version = "~> 1.16.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.69.1"
    }
  }
}
