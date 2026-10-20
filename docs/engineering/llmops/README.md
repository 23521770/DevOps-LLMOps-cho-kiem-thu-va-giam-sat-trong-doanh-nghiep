# RAG, LLMOps và evaluation

Đọc [contract ba môi trường](../../architecture/environments.md) để tách app env khỏi split Dev/CI/Holdout, version/verify KB content và promote cùng semantic candidate. Bản HTML là export lịch sử, không chứa thiết kế ba môi trường mới.

**Phụ trách:** Trần Gia Phú; phối hợp Vân về report/gate, Kiệt về tracing/cost và Lân/Phúc về runtime/KB.

| Tài liệu | Nội dung |
|---|---|
| [Vòng đời LLMOps](llmops-lifecycle.md) | Đọc trước: flow thay đổi → evaluation → release → vận hành → học hỏi; tiêu chí, ưu tiên và bằng chứng cho CV |
| [RAG pipeline design](pipeline-design.md) | Ingestion, retrieval/generation, dữ liệu, evaluator và các lựa chọn baseline |
| [Phương án thay thế](alternatives.md) | Lựa chọn dự phòng; đọc các giới hạn trước khi áp dụng |
| [Bản HTML](pipeline-design.html) | Bản xuất chia sẻ theo thời điểm, không phải nguồn sửa độc lập |

Tài liệu được gom từ `docs/rag/`; ảnh vẫn ở [assets/](assets/). Code và cách chạy giữ tại [RAG prototype GUIDE](../../../llmops-model-eval-db-design/rag_prototype/GUIDE.md); đối soát dữ liệu xem [verify guide](../../../llmops-model-eval-db-design/verify/verify_evidence_README.md).

Ngưỡng/schema/budget cần thống nhất theo [kiến trúc chung](../../architecture/overview.md) và [audit](../../evidence/reports/project-audit-2026-10-16.md). Mock, output ví dụ và thiết kế không phải bằng chứng đạt chất lượng RAG thật.

Bản vòng đời LLMOps là đề xuất ngày 17/10/2026, tập trung vào quy trình và cách nghiệm thu. Chi tiết implementation RAG được bàn sau; bản này chưa chốt thay các ngưỡng/model trong thiết kế cũ.
