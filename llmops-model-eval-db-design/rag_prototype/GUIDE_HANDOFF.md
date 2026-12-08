# Bàn giao RAG runtime và Knowledge Base

Tài liệu dành cho thành viên nhận source và bundle KB để chạy lại ứng dụng, kiểm HTTP và tích hợp CI/deployment. **Owner:** Phú — RAG/KB. Vân nhận build/test contract; Lân nhận runtime/GitOps; Phúc nhận hạ tầng/storage/cấu hình dev; Kiệt nhận telemetry.

**Phạm vi đã kiểm:** local Docker Linux với BKAI CPU + Qdrant thật, generator mock. Chưa nghiệm thu toàn bộ job 2 vCPU/4 GiB, Jenkins hoặc deployment AWS chung. Ưu tiên và phần còn thiếu tại [kế hoạch bàn giao CI](../TO_DO_STAGE.md#ưu-tiên-hiện-tại--bàn-giao-contract-ci); nghiệm thu chung tại [checklist](../../docs/evidence/README.md).

## 1. Thành phần và phiên bản bàn giao

| Thành phần | Giá trị/điều kiện |
|---|---|
| Source | Commit/nhánh được ghi trong thông tin bàn giao; chứa `Dockerfile`, `compose.runtime.yaml`, `kb_transfer.py`, `requirements.cpu.lock` và corpus |
| KB | Snapshot `65c7ce8fa7e2d77edb28`, 405 văn bản, 21.904 chunks/vectors; snapshot nghiên cứu, không cam kết pháp luật hiện hành |
| Embedding | `bkai-foundation-models/vietnamese-bi-encoder`, revision `84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0`, 768 chiều, PyVi; CPU trong image |
| Generator mặc định | Mock, trạng thái `DEMO_MOCK`; không cần AWS token và không chứng minh chất lượng sinh đáp án |
| Storage | Qdrant single-node 1.19.2; bundle và model cache nằm ngoài Git |
| Nguồn bundle | Link artifact kèm commit/tag do người phát hành cung cấp; **chưa có URL phát hành cố định trong repo** |

### Nhận bundle

Source được clone bằng Git. Bundle được tải riêng từ link trong thông tin bàn giao: có thể là **GitHub Release assets** hoặc kho artifact/kênh chia sẻ đã thống nhất. Nếu dùng Releases, lấy ba assets đính kèm; bản `Source code.zip` tự sinh không chứa bundle ignored. Release private cần quyền truy cập repo; CI cần quyền tải artifact tương ứng.

| File | Nội dung |
|---|---|
| `bundle.json` | Checksum snapshot, version Qdrant và identity/fingerprint |
| `kb-manifest.json` | Recipe, corpus/model/revision, doc IDs và counts |
| `collection.snapshot` | Vectors + text chunks + metadata, khoảng 148 MiB |

Giữ nguyên tên và đặt ba file trực tiếp tại `<repo>/llmops-model-eval-db-design/artifacts/kb-release/`. Nếu tải ZIP, giải nén trước; không lồng `kb-release/kb-release/`. Không cần dùng đường dẫn hoặc ổ đĩa giống người phát hành.

```text
llmops-model-eval-db-design/
├── datasets_raw/bidding_knowledge_corpus.jsonl
├── rag_prototype/                 # Source, Dockerfile, Compose và guide này
└── artifacts/kb-release/          # Tải riêng; phải đủ cả ba file cùng phiên bản
    ├── bundle.json
    ├── kb-manifest.json
    └── collection.snapshot
```

`artifacts/runtime/` do restore tạo sau; không đặt file tải về vào đó. Checksum phát hiện file hỏng/khác gói, không thay xác thực nguồn phát hành. Bundle chứa nội dung corpus nên quyền chia sẻ phải phù hợp nguồn dữ liệu. Không nhận/gửi kèm `.env`, credentials hoặc volume cá nhân.

Giữ `artifacts/` trong `.gitignore`: đây là dữ liệu sinh ra, không phải source. Snapshot hiện tại vượt giới hạn 100 MiB của GitHub cho Git thông thường; Releases cho phép phân phối binary riêng với lịch sử source. [Giới hạn và cách phân phối file lớn của GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github). Chưa có lệnh tự tải/upload Release trong contract hiện tại.

## 2. Khởi động và kiểm HTTP bằng Docker

**Cần bật:** Docker Desktop (Linux containers) hoặc Docker Engine. Compose tự khởi động Qdrant và API, restore KB; không cần chạy riêng Python/venv, GPU, AWS Console hay stack dashboard. Có bundle không đồng nghĩa có weights BKAI: lần đầu vẫn cần mạng để tải image/dependencies/model.

Tên entrypoint theo mục đích: `compose.runtime.yaml`, `requirements.cpu.lock`, `smoke_runtime.py`. Project hiện là **`rag-runtime`**, image local là `nt548-rag-runtime:local`. Tên volume cố định `rag-gd3_gd3_qdrant_data` và `rag-gd3_gd3_model_cache` cùng các biến `GD3_*` được giữ để dùng lại dữ liệu/cache và tương thích cấu hình cũ. Các tên volume này không phải container cũ; không xóa chúng khi chỉ đổi tên project. Các report/ledger lịch sử còn tên `gd3`/`stage3`; không đổi hoặc xóa ledger để bắt đầu lại ngân sách.

Cần Docker Desktop ở Linux containers trên Windows, hoặc Docker Engine + Compose v2 trên Linux. Chạy các lệnh dưới tại **`llmops-model-eval-db-design/rag_prototype`**, sau khi đặt gói đúng vị trí ở mục 1.

```powershell
$env:LLM_PROVIDER='mock'
docker compose -f compose.runtime.yaml up -d --build --wait --wait-timeout 600 rag-api
docker compose -f compose.runtime.yaml ps
```

Lệnh đầu tự **build image → bật Qdrant → chạy job restore/verify → bật API → chờ healthy**. Job `kb-restore` phải exit 0, báo `verified`, **405 documents / 21904 chunks**; nếu thiếu gói/restore lỗi, API chưa được bật. Xem kết quả bằng `docker compose -f compose.runtime.yaml logs --tail 20 kb-restore`. Image CPU/dependencies được khóa bằng base digest và `requirements.cpu.lock`. Lần build đầu cần mạng; lần đầu API tải BKAI revision đã pin vào model-cache volume, có thể mất vài phút. Không embedding lại 405 văn bản: BKAI chỉ cần để encode câu hỏi. Nếu môi trường đích không ra Hugging Face được, môi trường nhận cần có cache/model artifact trước, không bật fallback mock embedding.

Mặc định **BKAI thật + Qdrant thật + generator mock**, không gọi AWS và không cần token. Project `rag-runtime` dùng volumes riêng cho Qdrant và model cache, tách khỏi nhóm prototype GĐ2. API chỉ bind loopback; dùng `/docs` để hỏi thử:

| Địa chỉ | Mục đích |
|---|---|
| http://127.0.0.1:18000/docs | Swagger, chọn `POST /ask` → Try it out |
| http://127.0.0.1:18000/version | Snapshot/model/prompt/retriever identity |
| http://127.0.0.1:18000/health/ready | Readiness của API và KB |
| http://127.0.0.1:16333/dashboard | Xem collection/vectors trong Qdrant |

### Hỏi thử trên Swagger

1. Kiểm `docker compose -f compose.runtime.yaml ps`: `rag-api` phải healthy. Job restore hoàn tất có thể không hiện trong `ps`; xem `ps -a` hoặc logs `kb-restore` để kiểm exit 0.
2. Mở http://127.0.0.1:18000/health/ready: cần `status=ready` và snapshot đúng bảng ở mục 1. Mở `/version`: khi mock, `model_version=mock`. Hai endpoint này không gọi Bedrock.
3. Mở http://127.0.0.1:18000/docs, mở **POST /ask**, bấm **Try it out**, thay request body bằng JSON dưới rồi bấm **Execute** một lần.

```json
{
  "question": "Theo Điều 5 Luật Đấu thầu 22/2023/QH15, nhà thầu cần hạch toán như thế nào?"
}
```

Đọc **Response body** bên dưới, không chỉ nhìn HTTP 200. Mock cần `embedding_mode=bkai`, `status=DEMO_MOCK`, `retrieved_contexts` có nội dung và `snapshot_id` đúng. Xem text trong contexts để biết hệ thống tìm được căn cứ gì; đây chưa phải câu trả lời Haiku. `citations` là nguồn được nhắc trong output, cần phân biệt với toàn bộ contexts truy xuất.

### Kiểm tự động và restart

Kiểm HTTP tự động ngay trong container, không cần cài Python trên máy:

```powershell
docker compose -f compose.runtime.yaml exec -T rag-api python -m rag_prototype.smoke_runtime --manifest /app/artifacts/runtime/kb-full.json --api-url http://127.0.0.1:8000 --output /tmp/runtime-http.json
docker compose -f compose.runtime.yaml restart rag-api
```

Sau restart, chạy `docker compose -f compose.runtime.yaml up -d --wait --wait-timeout 600 rag-api` để chờ healthy rồi chạy lại smoke; snapshot phải giữ nguyên. Có thể lấy report bằng `docker compose -f compose.runtime.yaml cp rag-api:/tmp/runtime-http.json ../artifacts/runtime-http-container.json`. Kiểm toàn bộ vectors/payload hoặc chạy lại restore đều dùng cùng CLI:

```powershell
docker compose -f compose.runtime.yaml run --rm kb-tools verify --bundle /app/artifacts/kb-release
```

Restore chạy lại trên collection đúng gói chỉ verify, không upload/ghi đè. Collection khác vectors/payload/count sẽ bị chặn dù có cùng tên. Chỉ xuất manifest runtime sau verify; file `kb-manifest.json` một mình không đủ phục vụ KB.

Kết thúc: `docker compose -f compose.runtime.yaml down` giữ dữ liệu/cache; lần sau chỉ `up -d qdrant rag-api`, không cần restore/build lại nếu gói/source không đổi. Không dùng `down -v` khi cần dữ liệu. Nếu trùng port, đặt `GD3_API_PORT`/`GD3_QDRANT_PORT` trong môi trường trước khi chạy Compose và dùng URL tương ứng.

### Chuyển từ project local cũ

Nhóm `rag_prototype` thuộc đường demo/lab GĐ2 và không cần bật khi kiểm runtime này. Với máy đã có `rag-gd3`, dùng cùng file Compose để gỡ container/network cũ trước khi chạy project mới:

```powershell
docker compose -p rag-gd3 -f compose.runtime.yaml down
```

Không thêm `-v`: KB và model cache được giữ và project mới tham chiếu cùng tên volume. Lệnh có thể chạy lại khi project cũ không còn. Sau đó chạy quickstart ở trên; Docker Desktop hiển thị nhóm `rag-runtime`. Compose có thể cảnh báo volume được tạo từ project khác; kiểm đúng hai tên volume ở trên, không xóa dữ liệu để xử lý cảnh báo. Các máy clone mới sẽ tạo các volume đó khi khởi động.

## 3. Contract bundle và restore

Bundle gồm đúng ba file cùng phiên bản; `bundle.json` mô tả checksum/identity, `kb-manifest.json` mô tả recipe và `collection.snapshot` chứa vectors/payload. `kb-manifest.json` không thể thay bằng `artifacts/kb-full.json` tùy ý. Restore/verify kiểm checksum, count/doc IDs và fingerprint; chỉ xuất manifest runtime khi đạt.

Công cụ hỗ trợ **Qdrant single-node, cùng version với bundle (gói hiện tại: 1.19.2)**. Không dùng để restore distributed cluster. URL/key của đích phải lấy từ cấu hình môi trường; `QDRANT_API_KEY` qua môi trường, không truyền key trên command line hoặc tắt TLS. Không chạy writer trong lúc export/restore; collection khác nội dung sẽ bị chặn thay vì ghi đè.

Các thao tác export/inspect/restore/verify dùng chung `kb_transfer.py`. Quickstart ở mục 2 gọi restore tự động qua Compose; contract Job cho môi trường chung ở mục 5. Quy trình tạo bundle dành cho người bảo trì ở [guide local](GUIDE_LOCAL.md).

## 4. Chạy và demo với Haiku thật

Môi trường bật Bedrock cần token/profile riêng, đúng tài khoản/region và quyền gọi model. Test có ngân sách dùng `smoke_runtime.py --paid --budget-usd 1` theo mục Tự build KB và kiểm model trong [guide local](GUIDE_LOCAL.md); ledger cộng dồn được giữ trong artifacts. **Không chạy Bedrock thật trong quickstart Docker mặc định.**

### Bật provider thật

Tại `rag_prototype`, cấu hình `.env` local với `AWS_BEARER_TOKEN_BEDROCK`, `AWS_REGION` và `BEDROCK_MODEL_ID` theo `.env.example`; không copy đè `.env` đang có. Token phải còn hạn và đủ quyền gọi model. Có token không đồng nghĩa model đã được gọi thành công. Compose truyền cấu hình vào container, không bake token vào image.

### Chuẩn bị ngân sách cho API Bedrock

API chạy `LLM_PROVIDER=bedrock` yêu cầu `RAG_BEDROCK_LEDGER_PATH` trỏ tới SQLite ledger đã khởi tạo trên storage bền vững. Guard hiện chỉ hỗ trợ model Haiku US Geo, region `us-east-1` và tối đa 1024 output tokens; model/region khác bị chặn khi khởi động cho đến khi có chính sách giá riêng. Khi thiếu/sai/không đọc được ledger, API không khởi động; khi hết số lượt, ngân sách ước tính hoặc không ghi được ledger, request trả `BUDGET_BLOCKED` và không gọi provider. Mỗi lượt được ghi **trước** SDK call; timeout/lỗi vẫn giữ reservation, và SDK không tự retry. Mock API không yêu cầu ledger.

Với Compose local, build image mới từ source này; volume `gd3_budget_data` được mount vào `/app/budget`. Sau khi chủ tài khoản xác nhận ngân sách và số lượt, người vận hành khởi tạo **một lần**. Thay `<USD>` và `<SO_LUOT>` bằng giá trị đã được duyệt; CLI chỉ nhận số dương tối đa 5 USD và 100 lượt:

```powershell
docker compose -f compose.runtime.yaml build rag-api
docker compose -f compose.runtime.yaml run --rm --no-deps --entrypoint python rag-api `
  -m rag_prototype.bedrock_budget --initialize --path /app/budget/bedrock.sqlite `
  --budget-usd <USD> --max-calls <SO_LUOT>
```

CLI từ chối ghi đè file có sẵn. Không xóa/sửa ledger, không dùng `docker compose down -v` để bắt đầu lại ngân sách; nếu file hỏng hoặc storage mất, dừng và đối soát với owner, bao gồm chi phí của các lượt đã chạy. Đường native Python dùng cùng CLI và `RAG_BEDROCK_LEDGER_PATH` là đường dẫn tuyệt đối tới file đó.

Đọc số reservation và ngân sách còn lại bằng lệnh chỉ đọc sau; các số tiền được trả theo **micro-USD** (1 USD = 1.000.000 micro-USD):

```powershell
docker compose -f compose.runtime.yaml run --rm --no-deps --entrypoint python rag-api `
  -m rag_prototype.bedrock_budget --status --path /app/budget/bedrock.sqlite
```

Mức 2/10 USD trên một triệu input/output token là **reservation dự phòng**, tính theo bytes prompt và `maxTokens`; đây là ước tính, không phải hóa đơn hoặc giới hạn cứng của AWS. Lượt chạy qua smoke CLI, script khác, account khác hoặc người dùng khác không nằm trong ledger API này. Phải trừ chi phí đã phát sinh khi chốt hạn mức; kiểm tra riêng budget và billing ở account token. Không tự tăng budget bằng cách tạo ledger mới.

Trên Kubernetes hiện chưa có PVC/ledger cho API hoặc triển khai image chứa guard này. Trước khi bật Bedrock cần chọn và provision storage bền vững, khởi tạo một lần có kiểm soát, giữ quyền ghi và backup/khôi phục; thống nhất cách dùng chung ledger nếu tăng replicas, tránh nhiều ledger có budget độc lập. Kết quả mock/kiểm thử local không chứng minh volume hay giới hạn cloud đã hoạt động.

Nếu chưa build/chạy runtime lần nào, hoàn thành mục 2 trước. Sau đó chuyển provider và chờ API healthy:

```powershell
$env:LLM_PROVIDER='bedrock'
docker compose -f compose.runtime.yaml up -d --wait --wait-timeout 600 rag-api
```

Có thể đặt `LLM_PROVIDER=bedrock` trong `.env`; nhưng biến `$env:LLM_PROVIDER` của terminal ưu tiên hơn `.env`. Dùng `Remove-Item Env:LLM_PROVIDER -ErrorAction SilentlyContinue` nếu muốn bỏ override terminal. Dùng `up` khi đổi cấu hình; `restart` đơn thuần không cập nhật environment của container.

Mở http://127.0.0.1:18000/version: `model_version` phải là ID Bedrock cấu hình, không còn `mock`; snapshot vẫn giữ nguyên. Đây chỉ xác nhận cấu hình runtime, chưa kiểm quyền gọi Bedrock.

### Hai ca demo qua API

Dùng Swagger **POST /ask → Try it out → Execute** như mục 2, mỗi lần một câu. Mỗi request có thể phát sinh phí:

| Ca | Giá trị `question` | Cách đọc kết quả |
|---|---|---|
| Có căn cứ rõ | `Theo Điều 5 Luật Đấu thầu 22/2023/QH15, nhà thầu cần hạch toán như thế nào?` | Kỳ vọng `ANSWERED`, có citation, nội dung phù hợp nguồn. Đọc `retrieved_contexts` và kiểm từng kết luận; không kết luận đúng chỉ vì có citation |
| Ngoài phạm vi | `Đội tuyển nào vô địch World Cup bóng đá nam năm 2022?` | Kỳ vọng `INSUFFICIENT_EVIDENCE`; không trả lời bằng kiến thức ngoài corpus |

Response thật cần `embedding_mode=bkai`, `model_version` là Bedrock và `snapshot_id` đúng. Xem `answer`, `citations`, `retrieved_contexts`, `token_usage`, `latency_ms`, `error`. API có thể trả HTTP 200 nhưng `status=ERROR`: vẫn là demo lỗi. Nếu ca có căn cứ bị từ chối, đọc contexts để phân biệt retrieval thiếu với generator từ chối; lưu kết quả và phân tích, không lặp request đến khi ra đáp án mong muốn.

Có thể gửi cùng request bằng PowerShell thay Swagger. Lệnh dưới gọi model của API đang chạy, chỉ chạy khi muốn thực hiện thêm một request:

```powershell
$body = @{
    question = 'Theo Điều 5 Luật Đấu thầu 22/2023/QH15, nhà thầu cần hạch toán như thế nào?'
} | ConvertTo-Json
$result = Invoke-RestMethod -Uri 'http://127.0.0.1:18000/ask' -Method Post -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
$result | ConvertTo-Json -Depth 20
```

`/ask` khi bật Bedrock có phí và dùng ledger API riêng, **không dùng ledger của smoke CLI**. Các lượt vượt tổng 5 USD cần Phú xác nhận trước; không đưa token vào log hoặc gửi `docker compose config` nguyên vẹn. Smoke HTTP `--api-url` ở mục 2 chỉ chấp nhận mock, sẽ từ chối API Bedrock trước khi gửi câu hỏi; không dùng lệnh đó để chứng minh generation thật. Muốn chạy smoke có ledger, dùng đường `--paid` trong guide local.

### Kết thúc demo và xử lý lỗi

Chuyển lại mock để lượt test sau không vô tình gọi model có phí:

```powershell
$env:LLM_PROVIDER='mock'
docker compose -f compose.runtime.yaml up -d --wait --wait-timeout 600 rag-api
```

Kiểm `/version` trở về `model_version=mock`. Nếu muốn lưu mặc định mock qua terminal mới, giữ `LLM_PROVIDER=mock` trong `.env`. Khi dừng toàn bộ runtime, chạy `docker compose -f compose.runtime.yaml down`, không thêm `-v`; lần sau bắt đầu lại mục 2.

Nếu API chưa healthy hoặc request có `status=ERROR`, xem `error` và `docker compose -f compose.runtime.yaml logs --tail 50 rag-api`. Với lỗi credentials/quyền/model, kiểm token, region, model và IAM theo [guide local](GUIDE_LOCAL.md); health ready không chứng minh các quyền đó. Nếu vẫn thấy `DEMO_MOCK`, kiểm override terminal và chạy lại `up` với provider bedrock. Không chia sẻ token khi gửi lỗi cho nhóm.

## 5. Handoff để chạy trên AWS chung

Phúc/Lân có thể dùng cùng **Dockerfile CPU + image + bundle**; không cần dựng lại thuật toán hoặc embedding corpus. Đây là contract bàn giao, chưa phải bằng chứng AWS đã deploy.

| Phần | Người nhận / điều kiện |
|---|---|
| Image | Phúc/Vân build từ `llmops-model-eval-db-design` bằng `rag_prototype/Dockerfile`, push ECR và bàn giao digest. Không build từ thư mục cha chứa dữ liệu cá nhân |
| Qdrant | Phúc chuẩn bị server 1.19.2 single-node, storage/PVC và đường truy cập nội bộ; không mở port 6333 công khai |
| Restore | Lân chạy `python -m rag_prototype.kb_transfer restore --bundle <mounted-bundle> --manifest-out <runtime-path>` trong Job dùng cùng image, URL/key từ cấu hình đích. Chỉ sync serving khi restore/verify đạt; job không dùng token model |
| Serving | Lân chạy CMD mặc định port 8000, một worker/process; mount manifest read-only, mount model-cache có quyền ghi hoặc chuẩn bị sẵn weights. Ingestion không chạy lúc API startup |
| Biến môi trường | `QDRANT_MODE=docker` (nghĩa là HTTP server cả trên Kubernetes), `QDRANT_URL`, tùy chọn `QDRANT_API_KEY`, `KB_MANIFEST_PATH`, `EMBEDDING_CACHE_PATH`, `EMBEDDING_DEVICE=cpu`, `USE_MOCK_EMBEDDING=false`, `USE_PYVI=true`, model revision giữ đúng manifest |
| Danh tính | `ENVIRONMENT`, `RELEASE_ID` theo env/digest thật; generator mặc định mock cho smoke, chỉ bật Bedrock sau khi quyền/quota/model chốt. Phúc cấp IAM, Kiệt nhận trace/usage; credentials/config riêng cho cluster |
| Health | Live: `/health/live`; startup/readiness: `/health/ready`, cho đủ thời gian nạp model. `/version` phải đúng snapshot/model/prompt/retriever; health không gọi Bedrock |
| Nghiệm thu | Restore count/hash đạt, query qua API, restart giữ KB, credentials/data theo env riêng. Tài nguyên CPU/RAM/startup phải đo trên máy đích; local Docker không nghiệm thu ba môi trường chung |

Không dùng Compose local thay cho Terraform/Ansible/Argo CD của nhóm. Source GitOps ngoài thư mục Phú do Lân tích hợp; đợt này không sửa foundation hoặc tự tạo EC2/EKS. Snapshot/index của mỗi app env phải theo thiết kế data binding, không restore ghi đè index đang phục vụ.

## 6. Build lại KB và công cụ bảo trì

Người nhận bundle không cần ingest lại corpus. Khi đổi corpus/chunking/embedding hoặc cần tạo bundle mới, dùng các mục **Tự build KB và kiểm model** và **Xuất bundle KB cho một phiên bản bàn giao** trong [GUIDE_LOCAL.md](GUIDE_LOCAL.md). Đây là quy trình tạo dữ liệu, tách khỏi quickstart nhận bàn giao.

Không trộn manifest và snapshot của hai phiên bản. Query/corpus phải dùng cùng embedding revision, PyVi và recipe; model embedding mới cần index/collection mới. Phần observability dùng manifest mock riêng theo guide local, không thay manifest KB thật.

## 7. Lỗi, chạy lại và giới hạn nghiệm thu

- **Thiếu gói/checksum sai:** nhận lại đủ ba file; restore dừng trước khi upload. Không chỉ gửi manifest JSON.
- **Collection khác nội dung/cùng tên:** công cụ không ghi đè. Owner kiểm writer/đích/bundle; không dùng force hoặc xóa volume để xử lý nhanh. Sau lỗi restore, kiểm trạng thái trước khi chạy lại; không tự publish manifest nếu verify chưa đạt.
- **Manifest khác corpus/model/dependencies:** dùng cùng source/image lock; build snapshot mới nếu đổi recipe. Không sửa hash hoặc đổi revision để bỏ qua kiểm tra.
- **API không ready:** xem `docker compose -f compose.runtime.yaml logs --tail 50 rag-api`; kiểm restore, model cache và mạng. Model tải lần đầu khác với embedding lại corpus. Image CPU không cần CUDA.
- **Export bị ngắt:** gói chỉ hợp lệ khi có descriptor ready và checksum đúng. Không phục vụ file tải dở. Build KB có lock riêng; xác minh writer đã dừng trước khi xử lý lock cũ.
- **Cổng bận:** Compose GĐ3 mặc định dùng 16333/18000; Compose prototype cũ dùng 6333/8000. Không đổi URL nội bộ `http://qdrant:6333` thành loopback container.

Exit codes của `kb_transfer.py`: **0** export/inspect/restore/verify đạt, **2** lỗi hoặc dữ liệu không khớp, **130** người dùng dừng. Import/restore có ghi DB đích; export tạo server snapshot và file local; inspect chỉ đọc file; verify chỉ đọc DB. Không mutation nào tự retry/force. Công cụ chờ Qdrant sẵn sàng tối đa 60 giây bằng GET.

Tài liệu Qdrant: [collection snapshots](https://qdrant.tech/documentation/operations/snapshots/), [upload/restore API](https://api.qdrant.tech/api-reference/snapshots/recover-from-uploaded-snapshot). API upload có thể ghi đè dữ liệu nên wrapper chỉ upload khi collection chưa tồn tại, yêu cầu owner không chạy writer/restore đồng thời.

Giới hạn chất lượng và kế hoạch theo [TO_DO_STAGE.md](../TO_DO_STAGE.md): citation/schema hợp lệ chưa chứng minh mọi claim đúng; câu hỏi tổng quát vẫn có thể thiếu retrieval. Smoke phục vụ Dev, không dùng CI/Holdout để sửa RAG. Vẫn cần Phú review ngữ nghĩa và GĐ4 đo chất lượng.

Runtime giữ query/corpus cùng embedding revision/PyVi, text gốc và span. `retrieval_scope` công khai rule lọc khi câu hỏi chỉ rõ số hiệu/Điều; không tự chọn phiên bản luật hiện hành. Prompt `bidding-grounded-v4-structured` trả JSON status/answer, chấp nhận một code fence bao trọn JSON và chỉ chuẩn hóa wrapper citation nếu ID có trong nguồn. Trạng thái từ chối không còn phụ thuộc nguyên câu mẫu. Nếu đổi recipe, dùng manifest/collection mới; ingest ready cùng recipe chỉ verify, build dở không phục vụ và lock writer không được tự force xóa.

**Kiểm bàn giao 25/10/2026:** đã export/restore gói full vào Qdrant Docker mới, fingerprint vectors/payload khớp; API Linux amd64 chạy BKAI CPU + generator mock qua HTTP. Image lock đạt 60 tests, 1 warning deprecation Starlette/AnyIO; bằng chứng local tại `artifacts/gd3-container-tests.log`, `gd3-http-container.json`, `gd3-handoff-verification.json`. Không có request Bedrock trong đợt bàn giao này. Đây là kiểm chuyển môi trường local Windows → Docker Linux, chưa phải nghiệm thu AWS chung.

Một số thông báo trong code còn nhắc tên cũ `GUIDE_GD3.md`; khi gặp thông báo đó, đọc `GUIDE_HANDOFF.md` này.
