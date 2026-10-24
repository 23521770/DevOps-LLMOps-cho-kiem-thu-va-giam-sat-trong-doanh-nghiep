# Plan với AWS provider giả lập: không tạo tài nguyên, không cần credentials.
mock_provider "aws" {
  override_during = plan

  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:ap-southeast-1:123456789012:repository/nt548/rag-api"
      repository_url = "123456789012.dkr.ecr.ap-southeast-1.amazonaws.com/nt548/rag-api"
    }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { id = "nt548-test-evidence", arn = "arn:aws:s3:::nt548-test-evidence" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/test", id = "test" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
}

variables {
  aws_region           = "ap-southeast-1"
  aws_account_id       = "123456789012"
  owner                = "test-owner"
  evidence_bucket_name = "nt548-test-evidence"
}

run "trust_only_main_branch_of_this_repository" {
  command = plan

  assert {
    condition = (
      jsondecode(aws_iam_role.publish.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"]
      == "repo:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep:ref:refs/heads/main"
    )
    error_message = "Role chỉ được tin workflow trên main của đúng repository."
  }

  assert {
    condition = (
      jsondecode(aws_iam_role.evaluate.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"]
      == "sts.amazonaws.com"
    )
    error_message = "Audience phải là sts.amazonaws.com."
  }
}

run "registry_is_immutable_and_scanned" {
  command = plan

  assert {
    condition     = aws_ecr_repository.rag_api.image_tag_mutability == "IMMUTABLE" && aws_ecr_repository.rag_api.image_scanning_configuration[0].scan_on_push
    error_message = "ECR phải dùng tag bất biến và scan khi push."
  }
}

run "promoted_images_outrank_candidates_in_ecr_lifecycle" {
  command = plan

  assert {
    condition = jsonencode({
      for rule in jsondecode(aws_ecr_lifecycle_policy.rag_api.policy).rules :
      tostring(rule.rulePriority) => rule.selection.tagPrefixList[0] if rule.selection.tagStatus == "tagged"
    }) == jsonencode({ "1" = "release-production-", "2" = "release-staging-", "3" = "sha-" })
    error_message = "Image production phải được giữ trước staging, staging trước candidate."
  }
}

run "publish_cannot_write_gate_decisions_and_evaluate_cannot_push" {
  command = plan

  # Mọi statement có quyền ghi S3 (kể cả wildcard) chỉ được trỏ vào candidates/ hoặc promotions/.
  assert {
    condition = alltrue(flatten([
      for statement in jsondecode(aws_iam_role_policy.publish.policy).Statement : [
        for resource in flatten([statement.Resource]) :
        startswith(resource, "arn:aws:s3:::nt548-test-evidence/candidates/") || startswith(resource, "arn:aws:s3:::nt548-test-evidence/promotions/")
      ] if anytrue([for action in flatten([statement.Action]) : action == "*" || action == "s3:*" || startswith(action, "s3:Put")])
    ]))
    error_message = "Role publish chỉ được ghi candidates/ và promotions/, không ghi evaluations/ hay toàn bucket."
  }

  assert {
    condition = alltrue([
      for statement in jsondecode(aws_iam_role_policy.evaluate.policy).Statement :
      !contains(flatten([statement.Action]), "ecr:PutImage")
    ])
    error_message = "Role evaluate không được push hoặc gắn tag image."
  }

  assert {
    condition = alltrue([
      for statement in jsondecode(aws_iam_role_policy.evaluate.policy).Statement :
      !startswith(statement.Sid, "InvokeApprovedModels")
    ])
    error_message = "Chưa khai báo model thì role evaluate không có quyền Bedrock."
  }
}

run "bedrock_access_is_limited_to_listed_models" {
  command = plan

  variables {
    bedrock_model_arns = ["arn:aws:bedrock:ap-southeast-1::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0"]
  }

  assert {
    condition = anytrue([
      for statement in jsondecode(aws_iam_role_policy.evaluate.policy).Statement :
      statement.Sid == "InvokeApprovedModels" && jsonencode(statement.Resource) == jsonencode(var.bedrock_model_arns)
    ])
    error_message = "Quyền Bedrock chỉ được cấp cho đúng danh sách model."
  }
}

run "reuse_existing_oidc_provider" {
  command = plan

  variables {
    create_github_oidc_provider = false
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "Không tạo provider thứ hai khi account đã có."
  }
}

run "reject_placeholder_account" {
  command = plan
  variables {
    aws_account_id = "000000000000"
  }
  expect_failures = [var.aws_account_id]
}

run "reject_wildcard_repository" {
  command = plan
  variables {
    github_repository = "23521770/*"
  }
  expect_failures = [var.github_repository]
}

run "reject_wildcard_model" {
  command = plan
  variables {
    bedrock_model_arns = ["arn:aws:bedrock:*:*:foundation-model/*"]
  }
  expect_failures = [var.bedrock_model_arns]
}
