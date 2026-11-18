output "identity_contract" {
  description = "Đầu ra công khai cho review/bootstrap; không có token hoặc giá trị provider."
  value = {
    issuer_url            = local.issuer_url
    audience              = local.audience
    namespace             = local.namespace
    service_account       = local.service_account
    subject               = "system:serviceaccount:${local.namespace}:${local.service_account}"
    role_name             = aws_iam_role.eso_dev.name
    role_arn              = aws_iam_role.eso_dev.arn
    secret_name           = aws_secretsmanager_secret.provider.name
    secret_arn            = aws_secretsmanager_secret.provider.arn
    trust_policy          = local.trust
    read_policy           = local.read_secret
    public_read_statement = local.public_get
    public_document_keys  = local.document_keys
  }
}
