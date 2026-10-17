# Kiểm tra bảo toàn tài liệu trước khi merge — 17/10/2026

**Phạm vi:** nhánh `docs/project-guide-20261016` so với `origin/main` sau khi fetch ngày 17/10/2026. Đây là kết quả kiểm tra repository và tài liệu, không phải bằng chứng ứng dụng hoặc hạ tầng đã chạy.

## Snapshot và cách kiểm tra

- Main đối chiếu: `f1757ae9ea9f9cc0e2fde28a008ed326094dfb2c`.
- Docs trước khi bổ sung bản lưu và báo cáo này: `8b303886ceed7af38811602ffa5a8e0a2157ed4d`.
- Working tree sạch trước khi kiểm tra. `git fetch origin` thành công; local main trùng `origin/main`, nhánh docs trùng nhánh remote.
- `git merge-base --is-ancestor origin/main HEAD`: exit code 0. Main là tổ tiên của nhánh docs, không có commit riêng trên main cần hòa giải.
- `git merge-tree --write-tree origin/main HEAD`: exit code 0, không có conflict; cây kết quả là `0404413169f7aae76e7c198aa03575a1ff0e2979`. Đây là lần thử trước khi thêm bản lưu và báo cáo này.
- Đối chiếu danh sách từ `git ls-tree -r`, rename bằng `git diff --find-renames=40%`, Git blob ID của file không phải Markdown và diff từng Markdown cũ với vị trí mới.

## Kết quả bảo toàn

| Kiểm tra | Kết quả |
|---|---|
| File đã được Git theo dõi trên main gốc | 60/60 có vị trí tương ứng sau tổ chức lại |
| Markdown gốc | 20/20 còn hiện diện, gồm 16 file chuyển vị trí và 4 hướng dẫn/README sửa tại chỗ |
| File không phải Markdown | 40/40 giữ nguyên Git blob; gồm code, workflow, cấu hình, dữ liệu, notebook và tài sản tài liệu |
| Tài liệu/tài sản chuyển vị trí | 20 file: 16 Markdown, 3 ảnh và 1 HTML |
| Thư mục cấp đầu của `docs/` | Đúng 6 thư mục: `project`, `architecture`, `engineering`, `evidence`, `reference`, `archive` |
| Thư mục chuyên môn giữ lại | `engineering/devsecops`, `gitops`, `infrastucture`, `llmops`, `observability` |
| Liên kết tài liệu sau bổ sung bản lưu và báo cáo này | 42 Markdown, 320 liên kết nội bộ và 32 anchor được kiểm tra; 0 lỗi |
| Sơ đồ LLMOps | Mermaid nhúng trùng file `.mmd`; Excalidraw có 69 phần tử native, ID/binding hợp lệ |

Các Markdown cũ không phải tất cả đều giống từng byte: có bổ sung bối cảnh/trạng thái, sửa liên kết, đường dẫn và điều hướng README. Đã đọc diff các file này; nội dung thiết kế, phân công và review gốc được giữ, không phát hiện phần nội dung chuyên môn bị xóa ngoài ý muốn.

Một trường hợp cần bổ sung là `docs/how-to-write-doc.md`: nhánh docs trước đó thay file này bằng [mẫu mới](../../reference/design-document-template.md), nên Git hiển thị một file bị xóa. Để giữ cả metadata lịch sử, đã lưu lại **nguyên byte bản trên main gốc** tại [initial-document-template.md](../../archive/planning/initial-document-template.md). Mẫu mới vẫn là mẫu dùng cho tài liệu tiếp theo.

## Đường dẫn cũ → mới

Đường dẫn cũ dưới đây là vị trí trên main gốc; các liên kết trỏ đến vị trí hiện tại.

| Đường dẫn cũ | Vị trí hiện tại |
|---|---|
| `docs/design.md` | [CI/CD design](../../engineering/devsecops/ci-cd-design.md) |
| `docs/ci-cd-flow.md` | [CI/CD pipeline](../../engineering/devsecops/pipeline.md) |
| `docs/git-workflow.md` | [Git workflow](../../engineering/devsecops/git-workflow.md) |
| `docs/how-to-write-doc.md` | [Bản mẫu ban đầu](../../archive/planning/initial-document-template.md) |
| `docs/sre/sre-architecture.md` | [SRE architecture](../../engineering/gitops/sre-architecture.md) |
| `docs/sre/sre-health-checks.md` | [Health checks](../../engineering/gitops/health-checks.md) |
| `docs/sre/sre-reliability-strategy.md` | [Reliability strategy](../../engineering/gitops/reliability-strategy.md) |
| `llmops-model-eval-db-design/docs/design/overview.md` | [Tổng quan ban đầu](../../archive/planning/initial-project-overview.md) |
| `llmops-model-eval-db-design/docs/design/task.md` | [Phân công LLMOps ban đầu](../../archive/planning/llmops-responsibilities.md) |
| `llmops-model-eval-db-design/docs/design/first_raw_prompt.md` | [Prompt ban đầu](../../archive/rag/initial-prompt.md) |
| `llmops-model-eval-db-design/docs/design/Report_LLMOPS_DESIGN.md` | [Thiết kế LLMOps ban đầu](../../archive/rag/llmops-design-2026-10-04.md) |
| `llmops-model-eval-db-design/docs/design/prompt_architect1.jpg` | [Ảnh kiến trúc ban đầu](../../archive/rag/assets/architecture-prompt.jpg) |
| `llmops-model-eval-db-design/docs/design/backup_design.md` | [Phương án thay thế](../../engineering/llmops/alternatives.md) |
| `llmops-model-eval-db-design/docs/design/rag_pipeline_design_report.md` | [Thiết kế pipeline](../../engineering/llmops/pipeline-design.md) |
| `llmops-model-eval-db-design/docs/design/rag_pipeline_design_report_share.html` | [Bản xuất HTML](../../engineering/llmops/pipeline-design.html) |
| `llmops-model-eval-db-design/docs/design/RAG Pipeline Architecture and Evaluation Flow.png` | [Ảnh pipeline/evaluation](../../engineering/llmops/assets/pipeline-evaluation.png) |
| `llmops-model-eval-db-design/docs/design/mermaid-diagram.png` | [Ảnh RAG](../../engineering/llmops/assets/rag-diagram.png) |
| `llmops-model-eval-db-design/docs/design/overview_knowledge.md` | [Tài nguyên tự học](../../reference/llmops-resources.md) |
| `llmops-model-eval-db-design/docs/reviews/rag_prototype_gd2_review.md` | [Review prototype GĐ2](rag-prototype-gd2.md) |
| `llmops-model-eval-db-design/docs/reviews/rag_cicd_alignment_gd2_2026-10-11.md` | [Đối chiếu RAG–CI/CD](rag-ci-cd-alignment-gd2-2026-10-11.md) |

Bốn Markdown sửa tại chỗ là `llmops-model-eval-db-design/README.md`, `rag_prototype/README.md`, `rag_prototype/GUIDE.md` và `verify/verify_evidence_README.md` trong module đó. Thay đổi tập trung vào liên kết tài liệu và hướng dẫn đường dẫn chạy từ repo.

## Giới hạn

Kiểm tra link chỉ xét liên kết tương đối và anchor trong repo; không xác nhận nội dung hoặc quyền truy cập URL bên ngoài. Kiểm tra này không chạy lại test ứng dụng, benchmark RAG, model API hoặc hạ tầng AWS vì không có thay đổi source/config/runtime trong phạm vi merge tài liệu. Những hạn chế triển khai đã biết vẫn được ghi trong [audit ngày 16/10](project-audit-2026-10-16.md).
