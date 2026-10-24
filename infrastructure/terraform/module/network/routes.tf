# Bảng định tuyến riêng cho subnet của ba EC2.
# AWS tự thêm route local của VPC để các máy giao tiếp bằng private IP.
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${var.name_prefix}-public-rt"
  }
}

# Gửi traffic IPv4 không khớp route cụ thể hơn qua Internet Gateway.
# Route chỉ chọn đường đi; Security Group sẽ kiểm soát traffic được phép.
resource "aws_route" "public_internet" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this.id
}

# Cho subnet sử dụng bảng vừa tạo thay cho main route table mặc định.
resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}
