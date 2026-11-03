# Truyền cấu hình mạng dùng chung vào module network.
module "network" {
  source = "../../module/network"

  name_prefix        = "nt548-g5"
  vpc_cidr           = "10.50.0.0/16"
  availability_zone  = "ap-southeast-1a"
  public_subnet_cidr = "10.50.0.0/24"
  admin_ipv4_cidrs   = var.admin_ipv4_cidrs
}

# Tạo ba máy Ubuntu trên network hiện có; cài Kubernetes ở bước bootstrap sau.
module "compute" {
  source = "../../module/compute"

  name_prefix                     = "nt548-g5"
  subnet_id                       = module.network.public_subnet_id
  node_security_group_id          = module.network.node_security_group_id
  control_plane_security_group_id = module.network.control_plane_security_group_id

  # Đã đối chiếu AWS ngày 21/10/2026 tại ap-southeast-1.
  instance_type   = "m7i-flex.large"
  ubuntu_ami_id   = "ami-0080f2c6aa4e378b7"
  root_volume_gib = 30

  # Chỉ đọc file .pub trên máy người chạy; không đọc hoặc tạo private key.
  ssh_public_key = file(pathexpand(var.ssh_public_key_path))

  # Mặc định không đổi gì; bật enable_worker_ecr_pull trong terraform.tfvars local sau khi review.
  worker_ecr_pull_repository_arn = var.enable_worker_ecr_pull ? "arn:aws:ecr:${var.aws_region}:${var.aws_account_id}:repository/${var.ecr_pull_repository_name}" : null
}
