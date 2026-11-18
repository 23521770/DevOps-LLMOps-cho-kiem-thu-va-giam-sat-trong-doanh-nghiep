# Module identity dev, được root enviroment/secrets gọi; không quản lý giá trị credential.
locals {
  region          = "ap-southeast-1"
  namespace       = "rag-dev"
  service_account = "eso-aws-reader"
  audience        = "sts.amazonaws.com"
  issuer_host     = "${var.oidc_bucket_name}.s3.${local.region}.amazonaws.com"
  issuer_url      = "https://${local.issuer_host}"
  document_keys   = [".well-known/openid-configuration", "openid/v1/jwks"]
  bucket_arn      = "arn:aws:s3:::${var.oidc_bucket_name}"
  public_get = {
    Sid       = "ReadOnlyTwoPublicOidcDocuments"
    Effect    = "Allow"
    Principal = "*"
    Action    = "s3:GetObject"
    Resource  = [for key in local.document_keys : "${local.bucket_arn}/${key}"]
  }
  trust = {
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = aws_iam_openid_connect_provider.cluster.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = { StringEquals = {
        "${local.issuer_host}:aud" = local.audience
        "${local.issuer_host}:sub" = "system:serviceaccount:${local.namespace}:${local.service_account}"
      } }
    }]
  }
  read_secret = {
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
      Resource = aws_secretsmanager_secret.provider.arn
    }]
  }
}

resource "aws_s3_bucket" "oidc" {
  bucket        = var.oidc_bucket_name
  force_destroy = false
  tags          = { Name = var.oidc_bucket_name, Component = "rag-oidc-public", Environment = "dev", Project = "nt548-llmops" }
  lifecycle {
    prevent_destroy = true
    precondition {
      condition     = strcontains(var.oidc_bucket_name, var.aws_account_id)
      error_message = "Account trong tên bucket không khớp account đầu vào."
    }
  }
}

resource "aws_s3_bucket_ownership_controls" "oidc" {
  bucket = aws_s3_bucket.oidc.id
  rule { object_ownership = "BucketOwnerEnforced" }
}

# Chỉ bucket OIDC mới cho phép policy public hai object; không sửa block ở account/state bucket.
resource "aws_s3_bucket_public_access_block" "oidc" {
  bucket                  = aws_s3_bucket.oidc.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = false
  restrict_public_buckets = false
}

resource "aws_s3_bucket_server_side_encryption_configuration" "oidc" {
  bucket = aws_s3_bucket.oidc.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_policy" "documents" {
  bucket = aws_s3_bucket.oidc.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [local.public_get, {
      Sid       = "DenyHttp"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [local.bucket_arn, "${local.bucket_arn}/*"]
      # Request ẩn danh không có PrincipalIsAWSService; IfExists vẫn chặn HTTP.
      Condition = {
        Bool         = { "aws:SecureTransport" = "false" }
        BoolIfExists = { "aws:PrincipalIsAWSService" = "false" }
      }
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.oidc]
}

resource "aws_s3_object" "discovery" {
  bucket       = aws_s3_bucket.oidc.id
  key          = local.document_keys[0]
  content_type = "application/json"
  content = jsonencode({
    issuer                                = local.issuer_url
    jwks_uri                              = "${local.issuer_url}/${local.document_keys[1]}"
    response_types_supported              = ["id_token"]
    subject_types_supported               = ["public"]
    id_token_signing_alg_values_supported = ["RS256"]
  })
}

resource "aws_s3_object" "jwks" {
  bucket       = aws_s3_bucket.oidc.id
  key          = local.document_keys[1]
  content_type = "application/json"
  content      = jsonencode(jsondecode(var.public_jwks_json))
}

resource "aws_iam_openid_connect_provider" "cluster" {
  url            = local.issuer_url
  client_id_list = [local.audience]
  depends_on     = [aws_s3_bucket_policy.documents, aws_s3_object.discovery, aws_s3_object.jwks]
  lifecycle { prevent_destroy = true }
}

# Chỉ metadata; key thật nhập bằng quy trình ngoài Terraform sau khi identity được duyệt.
resource "aws_secretsmanager_secret" "provider" {
  name                    = "nt548/rag/dev/provider"
  description             = "Credential provider RAG dev; ESO reader chỉ đọc đúng ARN này."
  recovery_window_in_days = 30
  tags                    = { Project = "nt548-llmops", Environment = "dev", Component = "rag-provider" }
  lifecycle { prevent_destroy = true }
}

resource "aws_iam_role" "eso_dev" {
  name                 = "nt548-g5-eso-rag-dev-reader"
  max_session_duration = 3600
  assume_role_policy   = jsonencode(local.trust)
}

resource "aws_iam_role_policy" "read_dev_provider" {
  name   = "read-only-rag-dev-provider"
  role   = aws_iam_role.eso_dev.id
  policy = jsonencode(local.read_secret)
}
