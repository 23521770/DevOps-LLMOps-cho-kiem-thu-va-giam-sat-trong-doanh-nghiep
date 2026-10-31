# Danh tính tạm để kubelet trên hai worker kéo image private từ đúng một repository ECR.
# ecr-credential-provider lấy credentials xoay vòng của instance profile qua IMDSv2 rồi đổi
# lấy ECR token 12 giờ; không có access key dài hạn trên node, trong Secret hay trong state.
locals {
  worker_ecr_pull_enabled = var.worker_ecr_pull_repository_arn != null
  # Chỉ worker chạy workload ứng dụng; control plane giữ taint NoSchedule nên không nhận quyền ECR.
  worker_ecr_pull_nodes = toset([
    for name, role in local.nodes : name if role == "worker" && local.worker_ecr_pull_enabled
  ])
}

resource "aws_iam_role" "worker_ecr_pull" {
  count = local.worker_ecr_pull_enabled ? 1 : 0

  name        = "${var.name_prefix}-worker-ecr-pull"
  description = "Kubelet on Kubernetes workers pulls images from one ECR repository"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "worker_ecr_pull" {
  count = local.worker_ecr_pull_enabled ? 1 : 0

  name = "pull-one-ecr-repository"
  role = aws_iam_role.worker_ecr_pull[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # API đăng nhập ECR không giới hạn được theo repository; token chỉ dùng được cho quyền bên dưới.
        Sid      = "EcrRegistryLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        # Chỉ đọc manifest và layer; không có quyền push, tag, xóa hay đọc repository khác.
        Sid      = "PullOneRepository"
        Effect   = "Allow"
        Action   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Resource = var.worker_ecr_pull_repository_arn
      },
    ]
  })
}

resource "aws_iam_instance_profile" "worker_ecr_pull" {
  count = local.worker_ecr_pull_enabled ? 1 : 0

  name = "${var.name_prefix}-worker-ecr-pull"
  role = aws_iam_role.worker_ecr_pull[0].name
}
