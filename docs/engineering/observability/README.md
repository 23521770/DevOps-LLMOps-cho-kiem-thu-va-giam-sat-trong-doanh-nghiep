# Observability và FinOps

**Bàn giao ba môi trường:** theo [environments.md](../../architecture/environments.md), thêm nhãn `environment=dev|staging|production` từ config/scrape tin cậy và `traffic_class` cho metrics; env/release identity cho logs/traces/usage. Dashboard/SLI/alerts tách từng env, không gộp lỗi inject staging thành production. Shared backend cần quyền đọc nội dung phù hợp, không chỉ nhãn. Kiệt cùng Phú/Phúc nghiệm thu ENV-09 và theo dõi production khi fault staging.

**Phụ trách:** Dương Gia Kiệt; phối hợp Phú về instrumentation, Phúc về SLI/alert/recovery và Lân về tài nguyên/chi phí AWS.

Đây là nơi đặt tài liệu tracing, logs, metrics, dashboards/alerts và cost tracking khi triển khai. Bắt đầu từ:

- [Observability và experiment tracking](../../architecture/overview.md#14-observability-và-experiment-tracking).
- [Reliability, health và SLO](../../architecture/overview.md#15-reliability-health-và-slo).
- [Capacity và chi phí](../../architecture/overview.md#16-capacity-scaling-và-chi-phí), [ràng buộc AWS](../../architecture/aws-account-constraints.md).
- [Hiện trạng đã kiểm tra](../../evidence/reports/project-audit-2026-10-16.md).

README này chỉ định hướng phạm vi. Khi có triển khai, ghi datasource, version/config, request/trace và bằng chứng kiểm tra. Không dùng dashboard mẫu hoặc metric chưa instrument làm kết quả thực tế; chỉ đưa stack lên theo tài nguyên/ngân sách đã đo.
