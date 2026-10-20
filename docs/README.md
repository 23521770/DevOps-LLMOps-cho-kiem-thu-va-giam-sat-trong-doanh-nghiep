# Tài liệu đồ án nhóm 5

**Yêu cầu ba môi trường — 20/10/2026:** đọc [dev, staging, production](architecture/environments.md) trước khi triển khai. Đây là nguồn thống nhất về topology, dữ liệu/quyền, state, promotion, capacity, owner và ENV-01–ENV-12. Các báo cáo/archive/HTML export giữ bối cảnh lịch sử; không dùng làm baseline hiện hành.

Cấu trúc cập nhật ngày 17/10/2026: `docs/` có đúng sáu thư mục cấp đầu. Các thư mục chuyên môn giữ nguyên tên và nội dung bên trong `engineering/`; báo cáo giữ trong `evidence/reports/`. Hướng dẫn chạy module vẫn ở cạnh code.

Quyết định platform ngày 20/10/2026: **ba EC2 tự dựng Kubernetes (1 control plane + 2 worker), bỏ EKS**, giữ Argo CD. Đọc [baseline hạ tầng](engineering/infrastucture/kubernetes-on-ec2.md) và [thiết kế mạng](engineering/infrastucture/network-design.md); version/sizing/network còn review, chưa xác nhận triển khai AWS.

## Tìm tài liệu theo câu hỏi

| Thư mục | Câu hỏi |
|---|---|
| [project/](project/) | Nhóm đang làm gì, vì sao, ai làm và khi nào? |
| [architecture/](architecture/) | Toàn hệ thống phối hợp ra sao, chịu ràng buộc nào? |
| [engineering/](engineering/README.md) | Từng phần được thiết kế và triển khai thế nào? |
| [evidence/](evidence/README.md) | Phần nào đã chạy, bằng chứng và kết quả ở đâu? |
| [reference/](reference/) | Học thêm hoặc lấy mẫu tài liệu ở đâu? |
| [archive/](archive/README.md) | Những bản cũ cần giữ để đối chiếu nằm đâu? |

## Bắt đầu đọc

1. [Hiện trạng đã kiểm tra ngày 16/10](evidence/reports/project-audit-2026-10-16.md): phần đã có, kết quả thực chạy và khoảng trống.
2. [Làm đồ án DevOps có ý nghĩa](project/devops-project-guide.md): mục tiêu, flow từ development đến vận hành, rubric và cách demo.
3. [Vòng đời LLMOps](engineering/llmops/llmops-lifecycle.md): từ thay đổi code/prompt/model/tri thức tới evaluation, release, vận hành và cải tiến; đọc trước khi deep dive RAG.
4. [Kiến trúc tổng thể](architecture/overview.md) và [ràng buộc AWS Free plan/$200](architecture/aws-account-constraints.md): đọc trước khi chọn cấu hình triển khai.
5. [Kế hoạch triển khai](project/execution-plan.md): việc theo tuần, owner, dependency và điều kiện bàn giao.
6. [Thiết kế theo chuyên môn](engineering/README.md), rồi [báo cáo và bằng chứng](evidence/README.md) để đối chiếu thiết kế với hiện trạng.

Tra cứu [bản đồ công cụ theo flow](architecture/toolchain-map.md) để biết tool dùng ở bước nào, ai phụ trách và phần nào mới là đề xuất.

Đọc [kiến trúc automation](architecture/automation.md) trước khi thêm script; dùng [danh mục lệnh chung](../scripts/README.md) để kiểm tra toolchain và tìm entrypoint đang có. Script chuyên môn giữ cạnh code, hướng dẫn và owner rõ ràng.

Xem [high-level architecture LLMOps](architecture/llmops-high-level.md) dưới dạng Excalidraw, Mermaid và ảnh; phần RAG được giữ ở mức một khối ứng dụng.

## Cấu trúc thư mục

```text
docs/
├── README.md
├── project/                 # Mục tiêu, flow, phân công và kế hoạch
├── architecture/            # Kiến trúc tích hợp và ràng buộc chung
├── engineering/             # Thiết kế và triển khai từng phần
│   ├── README.md
│   ├── devsecops/           # Git, CI/CD và security
│   ├── gitops/              # GitOps, SRE và phục hồi
│   ├── infrastucture/       # Giữ nguyên tên thư mục hạ tầng hiện có
│   ├── llmops/              # RAG, dữ liệu, evaluation và assets/
│   └── observability/       # Traces/logs/metrics và FinOps
├── evidence/                # Báo cáo và kết quả đã kiểm tra
│   ├── README.md
│   └── reports/             # Audit và review theo ngày
├── reference/               # Tài nguyên tự học và mẫu tài liệu
└── archive/                 # Bản cũ để đối chiếu
    ├── README.md
    ├── planning/
    └── rag/                 # Giữ cả assets/ của bản thiết kế cũ
```

