output "resource_group_name" {
  description = "Resource group name."
  value       = azurerm_resource_group.this.name
}

output "nodes" {
  description = "Node names, roles, and addresses for subsequent Ansible configuration."
  value = {
    for name, ip in local.nodes : name => {
      vm_name    = azurerm_linux_virtual_machine.node[name].name
      role       = name == "control-plane" ? "control-plane" : "worker"
      private_ip = ip
      public_ip  = azurerm_public_ip.node[name].ip_address
      ssh_user   = var.admin_username
    }
  }
}
