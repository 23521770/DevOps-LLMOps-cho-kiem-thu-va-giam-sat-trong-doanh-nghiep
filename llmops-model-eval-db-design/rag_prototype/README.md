# RAG — demo local và runtime bàn giao

**Owner:** Phú. Thư mục này chứa cùng một bộ code phát triển từ prototype GĐ2 đến runtime GĐ3. Demo nhỏ dùng CLI; API mở manifest KB đã ready và không ingest lúc startup.

| Bạn muốn làm gì? | Đọc ở đâu? |
|---|---|
| Cài Python, chạy mock, BKAI và demo Bedrock từ source | [GUIDE_LOCAL.md](GUIDE_LOCAL.md) |
| Nhận bundle KB, chạy Docker CPU, restore và kiểm HTTP | [GUIDE_HANDOFF.md](GUIDE_HANDOFF.md) |
| Biết việc cần làm cho issue CI và lộ trình evaluation | [TO_DO_STAGE.md](../TO_DO_STAGE.md) |
| Chạy Phoenix, Prometheus và Grafana local | [Hướng dẫn observability](../../docs/engineering/observability/README.md) |
| Xem nghiệm thu chung | [Checklist của nhóm](../../docs/evidence/README.md) |
| Test API Docker đang bật, có preflight/ledger cho Haiku thật | [Verify guide](../verify/verify_evidence_README.md#test-rag-docker-đang-chạy), entrypoint `smoke_http.py` |
| GĐ4: thu output RAG rồi chấm Ragas/Behavior bằng worker riêng | [Evaluation README](../evaluation/README.md); không cài evaluator vào API |
| So tài nguyên BKAI và phương án Gemini Embedding 2 | [MODEL_GEMINI_CHANGING.md](../MODEL_GEMINI_CHANGING.md), phân tích/đề xuất, chưa chuyển provider |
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
- `bedrock_budget.py`: paid API yêu cầu SQLite ledger được khởi tạo trước trên storage bền vững; giới hạn lượt và dự toán từng request. [Cách chuẩn bị và giới hạn](GUIDE_HANDOFF.md#chuẩn-bị-ngân-sách-cho-api-bedrock).
- Prompt source hiện là `bidding-grounded-v5-citation-list`: thêm danh sách citation ID chính xác để model chép đúng; giữ kiểm lỗi citation lạ. Image/API v4 đang chạy không tự nhận thay đổi này, cần build/smoke lại khi bàn giao bản mới.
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

## Chạy job CI local

Build trên Jenkins rootless dùng runner riêng `ci/build-scan-rag.py` và cờ `BUILD_RAG_IMAGE`, không thay đường Compose/Docker local bên dưới. [Runbook RAG CI](../../infrastructure/jenkins/README.md#910-buildquét-rag-và-thử-quality-gate-không-gọi-model) mô tả Plan, guard RAM/disk, quét Wolfi/Python và metadata. Runner chưa publish hoặc restore/smoke bundle thật; không suy từ image build PASS thành chất lượng RAG hay nghiệm thu toàn job 4 GiB.

Từ `llmops-model-eval-db-design/`, sau khi nhận bundle KB theo GUIDE_HANDOFF, chạy:

```powershell
python -m rag_prototype.ci_job --bundle artifacts/kb-release --output-dir artifacts/ci/pass-new --project rag-ci-pass-new
```

Runner tự build, test, restore, kiểm API/restart và dọn containers/volumes riêng. Generator mock, không gọi model có phí. Báo cáo nằm trong output đã chọn; exit 0 = PASS, 1 = FAIL, 2 = lỗi. Output/project phải mới.

Kiểm FAIL cùng image: chạy lệnh trên với output/project mới, thêm `--candidate-report artifacts/ci/pass-new/report.json --expected-snapshot intentionally-wrong`; kết quả phải exit 1. Trên agent đích thêm `--require-agent-envelope`; laptop lớn hơn bị chặn. Số đo laptop chưa thay nghiệm thu toàn job 2 vCPU/4 GiB/disk hoặc Jenkins.

## Candidate vá dependency — cần review

Nhánh review dùng Wolfi/Python 3.11 pin version, Torch `2.10.0+cpu`, FastAPI/Starlette và các dependency đã cập nhật; Dockerfile chạy test fixture/mock và bỏ pip khỏi runtime cuối. Đây là source đang review, không phải bằng chứng image mới đã build, scan hoặc phát hành. Kết quả scan cũ trên agent khác cần được chạy lại cho đúng image và dữ liệu lỗ hổng hiện tại.

Ngày 05/12, Jenkins #18 build RAG thành công nhưng Trivy chặn 4 HIGH ở hai thư viện OpenSSL `4.0.3-r8`. Dockerfile bổ sung pin `openssl-4.0-libcrypto` và `openssl-4.0-libssl` ở `4.0.4-r0`, đã có trong APK index Wolfi qua HTTPS. Python/Torch, model và recipe KB giữ nguyên; cần build/quét lại toàn image bằng Jenkins sau khi bản vá được review/merge. Không bỏ finding hoặc đổi ngưỡng scan để phát hành.

Nếu mạng build có CA nội bộ đã được tổ chức tin cậy, truyền tùy chọn BuildKit `--secret id=build_ca,src=<CA_BUNDLE>` khi build; CA chỉ được mount ở hai bước tải dependency và không được copy vào runtime. Khi không dùng CA riêng, build dùng trust store mặc định. Không tắt xác minh TLS.

**KB cũ chưa dùng được với runtime này:** recipe của snapshot ghi phiên bản Torch và `load_manifest()` kiểm tra khớp. Bundle `65c7ce8fa7e2d77edb28` ghi Torch 2.7.1; runtime 2.10.0 sẽ từ chối bundle đó. Phú là owner KB/model: cần quyết định và tạo/kiểm bundle mới với runtime đã vá, không sửa tay recipe/snapshot ID hoặc bỏ guard. Dùng generator mock khi ingest/test, không cần gọi Bedrock. Việc build/scan và đánh giá retrieval phải kiểm riêng.

## Pilot image ECR Sydney

Owner Lân (registry), Phú (RAG), Vân (CI review). Script `scripts/publish_sydney_candidate.py` là pilot chạy bởi người vận hành, **không phải Jenkins pipeline**. Nó pin account `685623625363`, region `ap-southeast-2`, repository `nt548-g5-rag-api`; script Singapore `Dockerfile.runtime` cũ không dùng cho candidate này. Không truyền API key trong lệnh hoặc Git.

Điều kiện: Python 3.12+, Git, Docker Desktop linux/amd64, image `aquasec/trivy:0.76.2`, AWS CLI/profile hợp lệ, đủ bộ nhớ/dung lượng và quyền ECR. Trước Plan, review/merge thay đổi, fetch `origin/main` và dùng checkout sạch có HEAD đúng `origin/main` local. Guard này không tự chứng minh PR đã được duyệt; cần kiểm review và fetch thật. Source build lấy từ `git archive` của commit, không lấy file `.env` hoặc file chưa track trong máy. Dockerfile chạy mock tests. Trivy kiểm Wolfi và Python, không bỏ CVE chưa có bản vá; Plan dừng nếu có HIGH/CRITICAL hoặc scan thiếu. Scan chỉ là kết quả tại thời điểm chạy.

Ví dụ PowerShell từ gốc checkout đã review (receipt và báo cáo phải ngoài repo):

```powershell
$receipt = Join-Path $env:LOCALAPPDATA 'nt548/rag-sydney-release/plan.json'
$ca = Join-Path $env:LOCALAPPDATA 'nt548-aws-ca-bundle.pem'
python llmops-model-eval-db-design/rag_prototype/scripts/publish_sydney_candidate.py --action plan --aws-profile nt548-new --ca-bundle $ca --receipt $receipt
```

Plan đọc AWS, build và scan local, tạo receipt mới; chưa login/push. Nếu Plan đạt, đọc receipt/report và review phạm vi. Sau đó người vận hành **chủ động** chạy cùng lệnh, đổi `--action plan` thành `--action apply`; script đối chiếu commit/image/account, quét lại rồi mới tag và push. `--action verify` chỉ đọc ECR và so digest với receipt. Các lệnh trả 0 thành công, 1 lỗi; nếu push xong mà chưa nhận digest hoặc tag đã tồn tại, dừng đối soát, không xóa tag hoặc tự push lại. Receipt chưa có digest sẽ cần đối soát thủ công sau lỗi giữa chừng.

Quét fixture offline: `python -m unittest discover -s llmops-model-eval-db-design/rag_prototype/tests -p test_publish_sydney_candidate.py -v`. Chưa coi fixtures là chạy thật hoặc hoàn thiện CI/CD. Image candidate trên registry chưa chứng minh KB thật tương thích, Pod kéo được image, quality gate hoặc deployment.
