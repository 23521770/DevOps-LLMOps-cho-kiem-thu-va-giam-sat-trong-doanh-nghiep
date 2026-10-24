variable "name_prefix" {
  description = "Tiền tố đặt tên tài nguyên mạng của đồ án."
  type        = string
  nullable    = false
}

variable "vpc_cidr" {
  description = "Dải địa chỉ IPv4 dành cho VPC."
  type        = string
  nullable    = false
}

variable "availability_zone" {
  description = "Availability Zone đặt subnet và ba EC2 của cụm."
  type        = string
  nullable    = false
}

variable "public_subnet_cidr" {
  description = "Dải địa chỉ IPv4 của subnet dành cho ba EC2."
  type        = string
  nullable    = false
}

variable "admin_ipv4_cidrs" {
  description = "Các IPv4 CIDR quản trị được phép SSH và gọi Kubernetes API; ưu tiên /32 cho từng máy."
  type        = set(string)
  nullable    = false

  validation {
    condition = length(var.admin_ipv4_cidrs) > 0 && alltrue([
      for cidr in var.admin_ipv4_cidrs :
      can(cidrnetmask(cidr)) &&
      try(tonumber(split("/", cidr)[1]) >= 24, false) &&
      try(cidrhost(cidr, 0) == split("/", cidr)[0], false)
    ])
    error_message = "Cần ít nhất một IPv4 CIDR quản trị chuẩn từ /24 đến /32; ưu tiên public IP/32, không dùng 0.0.0.0/0."
  }
}
