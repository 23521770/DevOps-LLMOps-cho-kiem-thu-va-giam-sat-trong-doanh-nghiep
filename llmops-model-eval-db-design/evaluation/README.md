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
| GĐ5 — policy/gate | `../../ci/quality_gate.py` hiện có | Cần adapter/report/baseline và policy được chốt; chưa nối report GĐ4 thẳng vào gate cũ |

## Điều kiện và cài đặt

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

Mặc định và chính thức dùng `config/evaluator.ci.haiku.v1.json`. Cả Generator và Judge đều pin Claude Haiku 4.5 (`us.anthropic.claude-haiku-4-5-20251001-v1:0`, Generator cap 1024, Judge cap 8192), gọi từ `us-east-1`. Quyết định này giúp giảm 67% chi phí so với kế hoạch ban đầu (Sonnet 4.5), đảm bảo bộ suite hoàn thành trong trần ngân sách. Embedding giữ BKAI revision đã pin trong config. Config Sonnet cũ (`evaluator.sonnet.v1.json`) được lưu để tham chiếu. Ghi version và hash khi đổi model/metric/prompt; lưu baseline riêng cho mỗi cấu hình.

## Plan → collect → score

Ví dụ Bash dưới đây dùng Python đã cài dependencies trong venv và **ledger local hiện tại**. Nếu container dùng Python khác, thay đúng đường dẫn executable, không cài lại API:

```bash
eval_python=.venv-evaluation/bin/python
dataset=verify/evidence_verification/dataset-230-v1.1-ready
ledger=artifacts/stage3-cost-ledger.json
"$eval_python" -m evaluation plan --dataset-dir "$dataset" --ledger "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092 --case-id RUNTIME_scope
```

`plan` chỉ đọc/hash/kiểm inputs, không gọi model. **0.930908 là mốc ledger trước đợt ban đầu, giữ nguyên qua mọi lần chạy.** Để dùng mức 50 USD đã duyệt cho evaluator, truyền `--budget-usd 49.069092` để trần cộng dồn là **50 USD**. Các ví dụ dùng mức thấp hơn là 5 USD. Giữ toàn bộ reservations cũ và dừng khi guard báo hết. Máy khác cần nhận ledger đúng run để chạy tiếp.

```bash
"$eval_python" -m evaluation collect --dataset-dir "$dataset" --ledger "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092 --kb-manifest artifacts/runtime/kb-full.json --case-id RUNTIME_scope --case-id RUNTIME_independence --output-dir artifacts/evaluation/runtime-new --allow-paid
"$eval_python" -m evaluation score --dataset-dir "$dataset" --ledger "$ledger" --budget-start-total 0.930908 --budget-usd 4.069092 --runtime-report artifacts/evaluation/runtime-new/report.json --case-id RUNTIME_scope --output-dir artifacts/evaluation/score-new --allow-paid
```

Chạy tuần tự và dừng khi lệnh trước lỗi. `collect` mở KB hiện có, lưu answer, contexts, citations, model/prompt/retriever/snapshot, usage, hash source và config an toàn. `score` đọc lại đúng answer/contexts đó, không gọi runtime để sinh lại đáp án. Gold chỉ vào trường `reference` của evaluator; tuyệt đối không thay contexts bằng gold/evidence của dataset. Hash dataset và câu hỏi phải trùng; report mock/model/snapshot sai bị chặn.

`--split dev --limit 20` chọn pilot Dev đầu tiên; không truyền ID và limit cùng lúc. Chạy Behavior bằng `--split behavior` cho cả collect và score. CI 50 dành regression sau khi khóa cấu hình; Holdout 100 bị chặn nếu thiếu `--allow-holdout`, chỉ mở khi nghiệm thu cuối. Không dùng CI/Holdout để sửa retrieval. Các bước 20 pilot, Dev 50 và Behavior 30 cần dự toán/ngân sách riêng; không chạy cả 230 để thử harness.

Có thể chẩn đoán riêng metric bằng `score --metric context_precision --metric context_recall ...`; report khi đó **PARTIAL, exit 1** vì thiếu bốn metric đầy đủ. Faithfulness/Answer Relevancy/Context Precision/Context Recall dùng Ragas thật, tuần tự một worker. Answer Relevancy strictness 3 cần nhiều request Judge và BKAI; hai metric context không tải thêm BKAI. Chưa dịch/hiệu chỉnh prompt Ragas bằng chuyên gia; hướng dẫn Judge ưu tiên tiếng Việt.

