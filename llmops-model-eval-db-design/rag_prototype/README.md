# RAG — demo local và runtime bàn giao

**Owner:** Phú. Thư mục này chứa cùng một bộ code phát triển từ prototype GĐ2 đến runtime GĐ3. Demo nhỏ dùng CLI; API mở manifest KB đã ready và không ingest lúc startup.

| Bạn muốn làm gì? | Đọc ở đâu? |
|---|---|
| Cài Python, chạy mock, BKAI và demo Bedrock từ source | [GUIDE_LOCAL.md](GUIDE_LOCAL.md) |
| Nhận bundle KB, chạy Docker CPU, restore và kiểm HTTP | [GUIDE_HANDOFF.md](GUIDE_HANDOFF.md) |
| Biết việc cần làm cho issue CI và lộ trình evaluation | [TO_DO_STAGE.md](../TO_DO_STAGE.md) |
| Chạy Phoenix, Prometheus và Grafana local | [Hướng dẫn observability](../../docs/engineering/observability/README.md) |
| Xem nghiệm thu chung | [Checklist của nhóm](../../docs/evidence/README.md) |

## Luồng RAG và thành phần

```text
Corpus → chunking → BKAI → Qdrant → contexts → generator → answer/citations
```

- `chunker.py`, `embeddings.py`: chia Điều/Khoản, giữ text gốc/span; BKAI vector 768 chiều. Cấu hình baseline tối đa 224 tokens/chunk, overlap 32; không tự fallback sang mock.
- `vector_store.py`, `pipeline.py`: truy xuất theo snapshot, lọc nguồn khi câu hỏi nêu rõ số hiệu/Điều, xây contexts và kiểm citation.
- `generator.py`: generator mock hoặc provider thật; baseline Haiku qua Bedrock. Gọi Bedrock có phí.
- `snapshots.py`, `kb_transfer.py`: manifest/identity, build và chuyển KB bằng export/restore/verify.
- `run_prototype.py`: CLI `preflight`, `demo`, `ingest`, `query`, `verify`.
- `service.py`: `/ask`, `/health/live`, `/health/ready`, `/version`, `/metrics`.
- `observability.py`, `observability/`: hooks telemetry và cấu hình stack local.

Corpus là `../datasets_raw/bidding_knowledge_corpus.jsonl`; QA/đáp án chuẩn không nạp vào Qdrant. Demo mặc định chỉ lấy 1 văn bản/10 Điều; runtime full dùng bundle/manifest xác định. Giới hạn snapshot và kết quả local xem [kế hoạch Phú](../TO_DO_STAGE.md), không suy từ demo thành nghiệm thu production.

## Lệnh tra cứu nhanh

Từ gốc repo, sau khi tạo `.venv` và cài dependencies theo [guide local](GUIDE_LOCAL.md), chạy:

```powershell
cd llmops-model-eval-db-design/rag_prototype
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe run_prototype.py --fast-test --qdrant-mode memory --limit-docs 1 --limit-articles 5
```

Hai lệnh này dùng fixtures/mock, không tải BKAI hoặc gọi model có phí. Để kiểm retrieval thật và API bằng Docker, làm theo [guide bàn giao](GUIDE_HANDOFF.md); cần nhận bundle trước. Đây là lệnh local hiện có, chưa phải contract Jenkins đã nghiệm thu trên agent 4 GiB.

## Đọc kết quả

- `ANSWERED`: có câu trả lời; citation đúng ID chưa chứng minh mọi claim đúng hoặc đầy đủ.
- `INSUFFICIENT_EVIDENCE`: thiếu căn cứ; có thể do nguồn không có hoặc retrieval chưa lấy đủ.
- `DEMO_MOCK`: generator mock, đọc contexts để kiểm luồng; xem `embedding_mode` để biết embedding thật hay mock.
- `ERROR`: lỗi thực thi; kiểm trường `error`.
- Output có contexts, sources/citations, snapshot/model/prompt/retriever, latency và usage. CLI exit `0` là thực thi hoàn tất, `2` là lỗi, `130` là dừng; exit 0 chưa phải đạt quality gate.

`.env`, `.venv`, cache, outputs và artifacts giữ local, không đưa secrets vào Git. Các lệnh local chưa tạo dev/staging/production; binding môi trường và deployment theo [thiết kế chung](../../docs/architecture/environments.md), Argo CD sở hữu deploy.
