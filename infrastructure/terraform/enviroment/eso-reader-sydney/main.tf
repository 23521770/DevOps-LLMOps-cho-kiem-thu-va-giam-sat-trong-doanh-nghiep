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
    tags = { Project = "nt548-llmops", Environment = "dev", ManagedBy = "Terraform" }
  }
}

# Chỉ metadata: giá trị Bedrock không được đưa vào Terraform hoặc state.
resource "aws_secretsmanager_secret" "rag_provider" {
  name                    = "nt548/rag/dev/provider"
  recovery_window_in_days = 30
  lifecycle { prevent_destroy = true }
}

resource "aws_iam_user" "eso_dev_reader" {
  name = "nt548-g5-eso-rag-dev-reader"
  path = "/nt548/"
}

resource "aws_iam_user_policy" "read_rag_provider" {
  name = "read-only-rag-dev-provider"
  user = aws_iam_user.eso_dev_reader.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
      Resource = aws_secretsmanager_secret.rag_provider.arn
    }]
  })
}

output "reader_contract" {
  value = {
    account_id = "685623625363"
    region     = "ap-southeast-2"
    user_name  = aws_iam_user.eso_dev_reader.name
    secret_arn = aws_secretsmanager_secret.rag_provider.arn
  }
}
