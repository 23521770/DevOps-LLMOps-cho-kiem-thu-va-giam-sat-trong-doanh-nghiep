# Chạy đánh giá RAG — GĐ4, chuẩn bị đầu vào cho GĐ5

**Owner:** Phú; Vân nhận CLI/report để tích hợp CI. Tiến độ và nghiệm thu chỉ ghi tại [checklist](../../docs/evidence/README.md). Hướng dẫn này giải thích cách chạy từ source, không xác nhận đã hoàn thành các GĐ.

## Tìm đúng code theo công việc

| GĐ / công việc | Nơi sửa | Trách nhiệm |
|---|---|---|
| GĐ3 — ứng dụng RAG | `../rag_prototype/` | Retrieval, generation, API, manifest KB và smoke; không nhúng evaluator vào API |
| GĐ4 — chuẩn bị data | `../verify/` | Tuyển/review/freeze 230 ca, schema và rubric; [cách tái tạo](../verify/verify_evidence_README.md#data-v1-1) |
| GĐ4 — đọc dataset | `dataset.py`, `io.py` | Kiểm version/hash, chọn split/ID, ánh xạ output thực tế sang Ragas |
| GĐ4 — thu câu trả lời | `runtime.py` | BKAI + Qdrant + Bedrock thật; không ingest hoặc đưa gold vào prompt runtime |
| GĐ4 — chấm điểm | `judge.py`, `ragas_metrics.py`, `behavior.py` | Adapter Bedrock/BKAI, bốn metric Ragas và rubric Behavior riêng |
| GĐ4 — chạy và lưu | `__main__.py`, `runner.py` | CLI, checkpoint từng ca/metric, exit code thật; không tự retry ca lỗi |
| GĐ4 — ngân sách/nguồn chạy | `budget.py`, `ledger_sync.py`, `provenance.py`, `package_worker.py` | Reserve trước mỗi request, giữ lịch sử ledger, chặn nhầm checkout và đóng gói source an toàn |
| GĐ4 — phiên bản và kiểm thử | `config/`, `requirements.cpu.lock`, `tests/` | Config JSON có version, dependencies pin và fixtures không gọi model |
| GĐ5 — policy/gate | `quality_gate.py`, `../../ci/check-rag-quality.py` | Tích hợp thử trên report lịch sử theo policy 05/12; chưa gắn image candidate để cho phép promotion. `../../ci/quality_gate.py` cũ dùng schema khác |

## Điều kiện và cài đặt

Gate số liệu/replay không cần cài Ragas/Torch hoặc API key. Từ root repo, `python3 ci/check-rag-quality.py --action replay` dùng projection baseline/regression của Phú; [runbook Jenkins](../../infrastructure/jenkins/README.md#910-buildquét-rag-và-thử-quality-gate-không-gọi-model) ghi policy thử, nguồn dữ liệu, exit code và giới hạn. `release_eligible=false` luôn được giữ; replay PASS chưa phải quality PASS của image mới. Module gate được nhận riêng từ PR #28, không xác nhận phần còn lại của PR đã merge. Các bước collect/score bên dưới là quy trình paid riêng, chưa chạy trong đợt nối gate này.

Chạy từ **`llmops-model-eval-db-design/`**, nơi chứa cả `rag_prototype` và `evaluation`. Linux amd64/Python 3.11 là môi trường mục tiêu của lock. Tạo venv evaluator riêng, giữ môi trường API độc lập:

```bash
python3.11 -m venv .venv-evaluation
.venv-evaluation/bin/python -m pip install -r evaluation/requirements.cpu.lock
.venv-evaluation/bin/python -m pip check
.venv-evaluation/bin/python -m pytest rag_prototype/tests evaluation/tests -q
```

Lock được lấy từ môi trường Linux đã kiểm `pip check`; chưa có bằng chứng cài lại lock từ môi trường sạch trên agent 4 GiB. Không cài thêm Ragas/LangChain vào venv API. Tài liệu tham chiếu: [Ragas 0.4.3](https://pypi.org/project/ragas/0.4.3/), [adapter LLM phiên bản 0.4.3](https://github.com/vibrantlabsai/ragas/blob/v0.4.3/src/ragas/llms/base.py). Lock giữ các package LangChain tương thích; adapter chỉ gọi Bedrock, không cần OpenAI API key.

Các inputs phải có trước khi `collect`:

- Dataset ready v1.1 cùng manifest, schema, rubrics và bốn splits; không chỉ copy riêng `dev.jsonl`. Artifacts local ở `verify/evidence_verification/dataset-230-v1.1-ready/`.
- KB ready đã restore theo [guide runtime](../rag_prototype/GUIDE_HANDOFF.md), corpus hash trùng dataset, Qdrant truy cập được và BKAI cache đúng revision.
- Các biến runtime: `CORPUS_PATH`, `QDRANT_MODE=docker`, `QDRANT_URL`, `EMBEDDING_CACHE_PATH`; đường dẫn phải tồn tại **trong môi trường worker**, không dùng đường dẫn Windows ở container Linux. Ví dụ khi chạy trong mạng Compose: `/app/datasets_raw/bidding_knowledge_corpus.jsonl`, `http://qdrant:6333`, `/app/.hf-cache`.
- Quyền Bedrock model dưới đây, credentials bằng profile/role ngoài Git. Có credentials không tự cấp quyền chạy có phí: CLI cần `--allow-paid`.
- Ledger canonical **`artifacts/stage3-cost-ledger.json`** hiện có, không xóa/tạo lại để làm mới budget. Chỉ một worker dùng ledger; nếu copy sang container thì tạm ngừng các tác vụ paid khác, đồng bộ về sau run.

Model runtime/Judge pin **`us.anthropic.claude-haiku-4-5-20251001-v1:0`**, region **`us-east-1`**; embedding runtime/evaluator **`bkai-foundation-models/vietnamese-bi-encoder`**, revision **`84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0`**, PyVi. `config/evaluator.v1.json` dùng output cap 1024 và Ragas 0.4.3; `evaluator.scope-pilot.v1.json` là cấu hình thử cap 512 cho câu ngắn, không dùng làm baseline toàn bộ data. Thay model/metric/prompt/config phải giữ phiên bản và hash mới, không gộp điểm của hai cấu hình.

## Plan → collect → score

Ví dụ Bash dưới đây dùng Python đã cài dependencies trong venv và **ledger local hiện tại**. Nếu container dùng Python khác, thay đúng đường dẫn executable, không cài lại API:

```bash
eval_python=.venv-evaluation/bin/python
dataset=verify/evidence_verification/dataset-230-v1.1-ready
ledger=artifacts/stage3-cost-ledger.json
"$eval_python" -m evaluation plan --dataset-dir "$dataset" --ledger "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092 --case-id RUNTIME_scope
```

`plan` chỉ đọc/hash/kiểm inputs, không gọi model; hiển thị reservation còn lại, không cam kết đủ tiền cho số ca đã chọn. **0.930908 là mốc ledger trước đợt ban đầu, giữ nguyên qua mọi lần sửa/chạy lại.** Phú đã cho phép trần tổng 5 USD: truyền cap tăng từ mốc là **4.069092**, vì `0.930908 + 4.069092 = 5`. Giữ toàn bộ reservations cũ; nguồn quyền và số mới tại checklist chung. Các lệnh paid bên dưới là hướng dẫn, chưa phải yêu cầu chạy toàn bộ baseline trong đợt ưu tiên issue #6. Máy khác nhận ledger/budget đúng run của mình, không chép mốc rồi tạo ledger rỗng.

```bash
"$eval_python" -m evaluation collect --dataset-dir "$dataset" --ledger "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092 --kb-manifest artifacts/runtime/kb-full.json --case-id RUNTIME_scope --case-id RUNTIME_independence --output-dir artifacts/evaluation/runtime-new --allow-paid
"$eval_python" -m evaluation score --dataset-dir "$dataset" --ledger "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092 --runtime-report artifacts/evaluation/runtime-new/report.json --case-id RUNTIME_scope --output-dir artifacts/evaluation/score-new --allow-paid
```

Chạy tuần tự và dừng khi lệnh trước lỗi. `collect` mở KB hiện có, lưu answer, contexts, citations, model/prompt/retriever/snapshot, usage, hash source và config an toàn. `score` đọc lại đúng answer/contexts đó, không gọi runtime để sinh lại đáp án. Gold chỉ vào trường `reference` của evaluator; tuyệt đối không thay contexts bằng gold/evidence của dataset. Hash dataset và câu hỏi phải trùng; report mock/model/snapshot sai bị chặn.

`--split dev --limit 20` chọn pilot Dev đầu tiên; không truyền ID và limit cùng lúc. Chạy Behavior bằng `--split behavior` cho cả collect và score. CI 50 dành regression sau khi khóa cấu hình; Holdout 100 bị chặn nếu thiếu `--allow-holdout`, chỉ mở khi nghiệm thu cuối. Không dùng CI/Holdout để sửa retrieval. Các bước 20 pilot, Dev 50 và Behavior 30 cần dự toán/ngân sách riêng; không chạy cả 230 để thử harness.

Có thể chẩn đoán riêng metric bằng `score --metric context_precision --metric context_recall ...`; report khi đó **PARTIAL, exit 1** vì thiếu bốn metric đầy đủ. Faithfulness/Answer Relevancy/Context Precision/Context Recall dùng Ragas thật, tuần tự một worker. Answer Relevancy strictness 3 cần nhiều request Judge và BKAI; hai metric context không tải thêm BKAI. Chưa dịch/hiệu chỉnh prompt Ragas bằng chuyên gia; hướng dẫn Judge ưu tiên tiếng Việt.

## Đọc kết quả và chạy lại

| Kết quả | Ý nghĩa / hành động |
|---|---|
| `collect COMPLETE`, exit 0 | Đúng status/identity/citations contract; vẫn phải kiểm nội dung đầy đủ |
| `score COMPLETE`, exit 0 | Đã tính đủ metric được contract yêu cầu; `quality_gate=NOT_CONFIGURED`, không được coi là đạt ngưỡng release |
| `FAIL` hoặc `PARTIAL`, exit 1 | Sai kỳ vọng/rubric hoặc thiếu metric; không chuyển thành PASS bằng bỏ ca lỗi |
| `ERROR`, exit 2 | Lỗi provider/schema/source/budget hoặc response bị cắt; giữ checkpoint và reservation, không tự gọi lại |

Behavior có từng rule boolean và lý do; sai status không gọi Judge, sai rule trả FAIL. Ca answerable bị từ chối giữ lại với `ANSWERABLE_REFUSED`, không loại khỏi tổng số để làm đẹp điểm. Report JSON có usage và request ID từng call, chưa có hóa đơn AWS hay human calibration. Logs không in SDK credentials. Dataset/evidence trong đồ án là snapshot nghiên cứu công khai, không dùng để khẳng định luật hiện hành.

Output directory phải mới. CLI hiện **không resume request Judge**; không chạy lại nguyên thư mục để thay report lỗi. Nếu cần chạy lại, chọn đúng ID/metric, output mới, giữ ledger và ghi lý do/config thay đổi. SDK một attempt, nhịp tối thiểu 6 giây, không hoàn reservation khi timeout/lỗi. Ước tính usage và cận reserve là hai số khác nhau; reserve dùng cận UTF-8 + wrapper và giá bảo thủ, không phải tiền đã trừ. Guard hiện nhận cap tối đa 5 USD và luôn chặn `anchor + cap > 5`; không dùng cap 5 với anchor 0.930908 vì sẽ vượt tổng được duyệt.

## Worker tách khỏi API đang bật

Đóng gói source bằng allowlist thay vì copy nguyên thư mục có `.env`/`.venv`:

```bash
"$eval_python" -m evaluation.package_worker --output artifacts/evaluation-worker-new.zip
```

Archive dùng allowlist Python source/tests, JSON fixtures/config và các file build/Compose/lock được nêu rõ; dữ liệu/cache/credentials không đi kèm. Dependencies của worker evaluator vẫn theo lock riêng. Khi giải nén ở `/tmp/worker-new`, bắt buộc `cd /tmp/worker-new` trước `python -m evaluation ...`; Docker tương đương `docker exec -w /tmp/worker-new ...`. `PYTHONPATH` riêng chưa đủ nếu current directory vẫn là `/app` của API cũ. Guard provenance chặn hai package nạp từ hai checkout khác nhau trước khi gọi model. Test fixtures tự cách ly `KB_MANIFEST_PATH`/mock provider khỏi env serving.

Sau khi copy ledger worker về local, dùng lệnh kiểm prefix lịch sử rồi đồng bộ:

```bash
"$eval_python" -m evaluation.ledger_sync --incoming verify/evidence_verification/g4-evaluator-local/cost-ledger.json --canonical "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092
```

Exit 0 nếu giữ được nguyên prefix canonical; exit 2 nếu schema/budget/lịch sử khác nhau. Không hợp nhất các nhánh ledger song song bằng cộng tay. Lệnh chạy lại được với cùng ledger, không gọi AWS.

## Tài nguyên và ranh giới CI

PR chạy fixtures/mock như lệnh pytest, không cấp Bedrock secrets. Evaluation paid chạy job riêng sau khi có quyền/ngân sách. Collect và score là hai process tuần tự, không ingest KB hoặc tải embedding API có phí. Chưa đo peak RAM/disk/time toàn job trên **2 vCPU/4 GiB**, nên chưa hứa full evaluation vừa agent đó. Không cài bộ evaluator vào serving image. Vân chốt worker/cache/giới hạn sau đo; Lân/Phúc nhận image/runtime và manifest dev theo guide GĐ3, Argo CD tiếp tục sở hữu deploy.

Bằng chứng local của đợt xây harness nằm tại `../verify/evidence_verification/g4-evaluator-local/`: `summary.json`, `result.md`, report runtime, report Ragas lỗi/partial và ledger có đủ lịch sử. Các artifact này ignored, chưa có trên máy người clone; nhận bundle dataset/evidence đúng hash từ owner trước khi tái lập. Phiên bản data và tiến độ xem nguồn tương ứng ở đầu README.
