# Tài liệu đồ án nhóm 5

Cấu trúc cập nhật ngày 17/10/2026: giữ các thư mục chuyên môn của nhóm ở ngay dưới `docs/`; gom kế hoạch, tài liệu tham khảo và báo cáo để dễ tìm. Hướng dẫn chạy module vẫn ở cạnh code.

## Bắt đầu đọc

1. [Hiện trạng đã kiểm tra ngày 16/10](reports/project-audit-2026-10-16.md): phần đã có, kết quả thực chạy và khoảng trống.
2. [Làm đồ án DevOps có ý nghĩa](project/devops-project-guide.md): mục tiêu, flow từ development đến vận hành, rubric và cách demo.
3. [Kiến trúc tổng thể](architecture/overview.md) và [ràng buộc AWS Free plan/$200](architecture/aws-account-constraints.md): đọc trước khi chọn cấu hình triển khai.
4. [Kế hoạch triển khai](project/execution-plan.md): việc theo tuần, owner, dependency và điều kiện bàn giao.

## Năm phần chuyên môn

| Thư mục | Phụ trách | Tài liệu và phạm vi |
|---|---|---|
| [devsecops/](devsecops/README.md) | Tường Vân | Git workflow, CI/CD, security, artifact và promotion |
| [gitops/](gitops/README.md) | Phúc | GitOps/Argo CD, SRE, health, SLI/SLO và recovery |
| [infrastucture/](infrastucture/README.md) | Lân | IaC, Docker/runtime, AWS/EKS/IAM/network/storage và backup |
| [llmops/](llmops/README.md) | Phú | RAG, KB, dữ liệu, evaluator, baseline và quality gate |
| [observability/](observability/README.md) | Kiệt | Traces/logs/metrics, dashboards/alerts, usage và cost |

Tên thư mục hạ tầng hiện có `infrastucture` được giữ nguyên. README trong mỗi phần chỉ dẫn tài liệu và trạng thái; có thư mục không đồng nghĩa phần triển khai đã hoàn thành.

## Tài liệu chung

| Thư mục | Mục đích và tài liệu chính |
|---|---|
| `project/` | [Hướng dẫn DevOps](project/devops-project-guide.md), [kế hoạch nhóm](project/execution-plan.md) |
| `architecture/` | [Kiến trúc](architecture/overview.md), [AWS constraints](architecture/aws-account-constraints.md), [nghiên cứu](architecture/research.md); sổ quyết định nằm trong kiến trúc |
| `reports/` | [Audit project 16/10](reports/project-audit-2026-10-16.md), [review prototype GĐ2](reports/rag-prototype-gd2.md), [đối chiếu RAG–CI/CD 11/10](reports/rag-ci-cd-alignment-gd2-2026-10-11.md) |
| `reference/` | [Tài nguyên tự học LLMOps](reference/llmops-resources.md), [mẫu design document](reference/design-document-template.md) |
| `archive/` | [Các bản thiết kế, phân công và ghi chép ban đầu](archive/README.md); giữ để đối chiếu lịch sử |

```text
docs/
├── README.md
├── project/          # Mục tiêu, flow và kế hoạch
├── architecture/     # Kiến trúc và ràng buộc chung
├── devsecops/        # Git, CI/CD và security
├── gitops/           # GitOps, SRE và phục hồi
├── infrastucture/    # Giữ tên thư mục hạ tầng hiện có
├── llmops/           # RAG, dữ liệu và evaluation; ảnh ở assets/
├── observability/    # Quan sát và FinOps
├── reports/          # Báo cáo/review có ngày và bằng chứng
├── reference/        # Tự học và mẫu tài liệu
└── archive/          # Bản cũ và nguồn gốc
```

## Chạy code và xem dữ liệu

- [Prototype GUIDE](../llmops-model-eval-db-design/rag_prototype/GUIDE.md): cài đặt và demo từng bước.
- [Prototype README](../llmops-model-eval-db-design/rag_prototype/README.md): lệnh nhanh, chế độ mock/real và cách đọc output.
- [README phần RAG/dataset](../llmops-model-eval-db-design/README.md): notebook, corpus, QA và công cụ hiện có.
- [Verify evidence guide](../llmops-model-eval-db-design/verify/verify_evidence_README.md): đối soát QA/corpus và giới hạn của phép kiểm tra.
- [RAG design HTML](llmops/pipeline-design.html), [pipeline/evaluation diagram](llmops/assets/pipeline-evaluation.png), [sơ đồ bổ sung](llmops/assets/rag-diagram.png): bản xuất/ảnh theo thời điểm; sửa thiết kế tại Markdown nguồn.

## Những phần đã gom

| Vị trí trước | Vị trí hiện tại |
|---|---|
| `ci-cd/` | `devsecops/` |
| `rag/` | `llmops/` |
| `sre/` | `gitops/`; kiến trúc SRE là `sre-architecture.md` |
| `planning/` | `project/`; phân công LLMOps ban đầu chuyển vào `archive/planning/` |
| `learning/`, `templates/` | `reference/` |
| `reviews/` | `reports/` |

`decisions/` cũ chưa có file và đã bỏ thư mục trống; dùng sổ quyết định trong [architecture overview](architecture/overview.md#20-sổ-quyết-định-kiến-trúc-và-phần-còn-mở). Các file tài liệu đã được chuyển, không xóa nội dung để giảm số thư mục.

## Cách bổ sung tài liệu

1. Chọn một nơi sở hữu nội dung; dẫn link từ phần khác thay vì sao chép hoặc tạo thư mục song song.
2. Giữ tài liệu tích hợp chung ở `architecture/`, việc điều phối ở `project/`, chi tiết chuyên môn trong năm phần trên.
3. Ghi owner, ngày, status, commit/môi trường nếu có; tách đề xuất và kế hoạch kiểm tra khỏi kết quả đã chạy.
4. Báo cáo có bằng chứng đặt ở `reports/`; bản cũ giữ ở `archive/`. Không dùng kết quả lịch sử để xác nhận commit mới.
5. Hướng dẫn chạy giữ cạnh code. Ảnh ở `assets/` của phần liên quan; dùng đường dẫn tương đối trong repo.
6. Khi schema/ngưỡng/budget giữa các phần chưa khớp, ghi quyết định cần chốt và review cùng bên nhận. Xem [những điểm đang lệch](reports/project-audit-2026-10-16.md#6-docs-hiện-đã-hợp-lý-chưa).

Hiện chưa có policy evaluation thực thi thống nhất. Mục lục, sơ đồ, tên thư mục và tên workflow không phải bằng chứng triển khai thành công.
