terraform {
  required_version = ">= 1.6.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.69.1"
    }
  }
  backend "s3" {}
}

provider "aws" {
  region              = "ap-southeast-2"
  allowed_account_ids = ["685623625363"]
  default_tags {
    tags = { Project = "nt548-llmops", Environment = "shared", ManagedBy = "Terraform" }
  }
}
