# Plan với AWS provider giả lập: không gọi AWS, không cần credentials, backend hay state.
# Chạy: terraform init -backend=false && terraform test (trong enviroment/shared).
mock_provider "aws" {
  override_during = plan
}

variables {
  aws_account_id      = "123456789012"
  owner               = "terraform-test"
  admin_ipv4_cidrs    = ["203.0.113.10/32"]
  ssh_public_key_path = "tests/fixtures/terraform-test-only.pub"
}

run "default_plan_adds_no_identity" {
  command = plan

  assert {
    condition     = output.worker_ecr_pull == null
    error_message = "Mặc định không được tạo IAM role hay gắn instance profile cho node."
  }
}

run "only_workers_get_pull_only_identity" {
  command = plan

  variables {
    enable_worker_ecr_pull = true
  }

  assert {
    condition     = jsonencode(output.worker_ecr_pull.attached_nodes) == jsonencode(["worker-1", "worker-2"])
    error_message = "Chỉ hai worker được gắn instance profile; control plane không nhận quyền ECR."
  }

  assert {
    condition     = output.worker_ecr_pull.instance_profile_name == "nt548-g5-worker-ecr-pull"
    error_message = "Tên instance profile phải khớp ecr_pull_instance_profile của playbook 69."
  }

  # So toàn bộ statement: không có quyền push/tag/xóa, không wildcard cho hành động theo repository.
  assert {
    condition = jsonencode(output.worker_ecr_pull.policy.Statement) == jsonencode([
      {
        Sid      = "EcrRegistryLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid      = "PullOneRepository"
        Effect   = "Allow"
        Action   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Resource = "arn:aws:ecr:ap-southeast-1:123456789012:repository/nt548-g5-rag-api"
      },
    ])
    error_message = "Policy chỉ được đăng nhập ECR và pull đúng repository nt548-g5-rag-api."
  }
}

run "reject_wildcard_repository" {
  command = plan

  variables {
    enable_worker_ecr_pull   = true
    ecr_pull_repository_name = "*"
  }

  expect_failures = [var.ecr_pull_repository_name]
}
