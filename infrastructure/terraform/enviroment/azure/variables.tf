variable "location" {
  description = "Azure region verified for the student subscription."
  type        = string
  default     = "indiasouthcentral"
}

variable "resource_group_name" {
  description = "Dedicated resource group for the Kubernetes infrastructure."
  type        = string
  default     = "nt548-azure-rg"
}

variable "vm_size" {
  description = "VM size for all three Kubernetes nodes."
  type        = string
  default     = "Standard_B2as_v2"
}

variable "admin_username" {
  description = "Linux SSH username."
  type        = string
  default     = "ubuntu"
}

variable "ssh_public_key" {
  description = "Contents of the OpenSSH RSA public key (.pub), never the private key."
  type        = string

  validation {
    condition     = can(regex("^ssh-rsa [A-Za-z0-9+/=]+", trimspace(var.ssh_public_key)))
    error_message = "Provide the OpenSSH RSA public key beginning with ssh-rsa."
  }
}

variable "admin_ssh_cidr" {
  description = "Trusted administrator public IPv4 address in /32 CIDR notation."
  type        = string

  validation {
    condition     = can(cidrnetmask(var.admin_ssh_cidr)) && endswith(var.admin_ssh_cidr, "/32")
    error_message = "Use the administrator's public IPv4 address with /32, not an open CIDR."
  }
}

variable "os_disk_size_gb" {
  description = "Per-node OS disk size in GiB."
  type        = number
  default     = 32

  validation {
    condition     = var.os_disk_size_gb >= 32 && floor(var.os_disk_size_gb) == var.os_disk_size_gb
    error_message = "Use an integer disk size of at least 32 GiB."
  }
}

variable "image_version" {
  description = "Ubuntu Marketplace image version; pin an exact version for reproducible builds."
  type        = string
  default     = "latest"
}
