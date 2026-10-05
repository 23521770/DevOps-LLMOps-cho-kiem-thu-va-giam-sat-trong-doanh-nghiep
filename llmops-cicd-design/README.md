# Thiết kế Git workflow và CI CD cho ứng dụng RAG

Bộ bàn giao GĐ1 cho Tường Vân, bám theo ô E2 trong **DevOps Plan.xlsx** và đề tài
**Xây dựng và triển khai khung LLMOps tự động hóa kiểm thử và giám sát ứng dụng RAG doanh nghiệp**.

Thiết kế chọn GitHub Flow với `main` được bảo vệ, nhánh ngắn cho từng thay đổi,
CI không dùng khóa LLM trên PR, evaluation có kiểm soát trên commit đã merge,
và CD đưa cùng image đã kiểm thử vào AWS ECR trước khi mở PR GitOps cho staging.
Argo CD triển khai từ Git. Production cần phê duyệt riêng.

## Tệp bàn giao

| Tệp | Nội dung |
| --- | --- |
| `docs/design.md` | Quy tắc Git, sơ đồ CI/CD, gate, môi trường, rollback và phân công |
| `examples/github-actions/ci.yml` | PR checks và CI tái sử dụng |
| `examples/github-actions/evaluate.yml` | Evaluation tái sử dụng trên main |
| `examples/github-actions/release.yml` | Gọi CI/evaluation, publish ECR và mở PR GitOps |
| `examples/PULL_REQUEST_TEMPLATE.md` | Checklist PR |
| `examples/CODEOWNERS.example` | Bản đồ người review, cần điền GitHub username thật |
| `examples/dependabot.yml` | Đề xuất cập nhật action và dependency qua PR |
| `examples/aws-oidc-trust.json` | Trust policy giới hạn AWS OIDC theo repo/environment |
| `examples/gitops/deployment.json` | Deployment staging để Argo CD theo dõi |
| `ci/quality_gate.py` | Gate chạy được, kiểm tra báo cáo evaluation và baseline |
| `ci/quality-policy.json` | Ngưỡng đề xuất ban đầu, cần benchmark để chốt |
| `tests/test_quality_gate.py` | Kiểm thử gate với dữ liệu tổng hợp, không gọi LLM |

## Phạm vi và điều kiện tích hợp

Đây là bộ **thiết kế và cấu hình mẫu**, không phải ứng dụng RAG đã hoàn thiện.
Các workflow đặt trong `examples/` để không tự kích hoạt khi chưa có app/hạ tầng.
Python 3.12, thư mục `app/`, AWS ECR và Kubernetes là giao diện đề xuất, cần nhóm
chốt trước khi sao chép workflow vào `.github/workflows/` của repository RAG.
Không áp dụng những workflow này vào dự án Tarot.

Trước khi bật workflow, repository RAG cần có:

- `app/`, `tests/`, `Dockerfile` dùng base image được ghim digest.
- `requirements.lock` và `requirements-dev.lock` đầy đủ phiên bản/hash, tạo bằng
  công cụ lock dependency của nhóm. Bộ dev cần ruff, pytest, pytest-cov, bandit,
  pip-audit; runtime nằm trong requirements.lock.
- Module `evaluation.run` do Trần Phú cung cấp, dataset đã ẩn danh và baseline
  đã được review. CLI và cấu trúc JSON được mô tả trong tài liệu thiết kế.
- Các file `ci/` của bộ bàn giao này và `evaluation/quality-policy.json`
  được sao chép từ `ci/quality-policy.json`.
- `evaluation/datasets/regression.jsonl`, `evaluation/baseline.json`.
  Mẫu giới hạn dataset regression đúng 30 case; đổi kích thước phải điều chỉnh
  max-cases/budget/policy và review baseline.
- Manifest `gitops/environments/staging/deployment.json`, theo ví dụ ở đây.
- GitHub Environments `evaluation`, `registry`, `staging` và `production`;
  variables/secrets, ruleset và GitHub App/Actions permissions theo thiết kế.
  Mẫu staging dùng `GITOPS_PR_TOKEN` của bot với quyền tối thiểu để PR tự chạy CI;
  khi có GitHub App, thay bằng bước cấp installation token ngắn hạn.

Workflow cố ý báo lỗi khi thiếu thành phần; không đánh dấu thành công bằng cách
bỏ qua test, evaluation, scanner hay deployment prerequisites.

## Kiểm thử gate tại máy

```sh
python -m unittest discover -s tests -v
python ci/quality_gate.py --help
```

Đã chạy 16 unit/CLI test tại máy với Python bundled, tất cả đạt. Dữ liệu test
là tổng hợp; chưa chạy RAGAS, gọi LLM, build image, publish AWS hoặc GitHub Actions.
Workflow đã rà soát thủ công, chưa chạy actionlint/YAML parser trong môi trường
này. Cần chạy CI trên repository thật sau khi hoàn thiện các điều kiện tích hợp.

## Lưu ý lịch trong Excel

Cột deadline đang trộn ngày Excel và chuỗi ngày/tháng. B2 được lưu thành
`2026-04-10`, B3 là `2026-11-10`, B6 là `2026-01-11`, B7 là `2026-08-11`.
Những giá trị này không thống nhất với thứ tự GĐ1 đến GĐ8 và các chuỗi `18/10`,
`25/10`, `15/11`, `22/11`. Bộ bàn giao dùng số giai đoạn làm mốc, không tự sửa
deadline hoặc đánh dấu checkbox E2/F2 hoàn thành trong file gốc.

Nguồn kỹ thuật và hướng dẫn thiết lập GitHub nằm cuối `docs/design.md`.
