# Khai báo VPC dùng chung cho hạ tầng của đồ án.
resource "aws_vpc" "this" {
  cidr_block = var.vpc_cidr

  # Bật hỗ trợ DNS và DNS hostname trong VPC.
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.name_prefix}-vpc"
  }
}