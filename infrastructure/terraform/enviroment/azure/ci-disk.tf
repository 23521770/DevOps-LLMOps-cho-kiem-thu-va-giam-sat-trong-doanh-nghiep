# The CI disk already exists. Enable only after reviewing/importing existing IDs.
# A plan proposing create, replace or destroy must not be applied to the live cluster.
variable "manage_existing_ci_disk" {
  description = "Opt-in management of the existing 64 GiB worker-2 CI disk and attachment, after import."
  type        = bool
  default     = false
}

resource "azurerm_managed_disk" "ci_data" {
  count                = var.manage_existing_ci_disk ? 1 : 0
  name                 = "nt548-worker-2-ci-data"
  location             = azurerm_resource_group.this.location
  resource_group_name  = azurerm_resource_group.this.name
  storage_account_type = "StandardSSD_LRS"
  create_option        = "Empty"
  disk_size_gb         = 64

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_virtual_machine_data_disk_attachment" "ci_data" {
  count              = var.manage_existing_ci_disk ? 1 : 0
  managed_disk_id    = azurerm_managed_disk.ci_data[0].id
  virtual_machine_id = azurerm_linux_virtual_machine.node["worker-2"].id
  lun                = 0
  caching            = "None"

  lifecycle {
    prevent_destroy = true
  }
}
