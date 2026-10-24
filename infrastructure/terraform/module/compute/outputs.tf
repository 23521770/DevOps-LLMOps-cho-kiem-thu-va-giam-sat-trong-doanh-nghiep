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
