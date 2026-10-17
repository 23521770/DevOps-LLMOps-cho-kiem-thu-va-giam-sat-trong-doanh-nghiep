> Báo cáo review theo thời điểm được ghi trong nội dung. Đọc cùng [review đối chiếu ngày 11/10](rag-ci-cd-alignment-gd2-2026-10-11.md); không dùng lỗi lịch sử làm kết luận cho source mới.

# Nhận xét RAG Prototype — Giai đoạn 2

Ngày kiểm tra: 10/10/2026.

> **Đã triển khai bản sửa theo yêu cầu người dùng ngày 10/10/2026.** Phần dưới lưu hiện trạng trước sửa để đối chiếu. Hướng dẫn vận hành mới tại `Project/GUIDE.md`; prototype hiện có token chunking, span/snapshot, ID theo vị trí, `.env`, Haiku 4.5, kiểm tra citation và báo lỗi. BKAI thật đã chạy thành công trên corpus mẫu với Qdrant Docker; Bedrock live cần credentials của người dùng.

## Phạm vi và kết luận

Kiểm tra toàn bộ `rag_prototype/`, script chạy, kiểm thử, requirements, mẫu cấu hình và corpus liên quan. Đối chiếu `docs/design/rag_pipeline_design_report.md` v2.7 và `Report_LLMOPS_DESIGN.md`.

Người dùng xác nhận **GĐ2 chỉ cần demo luồng; hoàn thiện ở GĐ3**. Theo phạm vi này, prototype chạy được luồng mock end-to-end, có cấu trúc module phù hợp và đủ nền tảng để tiếp tục. Chưa có bằng chứng chạy đúng chất lượng RAG với BKAI và LLM thật. Không nên ghi nhận prototype đã tuân thủ đầy đủ baseline thiết kế.

Không chỉnh sửa mã nguồn trong lần kiểm tra này. Không gọi LLM trả phí, không tải trọng số BKAI và không thay đổi Qdrant persistent/remote của người dùng.

## Những điểm đã làm tốt

- Tách rõ cấu hình, chunking, embedding, vector store, generator và pipeline.
- Ingestion đọc corpus tri thức riêng; không nạp QA/ground truth vào pipeline.
- Qdrant dùng Cosine, vector mặc định 768 chiều, Point ID hợp lệ theo UUID.
- Có text gốc và text embedding riêng, metadata tên văn bản/số hiệu/Điều.
- Có adapter mock, Bedrock, OpenAI và Ollama; memory mode phù hợp demo GĐ2.
- Prompt có quy tắc grounding, citation và từ chối khi thiếu căn cứ.

## Bằng chứng kiểm tra thực tế

| Kiểm tra | Kết quả |
|---|---|
| `python test_prototype.py` | 2/2 bài kiểm thử qua. |
| `python -m pytest test_prototype.py -q` | 2 passed trong 54,37 giây, exit code 0; có cảnh báo dọn tài nguyên từ pyreadline3 khi thoát. |
| `python run_prototype.py --fast-test` | Chạy thành công; nạp 78 chunks từ 30 Điều đầu, retrieve 4 contexts và sinh phản hồi mock. |
| Corpus đầu vào | 405 văn bản, 405 ID khác nhau; văn bản đầu có số hiệu `74/VBHN-VPQH`. |
| Văn bản giả lập không có tiêu đề Điều | 3.010 ký tự đầu vào, chỉ còn 1.200 ký tự trong một chunk; phần cuối bị mất. |
| Nạp toàn bộ văn bản đầu, embedding mock, PyVi tắt | Sinh 276 chunks nhưng Qdrant chỉ lưu 268 points, do 8 chunk ID bị trùng. |
| Nạp lại chỉ Điều đầu vào cùng collection | Collection vẫn có 268 points; upsert không xóa các chunks ngoài phạm vi mới. |
| Câu hỏi ngoài phạm vi: World Cup | Vẫn retrieve 4 contexts và mock trả kết luận có căn cứ; mock không chứng minh hành vi từ chối. |
| Cùng câu, mock document đã PyVi và mock query chưa PyVi | Cosine khoảng 0,2465; tiền xử lý hai nhánh mock khác nhau. |
| Import `sentence_transformers` riêng | Khoảng 43 giây trong một lần đo trên môi trường này; fast-test vẫn import thư viện model dù không dùng model. |

