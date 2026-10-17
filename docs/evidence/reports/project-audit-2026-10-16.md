# Rà soát toàn bộ repository và cách tổ chức docs — 16/10/2026

**Trạng thái:** báo cáo kiểm tra local, không phải xác nhận hệ thống cloud đã chạy.\
**Snapshot code:** `main`, commit `f1757ae9ea9f9cc0e2fde28a008ed326094dfb2c`; docs có thay đổi local chưa commit.\
**Ràng buộc người dùng xác nhận:** AWS Free account plan, đã dùng được EKS, còn $200 credit; nộp đầu tháng 12/2026.

## 1. Phạm vi đọc và giới hạn

- Rà 17 file Python, bốn GitHub workflows, hai Compose, `pyproject.toml`, requirements, `.gitignore` và `.env.example`; đối chiếu imports, CLI, tests và những đường dẫn được tham chiếu.
- Đọc code/Markdown của cả hai notebook, tổng 20 cells; không chạy lại notebook vì có tải dữ liệu và ghi đè dataset.
- Rà tài liệu kiến trúc, CI/CD, RAG, SRE, kế hoạch, hướng dẫn chạy và các bản lịch sử; xem ba ảnh sơ đồ. HTML là bản xuất chia sẻ, không phải nguồn quyết định độc lập.
- Parse toàn bộ bốn file dữ liệu đã xuất, kiểm tra counts/ID/schema/joins và chạy đối soát evidence trên toàn bộ corpus/QA. Không đọc 405 văn bản như một cuộc thẩm định pháp luật; không xác nhận hiệu lực luật hiện hành hay mọi đáp án đúng nghĩa.
- File `.pem` chỉ được phân loại marker private key và trạng thái Git; không hiển thị payload. Không lấy credentials, gọi Bedrock, tải model BKAI, tạo/sửa/xóa AWS resource hoặc đổi account plan.
- Kết quả trong các review ngày 10–11/10 là bằng chứng lịch sử; chỉ các lần chạy ghi ở mục 4 dưới đây là kiểm tra mới trong lần audit này.

## 2. Nhóm thực sự đã làm được gì?

| Mảng | Hiện có trong repo | Mức hoàn thiện và giới hạn |
|---|---|---|
| Thu thập và đóng gói dữ liệu | Hai notebook; corpus 405 văn bản; 999 QA, 100 QA subset, 298 contexts | Có dữ liệu để phát triển. Notebook chưa phải ingestion production hoặc pipeline tái tạo có lock/hash nguồn đầy đủ |
| Đối soát QA/evidence | `verify/verify_evidence.py` + 17 test | Có công cụ chạy lại bằng stdlib; phân biệt containment, source/span và semantic review |
| RAG prototype | Config → chunker → embedding → Qdrant → generator → CLI | Có implementation có cấu trúc; phục vụ demo trong terminal, chưa phải HTTP service |
| Chunking | Theo Điều/Khoản, giới hạn input embedding 224, overlap 32; raw span, snapshot/IDs | Có kiểm tra không mất text/ID; nhận diện phụ chú vẫn là heuristic cần rà toàn corpus |
| Embedding | BKAI 768 chiều, revision pin; mock xác định; tiền xử lý query/document thống nhất | Chế độ thật và mock tách rõ; lần audit này không benchmark BKAI thật |
| Retrieval | Qdrant memory/local/server, Cosine; 8 ứng viên → dedup → tối đa 4 | Query cần ingest trong cùng pipeline; chưa có serving mở KB đã chuẩn bị một cách độc lập |
| Generation | Mock, Bedrock, OpenAI, Ollama; prompt grounding; XML escape; citation ID check; token usage | Không tự fallback. Citation ID hợp lệ chưa chứng minh từng claim đúng hoặc chống được mọi injection |
| Kiểm thử prototype | 18 test source, gồm pipeline mock, lỗi provider, citation, snapshot và persistence | Test SDK Bedrock là mock; không xác nhận account/model access, chất lượng hay hiệu năng Qdrant server |
| Package gốc | `src/rag_app/chunking.py`: chia cửa sổ theo số từ | Là phần nền nhỏ, khác legal chunker của prototype; không phải API RAG đã tích hợp |
| CI | Workflow Python 3.12, cài pytest, chạy pytest | Chưa cài package; root pytest chỉ discover `tests/`; chưa nối test prototype/verify |
| Security/evaluation/deploy | Ba workflow đã đặt tên | Nội dung giữ chỗ bằng `echo`, chưa thực hiện scan/evaluation/deployment |
| Docker | Compose Qdrant cạnh prototype, bind localhost; Compose ứng dụng ở gốc | Compose gốc trỏ `deployment/Dockerfile` chưa tồn tại; chưa có app image tái lập |
| Evaluation/quality gate | Thiết kế chi tiết và 16 test gate ở gốc | Thiếu module `ci.quality_gate`, evaluator, baseline, policy/manifest thực thi trong snapshot hiện tại |
| IaC/GitOps/telemetry/SRE | Nhiều tài liệu thiết kế | Chưa thấy Terraform, Argo Application/workload manifests, HTTP health, Phoenix/Prometheus instrumentation trong code hiện tại |
| AWS thực tế | Người dùng báo đã dùng EKS | Có thông tin từ người dùng; chưa kiểm kê live, không kết luận hạ tầng ngoài repo chưa từng được làm |

