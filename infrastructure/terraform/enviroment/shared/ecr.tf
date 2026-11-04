# Một kho image RAG dùng chung cho ba môi trường; mỗi lần phát hành chọn digest riêng.
resource "aws_ecr_repository" "rag_api" {
  name                 = "nt548-g5-rag-api"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  # ECR Basic scan khi push; CI vẫn phải đọc kết quả và quyết định gate.
  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }

  tags = {
    Name = "nt548-g5-rag-api"
  }

  lifecycle {
    prevent_destroy = true
  }
}
