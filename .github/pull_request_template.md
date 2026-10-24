## Mục tiêu

Issue/ticket:

## Thay đổi

Nêu phần bị ảnh hưởng: code, prompt, model, retriever, KB/dataset, workflow, IaC hoặc GitOps.

## Kiểm thử và bằng chứng

- [ ] `python -m pytest` đạt tại máy hoặc CI xanh trên PR này.
- [ ] Không có API key, token, `.env`, state Terraform hay dữ liệu nhạy cảm trong diff/log.
- [ ] Thay đổi RAG có test tương ứng; không sửa baseline/policy gate để che regression.
- [ ] Thay đổi workflow, IAM, `ci/` hoặc `gitops/environments/production` có người review độc lập.

## Triển khai và rollback

Ảnh hưởng tới dev/staging/production và cách quay lại (revert commit promotion, không rebuild image cũ).
