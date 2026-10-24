# Subnet dành cho ba EC2 của cụm Kubernetes.
resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.this.id
  cidr_block        = var.public_subnet_cidr
  availability_zone = var.availability_zone

  # Tự cấp public IPv4 khi khởi chạy EC2 trong subnet.
  map_public_ip_on_launch = true

  tags = {
    Name = "${var.name_prefix}-public-a"
  }
}