Kết luận hiện trạng: **repo có nền RAG prototype và bộ công cụ dữ liệu; nền vận hành LLMOps tích hợp vẫn đang ở giai đoạn thiết kế và nối các phần**. Không quy đổi số trang docs thành phần trăm hoàn thành triển khai.

## 3. Dữ liệu đã kiểm tra lại

| File trong `llmops-model-eval-db-design/datasets_raw/` | Bản ghi | ID trùng |
|---|---:|---:|
| `bidding_knowledge_corpus.jsonl` | 405 văn bản | 0 |
| `vietnamese_legal_testset.json` | 999 QA | 0 |
| `testset_ci_gate_100.json` | 100 QA | 0 |
| `vibid_lqa_contexts.json` | 298 contexts | 0 |

Toàn bộ QA join được context ID và đúng evidence text; 100 QA là subset nguyên vẹn của 999 QA. Subset 100 có **91 context ID khác nhau**. 999 QA có **964 chuỗi câu hỏi khác nhau** sau casefold/trim, cho thấy chia tập cần gom nhóm và kiểm tra gần trùng, không chỉ kiểm tra ID.

Chạy đối soát toàn bộ: 197 evidence khớp nguyên văn; 471 sau chuẩn hóa; 473 sau chuẩn hóa/bỏ tiền tố. Trạng thái loại trừ nhau:

| Kết quả audit evidence | Số QA |
|---|---:|
| `TEXT_ALIGNED` | 472 |
| `EVIDENCE_MATCH_WITH_CONFLICT` | 1 |
| `NEEDS_REVIEW_ARTICLE_CONFLICT` | 260 |
| `EVIDENCE_NOT_FOUND` | 266 |
| **Tổng** | **999** |

472 là **ứng viên đã khớp văn bản/span**, chưa phải bộ benchmark đã được xác minh nội dung. 527 mẫu còn lại không tự bị kết luận sai pháp lý. Các trường ngày/hiệu lực của corpus là metadata local; không coi là nguồn xác thực luật hiện hành.

Notebook còn dùng cache `E:\01_Datasets`, output theo working directory và cài dependency không pin. `explore_datasets` đánh lại QA IDs theo thứ tự sau lọc, lấy subset theo stride; chưa có split manifest theo nhóm căn cứ/seed. Các phát biểu “999 câu chuẩn xác”, “CI <3 phút”, “O(1) RAM” trong notebook là mục tiêu/diễn giải cần thận trọng: script vẫn giữ các danh sách, lookup và corpus con trong bộ nhớ.

