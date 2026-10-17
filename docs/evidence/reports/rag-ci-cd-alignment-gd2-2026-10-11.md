> Báo cáo lịch sử ngày 11/10/2026. Liên kết đến mã CI/CD đã chuyển sang commit gốc để giữ đúng bối cảnh; kiến trúc chung hiện được đề xuất tại [overview.md](../../architecture/overview.md).

# Kiểm tra prototype RAG và đối chiếu CI/CD — GĐ2

Ngày kiểm tra: 11/10/2026. Phạm vi: mã nguồn và tài liệu hiện tại của `llmops-model-eval-db-design` và `llmops-cicd-design` trong workspace.

## Kết luận

Prototype **ổn về cấu trúc và kiểm thử luồng GĐ2**, nhưng **chưa tích hợp trực tiếp được với workflow mẫu CI/CD**. Các thiết kế thống nhất về hướng kiến trúc, còn lệch hợp đồng evaluation, policy, dataset và xác thực. Chưa đủ bằng chứng trong lần kiểm tra này để xác nhận chất lượng câu trả lời bằng BKAI + Bedrock thật.

Theo [overview.md](../../archive/planning/initial-project-overview.md), GĐ2 của Phú là xây dựng prototype; GĐ3 hoàn thiện pipeline/KB; GĐ4 đánh giá; GĐ5 automated evaluation/gate. Vì vậy thiếu Ragas/Judge/MLflow ở GĐ2 là phần chưa triển khai theo lịch, không tự động là lỗi prototype. Tuy nhiên các hợp đồng bàn giao cần thống nhất sớm.

Chỉ thêm báo cáo này; không sửa mã nguồn, policy hoặc workflow. Báo cáo [ngày 10/10](rag-prototype-gd2.md) chủ yếu lưu hiện trạng trước sửa; không dùng các lỗi lịch sử trong đó làm kết luận cho code hiện tại.

## Bằng chứng thực chạy

Môi trường kiểm tra: Python 3.11.9 trên Windows, không tải model hoặc gọi API trả phí.

| Kiểm tra | Kết quả |
|---|---|
| `python -m pytest rag_prototype/tests -q` tại thư mục model/eval | 18 passed, 1 warning PyVi/NumPy, exit 0. |
| `python -m unittest discover -s tests -v` tại thư mục CI/CD | 16 passed, exit 0. |
| `python rag_prototype/run_prototype.py --fast-test` | Exit 0; Qdrant memory; 1 văn bản `74/VBHN-VPQH`, 10 Điều; 62 chunks; 4 contexts thuộc Điều 5; status `DEMO_MOCK`. |
| Thống kê dữ liệu | Corpus 405 văn bản; testset 999 QA; subset CI hiện tại 100 QA, dạng JSON array với `question_id`. |
| Probe policy bằng dữ liệu tổng hợp | CI gate PASS khi F/R = 0,875, P/C = 0,725; baseline F/R = 0,9, P/C = 0,75. Mỗi metric giảm 0,025. Chỉ giảm `minimum_cases` xuống 2 để dùng fixture; giữ nguyên ngưỡng policy. |
| Probe schema bằng object theo hình dạng báo cáo thiết kế | Gate từ chối ở bước đầu với `evaluation did not complete`, vì thiếu top-level `status=completed`; các trường bắt buộc khác cũng chưa được ánh xạ. |

Số token tối đa 224 ở smoke test là **ước lượng mock**, không xác nhận token BKAI thực. Test Bedrock dùng mock SDK, không chứng minh tài khoản gọi model được. Chưa chạy BKAI thật, Bedrock/Judge thật, Qdrant Docker, Ubuntu/Python 3.12, GitHub Actions, security scanners hoặc deployment trong lần review này.

## Những phần đã khớp

- Modules config/chunker/embeddings/vector_store/generator/pipeline tách rõ trách nhiệm.
- Chunk theo Điều/Khoản, cửa sổ token tối đa 224 gồm header/special tokens, overlap tối đa 32; embedder thật kiểm tra input trước encode.
- Cùng preprocessing cho document/query; BKAI 768 chiều và revision đã pin; không tự fallback sang mock.
- Qdrant Cosine; ID theo doc/snapshot/span; kiểm tra trùng ID, dimension và số points; tách collection mock/BKAI, lọc snapshot vừa ingest.
- Retrieve 8 ứng viên, deduplicate, giữ tối đa 4; lưu text nguồn, span, số hiệu, Điều/Khoản.
- Generator cấu hình Haiku 4.5; prompt yêu cầu grounding/citation và escape evidence; provider lỗi được biểu diễn `ERROR`, CLI exit 2.
- Không nạp ground truth vào KB; Judge dự kiến nằm ngoài runtime. CI gate tự tính điểm từ từng case, kiểm tra hash dataset, SHA commit và độ phủ ID thay vì tin aggregate.

