# Mục lục tài liệu nhóm 5

Tài liệu thiết kế dùng chung được tập trung ở đây. Các hướng dẫn chạy prototype và công cụ giữ cạnh code để đường dẫn thao tác vẫn rõ ràng.

## Thứ tự đọc để nắm đồ án

1. [Hiện trạng project ngày 16/10](reviews/project-audit-2026-10-16.md): code đã có, kết quả kiểm tra mới, khoảng trống và các tài liệu đang lệch nhau.
2. [Làm đồ án DevOps có ý nghĩa](planning/devops-project-guide.md): triết lý, góc nhìn giảng viên/senior, flow thay đổi, cách đo và demo có bằng chứng.
3. [Ràng buộc AWS](architecture/aws-account-constraints.md): Free account plan, EKS đã dùng được theo xác nhận của người dùng, $200 credit và profile lab cần review.
4. [Kiến trúc tổng thể](architecture/overview.md): kiến trúc đích, luồng query/KB/evaluation/release; phần lớn vẫn là đề xuất.
5. [Kế hoạch triển khai](planning/execution-plan.md): công việc theo tuần và điều kiện bàn giao.
6. Tài liệu chuyên môn theo bảng dưới; [nghiên cứu kiến trúc](architecture/research.md) khi cần xem căn cứ lựa chọn.
7. [Hướng dẫn prototype](../llmops-model-eval-db-design/rag_prototype/GUIDE.md) khi bắt đầu chạy local.

## Tìm theo chủ đề

| Chủ đề | Tài liệu | Mục đích / trạng thái |
|---|---|---|
| Hiện trạng và giới hạn triển khai | [Audit 16/10](reviews/project-audit-2026-10-16.md), [AWS constraints](architecture/aws-account-constraints.md) | Điểm bắt đầu; tách source/test đã kiểm tra, xác nhận của người dùng và điều chưa kiểm chứng trên AWS |
| Mục tiêu và cách đánh giá đồ án | [DevOps project guide](planning/devops-project-guide.md) | Hướng dẫn dễ hiểu dựa trên nghiên cứu; rubric tự đánh giá, flow phát hành, bằng chứng và ba câu chuyện demo; chưa phải rubric chính thức của môn |
| Kiến trúc chung | [Overview](architecture/overview.md), [research](architecture/research.md) | Đề xuất kiến trúc tổng thể v0.2 ngày 16/10/2026; áp dụng ràng buộc Free plan/$200 trước khi chọn topology |
| Kế hoạch và phân công | [Execution plan](planning/execution-plan.md), [phạm vi LLMOps ban đầu](planning/llmops-responsibilities.md) | Điều phối theo tuần; bản phạm vi ban đầu giữ làm tham khảo |
| Git và CI/CD | [Git workflow](ci-cd/git-workflow.md), [pipeline cơ bản](ci-cd/pipeline.md), [thiết kế chi tiết](ci-cd/design.md) | Thiết kế chuyên môn; đối chiếu kiến trúc chung khi chốt implementation |
| RAG và evaluation | [Pipeline design](rag/pipeline-design.md), [phương án thay thế](rag/alternatives.md) | Thiết kế chuyên môn v2.7 và các lựa chọn kỹ thuật; ngưỡng/cấu hình cần đối chiếu bản chung |
| SRE và reliability | [Architecture](sre/architecture.md), [health checks](sre/health-checks.md), [reliability strategy](sre/reliability-strategy.md) | Thiết kế SRE, semantics của probe, SLI/SLO và recovery; không phải chứng nhận đã đạt SLO |
| Review và bằng chứng theo thời điểm | [Review prototype GĐ2](reviews/rag-prototype-gd2.md), [đối chiếu RAG–CI/CD ngày 11/10](reviews/rag-ci-cd-alignment-gd2-2026-10-11.md) | Báo cáo lịch sử; không dùng lỗi hoặc kết quả cũ làm xác nhận cho phiên bản mới |
| Tự học | [Tài nguyên LLMOps](learning/llmops-resources.md) | Nguồn tham khảo, không phải policy; ví dụ/ngưỡng/model có thể khác thiết kế và code hiện tại |
| Mẫu tài liệu | [Design document](templates/design-document.md) | Mẫu cho thiết kế mới; điền owner, status, quyết định và cách nghiệm thu |
| Bản ban đầu | [Mục lục archive](archive/README.md) | Giữ các bản thiết kế/tổng quan/prompt gốc để đối chiếu |

## Hướng dẫn chạy và dữ liệu

