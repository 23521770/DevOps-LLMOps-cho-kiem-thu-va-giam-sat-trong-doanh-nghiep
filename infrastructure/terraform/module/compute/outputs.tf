output "nodes" {
  description = "ID, vai trò và địa chỉ ba máy; public IPv4 có thể đổi sau stop/start."
  value = {
    for name, instance in aws_instance.nodes : name => {
      instance_id = instance.id
      role        = local.nodes[name]
      private_ip  = instance.private_ip
      public_ip   = instance.public_ip
      ssh_user    = "ubuntu"
    }
  }
}

output "worker_ecr_pull" {
  description = "Instance profile chỉ pull ECR đã gắn cho hai worker; null khi chưa bật."
  value = local.worker_ecr_pull_enabled ? {
    role_arn              = aws_iam_role.worker_ecr_pull[0].arn
    instance_profile_name = aws_iam_instance_profile.worker_ecr_pull[0].name
    attached_nodes        = sort(local.worker_ecr_pull_nodes)
    policy                = jsondecode(aws_iam_role_policy.worker_ecr_pull[0].policy)
  } : null
}
