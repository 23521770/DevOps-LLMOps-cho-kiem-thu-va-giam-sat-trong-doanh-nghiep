output "ecr_repository_url" {
  description = "Registry/repository để workflow push và Kubernetes pull theo digest."
  value       = aws_ecr_repository.rag_api.repository_url
}

output "evidence_bucket" {
  description = "Bucket lưu candidate, gate decision và promotion record."
  value       = aws_s3_bucket.evidence.id
}

output "publish_role_arn" {
  description = "Role cho workflow Deploy/Promote."
  value       = aws_iam_role.publish.arn
}

output "evaluate_role_arn" {
  description = "Role cho workflow Evaluation."
  value       = aws_iam_role.evaluate.arn
}

# Dán nguyên giá trị này vào ci/delivery-config.json (terraform output -json github_delivery_config).
output "github_delivery_config" {
  description = "Cấu hình không bí mật cho GitHub Actions; credentials vẫn đến từ OIDC lúc chạy."
  value = {
    enabled           = true
    aws_region        = var.aws_region
    aws_account_id    = var.aws_account_id
    ecr_repository    = aws_ecr_repository.rag_api.name
    publish_role_arn  = aws_iam_role.publish.arn
    evaluate_role_arn = aws_iam_role.evaluate.arn
    evidence_bucket   = aws_s3_bucket.evidence.id
  }
}
