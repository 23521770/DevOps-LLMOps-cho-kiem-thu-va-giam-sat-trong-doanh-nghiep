variable "aws_region" {
  description = "Region đặt ECR và bucket evidence; trùng region của bucket state bootstrap."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]+$", var.aws_region))
    error_message = "Điền region đúng định dạng, ví dụ ap-southeast-1."
  }
}

variable "aws_account_id" {
  description = "Account được phép apply; provider từ chối credentials của account khác."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id)) && var.aws_account_id != "000000000000"
    error_message = "Điền account ID 12 chữ số đã xác minh; không dùng giá trị toàn số 0."
  }
}

variable "owner" {
  description = "Người/vai trò chịu trách nhiệm role CI, registry và evidence."
  type        = string
  nullable    = false

  validation {
    condition     = length(trimspace(var.owner)) >= 2 && length(var.owner) <= 128
    error_message = "Điền người hoặc vai trò phụ trách, dài 2–128 ký tự."
  }
}

variable "github_repository" {
  description = "Repository duy nhất được assume role, dạng owner/name."
  type        = string
  default     = "23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep"

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Dùng đúng owner/name, không dùng ký tự đại diện."
  }
}

variable "trusted_branch" {
  description = "Chỉ workflow chạy trên nhánh này mới assume được role; PR không có quyền AWS."
  type        = string
  default     = "main"

  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]+$", var.trusted_branch)) && !strcontains(var.trusted_branch, "*")
    error_message = "Tên nhánh cụ thể, không chứa ký tự đại diện."
  }
}

variable "create_github_oidc_provider" {
  description = "false khi account đã có OIDC provider token.actions.githubusercontent.com."
  type        = bool
  default     = true
}

variable "ecr_repository_name" {
  description = "Repository ECR chứa image RAG API."
  type        = string
  default     = "nt548/rag-api"

  validation {
    condition     = can(regex("^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$", var.ecr_repository_name))
    error_message = "Tên ECR repository chỉ gồm chữ thường, số và . _ - /."
  }
}

variable "evidence_bucket_name" {
  description = "Bucket riêng lưu candidate descriptor, scan report, gate decision và promotion record."
  type        = string
  nullable    = false

  validation {
    condition = (
      can(regex("^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", var.evidence_bucket_name)) &&
      !can(regex("^(xn--|sthree-|amzn-s3-demo-)", var.evidence_bucket_name))
    )
    error_message = "Tên bucket 3–63 ký tự chữ thường/số/gạch nối, không dùng tiền tố S3 dành riêng."
  }
}

variable "bedrock_model_arns" {
  description = "Model/inference profile ARN mà evaluator được gọi. Để trống thì role evaluate không có quyền Bedrock."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for arn in var.bedrock_model_arns : can(regex("^arn:aws:bedrock:[a-z0-9-]*:[0-9]*:(foundation-model|inference-profile)/[A-Za-z0-9.:_-]+$", arn))])
    error_message = "Chỉ nhận ARN foundation-model hoặc inference-profile cụ thể, không dùng ký tự đại diện."
  }
}

variable "retained_candidate_images" {
  description = "Số image tag sha-* mới nhất được giữ; image cũ hơn hết hạn để kiểm soát chi phí lưu trữ."
  type        = number
  default     = 20

  validation {
    condition     = var.retained_candidate_images >= 5
    error_message = "Giữ ít nhất 5 candidate để còn đường rollback."
  }
}

variable "retained_production_images" {
  description = "Số image đã promote production (tag release-production-*) được giữ; ưu tiên cao nhất."
  type        = number
  default     = 10

  validation {
    condition     = var.retained_production_images >= 3
    error_message = "Giữ ít nhất 3 release production để còn đường rollback."
  }
}

variable "retained_staging_images" {
  description = "Số image đã promote staging (tag release-staging-*) được giữ; ưu tiên hơn candidate."
  type        = number
  default     = 10

  validation {
    condition     = var.retained_staging_images >= 3
    error_message = "Giữ ít nhất 3 release staging để còn đường rollback."
  }
}
