locals {
  github_oidc_url = "https://token.actions.githubusercontent.com"
  github_oidc_provider_arn = (var.create_github_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
  : data.aws_iam_openid_connect_provider.github[0].arn)
}

# GitHub Actions đổi token OIDC lấy credentials tạm qua STS; repo không lưu access key.
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_github_oidc_provider ? 1 : 0
  url            = local.github_oidc_url
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1
  url   = local.github_oidc_url
}

# Tag bất biến: một tag không bao giờ trỏ sang nội dung khác; deploy và rollback dùng digest.
resource "aws_ecr_repository" "rag_api" {
  name                 = var.ecr_repository_name
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  # Basic scanning miễn phí, quét OS packages khi push; Trivy trong CI quét thêm Python packages.
  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }

  # Image production phải còn để rollback; xóa repository là quyết định riêng ngoài Terraform.
  lifecycle {
    prevent_destroy = true
  }
}

# Rule ưu tiên cao hơn bảo vệ image đã promote khỏi rule dọn candidate (ECR không expire
# một image đã khớp điều kiện tag của rule có priority cao hơn).
resource "aws_ecr_lifecycle_policy" "rag_api" {
  repository = aws_ecr_repository.rag_api.name
  policy = jsonencode({
    # Image khớp một rule thì rule ưu tiên thấp hơn không xóa được nó. Production và staging có quota
    # riêng nên nhiều lần promote staging không đẩy image production đang chạy ra khỏi phần được giữ.
    rules = [
      {
        rulePriority = 1
        description  = "Keep the newest images promoted to production"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["release-production-"]
          countType     = "imageCountMoreThan"
          countNumber   = var.retained_production_images
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep the newest images promoted to staging"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["release-staging-"]
          countType     = "imageCountMoreThan"
          countNumber   = var.retained_staging_images
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 3
        description  = "Keep the newest candidate images built from main"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["sha-"]
          countType     = "imageCountMoreThan"
          countNumber   = var.retained_candidate_images
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 4
        description  = "Remove untagged images left by failed pushes"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = { type = "expire" }
      }
    ]
  })
}

# Evidence của pipeline tách khỏi bucket Terraform state: chỉ role CI ghi theo prefix được giao.
resource "aws_s3_bucket" "evidence" {
  bucket        = var.evidence_bucket_name
  force_destroy = false

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_ownership_controls" "evidence" {
  bucket = aws_s3_bucket.evidence.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "evidence" {
  bucket                  = aws_s3_bucket.evidence.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Versioning giữ lại bản cũ nếu một record bị ghi đè, để còn đối chiếu khi review release.
resource "aws_s3_bucket_versioning" "evidence" {
  bucket = aws_s3_bucket.evidence.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "evidence" {
  bucket = aws_s3_bucket.evidence.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "evidence_tls" {
  bucket = aws_s3_bucket.evidence.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.evidence.arn, "${aws_s3_bucket.evidence.arn}/*"]
      Condition = {
        Bool = {
          "aws:SecureTransport"       = "false"
          "aws:PrincipalIsAWSService" = "false"
        }
      }
    }]
  })
}
