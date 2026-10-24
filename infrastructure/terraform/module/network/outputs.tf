output "vpc_id" {
  description = "ID VPC dùng chung để các module khác tham chiếu."
  value       = aws_vpc.this.id
}

output "public_subnet_id" {
  description = "ID subnet; module tạo EC2 sẽ đợi routing hoàn tất khi tham chiếu output này."
  value       = aws_subnet.public.id

  depends_on = [
    aws_route.public_internet,
    aws_route_table_association.public,
  ]
}

output "node_security_group_id" {
  description = "SG chung cho cả ba node, bao gồm rule nội bộ, outbound và SSH quản trị."
  value       = aws_security_group.nodes.id

  depends_on = [
    aws_vpc_security_group_ingress_rule.nodes_internal,
    aws_vpc_security_group_egress_rule.nodes_ipv4,
    aws_vpc_security_group_ingress_rule.admin_ssh,
  ]
}

output "control_plane_security_group_id" {
  description = "SG gắn thêm cho control plane để nhận Kubernetes API từ máy quản trị."
  value       = aws_security_group.control_plane.id

  depends_on = [aws_vpc_security_group_ingress_rule.admin_kubernetes_api]
}
