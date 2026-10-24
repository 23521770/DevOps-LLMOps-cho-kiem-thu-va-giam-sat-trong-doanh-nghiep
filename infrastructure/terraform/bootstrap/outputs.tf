output "state_bucket_name" {
  description = "Tên bucket riêng lưu Terraform state; dữ liệu ứng dụng dùng nơi lưu và quyền riêng."
  value       = aws_s3_bucket.state.id
}

output "state_bucket_arn" {
  description = "ARN của bucket để đối chiếu và cấu hình IAM policy đã được review."
  value       = aws_s3_bucket.state.arn
}

output "state_keys" {
  description = "Các key state tách biệt; mỗi key có lock riêng để kiểm soát thao tác ghi đồng thời."
  value       = local.state_keys
}

output "backend_access_policies" {
  description = "JSON policy để review theo từng client dùng state; output này chưa cấp hoặc gắn quyền IAM."
  value       = local.backend_access_policies
}
