provider "aws" {
  region              = "ap-southeast-1"
  allowed_account_ids = ["682849160611"]
  default_tags {
    tags = {
      Project     = "nt548-llmops"
      Environment = "dev"
      Component   = "rag-secret-identity"
      Owner       = "nhom-5-infrastructure"
      ManagedBy   = "Terraform"
    }
  }
}
