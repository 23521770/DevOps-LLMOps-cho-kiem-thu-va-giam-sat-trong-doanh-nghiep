# Dùng bucket state đã bootstrap, với key riêng nt548/ci-delivery/terraform.tfstate (xem backend.hcl.example).
# Vòng đời tách khỏi foundation EC2: teardown lab không xóa ECR, role CI và evidence.
terraform {
  backend "s3" {}
}
