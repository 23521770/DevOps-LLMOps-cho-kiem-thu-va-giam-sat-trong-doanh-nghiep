# Gắn SG này cho cả ba node; dùng private IP để giao tiếp nội bộ.
resource "aws_security_group" "nodes" {
  name        = "${var.name_prefix}-nodes"
  description = "Lab cluster nodes - private traffic and admin SSH"
  vpc_id      = aws_vpc.this.id

  tags = {
    Name = "${var.name_prefix}-nodes"
  }
}

# Chỉ gắn thêm SG này cho control plane để nhận API từ máy quản trị.
resource "aws_security_group" "control_plane" {
  name        = "${var.name_prefix}-control-plane"
  description = "Control plane - Kubernetes API from approved admin CIDRs"
  vpc_id      = aws_vpc.this.id

  tags = {
    Name = "${var.name_prefix}-control-plane"
  }
}

# Baseline lab: các node cùng SG tin cậy nhau qua private IP.
# Khi chốt CNI/runtime, thu gọn thành các port/protocol thực sự cần dùng.
resource "aws_vpc_security_group_ingress_rule" "nodes_internal" {
  security_group_id            = aws_security_group.nodes.id
  referenced_security_group_id = aws_security_group.nodes.id
  ip_protocol                  = "-1"
  description                  = "Private node-to-node traffic - lab baseline"
}

# Cho node tải package/image và gọi các API ngoài; inbound quản trị nằm ở rule riêng.
resource "aws_vpc_security_group_egress_rule" "nodes_ipv4" {
  security_group_id = aws_security_group.nodes.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
  description       = "Node IPv4 outbound traffic - lab baseline"
}

# Mỗi CIDR tạo một rule SSH riêng; địa chỉ CIDR là khóa ổn định trong state.
resource "aws_vpc_security_group_ingress_rule" "admin_ssh" {
  for_each = var.admin_ipv4_cidrs

  security_group_id = aws_security_group.nodes.id
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  description       = "SSH from approved admin CIDR"
}

# Kubernetes API chỉ nhận từ các CIDR quản trị đã khai báo.
resource "aws_vpc_security_group_ingress_rule" "admin_kubernetes_api" {
  for_each = var.admin_ipv4_cidrs

  security_group_id = aws_security_group.control_plane.id
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 6443
  to_port           = 6443
  description       = "Kubernetes API from approved admin CIDR"
}
