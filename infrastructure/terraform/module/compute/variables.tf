variable "name_prefix" {
  description = "Tiền tố tên để nhận diện tài nguyên của nhóm."
  type        = string
  nullable    = false
}

variable "subnet_id" {
  description = "Public subnet đã có routing Internet; cả ba máy cùng đặt tại đây."
  type        = string
  nullable    = false
}

variable "node_security_group_id" {
  description = "SG chung cho SSH, giao tiếp nội bộ và outbound của ba node."
  type        = string
  nullable    = false
}

variable "control_plane_security_group_id" {
  description = "SG Kubernetes API, chỉ gắn thêm cho control plane."
  type        = string
  nullable    = false
}

variable "ubuntu_ami_id" {
  description = "AMI Ubuntu 24.04 amd64 đã kiểm tra tại region triển khai; không tự đổi sang bản mới nhất."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^ami-[0-9a-f]{17}$", var.ubuntu_ami_id))
    error_message = "AMI ID phải có dạng ami- và 17 ký tự hexadecimal."
  }
}

variable "instance_type" {
  description = "Loại máy đã đối chiếu Free plan, kiến trúc x86_64, quota và ngân sách."
  type        = string
  nullable    = false
}

variable "root_volume_gib" {
  description = "Dung lượng ổ hệ điều hành gp3 cho mỗi node, tính bằng GiB."
  type        = number
  nullable    = false

  validation {
    condition     = var.root_volume_gib >= 30 && floor(var.root_volume_gib) == var.root_volume_gib
    error_message = "Baseline lab cần ổ root ít nhất 30 GiB và dung lượng là số nguyên."
  }
}

variable "worker_ecr_pull_repository_arn" {
  description = "ARN một repository ECR mà kubelet trên worker được pull image; null giữ worker không có IAM role."
  type        = string
  default     = null

  validation {
    condition = var.worker_ecr_pull_repository_arn == null || can(regex(
      "^arn:aws:ecr:[a-z]{2}(-[a-z]+)+-[0-9]:[0-9]{12}:repository/[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$",
      var.worker_ecr_pull_repository_arn,
    ))
    error_message = "Chỉ nhận ARN của đúng một repository ECR, không wildcard."
  }
}

variable "ssh_public_key" {
  description = "Nội dung public key OpenSSH; tuyệt đối không truyền private key vào Terraform."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^(ssh-ed25519|ssh-rsa) [A-Za-z0-9+/]+={0,2}( [^\r\n]*)?$", trimspace(var.ssh_public_key)))
    error_message = "Chỉ truyền public key OpenSSH một dòng bắt đầu bằng ssh-ed25519 hoặc ssh-rsa."
  }
}
