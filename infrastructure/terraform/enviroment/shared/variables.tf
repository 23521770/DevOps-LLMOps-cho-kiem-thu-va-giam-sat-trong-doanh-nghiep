variable "aws_region" {
  description = "Region triển khai hạ tầng dùng chung."
  type        = string
  default     = "ap-southeast-1"
  nullable    = false
}

variable "aws_account_id" {
  description = "Account AWS được phép triển khai hạ tầng."
  type        = string
  nullable    = false

  validation {
    condition = (
      can(regex("^[0-9]{12}$", var.aws_account_id)) &&
      var.aws_account_id != "000000000000"
    )
    error_message = "Account ID phải gồm 12 chữ số hợp lệ."
  }
}

variable "owner" {
  description = "Người hoặc vai trò chịu trách nhiệm hạ tầng."
  type        = string
  nullable    = false
}

variable "admin_ipv4_cidrs" {
  description = "Public IPv4 CIDR của máy/mạng quản trị; điền trong terraform.tfvars, ưu tiên /32."
  type        = set(string)
  nullable    = false
}

variable "enable_worker_ecr_pull" {
  description = "Gắn instance profile chỉ pull ECR cho hai worker; giữ false tới khi review Plan."
  type        = bool
  default     = false
  nullable    = false
}

variable "ecr_pull_repository_name" {
  description = "Repository ECR đã có mà kubelet trên worker được pull image."
  type        = string
  default     = "nt548-g5-rag-api"
  nullable    = false

  validation {
    condition     = can(regex("^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$", var.ecr_pull_repository_name))
    error_message = "Tên repository ECR không hợp lệ hoặc chứa wildcard."
  }
}

variable "ssh_public_key_path" {
  description = "Đường dẫn public key mới ngoài repo; có thể đổi trong terraform.tfvars local."
  type        = string
  default     = "~/.ssh/nt548-g5-k8s-2026.pub"
  nullable    = false

  validation {
    condition     = endswith(var.ssh_public_key_path, ".pub")
    error_message = "Đường dẫn phải trỏ tới file public key .pub, không phải private key."
  }
}
