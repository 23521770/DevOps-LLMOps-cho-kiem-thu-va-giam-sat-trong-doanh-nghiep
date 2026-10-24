# RAG Prototype — Giai đoạn 2

**Phạm vi triển khai:** lệnh prototype/local ở đây chưa tạo dev/staging/production. Xem [thiết kế ba môi trường](../../docs/architecture/environments.md) cho namespace/data/credentials/release bindings và promotion; mock/CLI local không thay thế bằng chứng ba môi trường trên cluster.

> **Đọc [GUIDE.md](GUIDE.md) để cài đặt, cấu hình AWS/Docker và thực hiện từng bước đúng thứ tự.** README này giới thiệu kiến thức prototype và các lệnh cơ bản để tra cứu nhanh.
>
> Để chạy API demo cùng Phoenix, Prometheus và Grafana, xem [hướng dẫn Observability/FinOps](../../docs/engineering/observability/README.md).

## Prototype làm gì?

```text
Corpus pháp luật → chia chunks → BKAI embedding → Qdrant retrieval
                → contexts → Haiku 4.5 / Bedrock → câu trả lời và citation
```

- **Corpus:** `../datasets_raw/bidding_knowledge_corpus.jsonl`; mẫu mặc định lấy 1 văn bản, 10 Điều đầu. QA/đáp án chuẩn không nạp vào Qdrant.
- **Chunking:** theo Điều/Khoản, tối đa 224 tokens sau PyVi gồm header/special tokens, overlap tối đa 32 tokens.
- **BKAI:** tạo vector 768 chiều, CPU mặc định; cache `../.hf-cache`, không tự fallback mock khi tải model lỗi.
- **Qdrant:** hỗ trợ memory/local/Docker; tách collection mock/BKAI, lọc snapshot vừa nạp. Retrieval lấy 8 ứng viên, bỏ đoạn gần trùng, giữ tối đa 4 contexts.
- **Generator:** Haiku 4.5 trên AWS Bedrock sinh đáp án; mock chỉ hiển thị retrieval. Citation hợp lệ chưa chứng minh nội dung đúng hoặc đầy đủ.
- **Phạm vi GĐ2:** demo luồng và ghi nhận hạn chế. Ragas/Judge, baseline và Quality Gate chính thức thuộc giai đoạn sau.

## Vào đúng thư mục

Mở terminal tại **thư mục gốc repo đã clone**, nơi chứa hai thư mục sau:

```text
<repo-root>/
├── docs/                       # Tài liệu chung của nhóm
└── llmops-model-eval-db-design/
    └── rag_prototype/            # Chạy các lệnh demo tại đây
```

Từ gốc repo, lệnh dùng được cả CMD và PowerShell:

```cmd
cd llmops-model-eval-db-design\rag_prototype
```

Nếu terminal đã ở `llmops-model-eval-db-design`, chỉ chạy `cd rag_prototype`. Nếu đã ở `rag_prototype`, bỏ qua bước `cd`. Không cần đường dẫn ổ đĩa của người khác.

Các lệnh dưới đây dùng Python trong `.venv`, không cần activate. Tạo môi trường, cài thư viện và copy `.env` theo **bước 1 trong GUIDE** trước khi chạy.

## Bảng các mẫu test

| Test | Embedding | Generator | Qdrant | Gọi AWS Bedrock thật? | Kết quả cần thấy |
|---|---|---|---|---|---|
| Tests hồi quy | Mock/fixtures | Mock/SDK giả lập | Memory/local | Không | Tests qua |
| Smoke test `--fast-test` | Mock | Mock | Memory | Không | `DEMO_MOCK`, có contexts |
| Test BKAI thật | BKAI thật | Mock | Memory | Không | Vector 768 chiều, contexts phù hợp |
| `check_bedrock.py` | Không dùng | Haiku 4.5 thật | Không dùng | Có, có phí token | Có phản hồi và token usage |
| Mẫu 1 — câu có căn cứ | BKAI thật | Haiku 4.5 thật | Docker | Có, có phí token | `ANSWERED`; đọc đối chiếu citation/nội dung |
| Mẫu 2 — câu ngoài phạm vi | BKAI thật | Haiku 4.5 thật | Docker | Có, có phí token | `INSUFFICIENT_EVIDENCE`, từ chối |

**BKAI thật không đồng nghĩa đã gọi Bedrock:** khi có `--llm mock`, generator vẫn là mock. BKAI có thể cần internet tải model lần đầu nhưng không gọi API Bedrock.

## Lệnh cơ bản

Sau khi chuẩn bị môi trường theo GUIDE:

```cmd
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe run_prototype.py --fast-test --qdrant-mode memory --limit-docs 1 --limit-articles 5
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm mock --qdrant-mode memory --limit-docs 1 --limit-articles 5
```

Sau khi điền xác thực AWS trong `.env` và bật Docker Desktop theo GUIDE:

```cmd
.\.venv\Scripts\python.exe check_bedrock.py
docker compose -f compose.yaml up -d
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm bedrock --qdrant-mode docker --limit-docs 1 --limit-articles 10 --output outputs/demo-answer.json
.\.venv\Scripts\python.exe run_prototype.py --real-embedding --llm bedrock --qdrant-mode docker --limit-docs 1 --limit-articles 10 --question "Ai vô địch World Cup 2022?" --output outputs/demo-refusal.json
docker compose -f compose.yaml down
```

Không chạy toàn bộ block một lần; kiểm tra kết quả từng lệnh theo GUIDE rồi mới tiếp tục. Dừng Docker sau khi đọc/lưu kết quả demo.

## Hiểu output

- `ingestion`: phạm vi nạp, model/revision, snapshot, số chunks và token count.
- `result`: trạng thái, answer, contexts, sources/citations, latency và token usage.
- `ANSWERED` là có câu trả lời; `INSUFFICIENT_EVIDENCE` là từ chối; `DEMO_MOCK` là demo retrieval; `ERROR` là lỗi thực thi.
- Exit code `0` là thực thi hoàn tất, `2` là lỗi, `130` là dừng; exit 0 chưa phải đạt Quality Gate.

`.env`, `.venv`, cache và `outputs/` được Git bỏ qua. Giữ output để bàn giao riêng; không chia sẻ credentials. Với lỗi Docker, AWS hoặc cache, xem **[GUIDE.md](GUIDE.md)**.