Nguồn trích dẫn cũng cần chỉnh khi viết báo cáo: notebook/metadata local ghi “Findings of ACL 2024”, trong khi [dataset card của tác giả](https://huggingface.co/datasets/ntphuc149/ViBidLQA) có citation ViBidLQA năm 2025 và [ViLegalLM trên ACL Anthology](https://aclanthology.org/2026.findings-acl.1801/) là Findings ACL 2026. Không sao chép nhãn local thành bibliography; giữ rõ dataset release và bài báo liên quan. Lần audit này không sửa dữ liệu nguồn hoặc đánh lại IDs.

## 4. Kiểm tra thực chạy trong lần rà soát này

Môi trường: Windows, Python **3.12.6**. Dùng venv audit ở thư mục temp, không thay dependency của project; pytest 8.4.2 phù hợp range dev ở `pyproject.toml`. Để chạy mock, cài Qdrant/PyVi và provider clients theo direct pins của prototype; không cài/tải stack model thật `sentence-transformers`/`transformers`/`torch`. Prototype đang pin pytest 9.1.1, khác range root `<9`; cần thống nhất dependency trước nghiệm thu full build.

| Kiểm tra | Kết quả |
|---|---|
| `python -m unittest discover -s llmops-model-eval-db-design/verify -p 'test_*.py' -v` | **17 passed**, exit 0 |
| `verify_evidence.py --expected-matches 473 --output-dir <temp>/evidence-full` | **Exit 0**, toàn bộ 999 QA / 405 văn bản; số đếm ở mục 3 |
| Root `python -m pytest -q` trong môi trường chỉ có pytest như CI | **Collection fail**, thiếu `rag_app` và `ci` |
| Root `PYTHONPATH=src`, chạy riêng `tests/test_chunking.py` | **4 passed** |
| Root `PYTHONPATH=src`, chạy toàn bộ pytest | **Collection fail**, vẫn thiếu `ci.quality_gate`; xác nhận thêm import path chưa đủ sửa CI |
| Parse cú pháp toàn bộ Python bằng `ast.parse` | **17 file hợp lệ**; không thay thế chạy test/import dependencies |
| `python -m pytest llmops-model-eval-db-design/rag_prototype/tests -q` | **18 passed**, exit 0, 46.30 giây; mock/fixtures, memory/local Qdrant |
| `run_prototype.py --fast-test --qdrant-mode memory --limit-docs 1 --limit-articles 10 --output <temp>/mock-smoke.json` | **Exit 0**, 1 văn bản `74/VBHN-VPQH`, 62 chunks, 4 contexts, `DEMO_MOCK`; token count là ước lượng mock |

Ba bộ riêng đạt **18 + 17 + 4 = 39 tests**. Đây không phải kết quả toàn bộ root CI xanh: root pytest vẫn không collect được gate tests. Mock smoke không chứng minh chất lượng câu trả lời, khả năng từ chối của model thật hoặc mức latency EKS.

Không chạy GitHub Actions live, full dependency/model build, Docker server, API/load test, Bedrock generator/judge hoặc AWS inventory. Windows mock pass nếu có không thay thế nghiệm thu Ubuntu CI, image, model thật và EKS.

Output đối soát mới nằm ngoài repo: `C:\Users\MSi\AppData\Local\Temp\nt548-project-audit-20261016\evidence-full`. Dataset đầu vào không đổi; công cụ kiểm tra lại hash trước khi kết thúc.

Kiểm tra cấu trúc docs sau cập nhật: **29 file Markdown, 202 local links, 22 anchors**, không thấy link/anchor nội bộ hỏng hoặc code fence mất cặp. Đối chiếu snapshot tổ chức tài liệu: 23 file đã di chuyển vẫn có đích; 4 ảnh/HTML và 32 file code/config giữ nguyên hash. Đây là kiểm tra cấu trúc, không phải render Mermaid hoặc xác minh tất cả URL ngoài repo.

## 5. Các việc cần ưu tiên theo bằng chứng

| Mức | Vấn đề | Việc tiếp theo / người phối hợp |
|---|---|---|
| P0 | `devops-cloudstack-key.pem` được Git theo dõi, có marker private key | Chủ tài khoản kiểm tra khóa còn hiệu lực và phạm vi sử dụng. Nếu còn dùng, thay/revoke quyền truy cập liên quan trước; sau đó xử lý bản trong Git và lịch sử theo kế hoạch riêng. Không hiển thị khóa, không tự xóa/rewrite history trong lần audit |
| P1 | Root CI không chạy được, module gate bị thiếu | Vân kiểm tra lịch sử migration, đưa implementation cần thiết về đúng package hoặc điều chỉnh phạm vi; cài app và discover đủ suite |
| P1 | Hai implementation chunking khác vai trò | Phú + Vân xác định prototype là nền ứng dụng chính; tránh phát triển song song một RAG ở `src` và một RAG ở module riêng |
| P1 | Chưa có API/Dockerfile/health contract thực thi | Phú + Lân + Phúc hoàn thành một luồng local có API/image trước khi triển khai toàn stack |
| P1 | EKS đã dùng nhưng chưa có inventory/cost record trong repo | Lân + Kiệt ghi thông tin vận hành không nhạy cảm và lịch lab; áp dụng [ràng buộc AWS](../../architecture/aws-account-constraints.md) |
| P1 | Policy/schema/dataset evaluation đang khác nhau giữa các docs | Phú + Vân chốt một contract và policy có version sau pilot; không chọn ngưỡng dễ hơn chỉ để gate xanh |
| P2 | Chưa có Phoenix/metrics và trace ID thực | Kiệt + Phú instrument luồng query trước khi mở rộng backend quan sát |
| P2 | Chưa có serving KB độc lập, retention/backup/restore thực nghiệm | Phú + Lân + Phúc tách ingestion khỏi query; xác minh phục hồi bằng retrieval/query |

## 6. Docs hiện đã hợp lý chưa?

**Cấu trúc thư mục phù hợp để tiếp tục; nội dung chưa hoàn toàn thống nhất.** Có một `docs/` dùng chung, phân theo chủ đề, hướng dẫn chạy ở cạnh code, ảnh ở `assets`, báo cáo theo ngày và bản cũ ở `archive`. Chưa cần đổi cả cây thư mục hoặc chia tiếp thành nhiều tầng.

Các điểm còn gây rối và cách xử lý:

| Điểm gây rối | Cách tổ chức / quy tắc sử dụng |
|---|---|
| Đọc kiến trúc lớn trước nên dễ tưởng mọi thứ đã có | Bắt đầu bằng báo cáo hiện trạng này, sau đó ràng buộc AWS rồi kiến trúc đích |
| `overview.md` hơn 1.100 dòng | Giữ làm bản tham chiếu có mục lục. Deep dive tiếp theo thay vì chép lại toàn bộ phải liên kết đến phần chuyên môn |
| CI/CD nói P/R 0.70, regression 0.03, 30 case/$1; RAG nói 0.75, 0.02, 100 case/$5 | Đánh dấu chưa chốt. Kiến trúc chung là hướng đề xuất, chưa có policy thực thi chuẩn. Chốt cùng dataset/evaluator/budget trong một thay đổi được review |
| Architecture mới đề xuất pilot20/gate50/final100; RAG cũ 100/100/100 +30 hành vi | Là hai phương án cỡ mẫu, không cộng gộp hoặc coi đã tuyển đủ; Phú/Vân chốt manifest sau review dữ liệu và cost pilot |
| SRE cũ còn để mở EKS/ECS/EC2 | Giữ bối cảnh lịch sử nhưng thêm ghi chú: hướng nhóm đã xác nhận là AWS/EKS/Argo CD; implementation chưa được xác nhận |
| RAG cũ dự toán ~$60 cho EC2 theo giờ sử dụng | Không dùng làm dự toán EKS. Ưu tiên ràng buộc Free plan/$200 và bảng tổng chi phí mới |
| Learning, responsibilities và alternatives có lời khuyên/số liệu tuyệt đối | Tài liệu tham khảo, không phải policy hoặc runbook đã kiểm chứng. Ví dụ XML không bảo đảm chống injection; Hybrid không bảo đảm sửa 100% lỗi; không có cờ tự fallback như ví dụ cũ |
| HTML/ảnh và báo cáo ngày trước có thể chậm hơn code | Markdown chuyên môn là nguồn sửa; HTML/ảnh là bản xuất theo thời điểm. Báo cáo mới không xóa bằng chứng cũ |
| Template điền sẵn owner/ngày/GĐ1 | Dùng placeholder để người viết điền đúng; thêm status, nguồn kiểm chứng và constraints |

### Quyền hạn của từng loại tài liệu

1. **Báo cáo hiện trạng theo ngày:** chứng minh đã quan sát/chạy gì trên snapshot nào; không thay thế test của commit mới.
2. **Ràng buộc AWS:** giới hạn tài khoản/ngân sách đã biết; không bảo đảm dịch vụ chưa thử được dùng.
3. **Architecture overview + sổ quyết định mục 20:** kiến trúc đích, phân biệt hướng người dùng xác nhận và lựa chọn còn đề xuất.
4. **Design chuyên môn:** chi tiết một phần; khi lệch contract phải ghi và thống nhất, không âm thầm coi bản mới nhất tự được duyệt.
5. **Execution plan:** việc dự kiến, owner, dependencies và tiêu chí nghiệm thu; ô kế hoạch không chứng minh hoàn thành.
6. **GUIDE/README cạnh code:** cách chạy phiên bản hiện tại và giới hạn.
7. **Archive/learning:** nguồn lịch sử/tự học; không tạo yêu cầu triển khai mới.

## 7. Đợt tích hợp kế tiếp nên hoàn thành gì?

Một lát cắt đủ nhỏ: **query → API → retrieval → generator cấu hình rõ → response có nguồn/lỗi → health → test CI → image local**. Sau đó đưa cùng image lên một EKS lab, thêm Argo CD và telemetry từng bước. Evaluator thật theo sau khi dataset, model access và budget đã được xác minh.

Như vậy vẫn giữ AWS/EKS/Argo CD và năm vai trò ban đầu, đồng thời có đầu ra có thể chạy và review mỗi tuần. Chưa cần dựng thêm nhiều dịch vụ để thể hiện DevOps; điều cần nghiệm thu là phối hợp bàn giao, phản hồi từ test/quan sát và cải thiện có bằng chứng.
