# Hướng dẫn test RAG Prototype — GĐ2

**Phạm vi triển khai:** lệnh prototype/local ở đây chưa tạo dev/staging/production. Xem [thiết kế ba môi trường](../../docs/architecture/environments.md) cho namespace/data/credentials/release bindings và promotion; mock/CLI local không thay thế bằng chứng ba môi trường trên cluster.

Làm theo thứ tự 6 bước. Sau mỗi bước, kiểm tra kết quả rồi mới tiếp tục.

**Luồng demo:** văn bản → BKAI → Qdrant → Claude Haiku 4.5 / Bedrock → câu trả lời có nguồn.

Cần **Python 3.11**; từ bước 4 cần tài khoản AWS có quyền gọi Bedrock, từ bước 5 cần **Docker Desktop**. Bước 4–5 gọi API có tính phí token.

## Tổng hợp các test sẽ chạy

| Test | Embedding | Generator | Qdrant | Gọi AWS Bedrock thật? | Kỳ vọng |
|---|---|---|---|---|---|
| Tests hồi quy — bước 2 | Mock/fixtures | Mock/SDK giả lập | Memory/local | Không | Tests qua |
| Smoke test — bước 2 | Mock | Mock | Memory | Không | `DEMO_MOCK`, có contexts |
| Test BKAI — bước 3 | BKAI thật | Mock | Memory | Không | Vector 768 chiều, retrieval phù hợp |
| Test kết nối — bước 4 | Không dùng | Haiku 4.5 thật | Không dùng | Có, có phí token | Có phản hồi/token usage |
| Mẫu 1: có căn cứ — bước 5 | BKAI thật | Haiku 4.5 thật | Docker | Có, có phí token | `ANSWERED`, nội dung được nguồn hỗ trợ |
| Mẫu 2: ngoài phạm vi — bước 5 | BKAI thật | Haiku 4.5 thật | Docker | Có, có phí token | `INSUFFICIENT_EVIDENCE`, từ chối |

`--real-embedding --llm mock` chỉ dùng BKAI thật, chưa gọi Bedrock. Model BKAI có thể cần internet để tải lần đầu.

## 1. Chuẩn bị môi trường

Trong VS Code, mở **Terminal → New Terminal** tại **thư mục gốc repo đã clone** (nơi chứa `docs`, `pyproject.toml` và `llmops-model-eval-db-design`). Dùng đường dẫn tương đối, chạy được trong PowerShell và CMD:

```powershell
cd llmops-model-eval-db-design\rag_prototype
```

Nếu đã ở `llmops-model-eval-db-design`, chỉ dùng `cd rag_prototype`. Nếu đã ở `rag_prototype`, bỏ qua dòng `cd`. Không dùng đường dẫn ổ đĩa trên máy người khác.

Các lệnh Python sau dùng được trong cả PowerShell và CMD, **không cần activate venv**:

```cmd
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements_prototype.txt
```

Tạo `.env` nếu chưa có; không copy đè cấu hình đã điền:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Trong CMD, dùng `if not exist .env copy .env.example .env`.

**Tất cả lệnh tiếp theo chạy tại `rag_prototype`.** Mở terminal mới thì quay lại thư mục này; không cần cài lại thư viện.

## 2. Test code và luồng mock

```cmd
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe run_prototype.py --fast-test --qdrant-mode memory --limit-docs 1 --limit-articles 5
```

**Đạt khi:** tests qua, ingestion không lỗi, có contexts và trạng thái `DEMO_MOCK`. Mock chỉ kiểm tra luồng, chưa sinh đáp án pháp lý.

## 3. Test BKAI thật

```cmd
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm mock --qdrant-mode memory --limit-docs 1 --limit-articles 5 --output outputs/bkai-demo.json
```

Lần đầu cần internet để tải model; lần sau dùng cache ở `../.hf-cache`. Không cần GPU.

**Đạt khi:** có dòng `Model thật đã sẵn sàng`; `embedding_dim` bằng 768, `token_count_mode` là `bkai_tokenizer`, `max_input_tokens` không quá 224. Câu hỏi mặc định về tư cách nhà thầu cần truy xuất căn cứ ở Điều 5; đọc contexts để kiểm tra.

## 4. Cấu hình và test Bedrock

