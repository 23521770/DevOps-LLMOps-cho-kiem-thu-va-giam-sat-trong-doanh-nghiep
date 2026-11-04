output "network" {
  description = "Thông tin mạng và danh sách SG bàn giao cho phần tạo ba EC2."
  value = {
    vpc_id           = module.network.vpc_id
    public_subnet_id = module.network.public_subnet_id
    control_plane_security_group_ids = [
      module.network.node_security_group_id,
      module.network.control_plane_security_group_id,
    ]
    worker_security_group_ids = [module.network.node_security_group_id]
  }
}

output "nodes" {
  description = "Ba EC2 để SSH và bàn giao cho bước bootstrap Kubernetes."
  value       = module.compute.nodes
}

output "worker_ecr_pull" {
  description = "Instance profile chỉ pull ECR của hai worker cho playbook 69; null khi chưa bật."
  value       = module.compute.worker_ecr_pull
}

output "rag_ecr_repository_url" {
  description = "URL ECR dùng chung cho image RAG; GitOps chọn image theo digest."
  value       = aws_ecr_repository.rag_api.repository_url
}
