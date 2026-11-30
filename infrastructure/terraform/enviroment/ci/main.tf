# Root CI có state riêng; foundation shared chỉ được đọc, không quản lý lại.
data "terraform_remote_state" "shared" {
  backend = "s3"
  config = {
    bucket              = var.shared_state_bucket
    key                 = var.shared_state_key
    region              = var.aws_region
    allowed_account_ids = [var.aws_account_id]
  }
}

locals {
  network = data.terraform_remote_state.shared.outputs.network
}

data "aws_ami" "ubuntu" {
  owners = ["099720109477"]
  filter {
    name   = "image-id"
    values = [var.ubuntu_ami_id]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "state"
    values = ["available"]
  }
}

data "aws_key_pair" "admin" {
  key_name = var.ssh_key_name
}

# Hỏi EC2 API ngay trong Plan; Free account từ chối type không eligible khi Apply.
data "aws_ec2_instance_type" "agent" {
  instance_type = var.instance_type
}

resource "aws_security_group" "agent" {
  name        = "nt548-g5-ci-agent"
  description = "CI agent; admin SSH only, Jenkins WebSocket outbound"
  vpc_id      = local.network.vpc_id
  tags        = { Name = "nt548-g5-ci-agent" }
}

resource "aws_vpc_security_group_ingress_rule" "admin_ssh" {
  for_each          = var.admin_ipv4_cidrs
  security_group_id = aws_security_group.agent.id
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  description       = "SSH from approved admin CIDR"
}

resource "aws_vpc_security_group_egress_rule" "agent_ipv4" {
  security_group_id = aws_security_group.agent.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
  description       = "Package and source downloads; no IAM role on pilot"
}

# Jenkins WebSocket qua HTTPS NodePort, chỉ nhận từ SG của CI agent.
# Rule này thuộc CI state dù gắn trên SG của cluster; không mở cho Internet.
resource "aws_vpc_security_group_ingress_rule" "jenkins_private" {
  security_group_id            = local.network.worker_security_group_ids[0]
  referenced_security_group_id = aws_security_group.agent.id
  ip_protocol                  = "tcp"
  from_port                    = 32080
  to_port                      = 32080
  description                  = "Jenkins HTTPS NodePort from CI agent only"
}

resource "aws_instance" "agent" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.instance_type
  subnet_id                   = local.network.public_subnet_id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.agent.id]
  key_name                    = data.aws_key_pair.admin.key_name

  # Quyền push là lựa chọn tường minh; mặc định không cấp cho agent.
  iam_instance_profile                 = var.enable_ecr_push ? aws_iam_instance_profile.ecr_push[0].name : null
  instance_initiated_shutdown_behavior = "stop"
  monitoring                           = false
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 40
    encrypted             = true
    delete_on_termination = true
  }
  tags = {
    Name = "nt548-g5-ci-agent"
    Role = "ci-agent"
  }
  volume_tags = {
    Name = "nt548-g5-ci-agent-root"
    Role = "ci-agent"
  }

  lifecycle {
    precondition {
      condition = (
        data.aws_ec2_instance_type.agent.free_tier_eligible &&
        data.aws_ec2_instance_type.agent.default_vcpus == 2 &&
        data.aws_ec2_instance_type.agent.memory_size == 4096 &&
        contains(data.aws_ec2_instance_type.agent.supported_architectures, "x86_64")
      )
      error_message = "CI agent cần type Free Tier eligible, 2 vCPU, 4096 MiB và x86_64 trong region đã chọn."
    }
  }
}
