# Terraform `ci-delivery`: tài nguyên AWS cho CI/CD

**Owner:** người phụ trách CI/CD; Lân review IAM/state, Phú cung cấp danh sách model cho evaluation.
**Trạng thái:** code đã `fmt`/`validate`/`test` bằng provider giả lập (xem [báo cáo kiểm tra](../../../docs/evidence/reports/ci-cd-validation-2026-10-23.md)); **chưa apply trên AWS**.

Root này tạo những thứ mà workflow trong `.github/workflows/` cần để publish image và lưu bằng chứng phát hành. Nó không tạo VPC/EC2/cluster (foundation của Lân).

| Tài nguyên | Vì sao |
|---|---|
| OIDC provider `token.actions.githubusercontent.com` | GitHub Actions lấy credentials tạm qua STS, repo không lưu access key |
| Role `nt548-github-publish` | Push/tag image ECR, ghi `candidates/` và `promotions/`; chỉ **đọc** `evaluations/` |
| Role `nt548-github-evaluate` | Pull đúng candidate, gọi model Bedrock đã liệt kê, ghi gate decision vào `evaluations/` |
| ECR `nt548/rag-api` | Tag bất biến, scan-on-push (basic, miễn phí), lifecycle giữ release ưu tiên hơn candidate |
| S3 evidence bucket | Candidate descriptor, Trivy report, SBOM, gate decision, promotion record; versioning + chặn public + bắt buộc HTTPS |

Cả hai role chỉ tin token có `sub = repo:<owner>/<repo>:ref:refs/heads/main`: workflow trên PR hay nhánh khác không assume được. Repo private gói Free không có GitHub Environments nên không dùng claim `environment`.

**Vì sao root/state riêng** (`nt548/ci-delivery/terraform.tfstate` trong bucket state đã bootstrap): registry, role CI và evidence phải sống qua các lần dừng hoặc teardown lab EC2. Nếu đặt chung foundation, `destroy` foundation sẽ xóa luôn image production và lịch sử gate. ECR và bucket có `prevent_destroy`.

## Apply lần đầu

Cần phiên AWS có quyền tạo OIDC provider, IAM role/policy, ECR và S3 trong đúng account. Chạy từ gốc repo:

```powershell
Copy-Item infrastructure/terraform/ci-delivery/ci-delivery.tfvars.example infrastructure/terraform/ci-delivery/ci-delivery.tfvars
Copy-Item infrastructure/terraform/ci-delivery/backend.hcl.example infrastructure/terraform/ci-delivery/backend.hcl
# Điền account ID, owner, tên bucket evidence (duy nhất toàn cầu); hai file này đã được .gitignore.

aws sts get-caller-identity
terraform "-chdir=infrastructure/terraform/ci-delivery" init -backend-config=backend.hcl -lockfile=readonly
terraform "-chdir=infrastructure/terraform/ci-delivery" test
terraform "-chdir=infrastructure/terraform/ci-delivery" plan -var-file=ci-delivery.tfvars -out=ci-delivery.tfplan
terraform "-chdir=infrastructure/terraform/ci-delivery" apply ci-delivery.tfplan
terraform "-chdir=infrastructure/terraform/ci-delivery" output -json github_delivery_config
```

Plan lần đầu cần có đúng: 1 OIDC provider (hoặc 0 nếu `create_github_oidc_provider = false`), 2 role, 2 role policy, ECR repository + lifecycle policy, S3 bucket + 5 cấu hình bảo vệ. Không có replace hoặc delete.

Nếu account đã có GitHub OIDC provider, plan sẽ báo lỗi tạo trùng. Khi đó đặt `create_github_oidc_provider = false` để dùng provider hiện có.

## Bật publish trong CI

1. Dán output `github_delivery_config` vào `ci/delivery-config.json` (giữ `"enabled": true`). File chỉ chứa ID/ARN, không có secret. Mở PR như thay đổi bình thường.
2. **Owner repo** bật *Settings → Actions → General → Workflow permissions → Allow GitHub Actions to create and approve pull requests*, để workflow Promote tự mở PR. Nếu không bật, workflow vẫn push nhánh và in link để mở PR bằng tay.
3. Khi Phú chốt model generator/judge cho evaluation, thêm ARN vào `bedrock_model_arns` rồi plan/apply lại. Inference profile `us.anthropic...` cần cả ARN profile lẫn ARN foundation model ở các region mà profile định tuyến tới.
4. Bootstrap hiện chỉ render policy backend cho hai key `bootstrap` và `shared`. Nếu principal chạy root này bị giới hạn theo key, Lân thêm key `nt548/ci-delivery/terraform.tfstate` vào `state_keys` của bootstrap.

## Chi phí và giới hạn

- OIDC, IAM, ECR basic scan: không tính phí. ECR tính theo GB lưu trữ; lifecycle giữ 10 image `release-production-*` (ưu tiên cao nhất), 10 image `release-staging-*`, 20 candidate `sha-*`, và xóa image không tag sau 7 ngày. Mỗi môi trường có quota riêng nên promote staging nhiều lần không làm mất image production. Image runtime khoảng 2,2 GB khi giải nén; nên xem dung lượng thực trong ECR sau vài lần build để chỉnh các số này. S3 evidence là các file JSON nhỏ.
- Repo không có branch protection (gói Free, private). Ai push được `main` cũng có thể sửa workflow để assume role. Ranh giới tin cậy thực tế là danh sách collaborator có quyền write. Muốn chặt hơn thì cần branch protection (Pro/public) hoặc tùy biến OIDC `sub` thêm `job_workflow_ref` (owner repo cấu hình).
- Role evaluate chưa có quyền Bedrock khi `bedrock_model_arns = []`. Đây là trạng thái đúng cho tới khi chốt model.
