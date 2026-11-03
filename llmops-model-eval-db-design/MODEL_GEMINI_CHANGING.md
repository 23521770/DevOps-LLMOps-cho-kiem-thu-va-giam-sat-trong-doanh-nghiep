# BKAI hay Gemini Embedding 2 cho RAG của nhóm?

**Owner:** Phú. **Đối chiếu source và tài liệu hãng:** 01/11/2026. **Phạm vi:** đánh giá và đề xuất chuyển đổi; chưa thay model, tạo index mới hoặc gọi Google API. Ngân sách mới 5 USD đã được ghi nhận tại [checklist chung](../docs/evidence/README.md); không xóa ledger cũ.

## 1. Câu trả lời dành cho Phú

**BKAI đang dùng một lượng tài nguyên đáng kể nhưng chưa có bằng chứng nó làm hạ tầng quá tải.** API hiện chạy CPU, một worker, không cần GPU. Số đo ít tải của cả API khoảng 1 GiB RAM; Qdrant khoảng 0,46 GiB. Mức này gợi ý có thể thử trên máy 4 GiB, nhưng chưa chứng minh cả job build/start/test/evaluation vừa 4 GiB.

**Gemini Embedding 2 đáng thử nếu mục tiêu là giảm RAM/CPU và thời gian tải model trên máy phục vụ. Tôi đề xuất thử một cấu hình 768 chiều trên Dev trước, giữ BKAI làm bản đối chứng và đường quay lại.** Chưa có kết quả để nói Gemini tìm luật tiếng Việt tốt hơn trên dataset của nhóm. Không nên thay baseline chỉ vì model mới hơn.

**Chuyển được, nhưng không phải đổi một tên model trong `.env`.** Phần gọi API tương đối nhỏ; phần cần làm cẩn thận là tách tokenizer khỏi model, embedding lại KB, tạo snapshot/bundle mới và kiểm chất lượng. Ước lượng công việc khoảng 1–3 ngày làm việc khi đã có quyền API/quota; đây là ước lượng triển khai, không phải thời gian đã đo hoặc cam kết hoàn tất.

Lỗi còn mở của ca independence là top-k chưa lấy được khoản dẫn chiếu. Đổi embedding có thể đổi thứ hạng tìm kiếm, nhưng không đảm bảo tự sửa được việc thiếu căn cứ giữa các khoản. Vẫn cần kiểm cách lấy đoạn liên quan và tính đầy đủ câu trả lời.

## 2. Hiện tại BKAI tốn gì?

Nguồn: [cấu hình](rag_prototype/config.py), [embedding](rag_prototype/embeddings.py), [Dockerfile](rag_prototype/Dockerfile), [Compose](rag_prototype/compose.runtime.yaml), [contract KB](rag_prototype/GUIDE_HANDOFF.md). Số đo đọc từ Docker ngày 01/11 lúc **10:16 UTC / 17:16 Việt Nam**:

| Thành phần | Giá trị quan sát | Đọc đúng ý nghĩa |
|---|---:|---|
| Container API | 1.012 MiB RAM, CPU 0,11% | Toàn bộ API/Python/model/dependencies; không phải RAM riêng BKAI |
| Container Qdrant | 472,3 MiB RAM, CPU 0,32% | Kho vectors/payload/index, vẫn cần nếu đổi embedding |
| API + Qdrant | Khoảng 1,45 GiB RAM | Snapshot ít tải; không phải peak hoặc phép thử đồng thời nhiều request |
| Cache model hiện có | 542.055.554 byte, khoảng 517 MiB | Tổng kích thước file duy nhất trong cache, không cộng trùng symlink |
| Image runtime local | 1.515.328.001 byte, khoảng 1,41 GiB | Kích thước logical image; không phải disk đỉnh lúc build, registry download hoặc cache Docker tổng |
| KB | 405 văn bản / 21.904 chunks | Snapshot `65c7ce8fa7e2d77edb28`, vectors 768 chiều |

Raw observation nằm local/ignored tại `verify/evidence_verification/model-gemini-assessment/resource-observation.json`. Docker đang thấy giới hạn khoảng **11,54 GiB**, không phải agent 4 GiB. Chưa đo peak khi startup, embedding ingest, build image hoặc chạy evaluator cùng API. Không dùng các số trên làm requests/limits Kubernetes đã nghiệm thu.