## Tài liệu chính trong mỗi phần

| Phần | Điểm bắt đầu |
|---|---|
| Project | [Hướng dẫn DevOps](project/devops-project-guide.md), [kế hoạch nhóm](project/execution-plan.md) |
| Architecture | [Kiến trúc](architecture/overview.md), [sơ đồ high level](architecture/llmops-high-level.md), [bản đồ công cụ](architecture/toolchain-map.md), [AWS constraints](architecture/aws-account-constraints.md), [nghiên cứu](architecture/research.md); sổ quyết định nằm trong kiến trúc |
| Engineering | [Mục lục năm phần chuyên môn và người phụ trách](engineering/README.md) |
| Evidence | [Audit project 16/10](evidence/reports/project-audit-2026-10-16.md), [review prototype GĐ2](evidence/reports/rag-prototype-gd2.md), [đối chiếu RAG–CI/CD 11/10](evidence/reports/rag-ci-cd-alignment-gd2-2026-10-11.md) |
| Reference | [Tài nguyên tự học LLMOps](reference/llmops-resources.md), [mẫu design document](reference/design-document-template.md) |
| Archive | [Các bản thiết kế, phân công và ghi chép ban đầu](archive/README.md) |

## Chạy code và xem dữ liệu

- [Bootstrap Terraform walkthrough](../infrastructure/terraform/bootstrap/README.md): code S3 backend, account/IAM/state guardrails, init/plan/migration và checklist nghiệm thu; [kết quả mock validation](evidence/reports/bootstrap-validation-2026-10-20.md).
- [Prototype GUIDE](../llmops-model-eval-db-design/rag_prototype/GUIDE.md): cài đặt và demo từng bước.
- [Prototype README](../llmops-model-eval-db-design/rag_prototype/README.md): lệnh nhanh, chế độ mock/real và cách đọc output.
- [README phần RAG/dataset](../llmops-model-eval-db-design/README.md): notebook, corpus, QA và công cụ hiện có.
- [Verify evidence guide](../llmops-model-eval-db-design/verify/verify_evidence_README.md): đối soát QA/corpus và giới hạn của phép kiểm tra.
- [RAG design HTML](engineering/llmops/pipeline-design.html), [pipeline/evaluation diagram](engineering/llmops/assets/pipeline-evaluation.png), [sơ đồ bổ sung](engineering/llmops/assets/rag-diagram.png): bản xuất/ảnh theo thời điểm; sửa thiết kế tại Markdown nguồn.

## Cách bổ sung tài liệu

1. Chọn một trong sáu thư mục cấp đầu theo câu hỏi ở trên. Thêm chủ đề mới dưới phần phù hợp; giữ tên các thư mục chuyên môn hiện có trong `engineering/`.
2. Giữ thiết kế tích hợp chung ở `architecture/`, điều phối nhóm ở `project/`, chi tiết từng phần ở `engineering/`. Dẫn link giữa các phần thay vì sao chép nội dung.
3. Ghi owner, ngày và status. Thiết kế hoặc kế hoạch kiểm tra nằm trong phần chuyên môn; kết quả đã chạy nằm trong `evidence/`, kèm commit, môi trường, lệnh, đầu ra và giới hạn.
4. Giữ báo cáo hiện có trong `evidence/reports/`; bản cũ trong `archive/`. Không dùng kết quả lịch sử để xác nhận commit mới.
5. Hướng dẫn chạy giữ cạnh code. Ảnh ở `assets/` của phần liên quan; dùng đường dẫn tương đối và cập nhật link khi chuyển tài liệu.
6. Khi schema/ngưỡng/budget giữa các phần chưa khớp, ghi quyết định cần chốt và review cùng bên nhận. Xem [những điểm đang lệch](evidence/reports/project-audit-2026-10-16.md#6-docs-hiện-đã-hợp-lý-chưa).

Hiện chưa có policy evaluation thực thi thống nhất. Mục lục, sơ đồ, tên thư mục và tên workflow không phải bằng chứng triển khai thành công. Kết quả đồng bộ thiết kế ba môi trường và giới hạn ở [audit 20/10](evidence/reports/three-environments-audit-2026-10-20.md).
