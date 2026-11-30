variable "aws_region" {
  type    = string
  default = "ap-southeast-1"
}

variable "aws_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "AWS account ID phải gồm 12 chữ số."
  }
}

variable "owner" {
  type = string
}

variable "enable_ecr_push" {
  description = "Cấp quyền push repository ECR dùng chung cho CI agent; chỉ bật sau review ranh giới job."
  type        = bool
  default     = false
}

variable "shared_state_bucket" {
  description = "Bucket state đã tạo ở bootstrap; chỉ đọc state shared."
  type        = string
}

variable "shared_state_key" {
  type    = string
  default = "nt548/shared/infrastructure.tfstate"
}

variable "admin_ipv4_cidrs" {
  description = "Public IPv4 /32 của từng máy quản trị được SSH đến CI agent."
  type        = set(string)
  validation {
    # Chặn /0, subnet rộng và IPv6; mỗi entry chỉ đại diện một public IPv4.
    condition = length(var.admin_ipv4_cidrs) > 0 && alltrue([
      for cidr in var.admin_ipv4_cidrs : can(regex("^[0-9.]+/32$", cidr)) && can(cidrhost(cidr, 0))
    ])
    error_message = "Cần ít nhất một public IPv4 /32 hợp lệ; không mở SSH cho cả subnet."
  }
}

variable "ssh_key_name" {
  description = "Tên AWS key pair đã có; Terraform không đọc private key."
  type        = string
  default     = "nt548-g5-k8s-2026"
}

variable "ubuntu_ami_id" {
  description = "Ubuntu 24.04 amd64 AMI đã review cho region."
  type        = string
  default     = "ami-0080f2c6aa4e378b7"
}

variable "instance_type" {
  type    = string
  default = "c7i-flex.large"
  validation {
    condition     = var.instance_type == "c7i-flex.large"
    error_message = "Pilot CI chỉ cho phép c7i-flex.large (2 vCPU, 4 GiB)."
  }
}