## Các điểm chưa khớp cần chốt

### 1. Cao — schema báo cáo và CLI evaluation chưa nối được

Thiết kế [mục 6.2](../../engineering/llmops/pipeline-design.md#62-cấu-trúc-output-evaluation--đặc-tả-schema) dùng `run_config`, `sample_counts`, `aggregate_metrics`, `per_question_results`, `quality_gate`. Code [quality_gate.py](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/blob/e58b53b16c25715ba084b037e005307cf66180ec/llmops-cicd-design/ci/quality_gate.py) yêu cầu `status`, `commit_sha`, `dataset_sha256`, `judge_id`, `configuration_id`, `cases`; từng case cần `id`, `status=ok`, bốn metrics, `latency_ms`, `cost_usd`.

Hiện chưa có `evaluation/run.py`, CLI `python -m evaluation.run`, baseline thật hay adapter tạo báo cáo tương thích. Output demo `{ingestion, result}` của `run_prototype.py` không phải báo cáo evaluation và không dùng làm baseline.

Đề xuất: giữ báo cáo chi tiết để phân tích/MLflow, xuất riêng báo cáo CI theo contract của gate. Dùng cùng dữ liệu case làm nguồn cho cả hai; không lấy điểm aggregate dựng ngược thành từng case. Evaluator phải từ chối mock, lưu lỗi case và enforce budget trong lúc thực thi.

### 2. Cao — policy CI/CD yếu hơn policy LLMOps

| Điều kiện | Thiết kế LLMOps | Code policy CI/CD |
|---|---|---|
| Faithfulness | ≥0,85 | ≥0,85 |
| Answer Relevance | ≥0,80 | ≥0,80 |
| Precision / Recall | ≥0,75 | ≥0,70 |
| Mức giảm tối đa so baseline | 0,02 | 0,03 |
| Runtime p95 | <5000 ms | ≤5000 ms |
| CI size | 100 QA, fallback 50; hành vi riêng | Workflow tối đa 30 case; gate phủ toàn bộ dataset |
| Budget cap | $5/run | $1/run |

Nguồn: [bảng metrics và dự toán](../../engineering/llmops/pipeline-design.md), [quality-policy.json](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/blob/e58b53b16c25715ba084b037e005307cf66180ec/llmops-cicd-design/ci/quality-policy.json), [evaluate.yml](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/blob/e58b53b16c25715ba084b037e005307cf66180ec/llmops-cicd-design/examples/github-actions/evaluate.yml).

Probe tổng hợp nêu trên chứng minh cùng kết quả có thể PASS CI/CD nhưng FAIL mục tiêu LLMOps. Cả hai tài liệu đều gọi ngưỡng là đề xuất, nên cần nhóm chọn một policy sau benchmark; không tự hạ ngưỡng để CI xanh. Chốt size, budget, max-cases và baseline cùng một lần.

### 3. Cao — workflow chưa phù hợp layout và dependency prototype

[ci.yml](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/blob/e58b53b16c25715ba084b037e005307cf66180ec/llmops-cicd-design/examples/github-actions/ci.yml) yêu cầu `app/`, root `tests/`, hai requirements lock có hash, lint/security cho `app tests ci evaluation`, coverage `app`, và build Dockerfile tại root. Prototype nằm trong `rag_prototype/`, test trong `rag_prototype/tests/`, chỉ có `requirements_prototype.txt`; chưa có app Dockerfile, API/health endpoint hoặc lock có hash.

Workflow dùng Python 3.12; dependency prototype ghi đã kiểm tra trên 3.11. Đây là khoảng trống xác minh, chưa có bằng chứng lỗi trên 3.12. Workflow hiện ở `examples/`, chưa tự kích hoạt; README CI/CD đã công bố các điều kiện tích hợp này.

Đề xuất GĐ2: CI cơ bản chạy mock tests đúng package/path trên phiên bản Python đã thống nhất, không cần secret. GĐ3 chuẩn hóa layout, lock và container. Không copy nguyên workflow đầy đủ rồi coi là CI prototype đã hoạt động.

### 4. Cao — authentication evaluation chưa khớp Bedrock

[evaluate.yml](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/blob/e58b53b16c25715ba084b037e005307cf66180ec/llmops-cicd-design/examples/github-actions/evaluate.yml) chỉ truyền và kiểm tra `LLM_API_KEY`. Prototype dùng boto3 và cấu hình `AWS_BEARER_TOKEN_BEDROCK` hoặc AWS credential/profile; không đọc `LLM_API_KEY`. Job evaluation chưa có bước assume role và quyền `id-token: write` như job publish.

Vì evaluator chưa tồn tại, cũng chưa có adapter xác thực nối hai bên. Chốt một cách: secret Bedrock đúng tên được adapter sử dụng, hoặc role OIDC dành riêng cho evaluation, cùng region/model IDs và quyền của Generator/Judge. Profile local không phải cấu hình runner CI.

### 5. Trung bình — dataset và trigger khác nhau

Subset hiện tại `testset_ci_gate_100.json` là JSON array với `question_id`; gate đọc JSONL với `id`. Cần manifest đã đối soát và exporter giữ ID ổn định, kèm hash dataset; không chỉ đổi đuôi tệp. Default ingest 1 văn bản/10 Điều là phạm vi demo, chưa bảo đảm bao phủ căn cứ của dataset evaluation.

Thiết kế RAG mục 3.4 ghi evaluation tự động khi PR; CI/CD thiết kế evaluation có secret chỉ sau push vào `main`. Đề xuất thống nhất: PR chạy kiểm thử không secret; evaluation thật trên commit main trước publish/deploy. Bộ 30 ca hành vi có rubric riêng trong thiết kế, nhưng code gate hiện chưa enforce rubric; cần thêm điều kiện gate hoặc bước kiểm tra riêng trước release, không ép mọi ca hành vi có đủ bốn metric answerable.

### 6. Trung bình — runtime và định danh evaluator chưa đầy đủ

[pipeline.query](../../../llmops-model-eval-db-design/rag_prototype/pipeline.py) trả `request_id`, không có `trace_id`; lỗi là `error.code`, khác trường `error_code` trong thiết kế. Có trạng thái mock `DEMO_MOCK` bên cạnh ba trạng thái runtime thật. Chưa có tracing Phoenix hoặc API, chưa có `cost_usd`; usage mới từ generator. `latency_ms` đo runtime query, phù hợp tách khỏi thời gian judge nếu evaluator giữ đúng ý nghĩa này.

Gate chỉ so `judge_id`; `configuration_id` chỉ bắt buộc là string không rỗng. Cần định danh evaluator chứa cả judge/profile, prompt/rubric, evaluator embedding và revision, metric implementation/version. Không yêu cầu candidate và baseline có cùng runtime configuration vì chính runtime là thứ cần so sánh; hãy tách runtime identity khỏi evaluator identity.

## Các giới hạn prototype để hoàn thiện GĐ3

- Chưa có ngân sách context đo bằng tokenizer generator; giới hạn token BKAI không đồng nghĩa giới hạn context LLM. Dedup 8→4 đã có, phần context budget của thiết kế chưa có.
- Citation check xác minh có ID nguồn đã retrieve, chưa chứng minh từng kết luận được nguồn hỗ trợ. Kiểm chứng bằng model thật, đánh giá và ca hành vi.
- Nhận diện phụ chú dựa vào số Điều giảm/lặp là heuristic; cần kiểm tra toàn KB trước coi metadata Điều/Khoản chính xác.
- Snapshot phụ thuộc corpus/config nhưng chưa ghi đầy đủ phiên bản PyVi/tokenizer/dependency. Cần manifest effective config và version để so baseline tái lập.
- Query cần ingest trước, chưa có luồng serving mở snapshot đã nạp để query độc lập. Snapshot cũ còn lưu; cần retention/cleanup khi mở rộng.

## Thứ tự bàn giao đề xuất

1. **Ngay GĐ2:** lưu output demo thật BKAI + Bedrock, ca trả lời trực tiếp và ca thiếu căn cứ; CI mock chạy đúng path; thống nhất Python và runtime contract với nhóm tracing/health.
2. **Trước GĐ3:** thống nhất policy, schema CI, trigger và authentication; chuẩn hóa dependency/container/layout. Chốt mẫu contract chưa cần dựng điểm evaluation giả.
3. **GĐ4:** dựng harness Ragas/Judge, dataset manifest/reference có căn cứ trong KB, hiệu chỉnh Judge, budget/retry và báo cáo case; đo baseline thật.
4. **GĐ5:** nối harness vào gate/workflow, kiểm chứng FAIL/ERROR chặn release, rubric hành vi và artifact; sau đó xác minh publish/deploy.

Có thể trình bày hiện trạng là: **“Prototype RAG GĐ2 đã chạy và có kiểm thử hồi quy; thiết kế evaluation/CI-CD cần đồng bộ contract trước tích hợp các giai đoạn tiếp theo.”**
