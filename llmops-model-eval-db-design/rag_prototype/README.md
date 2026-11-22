# RAG — demo local và runtime bàn giao

**Owner:** Phú. Thư mục này chứa cùng một bộ code phát triển từ prototype GĐ2 đến runtime GĐ3. Demo nhỏ dùng CLI; API mở manifest KB đã ready và không ingest lúc startup.

| Bạn muốn làm gì? | Đọc ở đâu? |
|---|---|
| Cài Python, chạy mock, BKAI và demo Bedrock từ source | [GUIDE_LOCAL.md](GUIDE_LOCAL.md) |
| Nhận bundle KB, chạy Docker CPU, restore và kiểm HTTP | [GUIDE_HANDOFF.md](GUIDE_HANDOFF.md) |
| Biết việc cần làm cho issue CI và lộ trình evaluation | [bàn giao và việc còn mở](../HANDOVER.md) |
| Chạy Phoenix, Prometheus và Grafana local | [Hướng dẫn observability](../../docs/engineering/observability/README.md) |
| Xem nghiệm thu chung | [Checklist của nhóm](../../docs/evidence/README.md) |
| Test API Docker đang bật, có preflight/ledger cho Haiku thật | [Verify guide](../verify/verify_evidence_README.md#test-rag-docker-đang-chạy), entrypoint `smoke_http.py` |
| GĐ4: thu output RAG rồi chấm Ragas/Behavior bằng worker riêng | [Evaluation README](../evaluation/README.md); không cài evaluator vào API |
| So tài nguyên BKAI và phương án Gemini Embedding 2 | [đối chiếu BKAI/Gemini ngày 01/11](../../docs/evidence/README.md), phân tích/đề xuất, chưa chuyển provider |
| Build/test/restore/HTTP/restart bằng job CI riêng, không phí model | [Chạy job CI local](#chạy-job-ci-local), `python -m rag_prototype.ci_job` |

## Luồng RAG và thành phần

```text
Corpus → chunking → BKAI → Qdrant → contexts → generator → answer/citations
```

- `chunker.py`, `embeddings.py`: chia Điều/Khoản, giữ text gốc/span; BKAI vector 768 chiều. Cấu hình baseline tối đa 224 tokens/chunk, overlap 32; không tự fallback sang mock.
- `retrieval.py`: chọn contexts, ưu tiên khoản được hỏi rõ, bổ sung một hop khoản dẫn chiếu cùng Điều; giới hạn top-k, không chứa QA/gold.
- `vector_store.py`, `pipeline.py`: I/O Qdrant theo snapshot và điều phối RAG; citation/schema vẫn kiểm ở pipeline.
- `fixtures/runtime-smoke.v1.json`, `smoke_contract.py`: một bộ tám câu từ Dev/Behavior ready v1.1, assertions nguồn/citation/status; không đưa gold vào model.
- `smoke_http_mock.py`: HTTP retrieval thật/generator mock, chặn paid server trước query; `smoke_runtime.py` là CLI chung và ledger.
- `ci_job.py`: điều phối job; `ci_docker.py`: Docker commands/preflight/cleanup; `ci_metrics.py`: đo tài nguyên và phân biệt laptop với agent nghiệm thu. `compose.ci.yaml` cách ly volumes/network, không nhận model credentials.
- `generator.py`: generator mock hoặc provider thật; baseline Haiku qua Bedrock. Gọi Bedrock có phí.
- Prompt source hiện là `bidding-grounded-v5-citation-list`: thêm danh sách citation ID chính xác để model chép đúng; giữ kiểm lỗi citation lạ. Image/API v4 đang chạy không tự nhận thay đổi này, cần build/smoke lại khi bàn giao bản mới.
- `snapshots.py`, `kb_transfer.py`: manifest/identity, build và chuyển KB bằng export/restore/verify.
- `run_prototype.py`: CLI `preflight`, `demo`, `ingest`, `query`, `verify`.
- `service.py`: `/ask`, `/health/live`, `/health/ready`, `/version`, `/metrics`.
- `observability.py`, `observability/`: hooks telemetry và cấu hình stack local.

Corpus là `../datasets_raw/bidding_knowledge_corpus.jsonl`; QA/đáp án chuẩn không nạp vào Qdrant. Demo mặc định chỉ lấy 1 văn bản/10 Điều; runtime full dùng bundle/manifest xác định. Giới hạn snapshot và kết quả local xem [bàn giao và việc còn mở](../HANDOVER.md), không suy từ demo thành nghiệm thu production.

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

## Chạy job CI local

Từ `llmops-model-eval-db-design/`, sau khi nhận bundle KB theo GUIDE_HANDOFF, chạy:

```powershell
python -m rag_prototype.ci_job --bundle artifacts/kb-release --output-dir artifacts/ci/pass-new --project rag-ci-pass-new
```

Runner tự build, test, restore, kiểm API/restart và dọn containers/volumes riêng. Generator mock, không gọi model có phí. Báo cáo nằm trong output đã chọn; exit 0 = PASS, 1 = FAIL, 2 = lỗi. Output/project phải mới.

Để tạo và kiểm gói KB cho image Torch 2.10.0, dùng `--handoff-image` với image bất biến đã có trên Docker local. [Quy trình tạo bundle bàn giao](GUIDE_LOCAL.md#xuất-bundle-kb-cho-một-phiên-bản-bàn-giao).

Kiểm FAIL cùng image: chạy lệnh trên với output/project mới, thêm `--candidate-report artifacts/ci/pass-new/report.json --expected-snapshot intentionally-wrong`; kết quả phải exit 1. Trên agent đích thêm `--require-agent-envelope`; laptop lớn hơn bị chặn. Số đo laptop chưa thay nghiệm thu toàn job 2 vCPU/4 GiB/disk hoặc Jenkins.