Hai bài kiểm thử hiện tại xác nhận luồng có output, không xác nhận căn cứ đúng. Ví dụ câu hỏi về phạm vi điều chỉnh lấy Điều 3 ở vị trí đầu và vẫn qua test.

## Các điểm nên sửa sớm để demo rõ ràng và tin cậy

### 1. Mất phần cuối của văn bản không khớp regex

Vị trí: `rag_prototype/chunker.py:64–82`.

Regex chỉ nhận `Điều` ở đầu dòng, không hỗ trợ khoảng trắng đầu dòng. Khi không nhận được tiêu đề, fallback lấy `full_text[:1200]` rồi trả một chunk, dù chú thích nói chia theo đoạn. Nên chia toàn bộ nội dung thành nhiều chunks, giữ phần cuối; thêm kiểm thử tiêu đề thụt đầu dòng và văn bản không có Điều.

### 2. Trùng chunk ID trên chính corpus mẫu khi tăng phạm vi

Vị trí: `rag_prototype/chunker.py:95–138`, `vector_store.py:70`.

Văn bản hợp nhất đầu tiên chứa những tiêu đề Điều trong phần trích dẫn/chú thích của các luật sửa đổi. Số Điều có thể xuất hiện lại. ID chỉ ghép `doc_id + article_number + sub_idx`, nên những phần khác nhau có cùng ID và cùng UUID; Qdrant ghi đè. Đã tái hiện 276 chunks thành 268 points. Nên nhận diện phần chính/phần chú thích và thêm vị trí xuất hiện hoặc span vào ID; kiểm tra ID duy nhất trước upsert. Không chỉ sửa ID rồi mặc định mọi tiêu đề trong phụ chú đều là Điều của văn bản chính.

Lỗi này không xuất hiện trong phạm vi mặc định 30 Điều đầu, nhưng xuất hiện khi nạp toàn bộ văn bản đầu.

### 3. `.env` được hướng dẫn nhưng không được nạp

Vị trí: `rag_prototype/config.py:21–49`, `run_prototype.py:29`; `Project/.env.example`.

Code chỉ đọc `os.getenv`, không có `load_dotenv`. Copy mẫu thành `.env` như hướng dẫn chưa đủ để cấu hình có tác dụng. Nên nạp `.env` trước khi import module cấu hình và không ghi đè biến môi trường đã có. Ngoài ra CLI luôn đặt Qdrant mode thành `memory` nếu không truyền cờ, ghi đè `QDRANT_MODE`; nên chốt thứ tự ưu tiên CLI > môi trường > mặc định.

### 4. Tên baseline và model Bedrock thực tế không khớp

Vị trí: `rag_prototype/config.py:40–42`, `generator.py:45`, `.env.example`.

Các chú thích và README ghi Haiku 4.5, nhưng ID mặc định là `anthropic.claude-3-haiku-20240307-v1:0`. Nếu demo mock thì không cản trở chạy; nếu demo baseline thật thì phải chốt ID/profile Haiku 4.5 theo region và quyền tài khoản, hoặc ghi rõ dùng Haiku 3 thay thế.

Tài liệu AWS có ví dụ `invoke_model` với `us.anthropic.claude-haiku-4-5-20251001-v1:0` và region `us-east-1`: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html>. Chưa xác minh quyền truy cập thực tế của tài khoản người dùng.

### 5. Lỗi API có thể được báo như câu trả lời thành công

Vị trí: `rag_prototype/generator.py:140–172`, `run_prototype.py:133`.

OpenAI exception và Ollama HTTP lỗi được chuyển thành chuỗi trả lời. Pipeline không có trạng thái ERROR; script vẫn in hoàn thành thành công. Khi demo provider thật, nên trả lỗi có cấu trúc hoặc raise exception, và script kết thúc với exit code khác 0. Bedrock hiện có cách xử lý khác hai provider này, nên cần thống nhất.

## Những phần cần hoàn thiện ở GĐ3 theo thiết kế