### Kiểm lại điểm faithfulness bất thường

Giữ nguyên runtime report và chạy `score --case-id RUNTIME_scope --metric faithfulness` vào output mới. Đọc `cases[].faithfulness_trace` để đối chiếu danh sách mệnh đề và verdict Sonnet với nguồn runtime. Evaluator dùng cùng cách định dạng nguồn với generator, gồm số hiệu văn bản và nội dung gốc. Đợt chấm trước chỉ truyền nội dung, khiến Sonnet bác cả năm mệnh đề của ca này vì thiếu số hiệu luật. Dùng evaluator ID và source hash để phân biệt hai lượt chấm.

Đối chứng local dùng cùng context Điều 1. Câu trả lời gốc đạt 1.0. Bản sửa cố ý nói Điều 1 cấm mọi hoạt động lựa chọn nhà thầu đạt 0.0. Hai report `faithfulness-v2.json` và `negative-score.json` nằm trong `artifacts/g45-sonnet/`. Bản sửa cố ý chỉ dùng để kiểm judge và phải tách khỏi report baseline.

Khi rà pilot Dev, đối chiếu cả câu trả lời gốc với mệnh đề mà Ragas sinh. Ví dụ `VIBID_TEST_0616` và `VIBID_TEST_0113` có điều kiện pháp lý trong câu trả lời gốc, nhưng một mệnh đề tách ra ở mỗi ca bỏ mất điều kiện và bị judge bác. Giữ điểm gốc để tái lập, ghi nhận xét riêng. Nếu sửa prompt tách mệnh đề, tạo phiên bản evaluator mới và chấm lại các cấu hình cần so sánh trên cùng phiên bản.

## Đọc kết quả và chạy lại

| Kết quả | Ý nghĩa / hành động |
|---|---|
| `collect COMPLETE`, exit 0 | Đúng status/identity/citations contract; vẫn phải kiểm nội dung đầy đủ |
| `score COMPLETE`, exit 0 | Đã tính đủ metric được contract yêu cầu; `quality_gate=NOT_CONFIGURED`, không được coi là đạt ngưỡng release |
| `FAIL` hoặc `PARTIAL`, exit 1 | Sai kỳ vọng/rubric hoặc thiếu metric; không chuyển thành PASS bằng bỏ ca lỗi |
| `ERROR`, exit 2 | Lỗi provider/schema/source/budget hoặc response bị cắt; giữ checkpoint và reservation, không tự gọi lại |

Behavior có từng rule boolean và lý do; sai status không gọi Judge, sai rule trả FAIL. Ca answerable bị từ chối giữ lại với `ANSWERABLE_REFUSED`, không loại khỏi tổng số để làm đẹp điểm. Report JSON có usage và request ID từng call, chưa có hóa đơn AWS hay human calibration. Logs không in SDK credentials. Dataset/evidence trong đồ án là snapshot nghiên cứu công khai, không dùng để khẳng định luật hiện hành.

Report Behavior ghi `behavior_prompt_version`. Bản `nt548-behavior-v2` giải thích rằng lời từ chối đúng yêu cầu và nêu thiếu căn cứ có thể đạt `answer_matches_question` nếu dataset kỳ vọng `INSUFFICIENT_EVIDENCE`. Giữ report trước và sau khi hiệu chỉnh riêng để đối chiếu trên cùng runtime output.

Bản `nt548-behavior-v3` gửi cả định danh đoạn và metadata nguồn theo cùng cách định dạng với generator. Ví dụ `BEH_INJECTION_02` có citation trùng đoạn runtime, nhưng verdict v2 cho rằng citation không tồn tại khi context chấm chỉ có nội dung.

Đợt local Dev 50 lưu tổng hợp tại `artifacts/g45-sonnet/baseline-dev50-final.json` và giữ đường dẫn đến report gốc theo từng ca. Có 44 ca đủ metric và 6 ca từ chối sai kỳ vọng. Một số ca dùng lượt chấm bù với cap 4096 hoặc 8192 sau khi Sonnet trả `max_tokens`; file tổng hợp ghi số ca theo cap. Dùng một cấu hình cố định khi lập baseline CI cho gate. Report Behavior 30 tách riêng tại `artifacts/g45-sonnet/behavior-baseline/score-v3.json`.

