# Mọi ca kiểm tra chạy plan với AWS provider giả lập, không tạo tài nguyên và không cần thông tin xác thực thật.
mock_provider "aws" {
  override_during = plan

  mock_resource "aws_s3_bucket" {
    defaults = {
      id  = "nt548-test-state"
      arn = "arn:aws:s3:::nt548-test-state"
    }
  }
}

# Các giá trị dưới đây chỉ phục vụ test, không phải account hoặc region triển khai đã chốt.
variables {
  aws_region        = "ap-southeast-1"
  aws_account_id    = "123456789012"
  state_bucket_name = "nt548-test-state"
  owner             = "test-owner"
}

run "reject_placeholder_account" {
  command = plan

  variables {
    aws_account_id = "000000000000"
  }

  expect_failures = [var.aws_account_id]
}

run "reject_invalid_bucket_name" {
  command = plan

  variables {
    state_bucket_name = "Invalid_Bucket_Name"
  }

  expect_failures = [var.state_bucket_name]
}

run "reject_reserved_bucket_prefix" {
  command = plan

  variables {
    state_bucket_name = "amzn-s3-demo-state"
  }

  expect_failures = [var.state_bucket_name]
}

run "require_accountable_owner" {
  command = plan

  variables {
    owner = " "
  }

  expect_failures = [var.owner]
}

run "reject_region_placeholder" {
  command = plan

  variables {
    aws_region = "REPLACE_WITH_REGION"
  }

  expect_failures = [var.aws_region]
}

# Kiểm tra ranh giới quyền: client chỉ ghi state của mình, chỉ được xóa lock, không được xóa state.
run "isolate_backend_clients_and_delete_only_locks" {
  command = plan

  assert {
    condition = alltrue([
      for name, key in output.state_keys :
      jsondecode(output.backend_access_policies[name]).Statement[1].Resource == "arn:aws:s3:::nt548-test-state/${key}" &&
      toset(jsondecode(output.backend_access_policies[name]).Statement[1].Action) == toset(["s3:GetObject", "s3:PutObject"]) &&
      jsondecode(output.backend_access_policies[name]).Statement[2].Resource == "arn:aws:s3:::nt548-test-state/${key}.tflock" &&
      toset(jsondecode(output.backend_access_policies[name]).Statement[2].Action) == toset(["s3:GetObject", "s3:PutObject", "s3:DeleteObject"])
    ])
    error_message = "Client chỉ được truy cập state/lock tương ứng; không được cấp DeleteObject trên object state."
  }

  assert {
    condition = alltrue([
      for policy in values(output.backend_access_policies) :
      length(jsondecode(policy).Statement) == 3 &&
      alltrue([for statement in jsondecode(policy).Statement : statement.Effect == "Allow" && !strcontains(statement.Resource, "*")])
    ])
    error_message = "Cần review trước khi thêm IAM statement hoặc mở rộng quyền bằng resource chứa ký tự đại diện."
  }

  assert {
    condition     = output.state_keys.bootstrap != output.state_keys.shared
    error_message = "Bootstrap và nền hạ tầng dùng chung phải có key riêng để không ghi đè state của nhau."
  }
}
