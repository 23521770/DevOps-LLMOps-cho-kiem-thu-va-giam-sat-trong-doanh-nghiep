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