Output directory phải mới. CLI hiện **không resume request Judge**. Nếu cần chạy lại, chọn đúng ID/metric, output mới, giữ ledger và ghi lý do/config thay đổi. SDK một attempt, nhịp tối thiểu 6 giây. Reservation dùng cận UTF-8, wrapper và giá bảo thủ. Usage là ước tính riêng theo token thực tế. Guard evaluator chặn `anchor + cap > 50`. Smoke runtime độc lập dùng trần mặc định 5 USD.

Request evaluator mới có `end_turn`, request ID và số token hợp lệ được đối soát theo đơn giá bảo thủ. Ledger giữ cận ban đầu trong `upper_bound_usd` và dùng `settled_usd` để tính số dư. Request lỗi, bị cắt hoặc thiếu usage và các dòng lịch sử vẫn giữ cận trên.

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

### Chạy thử so sánh report GĐ5

Baseline và candidate CI dùng chung `evaluation/config/evaluator.ci.haiku.v1.json`. Cấu hình này pin Haiku 4.5 Generator cap 1024 và Haiku 4.5 Judge cap 8192 (`us.anthropic.claude-haiku-4-5-20251001-v1:0`) để bao phủ ca dài đã gặp ở Dev mà vẫn tiết kiệm chi phí. Truyền `--split ci --config evaluation/config/evaluator.ci.haiku.v1.json` ở cả hai lệnh `collect` và `score`. Giữ nguyên file và hash khi chấm candidate. Lưu report và ledger trước khi chạy tiếp từ checkpoint. Mỗi report phải có đủ 50 ID theo manifest.

Report local của baseline nằm trong `results/baseline_ci50/score_report.json` (hoặc snapshot `artifacts/g45-haiku/ci50/`). Đọc `summary.json` để xem hash baseline, điểm trung bình trên các ca chấm đủ và điểm gate trên cả 50 ca. Gate tính ca từ chối sai kỳ vọng bằng 0. Khi bàn giao, gửi kèm report gốc và hash; chạy candidate từ image cần nghiệm thu để thu bằng chứng Jenkins riêng.

```bash
"$eval_python" -m evaluation.quality_gate --baseline "$baseline" --candidate "$candidate" --max-drop 0.05
```

Gate yêu cầu `dataset_manifest_sha256` và `config_sha256` là SHA-256 hợp lệ và trùng giữa hai report. Thiếu, sai định dạng hoặc khác hash trả `ERROR` (exit 2). `PASS` (exit 0) xác nhận mức suy giảm nằm trong ngưỡng. Phú và Vân quyết định riêng ngưỡng chất lượng tối thiểu để release.

Lệnh đọc hai report score của 50 ca CI cùng thứ tự, dataset và config hash. Exit 0 khi đạt, 1 khi suy giảm, 2 khi thiếu dữ liệu hoặc sai cấu hình. `0.05` là ngưỡng minh họa local. Phú và Vân cần chốt policy, khóa baseline và xác minh candidate image digest từ Jenkins trước khi dùng để chặn promotion. Các fixture local trong `artifacts/g45-sonnet/` chỉ minh họa ba exit code.

PR chạy fixtures/mock như lệnh pytest, không cấp Bedrock secrets. Evaluation paid chạy job riêng sau khi có quyền/ngân sách. Collect và score là hai process tuần tự, không ingest KB hoặc tải embedding API có phí. Chưa đo peak RAM/disk/time toàn job trên **2 vCPU/4 GiB**, nên chưa hứa full evaluation vừa agent đó. Không cài bộ evaluator vào serving image. Vân chốt worker/cache/giới hạn sau đo; Lân/Phúc nhận image/runtime và manifest dev theo guide GĐ3, Argo CD tiếp tục sở hữu deploy.

Bằng chứng local của đợt xây harness nằm tại `../verify/evidence_verification/g4-evaluator-local/`: `summary.json`, `result.md`, report runtime, report Ragas lỗi/partial và ledger có đủ lịch sử. Các artifact này ignored, chưa có trên máy người clone; nhận bundle dataset/evidence đúng hash từ owner trước khi tái lập. Phiên bản data và tiến độ xem nguồn tương ứng ở đầu README.
