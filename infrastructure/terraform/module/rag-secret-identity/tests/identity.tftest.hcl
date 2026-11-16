# Mock Plan: không tạo bucket/role/Secret, không gọi AWS hoặc model.
mock_provider "aws" {
  override_during = plan
  mock_resource "aws_secretsmanager_secret" {
    defaults = { arn = "arn:aws:secretsmanager:ap-southeast-1:123456789012:secret:nt548/rag/dev/provider-test12" }
  }
}

variables {
  aws_account_id   = "123456789012"
  oidc_bucket_name = "nt548-g5-oidc-public-123456789012-test"
  # Chỉ fixture hình dạng public key; không phải khóa để publish lên AWS.
  public_jwks_json = jsonencode({ keys = [{ kty = "RSA", use = "sig", kid = "fixture", alg = "RS256", n = join("", [for i in range(342) : "A"]), e = "AQAB" }] })
}

run "public_access_is_only_two_documents" {
  command = plan
  assert {
    condition = jsonencode(output.identity_contract.public_read_statement) == jsonencode({
      Sid      = "ReadOnlyTwoPublicOidcDocuments", Effect = "Allow", Principal = "*", Action = "s3:GetObject"
      Resource = ["arn:aws:s3:::nt548-g5-oidc-public-123456789012-test/.well-known/openid-configuration", "arn:aws:s3:::nt548-g5-oidc-public-123456789012-test/openid/v1/jwks"]
    })
    error_message = "Không cho public list/write hoặc đọc object khác hai tài liệu OIDC."
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.oidc.block_public_acls && aws_s3_bucket_public_access_block.oidc.ignore_public_acls && aws_s3_bucket.oidc.force_destroy == false
    error_message = "Giữ ACL bị chặn và không cho force destroy bucket."
  }
}

run "trust_exact_service_account_and_sts_audience" {
  command = plan
  assert {
    condition = jsonencode(output.identity_contract.trust_policy.Statement[0].Condition.StringEquals) == jsonencode({
      "nt548-g5-oidc-public-123456789012-test.s3.ap-southeast-1.amazonaws.com:aud" = "sts.amazonaws.com"
      "nt548-g5-oidc-public-123456789012-test.s3.ap-southeast-1.amazonaws.com:sub" = "system:serviceaccount:rag-dev:eso-aws-reader"
    })
    error_message = "Không dùng wildcard subject/audience hoặc cấp role cho ServiceAccount khác."
  }
  assert {
    condition     = output.identity_contract.trust_policy.Statement[0].Action == "sts:AssumeRoleWithWebIdentity" && aws_iam_role.eso_dev.max_session_duration == 3600
    error_message = "Role phải dùng web identity và session tối đa một giờ."
  }
}

run "deny_http_including_anonymous_requests" {
  command = plan
  assert {
    condition = jsonencode(jsondecode(aws_s3_bucket_policy.documents.policy).Statement[1].Condition) == jsonencode({
      Bool         = { "aws:SecureTransport" = "false" }
      BoolIfExists = { "aws:PrincipalIsAWSService" = "false" }
    })
    error_message = "PrincipalIsAWSService vắng mặt với request ẩn danh; phải dùng BoolIfExists để HTTP vẫn bị deny."
  }
}

run "only_read_one_dev_secret" {
  command = plan
  assert {
    condition = jsonencode(output.identity_contract.read_policy.Statement) == jsonencode([{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
      Resource = "arn:aws:secretsmanager:ap-southeast-1:123456789012:secret:nt548/rag/dev/provider-test12"
    }])
    error_message = "Không thêm ListSecrets, ghi/xóa, Bedrock, wildcard hoặc nguồn production."
  }
  assert {
    condition     = aws_secretsmanager_secret.provider.name == "nt548/rag/dev/provider" && aws_secretsmanager_secret.provider.recovery_window_in_days == 30
    error_message = "Chỉ secret dev và giữ cửa sổ recovery."
  }
}

run "reject_private_key_material" {
  command = plan
  variables {
    public_jwks_json = jsonencode({ keys = [{ kty = "RSA", use = "sig", kid = "fixture", alg = "RS256", n = join("", [for i in range(342) : "A"]), e = "AQAB", d = "DO_NOT_ACCEPT_PRIVATE_FIELDS" }] })
  }
  expect_failures = [var.public_jwks_json]
}

run "reject_state_bucket_name" {
  command = plan
  variables { oidc_bucket_name = "uit-nt548-g5-llmops-tfstate-2026-a7c9" }
  expect_failures = [var.oidc_bucket_name]
}
