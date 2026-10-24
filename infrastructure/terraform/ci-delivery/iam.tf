locals {
  # Chỉ workflow chạy trên nhánh tin cậy của đúng repo được assume role. PR (sub = ...:pull_request)
  # và nhánh khác bị từ chối. Repo private gói Free không có GitHub Environments nên không dùng claim environment.
  github_subject = "repo:${var.github_repository}:ref:refs/heads/${var.trusted_branch}"

  github_trust_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = local.github_oidc_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = local.github_subject
        }
      }
    }]
  })

  ecr_pull_actions = [
    "ecr:BatchCheckLayerAvailability",
    "ecr:BatchGetImage",
    "ecr:DescribeImages",
    "ecr:GetDownloadUrlForLayer",
  ]

  # Publish: build/scan/push candidate, gắn tag release-* khi promote, ghi candidates/ và promotions/.
  # Chỉ ĐỌC evaluations/: quyết định gate do role evaluate ghi, publish không tự cấp PASS cho mình.
  publish_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EcrLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid    = "PushAndTagRagApi"
        Effect = "Allow"
        Action = concat(local.ecr_pull_actions, [
          "ecr:CompleteLayerUpload",
          "ecr:DescribeImageScanFindings",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ])
        Resource = aws_ecr_repository.rag_api.arn
      },
      {
        Sid      = "ListEvidence"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.evidence.arn
      },
      {
        Sid      = "ReadEvidence"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.evidence.arn}/*"
      },
      {
        Sid    = "WriteBuildAndPromotionEvidence"
        Effect = "Allow"
        Action = "s3:PutObject"
        Resource = [
          "${aws_s3_bucket.evidence.arn}/candidates/*",
          "${aws_s3_bucket.evidence.arn}/promotions/*",
        ]
      },
    ]
  })

  # Evaluate: pull đúng candidate, gọi model đã duyệt, ghi gate decision; không push image hay sửa candidate.
  evaluate_statements = concat([
    {
      Sid      = "EcrLogin"
      Effect   = "Allow"
      Action   = "ecr:GetAuthorizationToken"
      Resource = "*"
    },
    {
      Sid      = "PullRagApi"
      Effect   = "Allow"
      Action   = local.ecr_pull_actions
      Resource = aws_ecr_repository.rag_api.arn
    },
    {
      Sid      = "ListEvidence"
      Effect   = "Allow"
      Action   = "s3:ListBucket"
      Resource = aws_s3_bucket.evidence.arn
    },
    {
      Sid      = "ReadCandidates"
      Effect   = "Allow"
      Action   = "s3:GetObject"
      Resource = "${aws_s3_bucket.evidence.arn}/candidates/*"
    },
    {
      Sid      = "WriteGateDecisions"
      Effect   = "Allow"
      Action   = "s3:PutObject"
      Resource = "${aws_s3_bucket.evidence.arn}/evaluations/*"
    },
    ], length(var.bedrock_model_arns) == 0 ? [] : [{
      Sid      = "InvokeApprovedModels"
      Effect   = "Allow"
      Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
      Resource = var.bedrock_model_arns
  }])
}

resource "aws_iam_role" "publish" {
  name                 = "nt548-github-publish"
  description          = "GitHub Actions on ${var.trusted_branch}: push RAG candidates to ECR and record promotions"
  assume_role_policy   = local.github_trust_policy
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "publish" {
  name   = "publish-candidates"
  role   = aws_iam_role.publish.id
  policy = local.publish_policy
}

resource "aws_iam_role" "evaluate" {
  name                 = "nt548-github-evaluate"
  description          = "GitHub Actions on ${var.trusted_branch}: evaluate a candidate and record the gate decision"
  assume_role_policy   = local.github_trust_policy
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "evaluate" {
  name   = "evaluate-candidates"
  role   = aws_iam_role.evaluate.id
  policy = jsonencode({ Version = "2012-10-17", Statement = local.evaluate_statements })
}
