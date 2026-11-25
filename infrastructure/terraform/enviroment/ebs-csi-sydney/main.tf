locals {
  volume_arn = "arn:aws:ec2:ap-southeast-2:685623625363:volume/*"
  worker_arns = [
    "arn:aws:ec2:ap-southeast-2:685623625363:instance/i-0f630ba5acc68e7eb",
    "arn:aws:ec2:ap-southeast-2:685623625363:instance/i-05be7af33f95cede7",
  ]
  owned_volume = {
    "ec2:ResourceTag/ebs.csi.aws.com/cluster" = "true"
    "ec2:ResourceTag/Project"                 = "nt548-llmops"
  }
  create_tags = {
    "aws:RequestTag/ebs.csi.aws.com/cluster" = "true"
    "aws:RequestTag/Project"                 = "nt548-llmops"
  }
}

# Key CSI được người vận hành tạo ngoài Terraform, không đưa vào state.
resource "aws_iam_user" "controller" {
  name = "nt548-g5-ebs-csi-controller"
  path = "/nt548/"
  lifecycle { prevent_destroy = true }
}

# Chỉ blank volume gp3/EBS-managed encryption, attach trên hai worker và resize.
# Snapshot/restore từ EBS snapshot hoặc KMS key tự quản lý cần thiết kế quyền riêng.
resource "aws_iam_user_policy" "controller" {
  name = "ebs-csi-sydney-workers"
  user = aws_iam_user.controller.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "Discover"
        Effect    = "Allow"
        Action    = ["ec2:DescribeAvailabilityZones", "ec2:DescribeInstances", "ec2:DescribeInstanceTypes", "ec2:DescribeSnapshots", "ec2:DescribeTags", "ec2:DescribeVolumes", "ec2:DescribeVolumesModifications", "ec2:DescribeVolumeStatus"]
        Resource  = "*"
        Condition = { StringEquals = { "aws:RequestedRegion" = "ap-southeast-2" } }
      },
      {
        Sid       = "CreateOwnedVolume"
        Effect    = "Allow"
        Action    = "ec2:CreateVolume"
        Resource  = local.volume_arn
        Condition = { StringEquals = local.create_tags }
      },
      {
        Sid       = "TagDuringCreate"
        Effect    = "Allow"
        Action    = "ec2:CreateTags"
        Resource  = local.volume_arn
        Condition = { StringEquals = merge(local.create_tags, { "ec2:CreateAction" = "CreateVolume" }) }
      },
      {
        Sid       = "ManageOwnedVolume"
        Effect    = "Allow"
        Action    = ["ec2:AttachVolume", "ec2:DetachVolume", "ec2:DeleteVolume", "ec2:ModifyVolume"]
        Resource  = local.volume_arn
        Condition = { StringEquals = local.owned_volume }
      },
      {
        Sid      = "AttachOnlyTwoWorkers"
        Effect   = "Allow"
        Action   = ["ec2:AttachVolume", "ec2:DetachVolume"]
        Resource = local.worker_arns
      }
    ]
  })
}

output "controller_identity" {
  value = {
    account_id = "685623625363"
    region     = "ap-southeast-2"
    user_name  = aws_iam_user.controller.name
    user_arn   = aws_iam_user.controller.arn
  }
}
