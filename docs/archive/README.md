# Lịch sử và quyết định đã thay thế

Archive chỉ giữ thông tin cần để giải thích quyết định, sự cố và kết quả cũ. Hiện trạng theo [checklist chung](../evidence/README.md); thiết kế đang dùng ở [architecture](../architecture/overview.md) và [engineering](../engineering/README.md).

## Ba bản lịch sử theo chủ đề

| Chủ đề | Nội dung còn cần tra cứu |
|---|---|
| [AWS và node](reports/infrastructure-history.md) | Bootstrap, network, discovery, EC2 plan/apply, incident terminate, recovery và preflight; phân biệt log người vận hành/API/mock |
| [Automation](reports/automation-history.md) | Kết quả test theo mốc, guardrails, tách thư viện và CI còn thiếu; không sao chép hướng dẫn chạy |
| [RAG và CI](reports/rag-review-history.md) | Lỗi trước sửa, kết quả sau sửa, lệch contract, root pytest và giới hạn mock/model thật |

Trường hợp SSH key cũ được ghi tại [runbook và lịch sử xử lý](../engineering/devsecops/leaked-ssh-key-runbook.md#incident-2026-10-20). Không giữ hai report khác nhau cho cùng sự việc.

<a id="platform"></a>
## Quyết định đã thay thế

| Mốc | Quyết định / lý do | Nguồn hiện hành |
|---|---|---|
| 16–17/10/2026 | Các bản đầu dùng EKS, private workers/NAT và dự toán control plane. Các phương án đó đã bị thay khi nhóm chọn tự quản lý trên ba EC2 | [AWS constraints](../architecture/aws-account-constraints.md), [network design](../engineering/infrastucture/network-design.md) |
| 20/10/2026 | Chốt AWS, 1 control plane + 2 workers, bỏ EKS. Terraform sở hữu AWS; không tự suy IAM/EKS integration còn dùng nguyên | [Baseline Kubernetes](../engineering/infrastucture/kubernetes-on-ec2.md) |
| 20/10/2026 | Bắt buộc dev/staging/production; thầy chưa yêu cầu ba cluster. Nhóm chọn shared cluster/ba namespace và phải chứng minh cách ly, không chỉ tạo namespace trống | [Environments](../architecture/environments.md) |
| 20/10/2026 | CI/CD cũ thiếu dev, có schema/ngưỡng và thứ tự evaluation/publish chưa thống nhất. Dùng candidate build một lần, dev smoke, gate rồi promotion; không giữ hai contract | [CI/CD design](../engineering/devsecops/ci-cd-design.md) |
| 21/10/2026 | Chọn Ansible từ Ubuntu WSL giữa Terraform và Argo CD; chưa có playbooks chỉ vì đã chọn công cụ | [Ansible design](../engineering/infrastucture/ansible-bootstrap.md) |

Model/provider, schema evaluation và policy do Phú/Vân chốt theo pilot; thông số trong bản RAG đầu tháng 10 không tự thành cấu hình cuối. [RAG design](../engineering/llmops/pipeline-design.md) và [vòng đời LLMOps](../engineering/llmops/llmops-lifecycle.md) giữ phần đang được tham khảo.

<a id="docs-history"></a>
## Các mốc rà soát tài liệu

| Mốc | Kết quả và phạm vi cần giữ |
|---|---|
| 16/10/2026 | Snapshot main f1757ae: 39 tests ở các bộ riêng đạt, root pytest collection fail; chi tiết tại [lịch sử RAG/repository](reports/rag-review-history.md#repository-16-10). Không phải cloud PASS |
| 17/10/2026 | Đối chiếu main f1757ae với nhánh docs: 60/60 file có vị trí tương ứng, 40 non-Markdown giữ blob; merge-tree không conflict ở mốc kiểm. Không xác nhận merge/remote hiện tại |
| 20/10/2026 — Terraform guide | 27 file ví dụ được dựng tạm; WSL init backend-disabled/validate 0 errors/0 warnings. Windows provider mTLS bị chặn; không hạ TLS, không dùng AWS credentials hoặc Plan/Apply. Sau đó ví dụ chuyển root lab sang shared và validate lại trên WSL |
| 20/10/2026 — ba môi trường | 52 Markdown, 459 link, 54 anchors và 29 diagrams được kiểm ở mốc đó; thiết kế được đồng bộ, chưa triển khai ba môi trường AWS |
| 22/10/2026 | Lượt đầu dời report nhưng còn 83 Markdown. Theo yêu cầu tiếp theo, gộp bằng chứng theo chủ đề, giữ một thiết kế chính và xóa các bản đã thay thế; kết quả kiểm cuối ở checklist |

Các số liệu trên là lịch sử có phạm vi, không phải test được chạy lại khi chỉnh tài liệu. Bài học Terraform đầy đủ giữ ở [reference](../reference/terraform-practical-guide.md); ví dụ trong đó không thay source triển khai.

## Quy tắc giữ lại

- Kết quả lặp lại cập nhật checklist và dẫn run/artifact; không sinh thêm một Markdown audit theo lượt.
- Chỉ tạo bản ghi riêng cho incident/quyết định có thông tin chưa có chỗ phù hợp.
- Prompt tư vấn, template cũ, bản thiết kế EKS/CI/RAG bị thay thế và README chuyển hướng đã được loại bỏ khi nội dung cần thiết có nguồn chính.
- Sơ đồ đang dùng ở [high-level architecture](../architecture/llmops-high-level.md) và [RAG assets](../engineering/llmops/assets/); bản HTML v2.6/ảnh tham khảo ban đầu đã bỏ khi nguồn hiện hành thay thế.
