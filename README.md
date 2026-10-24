# Nền tảng LLMOps cho kiểm thử và giám sát ứng dụng RAG

**Ba môi trường bắt buộc:** [thiết kế dev/staging/production](docs/architecture/environments.md) — một cluster/ba EC2 đề xuất, ba app env tách dữ liệu/cấu hình/quyền, cùng artifact được promote qua gate và approval. Thiết kế chưa được triển khai AWS.

Đồ án nhóm 5, NT548.R11, năm học 2026–2027. Hướng đã chốt ngày 20/10/2026: AWS, Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker) và Argo CD; bỏ EKS.

Nhóm xây dựng quy trình phát triển, đánh giá, triển khai và quan sát RAG có thể truy ngược từ thay đổi code/prompt/KB đến kết quả vận hành.

## Bắt đầu ở đây

1. [Mục lục tài liệu](docs/README.md): chọn tài liệu theo chủ đề và vai trò.
2. [Hiện trạng đã kiểm tra ngày 16/10](docs/evidence/reports/project-audit-2026-10-16.md): phần đã có, kết quả test mới và các khoảng trống.
3. [Làm đồ án DevOps có ý nghĩa](docs/project/devops-project-guide.md): cần chứng minh điều gì, flow phát hành, cách tự đánh giá và demo.
4. [Ràng buộc AWS Free plan/$200](docs/architecture/aws-account-constraints.md), rồi [kiến trúc tổng thể](docs/architecture/overview.md).
5. [Kế hoạch nhóm](docs/project/execution-plan.md): công việc theo tuần, người bàn giao và tiêu chí nghiệm thu.
6. [Hướng dẫn chạy RAG prototype](llmops-model-eval-db-design/rag_prototype/GUIDE.md): thao tác local theo từng bước.

## Cấu trúc hiện tại

```text
docs/                         Sáu phần: project, architecture, engineering, evidence, reference, archive
.github/workflows/            Workflows CI/evaluation/security/deploy hiện có
src/                          Package ứng dụng ở gốc repo
tests/                        Tests ở gốc repo
deployment/                   Cấu hình triển khai local hiện có
llmops-model-eval-db-design/
  rag_prototype/              Prototype RAG và hướng dẫn chạy cạnh code
  crawl_dataset/              Notebook thu thập/xử lý dữ liệu
  datasets_raw/               Corpus và dữ liệu đánh giá
  verify/                    Công cụ đối soát evidence và hướng dẫn
```

## Trạng thái và cách làm việc

Kiến trúc tổng thể và kế hoạch là bản đề xuất đang được nhóm rà soát. Tài liệu mô tả thiết kế không đồng nghĩa mọi thành phần đã triển khai; xem phần hiện trạng và bằng chứng trong từng tài liệu.

Repo hiện có RAG prototype/CLI, API FastAPI có telemetry (local) và công cụ dữ liệu. Từ 23/10 có [CI/CD](docs/engineering/devsecops/pipeline.md): test, security scan, build/scan/smoke image, publish ECR theo digest, promote dev/staging/production qua GitOps và quality gate; Terraform cho phần AWS của CI nằm ở `infrastructure/terraform/ci-delivery` (chưa apply). Evaluator thật, cluster/Argo CD và foundation EC2 chưa có. Người dùng báo Free account plan và $200 credit ngày 16/10; ngày 20/10 đã chốt bỏ EKS. Hạ tầng live, credit/expiry hiện tại chưa được kiểm kê. Xem [baseline ba EC2](docs/engineering/infrastucture/kubernetes-on-ec2.md).

- [Quy trình Git](docs/engineering/devsecops/git-workflow.md).
- [Luồng CI/CD đã triển khai](docs/engineering/devsecops/pipeline.md).
- [Thiết kế CI/CD chi tiết](docs/engineering/devsecops/ci-cd-design.md).
- [Mẫu viết tài liệu thiết kế](docs/reference/design-document-template.md).

Khi bổ sung tài liệu, cập nhật [mục lục chung](docs/README.md). Hướng dẫn chạy giữ cạnh code mà nó hướng dẫn; thiết kế dùng chung được đặt trong `docs/`.
