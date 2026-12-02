# Quyền này là của toàn bộ EC2, không cô lập riêng một job hay tag image.
data "aws_iam_policy_document" "ecr_push_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "ecr_push" {
  statement {
    sid       = "RegistryLogin"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid    = "PushOneSharedRepository"
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeImages",
      "ecr:DescribeRepositories",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    resources = ["arn:aws:ecr:${var.aws_region}:${var.aws_account_id}:repository/nt548-g5-rag-api"]
  }
}

resource "aws_iam_role" "ecr_push" {
  count              = var.enable_ecr_push ? 1 : 0
  name               = "nt548-g5-ci-ecr-push"
  assume_role_policy = data.aws_iam_policy_document.ecr_push_trust.json
}

resource "aws_iam_role_policy" "ecr_push" {
  count  = var.enable_ecr_push ? 1 : 0
  name   = "push-one-shared-ecr-repository"
  role   = aws_iam_role.ecr_push[0].id
  policy = data.aws_iam_policy_document.ecr_push.json
}

resource "aws_iam_instance_profile" "ecr_push" {
  count = var.enable_ecr_push ? 1 : 0
  name  = "nt548-g5-ci-ecr-push"
  role  = aws_iam_role.ecr_push[0].name
}
