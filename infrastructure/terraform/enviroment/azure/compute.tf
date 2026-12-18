locals {
  nodes = {
    "control-plane" = "10.0.1.10"
    "worker-1"      = "10.0.1.11"
    "worker-2"      = "10.0.1.12"
  }
}

resource "azurerm_public_ip" "node" {
  for_each = local.nodes

  name                = "nt548-${each.key}-pip"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_network_interface" "node" {
  for_each = local.nodes

  name                = "nt548-${each.key}-nic"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.k8s.id
    private_ip_address_allocation = "Static"
    private_ip_address            = each.value
    public_ip_address_id          = azurerm_public_ip.node[each.key].id
  }

  depends_on = [azurerm_subnet_network_security_group_association.k8s]
}

resource "azurerm_linux_virtual_machine" "node" {
  for_each = local.nodes

  name                            = "nt548-${each.key}"
  computer_name                   = each.key
  location                        = azurerm_resource_group.this.location
  resource_group_name             = azurerm_resource_group.this.name
  size                            = var.vm_size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.node[each.key].id]
  tags                            = merge(local.tags, { role = each.key == "control-plane" ? "control-plane" : "worker" })

  admin_ssh_key {
    username   = var.admin_username
    public_key = trimspace(var.ssh_public_key)
  }

  os_disk {
    name                 = "nt548-${each.key}-os"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = var.os_disk_size_gb
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = var.image_version
  }
}