Mỗi worker/process phục vụ tải BKAI riêng; tăng replicas hoặc chạy ba môi trường có thể nhân phần RAM model. Image/cache có thể chia sẻ trên cùng node nhưng bộ nhớ process không tự chia sẻ theo cách đó. Worker evaluator cũng có thể tải BKAI riêng khi tính Answer Relevancy; hai metric context hiện không cần tải nó.

BKAI tạo vector 768 chiều, backbone PhoBERT, có huấn luyện với dữ liệu truy hồi pháp luật tiếng Việt. Đây là lý do hợp lý để giữ làm đối chứng, không phải bằng chứng thắng Gemini trên bộ của nhóm. [Model card của tác giả](https://huggingface.co/bkai-foundation-models/vietnamese-bi-encoder).

Chi phí BKAI không có phí API embedding theo request, nhưng vẫn có CPU/RAM/disk/EC2. Mỗi câu hỏi chỉ encode câu hỏi rồi tìm Qdrant; không encode lại 405 văn bản. Ingest full trước đây mất 477,01 giây trên laptop dùng CUDA theo [nhật ký cũ](TO_DO_STAGE.md#kết-quả-thực-hiện-local--25102026); không dùng số GPU đó để dự đoán tốc độ CPU 2 vCPU.

## 3. Gemini thay phần nào trong hệ thống?

```text
Hiện tại:   câu hỏi → BKAI trên máy nhóm → Qdrant BKAI → Haiku/Bedrock → câu trả lời
Phương án:  câu hỏi → Google Embedding API → Qdrant Gemini → Haiku/Bedrock → câu trả lời
```

Embedding là bước biến văn bản thành vector để tìm nguồn. Haiku là model viết câu trả lời. Chuyển embedding sang Google **không bắt buộc đổi Haiku, Judge, FastAPI, Qdrant hoặc Argo CD**.

Model chính thức đang được tài liệu hãng liệt kê là **`gemini-embedding-2`**, stable; nhận tối đa 8.192 input tokens và hỗ trợ 128–3.072 chiều. Chọn **768 chiều** cho thử nghiệm đầu để giữ quy mô vector tương đương BKAI. Khả năng đa phương thức chưa phải nhu cầu của corpus JSONL hiện tại. [Thông số model](https://ai.google.dev/gemini-api/docs/models/gemini-embedding-2).

Các yêu cầu adapter dễ làm sai:

- Gemini Embedding 2 không hỗ trợ `task_type`; cần version hóa chỉ dẫn retrieval trong nội dung gửi model.
- Nhiều đầu vào trong một request có thể tạo embedding gộp. Phải dùng cách biểu diễn `Content` độc lập/đường batch phù hợp và kiểm **N chunks → N vectors**.
- Kiểm dimension, giá trị hữu hạn, vector norm và mapping ID trước khi ghi Qdrant.

Hai hành vi API đầu tiên được nêu trong [hướng dẫn embeddings chính thức](https://ai.google.dev/gemini-api/docs/embeddings). Không sao chép nguyên ví dụ `RETRIEVAL_QUERY`/`RETRIEVAL_DOCUMENT` của embedding-001 sang embedding-2.

## 4. So sánh tác động với đồ án này

| Tiêu chí | BKAI local hiện tại | Gemini API — tác động dự kiến cần đo |
|---|---|---|
| RAM/CPU encode trên máy nhóm | Có model local; inference dùng CPU ở serving | Bỏ inference local nếu đã tách code/dependencies; vẫn có API, client, Qdrant và mạng |
| GPU cho API | Không cần trong image CPU hiện tại | Không cần vì Google chạy model |
| Image/startup | Có Torch/SentenceTransformers/weights/cache | Có thể nhẹ và nhanh hơn sau khi bỏ dependencies local khỏi serving image; chỉ đổi API call chưa làm image nhỏ đi |
| Phí embedding | Không thu theo token, vẫn có tiền hạ tầng | Theo token gửi Google; thêm phí ngoài AWS/Bedrock |
| Mạng khi query | Encode local không gọi mạng; generator thật vẫn cần Bedrock | Thêm một lời gọi Google trước retrieval; latency/quota/timeout cần tính vào p95 |
| Mức độc lập lúc test | Có cache thì retrieval có thể chạy không ra Internet | Retrieval thật phụ thuộc endpoint Google; PR vẫn nên dùng fixture/mock |
| Chất lượng luật tiếng Việt | Đã có lỗi Dev để phân tích | Chưa đo trên data của nhóm, không suy từ benchmark tổng quát |
| Dữ liệu | Text embedding xử lý local | Câu hỏi và chunks gửi Google; phải chốt quyền dữ liệu/tier/endpoint trước khi gửi dữ liệu doanh nghiệp |
| Vận hành | Cache/revision local, CPU và concurrency | Secrets Google, quota, endpoint, retry/cache/usage, ngoài provider Bedrock đang có |

Khuyến nghị của tôi: nếu single API + Qdrant thực sự vừa giới hạn và chất lượng đủ, BKAI vẫn là lựa chọn đơn giản để bàn giao trước. Nếu cần nhiều replicas/môi trường trên node nhỏ, hoặc cold start/image đang là trở ngại đo được, Gemini API có lợi thế về tài nguyên local và đáng làm thử nghiệm A/B ngay trên Dev.

## 5. Vì sao phải tạo lại toàn bộ index?

**Vector BKAI và vector Gemini thuộc hai không gian khác nhau. Cùng 768 chiều không làm chúng tương thích.** Không dùng Gemini encode câu hỏi rồi tìm trong collection BKAI cũ.

Với KB hiện tại, phải tạo **21.904 vectors mới** nếu giữ nguyên cách chia chunks. Tạo collection/snapshot/bundle mới; giữ nguyên collection BKAI và bundle Release cũ để rollback. Qdrant vẫn dùng Cosine, payload/spans/source metadata có thể tái sử dụng sau khi gắn identity snapshot mới đúng contract. Chunk ID hiện chứa snapshot ID; cần sinh và fingerprint lại, không chỉ sửa tên model trong manifest cũ.

Nếu để mặc định 3.072 chiều, dung lượng phần vector float32 lý thuyết tăng bốn lần:

| Cấu hình | Phần vectors thuần cho 21.904 chunks |
|---|---:|
| 768 chiều | Khoảng 64,17 MiB |
| 3.072 chiều | Khoảng 256,69 MiB |

Đây là phép tính `chunks × dimensions × 4 byte`, chưa gồm HNSW, payload, WAL, replica, snapshot hoặc cache. Đổi provider không tự giảm RAM/disk Qdrant. Khi giữ hai index để so sánh, phải dự trù thêm disk cho index/snapshot mới.

## 6. Cần sửa những chỗ nào trong source?

Source hiện **chưa có Gemini embedding provider**. Thêm `EMBEDDING_PROVIDER=gemini` vào `.env` bây giờ chưa triển khai được chuyển đổi.

| Nơi sửa | Việc cần làm | Mức ảnh hưởng |
|---|---|---|
| `rag_prototype/embeddings.py` | Tách interface encode query/documents khỏi BKAI; thêm adapter Gemini, dimension/finite/count checks, timeout, quota và không tự fallback | Vừa |
| `rag_prototype/chunker.py` + tokenizer/preprocess | Tách bộ đếm token khỏi instance embedding; chốt raw text/header/chỉ dẫn query-document | Lớn nhất về thiết kế hiện tại |
| `rag_prototype/config.py` | Thêm provider/model/dimension/task-instruction version, cấu hình key/endpoint an toàn; tách embedding provider khỏi `LLM_PROVIDER` | Vừa |
| `rag_prototype/pipeline.py` | Khởi tạo đúng adapter; bỏ giả định hậu tố chỉ mock/bkai, version retriever; serving không khởi tạo model/tokenizer ingest không cần thiết | Vừa |
| `rag_prototype/snapshots.py` | Recipe lưu provider/model/dimension/preprocess/tokenizer/SDK/instruction version; validate collection theo provider mới | Vừa, ảnh hưởng tương thích bundle |
| `rag_prototype/kb_transfer.py` | Export/restore/verify được bundle mới, kiểm provenance; giữ đường restore BKAI cũ | Vừa, phải kiểm hồi quy |
| `rag_prototype/service.py`, smoke và tests | `/version` thể hiện embedding identity riêng; smoke không hard-code bkai; lỗi/quota/mất mạng trả exit thật | Vừa |
| `Dockerfile`, requirements/lock, Compose/env mẫu | Bổ sung SDK Google đã kiểm; tách image serving nhẹ khỏi ingest/evaluator; truyền key ngoài Git | Vừa |
| `evaluation/runtime.py`, `runner.py` | Các guard hiện chỉ nhận `embedding_mode=bkai`/revision BKAI; chuyển sang kiểm identity candidate được chốt | Vừa |
| `evaluation/config/`, report/budget | Giữ embedding evaluator cố định cho phép so công bằng; ghi embedding runtime riêng; tính phí Google vào cùng ngân sách | Vừa |
| README/contract dev của nhóm | Handoff secrets/egress/health/startup/cache/rollback; cập nhật Vân/Lân/Phúc theo ownership | Nhỏ về code, bắt buộc trước bàn giao |

Ước lượng ảnh hưởng khoảng **10–15 file code/config chính, cộng tests/locks/hướng dẫn**, không phải viết lại toàn bộ RAG. Bảng là bản đồ dự kiến, chưa phải diff đã triển khai.

Với BKAI có commit revision của weights; với API Google không tự coi tên model stable là một SHA weights bất biến. Ghi model ID được yêu cầu, phiên bản phản hồi nếu API cung cấp, ngày chạy, SDK, chỉ dẫn và hash vectors đã nhận. Giữ snapshot/cache vectors để tái lập đúng index đã bàn giao; không tự bịa model revision.

Điểm quan trọng khi giảm tài nguyên: hiện `EmbeddingManager` vừa tải BKAI vừa cung cấp tokenizer/PyVi cho `LegalChunker`, và `RAGPipeline` khởi tạo các thành phần đó cả khi serving. Nếu vẫn giữ nguyên đường này rồi thêm Google call, có thể **vừa tốn RAM BKAI vừa tốn phí Gemini**. Cần tách trách nhiệm trước.

## 7. Có phải làm lại data 230 ca và toàn bộ GĐ3 không?

**Không phải tuyển lại 230 ca chỉ vì đổi embedding.** Gold/source của bộ ready v1.1 liên kết corpus theo document/span/hash; thay vector không tự làm gold sai. Giữ corpus và dataset bất biến khi thử A/B. Nếu đổi cả corpus/chunking làm evidence/rubric bị ảnh hưởng, phải kiểm lineage và version tương ứng.

Các bằng chứng phải chạy lại là retrieval/generation, identity/snapshot, restore/startup, resource measurements và baseline ứng với candidate mới. Bằng chứng BKAI vẫn giữ cho BKAI; không dùng nó xác nhận Gemini.

Đặc biệt, embedding dùng trong **Ragas Answer Relevancy** là một cấu hình evaluator khác với embedding runtime. Khi so BKAI và Gemini, nên giữ evaluator embedding BKAI cố định trên worker riêng. Không tự đổi cả hai rồi quy chênh lệch điểm cho retrieval. API Gemini có thể nhẹ hơn trong khi evaluator vẫn cần BKAI; hai điều này không mâu thuẫn. Nếu sau này đổi evaluator embedding, tăng evaluator version và đo lại baseline.

## 8. Chi phí và thời gian chuyển

Giá text Gemini Embedding 2 được công bố tại thời điểm đối chiếu: **0,20 USD/triệu tokens Standard**, **0,10 USD/triệu tokens Batch**. Free tier có quota và chính sách sử dụng dữ liệu khác Paid; không coi miễn phí là mặc định phù hợp dữ liệu doanh nghiệp. [Giá chính thức Gemini Developer API](https://ai.google.dev/gemini-api/docs/pricing#gemini-embedding-2).

Các con số sau là **kịch bản tính toán**, chưa phải token count đo bằng Gemini của KB này; không quy đổi trực tiếp 224 tokens BKAI thành 224 tokens Gemini:

| Tổng input thực tế tính phí | Standard | Batch theo giá công bố |
|---|---:|---:|
| 1 triệu tokens | 0,20 USD | 0,10 USD |
| 5 triệu tokens | 1,00 USD | 0,50 USD |
| 10 triệu tokens | 2,00 USD | 1,00 USD |

Chưa gồm encode câu hỏi, retry/lượt chưa rõ kết quả, Haiku/Judge, hạ tầng và thuế. Batch chỉ chọn sau khi xác minh endpoint/SDK hỗ trợ luồng embedding cần dùng; giá công bố không tự chứng minh wrapper đã chạy được. Không bảo đảm ngân sách 5 USD đủ cả reindex lẫn full Ragas 230 ca. Dự toán từ pilot, dành tiền cho cả hai provider và giữ ledger toàn bộ lịch sử. AWS credits không mặc nhiên trả được hóa đơn Google.

Thời gian embedding lại phụ thuộc quota của project. Google tính RPM/TPM/RPD theo project, vượt một giới hạn có thể lỗi dù giới hạn khác còn trống. Chưa kiểm quota/quyền model của account Phú. [Quy tắc rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).

Ví dụ riêng về toán thời gian: nếu **một chunk/request**, 21.904 requests ở 100 RPM cần ít nhất khoảng **219 phút**, chưa tính TPM, latency và lỗi. Gom nhiều item độc lập đúng API có thể giảm số request, nhưng vẫn bị token quota. Không cam kết “đổi xong trong vài phút”.

| Phần việc | Ước lượng để lập kế hoạch, chưa đo |
|---|---|
| Adapter/provider/config, tách coupling chính, fixtures | Khoảng 0,5–1,5 ngày |
| Reindex + verify + thử A/B Dev + image/smoke/docs | Khoảng 0,5–1,5 ngày nữa; quota/batch có thể kéo dài |
| Chỉ viết một ví dụ gọi API | Có thể nhanh hơn nhiều, nhưng chưa đáp ứng contract bàn giao |

## 9. Thứ tự tôi đề xuất trước khi quyết định đổi

1. **Giữ BKAI làm baseline.** Sửa/đo ca thiếu căn cứ trên Dev và xác định bottleneck là embedding, top-k, dẫn chiếu hay giới hạn CPU/RAM. Không mở CI/Holdout để tinh chỉnh.
2. **Tách adapter và tokenizer trong source.** Thêm tests offline cho một input/một vector, ID mapping, dimension sai, NaN, timeout/429, budget, resume ingest và manifest/restore hai provider. Khi triển khai, đi cùng CLI checkpoint/resume theo quy ước automation, không làm 21.904 requests bằng bước tay.
3. **Pilot Gemini trên dữ liệu KB công khai**, đo tokens, phí, latency và quota; raw text/header/chỉ dẫn có version. Đây là bước sau tài liệu này, chưa thực hiện.
4. **Tạo index Gemini 768 riêng trên cùng 405 văn bản.** Giữ nguyên chunk boundaries cho phép thử đầu nếu khả thi; nếu đổi chunking cùng lúc, công bố đó là thay hai yếu tố và không quy toàn bộ kết quả cho model.
5. **So trên cùng Dev**, trước hết kiểm retrieval Recall@k/căn cứ bắt buộc và coverage, rồi RAG/Ragas/Behavior. Giữ generator/Judge/evaluator embedding cố định. Đo peak RAM, CPU, disk, startup, runtime p50/p95 và cost trên cùng điều kiện.
6. **Chỉ promote sau khi có kết quả.** Gemini phải cải thiện tài nguyên hoặc chất lượng theo mục tiêu đã chọn, không làm mất nguồn/ngữ nghĩa và có lỗi/rollback rõ ràng. Mức regression chấp nhận cần Phú/Vân chốt trước khi nhìn kết quả; không tự hạ ngưỡng sau khi thử.

Sau khi chọn candidate, giao Vân lệnh/exit code thật; Lân/Phúc nhận image/runtime và inputs manifest dev. Phúc/Lân review triển khai môi trường chung, Argo CD giữ quyền deploy. PR thường ngày không gọi Google/Bedrock có phí; evaluation thật chạy job có quyền và ngân sách riêng.

## 10. Những gì đã kiểm trong đợt tài liệu này

- Đã đọc source các lớp embedding/chunker/pipeline/manifest/transfer, cấu hình serving và evaluator; đối chiếu tài liệu Google chính thức.
- Đã đọc RAM/CPU hiện tại, image size, cache size và số lượng KB, lưu raw observation trong `verify`.
- **Chưa gọi Gemini, chưa benchmark chất lượng/latency của Gemini, chưa đổi dependencies/runtime/index hay build lại image.** Không phát sinh phí model trong đợt này.
- Chưa có bằng chứng agent 2 vCPU/4 GiB hoặc người nhận nghiệm thu. Tiến độ GĐ3–GĐ5 vẫn theo [checklist](../docs/evidence/README.md), không đóng mốc vì tài liệu đề xuất đã có.