| Thành phần | Hiện tại | Thiết kế / việc cần bổ sung |
|---|---|---|
| Chunking | 1.200 ký tự, overlap 200 ký tự; không tách Khoản | Theo Điều/Khoản, tối đa 224 tokens sau PyVi và gồm header/special tokens, overlap 32 tokens. |
| Tiền xử lý | Corpus PyVi ở chunker rồi thêm lần nữa ở real embedder; nhánh mock bỏ qua preprocessing query | Một nơi xử lý thống nhất cho corpus/query; validate PyVi có sẵn khi yêu cầu dùng. |
| Retrieval | Lấy thẳng top 4 | Lấy 8 ứng viên, khử đoạn trùng/overlap theo chính sách rõ ràng, giữ tối đa 4 trong ngân sách LLM. |
| Citation metadata | Có doc/chunk ID, tên, số hiệu, Điều; thiếu Khoản/span/snapshot | Giữ span trên nguồn gốc, snapshot/version và metadata để truy vết citation. |
| Text gốc | Sub-chunk có thêm header nhân tạo trong `raw_text` | Header bổ sung thuộc text embedding/context; giữ text_raw bằng đúng lát cắt nguồn. |
| Prompt | 3 quy tắc, context không escape và không gắn IDs | Thêm trả lời phần có căn cứ, bỏ qua lệnh trong evidence, escape thẻ và gắn IDs như thiết kế. |
| Runtime output | question, answer, retrieved_contexts | Thêm status, citations, version, request/trace ID, latency, usage, error theo contract đã thống nhất. |
| Tái lập | Dependency dùng `>=`, model không pin revision | Ghi effective config, pin phiên bản đã xác nhận chạy ổn và model revision. |
| Collection | Chỉ kiểm tra tên đã tồn tại; không kiểm tra model/dimension/snapshot | Tách mock/real và snapshot; kiểm tra tương thích trước ingest/query; chính sách xử lý chunks cũ. |
| Embedding thất bại | Tự chuyển sang mock | Với run thật nên báo lỗi rõ ràng; chỉ fallback khi được cấu hình và ghi model thực đã sử dụng. |

BKAI yêu cầu input đã tách từ và có `max_seq_length=256`; cắt theo ký tự không đảm bảo không truncation. Nguồn model card: <https://huggingface.co/bkai-foundation-models/vietnamese-bi-encoder>.

Memory mode kiểm chứng luồng truy xuất nhưng không chứng minh hiệu năng HNSW của Qdrant server. Docker, toàn bộ corpus, Ragas/Judge, Quality Gate và MLflow chưa cần coi là điều kiện hoàn tất demo GĐ2 theo phạm vi người dùng đã xác nhận. Hybrid cũng được tài liệu dự kiến sau đối chuẩn ở GĐ4.

## Đề xuất bộ demo GĐ2

1. Khai báo rõ chế độ mock hay real trên kết quả; không dùng output mock làm bằng chứng chất lượng pháp lý.
2. Chọn 1–2 văn bản, ghi số hiệu và phạm vi Điều đã nạp; tránh gọi 30 Điều đầu là toàn bộ Knowledge Base.
3. Demo vài câu tra cứu trực tiếp, một câu cần hai căn cứ và một câu thiếu căn cứ; ca sau cần model thật để kiểm chứng hành vi sinh câu trả lời.
4. Thêm test không mất text, ID duy nhất, số points lưu đúng và lỗi provider được báo đúng; giữ smoke test hiện có.
5. Lưu một output mẫu có câu hỏi, contexts thực dùng, câu trả lời và cấu hình thực chạy để bàn giao nhóm.

## Những quyết định còn cần người dùng chốt

- Demo bằng mock, BKAI + Bedrock hay BKAI + Ollama?
- Corpus được coi là snapshot cố định của đồ án hay hệ thống cần chọn nguồn theo hiệu lực pháp luật hiện hành?
- Nhóm muốn chốt contract tối thiểu cho CI/Phoenix ngay GĐ2 hay triển khai theo contract đầy đủ ở GĐ3?

Kiểm tra này đánh giá mã nguồn và sự phù hợp với thiết kế, không thẩm định tính hiệu lực pháp lý của corpus.