| Nhu cầu | Mở tài liệu |
|---|---|
| Cài đặt và demo RAG theo từng bước | [Prototype GUIDE](../llmops-model-eval-db-design/rag_prototype/GUIDE.md) |
| Tra cứu nhanh lệnh và hiểu output prototype | [Prototype README](../llmops-model-eval-db-design/rag_prototype/README.md) |
| Hiểu dữ liệu, notebook và công cụ RAG hiện có | [README phần RAG/dataset](../llmops-model-eval-db-design/README.md) |
| Đối soát evidence của QA với corpus | [Verify evidence guide](../llmops-model-eval-db-design/verify/verify_evidence_README.md) |
| Xem bản HTML của thiết kế RAG | [Pipeline design HTML](rag/pipeline-design.html) |
| Xem sơ đồ RAG | [Pipeline/evaluation](rag/assets/pipeline-evaluation.png), [sơ đồ bổ sung](rag/assets/rag-diagram.png) |

## Tìm theo vai trò

- **Lân:** kiến trúc chung, phần AWS/EKS/storage/IAM; kế hoạch nhóm; hướng dẫn prototype để thống nhất Docker/runtime.
- **Vân:** Git/CI/CD, contract evaluation/release trong kiến trúc chung; review đối chiếu RAG–CI/CD.
- **Phú:** thiết kế RAG/evaluation, dữ liệu/verify, contract API/KB/evaluator và phạm vi bàn giao trong kế hoạch.
- **Kiệt:** observability/experiment/cost trong kiến trúc chung; phối hợp SRE về metrics, alerts và cửa sổ đo.
- **Phúc:** SRE/health/reliability, GitOps/rollback trong kiến trúc chung và các đầu việc tích hợp trong kế hoạch.

## Quy tắc giữ tài liệu gọn

1. Thiết kế dùng chung đặt trong thư mục chủ đề của `docs/`; không thêm một cây tài liệu nhóm thứ hai trong thư mục code.
2. Hướng dẫn chạy một module giữ cạnh module đó; mục lục này trỏ tới hướng dẫn thay vì sao chép nội dung.
3. Đặt tên file bằng chữ thường và dấu gạch nối. `README.md` dùng cho trang bắt đầu/mục lục.
4. Một tài liệu cần có owner, ngày, trạng thái và cách kiểm chứng. Đánh dấu rõ đề xuất, quyết định đã chốt và kết quả thực chạy.
5. Bản thay thế hoặc ghi chép ban đầu giữ trong `archive/` cùng ghi chú nguồn gốc; không xóa để làm sạch lịch sử.
6. Dùng liên kết tương đối trong repo; tránh `file:///D:/...` hoặc đường dẫn ổ đĩa của một thành viên.
7. Thư mục `assets/` giữ ảnh liên quan tới tài liệu; bản HTML xuất để chia sẻ đặt cạnh Markdown nguồn.
8. Báo cáo theo ngày ghi commit, môi trường, lệnh đã chạy và giới hạn. Mọi kết quả lịch sử chỉ áp dụng cho snapshot đó.
9. Khi hai thiết kế lệch schema/ngưỡng/budget, ghi quyết định cần chốt ở mục 20 của architecture; không chọn một bộ số rồi coi đã được nhóm duyệt. Xem [các chỗ đang lệch](reviews/project-audit-2026-10-16.md#6-docs-hiện-đã-hợp-lý-chưa).

Hiện chưa có policy evaluation thực thi thống nhất. Architecture là hướng tích hợp đề xuất; thiết kế chuyên môn vẫn cần review để đồng bộ. Bảng kế hoạch, sơ đồ và tên workflow không phải bằng chứng triển khai thành công.

## Các tên cũ thường gặp

| Trước đây | Hiện tại |
|---|---|
| `docs/architecture.md` | [architecture/overview.md](architecture/overview.md) |
| `docs/architecture-research.md` | [architecture/research.md](architecture/research.md) |
| `docs/group-5-execution-plan.md` | [planning/execution-plan.md](planning/execution-plan.md) |
| `docs/design.md` | [ci-cd/design.md](ci-cd/design.md) |
| `docs/ci-cd-flow.md` | [ci-cd/pipeline.md](ci-cd/pipeline.md) |
| `docs/how-to-write-doc.md` | [templates/design-document.md](templates/design-document.md) |
| `llmops-model-eval-db-design/docs/design/` | Thiết kế ở [rag/](rag/); nguồn tự học ở [learning/](learning/); bản ban đầu ở [archive/](archive/README.md) |
| `llmops-model-eval-db-design/docs/reviews/` | [reviews/](reviews/) |