1. Mở [AWS Console](https://console.aws.amazon.com/), chọn region **us-east-1**, mở **Amazon Bedrock**.
2. Trong **Model catalog**, tìm **Claude Haiku 4.5**, hoàn tất yêu cầu truy cập nếu AWS hiển thị. Nếu thiếu quyền, nhờ người quản lý AWS của nhóm hỗ trợ.

### 4.3. Tạo API key trên Bedrock Console

Nếu đang ở **Playground** như ảnh hướng dẫn, key không nằm trong khung chat. Làm lần lượt:

1. Giữ region **United States (N. Virginia)** (`us-east-1`) ở góc trên bên phải.
2. Bấm **API keys** ở menu trái, ngay dưới **Model catalog**.
3. Chọn tab **Short-term API keys**, bấm **Generate short-term API keys**.
4. Copy giá trị key được tạo và dán vào `.env` ở bước dưới. Key dùng trong region tạo key, hết hạn theo phiên đăng nhập và tối đa 12 giờ; hết hạn thì tạo lại.

Nếu cần key dùng nhiều buổi: chọn tab **Long-term API keys**, bấm **Generate long-term API keys**, chọn thời hạn rồi bấm **Generate**. Loại này tạo IAM user kèm quyền và cần quyền IAM tương ứng; với một buổi demo, dùng short-term trước.

Nếu nút bị khóa hoặc AWS báo thiếu quyền, nhờ người quản lý AWS kiểm tra quyền của tài khoản. Key short-term kế thừa quyền hiện tại, không tự mở quyền model. Nếu nhóm đã cấp profile/SSO, có thể bỏ bước tạo key và dùng profile như hướng dẫn dưới.

Nguồn: [AWS — tạo Bedrock API key](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-generate.html).

### 4.4. Điền key và kiểm tra kết nối

Mở `.env`:

```cmd
notepad .env
```

Sửa các dòng tương ứng, không thay toàn bộ file:

```dotenv
AWS_REGION=us-east-1
BEDROCK_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0
AWS_BEARER_TOKEN_BEDROCK=DIEN_KEY_THAT_CUA_BAN
EMBEDDING_CACHE_PATH=../.hf-cache
```

Nếu dùng profile: để trống `AWS_BEARER_TOKEN_BEDROCK`, thêm `AWS_PROFILE=ten_profile_cua_ban`; với SSO, đăng nhập profile bằng AWS CLI trước. Chỉ dùng một cách xác thực. `.env` được Git bỏ qua; không chia sẻ key.

Lưu file, chạy:

```cmd
.\.venv\Scripts\python.exe check_bedrock.py
```

**Đạt khi:** nhận phản hồi và token usage, không lỗi xác thực/model. Tạo key không tự cấp quyền truy cập model.

## 5. Chạy đầy đủ và lưu hai ca demo

Mở Docker Desktop, chờ engine sẵn sàng:

```cmd
docker compose up -d
docker compose ps
```

**Đạt khi:** Qdrant đang chạy. Dashboard: [localhost:6333/dashboard](http://localhost:6333/dashboard).

Test câu có căn cứ (mặc định về tư cách nhà thầu):

```cmd
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm bedrock --qdrant-mode docker --limit-docs 1 --limit-articles 10 --output outputs/demo-answer.json
```

Test câu ngoài phạm vi:

```cmd
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm bedrock --qdrant-mode docker --limit-docs 1 --limit-articles 10 --question "Ai vô địch World Cup 2022?" --output outputs/demo-refusal.json
```

**Đạt khi:** ca đầu trả `ANSWERED`, nội dung được nguồn hỗ trợ và có citation; ca sau trả `INSUFFICIENT_EVIDENCE` và từ chối. Nếu kết quả khác, lưu lại để kiểm tra; chạy xong chưa đồng nghĩa demo đạt.

Muốn chat: dùng lệnh ca đầu, bỏ `--output outputs/demo-answer.json`, thêm `--interactive`; gõ `exit` để thoát. Mỗi câu hỏi có thể phát sinh phí Bedrock.

## 6. Đọc kết quả và bàn giao

Mở hai JSON trong `outputs/`:

| Trường | Cần kiểm tra |
|---|---|
| `ingestion` | Phạm vi, model/revision, snapshot và số chunks |
| `result.status` / `result.error` | Trả lời, từ chối hay lỗi |
| `result.answer` | Nội dung câu trả lời |
| `result.retrieved_contexts` / `result.citations` | Đọc căn cứ và đối chiếu từng kết luận |
| `result.latency_ms` / `result.token_usage` | Độ trễ query và token sử dụng |

**Hoàn tất prototype GĐ2 khi** tests qua, luồng thật chạy được và đã đọc đối chiếu hai ca demo. Ghi rõ phạm vi **1 văn bản `74/VBHN-VPQH`, 10 Điều đầu**, không phải toàn bộ 405 văn bản. Citation đúng ID chưa bảo đảm nội dung đúng; câu trả lời dựa trên snapshot đồ án.

Giữ output để bàn giao (Git bỏ qua `outputs/`). GĐ2 chưa yêu cầu Ragas/Judge hoặc Quality Gate chính thức. Gửi lệnh tests cho CI/CD và vị trí `RAGPipeline.query()` trong `pipeline.py` cho nhóm tracing.

## Demo API và Observability local

Bộ Phoenix/Prometheus/Grafana và API mock có hướng dẫn riêng tại [Observability và FinOps](../../docs/engineering/observability/README.md). Bản demo này build API trong Docker với mock embedding/LLM, không tải BKAI và không phát sinh phí model; nó kiểm tra đường đi trace/metrics/dashboard chứ không chứng minh chất lượng RAG thật.

```powershell
cd llmops-model-eval-db-design\rag_prototype
docker compose -f compose.yaml --profile observability up --build -d
docker compose -f compose.yaml --profile observability ps
```

Sau khi API sẵn sàng, gửi query tới `http://localhost:8000/ask`, rồi đối chiếu `trace_id` trong Phoenix, metrics ở Prometheus và dashboard Grafana. Giữ profile tắt nếu chỉ cần Qdrant cho các bước prototype thông thường. Khi dừng stack, dùng `docker compose -f compose.yaml --profile observability down`; không thêm `-v` nếu cần giữ volume local.

Dừng Docker khi xong, vẫn giữ dữ liệu volume:

```cmd
docker compose down
```

## Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| Không tìm thấy Python 3.11 | Cài Python 3.11, mở lại terminal. |
| Không tìm thấy corpus | Kiểm tra file và `CORPUS_PATH=../datasets_raw/bidding_knowledge_corpus.jsonl`. |
| BKAI báo thiếu file ở đường dẫn dài | Dùng `EMBEDDING_CACHE_PATH=../.hf-cache` hoặc đường dẫn tuyệt đối ngắn hơn. |
| Không tải được BKAI | Kiểm tra mạng/proxy; cache chưa đủ cần tải tiếp. Cảnh báo token/symlink riêng lẻ không đồng nghĩa tải thất bại. |
| Bedrock thiếu credentials/key hết hạn | Kiểm tra bước 4, cập nhật key/session rồi chạy lại. |
| `AccessDeniedException` | Nhờ người quản lý AWS kiểm tra quyền model, region và inference profile. |
| Không kết nối Qdrant | Kiểm tra Docker Desktop, `docker compose ps`, cổng 6333; xem log bằng `docker compose logs --tail 50 qdrant`. |
| `INCOMPLETE_RESPONSE` | Thử `LLM_MAX_TOKENS=2048` trong `.env`, chạy lại. |
| `INVALID_CITATION` | Đọc contexts/prompt và output; model thiếu hoặc dùng citation không hợp lệ. |
| Sửa `.env` không có tác dụng | Chạy lại chương trình; CLI và biến môi trường cùng tên được ưu tiên hơn `.env`. |

## Docker — kiểm tra trước khi chạy mẫu 2

`ResponseHandlingException` ngay sau khi BKAI sẵn sàng là lỗi khởi tạo/kết nối Qdrant, **không phải model từ chối đúng**. Mẫu 2 chỉ đạt khi trả `INSUFFICIENT_EVIDENCE` và câu từ chối; chưa gọi được pipeline thì chưa kiểm tra hành vi này.

1. Mở **Docker Desktop**, chờ engine chạy. Nếu terminal đang ở gốc repo, vào thư mục có `compose.yaml`:

```powershell
cd llmops-model-eval-db-design\rag_prototype
```

Nếu đã ở `llmops-model-eval-db-design`, dùng `cd rag_prototype`; nếu đã ở `rag_prototype`, không chạy lại dòng `cd`.

2. Bật Qdrant và kiểm tra trạng thái:

```cmd
docker version
docker compose -f compose.yaml up -d
docker compose -f compose.yaml ps
```

Service `qdrant` cần ở trạng thái chạy, có mapping cổng 6333. Nếu `docker version` không có phần Server hoặc báo không kết nối engine, xử lý Docker Desktop trước.

3. Mở [Qdrant dashboard](http://localhost:6333/dashboard). Kiểm tra HTTP:

```cmd
curl.exe --noproxy "*" http://localhost:6333/collections
```

Cần nhận JSON của Qdrant, không phải trang HTML hay lỗi kết nối. Trong `.env`, giữ `QDRANT_URL=http://localhost:6333`; cờ `--qdrant-mode docker` sẽ ghi đè `QDRANT_MODE=memory` khi chạy mẫu này.

4. Nếu bước 3 thành công, chạy lại mẫu 2:

```cmd
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm bedrock --qdrant-mode docker --limit-docs 1 --limit-articles 10 --question "Ai vô địch World Cup 2022?" --output outputs/demo-refusal.json
```

5. Nếu vẫn lỗi, xem log:

```cmd
docker compose -f compose.yaml logs --tail 50 qdrant
```

Nếu báo cổng 6333 đã dùng, đổi hai dòng trong `.env` thành `QDRANT_HTTP_PORT=6335` và `QDRANT_URL=http://localhost:6335`, chạy lại `docker compose -f compose.yaml up -d`, rồi kiểm tra dashboard/HTTP ở cổng 6335. Nếu HTTP hoạt động nhưng Python vẫn lỗi, cần xem nguyên nhân chi tiết của exception; không kết luận model từ chối đúng.

Khi xong mới dừng service bằng `docker compose -f compose.yaml down`.
