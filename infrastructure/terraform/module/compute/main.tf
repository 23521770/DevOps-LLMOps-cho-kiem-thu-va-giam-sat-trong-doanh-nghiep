# Ba khóa cố định giúp địa chỉ resource ổn định khi chỉnh cấu hình.
locals {
  nodes = {
    control-plane = "control-plane"
    worker-1      = "worker"
    worker-2      = "worker"
  }
}

# Đọc đúng AMI đã chốt, kiểm tra nguồn Canonical và kiến trúc tương thích.
data "aws_ami" "ubuntu" {
  owners = ["099720109477"]

  filter {
    name   = "image-id"
    values = [var.ubuntu_ami_id]
  }

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }

  filter {
    name   = "architecture"
    values = ["x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }

  filter {
    name   = "root-device-type"
    values = ["ebs"]
  }

  filter {
    name   = "state"
    values = ["available"]
  }

  filter {
    name   = "free-tier-eligible"
    values = ["true"]
  }
}

# AWS nhận public key; private key do người vận hành giữ ngoài repo và state.
resource "aws_key_pair" "admin" {
  key_name   = "${var.name_prefix}-k8s-2026"
  public_key = trimspace(var.ssh_public_key)

  tags = {
    Name = "${var.name_prefix}-k8s-2026"
  }
}

resource "aws_instance" "nodes" {
  for_each = local.nodes

  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  associate_public_ip_address = true
  key_name                    = aws_key_pair.admin.key_name

  # Control plane nhận SG chung và SG API; worker chỉ nhận SG chung.
  vpc_security_group_ids = each.value == "control-plane" ? [
    var.node_security_group_id,
    var.control_plane_security_group_id,
  ] : [var.node_security_group_id]

  # Profile chỉ pull ECR cho các node trong worker-ecr-pull.tf; gắn/gỡ là cập nhật tại chỗ, không thay máy.
  # Dùng "" thay null: thuộc tính Optional+Computed nên null giữ profile cũ, còn "" mới tháo profile khi tắt.
  iam_instance_profile = contains(local.worker_ecr_pull_nodes, each.key) ? aws_iam_instance_profile.worker_ecr_pull[0].name : ""

  # Shutdown trong Ubuntu dừng máy; lịch 4 giờ/ngày vẫn cần người vận hành thực hiện.
  instance_initiated_shutdown_behavior = "stop"
  monitoring                           = false

  # IMDSv2 yêu cầu token; hop limit 1 giảm đường truy cập metadata qua mạng container.
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  # Ổ root giữ lại khi stop, nhưng xóa theo máy khi terminate/thay thế.
  # Không chỉ định KMS key: AWS dùng khóa EBS mặc định của account/region.
  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gib
    encrypted             = true
    delete_on_termination = true
  }

  tags = {
    Name = "${var.name_prefix}-${each.key}"
    Node = each.key
    Role = each.value
  }

  volume_tags = {
    Name = "${var.name_prefix}-${each.key}-root"
    Node = each.key
    Role = each.value
  }
}
