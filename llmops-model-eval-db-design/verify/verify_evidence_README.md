# Kiểm tra evidence và review runtime

**Owner:** Phú. Review câu trả lời GĐ3 theo quy trình sau. Kiểm QA/corpus bằng `verify_evidence.py` ở phần sau; hai phép kiểm không thay thế nhau.

**Run runtime/CI mới nhất:** xem `evidence_verification/issue6-local/result.md` và `summary.json`. Tám ca fixture v1.1 đã chạy model thật với retriever v2; AI review có hash riêng, không thay bản data ready hoặc đánh đồng với human review. Job local PASS/FAIL cùng candidate, HTTP Haiku và guard agent được lưu riêng; tiến độ chung chỉ tại [checklist](../../docs/evidence/README.md). Các mốc/lỗi cũ phía dưới là lịch sử theo source đã chạy.

<a id="data-v1-1"></a>

## Data hiện tại — v1.1 đã chốt để chạy evaluator

Chạy RAG/Ragas sau bước data dùng [evaluation README](../evaluation/README.md), code riêng khỏi `verify` và API. Tiến độ GĐ3–GĐ5 tại [checklist](../../docs/evidence/README.md). Chứng cứ run thật bổ sung ở `evidence_verification/g4-evaluator-local/`: `result.md` giải thích PASS contract/thiếu nội dung, `summary.json` và các report JSON/ledger giữ cả lỗi và điểm partial. Ngân sách data-pilot ghi bên dưới là snapshot trước đợt evaluator này; tổng mới xem receipt/checklist, không dùng số cũ để tính tiền còn lại.

**Ngày 01/11/2026, owner Phú:** bản sử dụng tiếp theo là `verify/evidence_verification/dataset-230-v1.1-ready/`. Đủ **230 ca = 50 Dev + 50 CI + 100 Holdout + 30 Behavior** (10 thiếu căn cứ / 10 một phần / 10 injection). Trạng thái máy đọc: `DATA_READY_FOR_EVALUATION_AI_REVIEWED`. Trạng thái này xác nhận phần chuẩn bị data theo AI review/schema/pilot; chưa phải RAG quality baseline hoặc nghiệm thu issue #6. Các mục v1 bên dưới giữ để đối chiếu lịch sử, được v1.1 thay thế về data sử dụng hiện tại.

### Đã sửa gì và vì sao?

| Thay đổi | Lý do và chứng cứ |
|---|---|
| `RUNTIME_scope` hỏi rõ **phạm vi điều chỉnh tại Điều 1** | Bỏ cách hiểu lẫn với danh sách hình thức lựa chọn nhà thầu; gold ghi đủ bốn nội dung của Điều 1 |
| `RUNTIME_independence` hỏi rõ **nhà thầu tham dự thầu theo khoản 2 Điều 6** | Gold nêu đúng các bên, hai nhóm ngoại lệ dẫn chiếu từ khoản 1 d và điều kiện đấu thầu hạn chế; không gộp nhà đầu tư/khoản 5 |
| Giữ lineage đủ 8 ca runtime; hai câu sửa có `original_question` và `legacy_runtime_observation` | Output smoke cũ thuộc câu cũ, không được gắn làm kết quả PASS của câu đã sửa. 6 câu còn lại không đổi |
| Thêm JSON Schema và **230 rubric theo ID** | Rõ status mong đợi, bắt buộc căn cứ/ngoại lệ, từ chối phần chưa biết, bỏ qua injection; Behavior chấm riêng với Ragas answerable |
| CI, Holdout, Behavior byte-identical với v1 | Không tuyển lại hoặc dùng kết quả Holdout để chỉnh data/model; chỉ sửa hai câu Dev |
| Schema/source/span/hash/count/split được kiểm và khóa version | Schema `dataset.schema.json`; bản vá có version `dataset_patch_v1_1.json`; manifest ghi hash inputs/outputs và script |

AI Codex/GPT-6 đã rà toàn bộ bản v1; v1.1 kế thừa 228 ca không đổi và rà lại hai ca sửa. Mã model/snapshot chính xác của Codex vẫn không được cung cấp, không tự điền. Reviewer thứ hai dùng **Bedrock thật**: `us.anthropic.claude-haiku-4-5-20251001-v1:0`, region `us-east-1`, temperature 0, output tối đa 512 tokens, một SDK attempt/request.

### Đã kiểm đến đâu?

- **230/230** đạt JSON Schema Draft 2020-12 bằng `jsonschema==4.26.0`, source span/hash và invariants số lượng/split; không còn ca `AI_REVIEWED_WITH_LIMITATION` trong bản data mới.
- **34 tests verify offline đạt**, gồm budget theo mốc cố định, checkpoint/resume không gọi lại ca đã xong, region rõ ràng, output JSON lỗi/truncated, legacy result không bị gán cho câu mới.
- Pilot **20/20 đúng kỳ vọng**: 10 gold được Haiku chấp nhận và 10 gold cố tình sửa sai bị từ chối. Chỉ dùng Dev/Behavior, không gửi nội dung CI/Holdout cho judge. Đây là kiểm dữ liệu/gold và rubric, chưa phải Ragas hay chạy RAG 230 ca.
- Lượt đầu thiếu region nên chưa gọi model; sau sửa region, một response có code fence khiến parser dừng. Đã giữ raw response và chỉ cho bóc đúng một code fence bao trọn JSON, không trích JSON tùy ý từ văn xuôi. AWS throttling sau 14 ca hoàn tất; tiếp tục 6 ca còn lại từ checkpoint đúng hash/prompt, nhịp ít nhất 6 giây/request, không gọi lại 14 ca đã xong.
- Ngân sách **mới tối đa 1 USD** được người dùng cho phép. Mốc ledger trước đợt `0.930908` USD reservation được giữ nguyên khi chạy lại; reservation tăng thêm toàn đợt **0.665722 USD**, kể cả request lỗi/không rõ kết quả. Usage estimate đã biết khoảng **0.0558371 USD**, gồm response lỗi wrapper; request throttled không tự hoàn reservation. Đây không phải hóa đơn AWS. Ước tính dùng US regional 1.1/5.5 USD/MTok theo [nguồn giá](https://platform.claude.com/docs/en/about-claude/pricing) kiểm ngày 01/11; cận reserve dùng 2/10, byte-bound và output cap.

### Mở file nào?

Trong `verify/evidence_verification/dataset-230-v1.1-ready/`:

- `review_index.csv`: 230 ID, split, loại ca, hai câu sửa và trạng thái; mở Excel để xem nhanh.
- `dev.jsonl`, `ci.jsonl`, `holdout.jsonl`, `behavior.jsonl`: bộ dùng tiếp; không ingest QA/gold vào KB.
- `rubrics.jsonl`: cách chấm từng ID và hash question/reference tương ứng.
- `changes.json`, `ai_review.jsonl`: thay đổi, lý do, người/model review và lineage về v1.
- `dataset.schema.json`, `validation.json`, `manifest.json`: contract và kiểm chứng/hash/version.
- `pilot_report.json`: đủ 20 kết quả judge thật, có Bedrock request IDs/usage; không chứa credentials.

Chứng cứ pilot và lịch sử lỗi/resume đầy đủ ở `verify/evidence_verification/data-pilot-v1.1/`; đọc `budget-receipt.json` để đối soát ngân sách. Ledger canonical local tại `artifacts/stage3-cost-ledger.json` đã đồng bộ sau khi xác minh prefix lịch sử cũ khớp. Artifacts local/ignored, chưa upload/commit/push.

### Tái tạo và kiểm lại

Từ gốc repo, cài dependency vào môi trường Python đang dùng nếu thiếu:

```powershell
python -m pip install -r .\llmops-model-eval-db-design\verify\requirements-validation.txt
python -X utf8 .\llmops-model-eval-db-design\verify\freeze_dataset.py --pilot-report .\llmops-model-eval-db-design\verify\evidence_verification\data-pilot-v1.1\report.json --output-dir .\llmops-model-eval-db-design\verify\evidence_verification\dataset-230-v1.1-rerun
```

Script dùng v1 final và bản vá/schema hiện có; chỉ ghi thư mục output mới, không gọi model. `--pilot-report` phải đúng hashes của toàn bộ data/rubric, đúng model và đủ 10 gold/10 mutant PASS mới được gắn trạng thái ready. Không truyền pilot thì chỉ `DATA_VALIDATED_PENDING_PILOT`. Exit 0 khi tạo được bản theo điều kiện, exit 2 khi source/hash/schema/pilot/output không hợp lệ. Không tự sửa hash hoặc ghi đè nhận xét để lấy PASS.

Muốn chạy lại **pilot có phí**, dùng `pilot_data_bedrock.py` trong runtime venv có boto3/config Bedrock đúng quyền; `--plan-only` không gọi AWS:

```powershell
python -X utf8 .\llmops-model-eval-db-design\verify\pilot_data_bedrock.py --dataset-dir .\llmops-model-eval-db-design\verify\evidence_verification\dataset-230-v1.1-ready --corpus .\llmops-model-eval-db-design\datasets_raw\bidding_knowledge_corpus.jsonl --ledger .\llmops-model-eval-db-design\artifacts\stage3-cost-ledger.json --output-dir .\llmops-model-eval-db-design\verify\evidence_verification\data-pilot-new --region us-east-1 --budget-usd 1 --plan-only
```

Chỉ thêm `--allow-paid --budget-start-total <mốc-reservation-trước-đợt-đã-được-duyệt>` khi có ngân sách cho đợt đó. Với đợt hiện tại giữ mốc **0.930908**, không lấy tổng mới làm mốc để bỏ qua phí/lỗi trước. Thêm `--resume-from <thư-mục-checkpoint>` và output mới để tiếp tục; chỉ reuse response hoàn tất có cùng data/model/prompt, giữ cả FAIL, không tự gọi lại để đổi điểm. Script exit 0 khi tất cả kỳ vọng đạt, 1 khi judge có bất đồng, 2 khi lỗi/thiếu quyền/budget/transport/schema. Mọi request lỗi hoặc timeout giữ reservation/checkpoint; không tự retry. Trong lượt thực thi này công cụ chạy ở `/tmp` container với credentials được app cung cấp, không thay image/API đang phục vụ.

Data đã sẵn sàng chuyển sang evaluator. Còn việc riêng: chạy runtime theo data mới, Ragas/baseline/policy và CI; không dùng kết quả pilot gold để báo RAG đã đạt 230 ca. Nguồn answerable bản này vẫn giới hạn snapshot Luật 22/2023/QH15; Behavior tổng hợp và AI review không thay nghiệm thu pháp lý độc lập nếu sau này cần.

## Bao nhiêu ca cần rà?

Theo [quy mô Phú đã chốt](../TO_DO_STAGE.md#1-giữ-đúng-quy-mô-và-phạm-vi), bộ đánh giá mục tiêu gồm **230 ca**: 50 Dev, 50 CI/Regression, 100 Holdout và 30 Behavior (10 thiếu căn cứ, 10 căn cứ một phần, 10 injection). 405 văn bản là KB, không phải số ca đánh giá. 999 QA là ngân hàng nguồn để tuyển; file subset 100 cũ chưa thay cho bộ CI 50 mới. Bản sử dụng hiện tại là v1.1 ở trên; v1 bên dưới giữ lịch sử, evaluator/baseline/policy vẫn là phần nghiệm thu riêng.

8 ca runtime GĐ3 nằm **trong tổng 230** của bản tuyển v1: `scope/eligibility/independence/language` ở Dev, `football/personal/partial/injection` ở Behavior. Không cộng thêm 8. Các ca và nhóm cùng căn cứ đã dùng phát triển không được vào Holdout.

## Bộ 230 ca đã tuyển và AI rà ngày 01/11/2026

Chứng cứ local tại `verify/evidence_verification/dataset-230-v1-final/` (được Git ignore). Trạng thái chung xem [checklist](../../docs/evidence/README.md). Bộ này gồm **196 QA từ ngân hàng đã khớp nguồn + 8 ca runtime + 26 Behavior tổng hợp mới**; đủ 50 Dev / 50 CI / 100 Holdout / 30 Behavior. QA/gold không được ingest vào KB.

| File | Mở để làm gì? |
|---|---|
| `review.md` | Đọc kết luận và giới hạn bằng lời dễ hiểu |
| `review_index.csv` | Lọc 230 ID theo split/loại/đã sửa/trạng thái; có thể mở bằng Excel |
| `ai_review.jsonl` | Chứng cứ AI rà từng ID: reviewer, rubric, điểm cần kiểm nguồn và lý do sửa |
| `dev.jsonl`, `ci.jsonl`, `holdout.jsonl`, `behavior.jsonl` | Câu hỏi và đáp án/rubric tham chiếu đã rà; giữ nội dung trước sửa trong `original_*` khi có sửa; source chỉ rõ Điều/span/hash corpus |
| `manifest.json` | Version schema, seed, hash inputs/outputs/quyết định review, giới hạn và phần chưa chạy |

AI đã đọc đủ 230 question/reference, đối chiếu các Điều nguồn cho phần có căn cứ. **47 ID được sửa/làm rõ/ghi giới hạn**, không có nghĩa 47 câu đều sai pháp lý. Ví dụ: sửa `<130%` khác `≤130%`, thêm điều kiện quốc tế, sửa câu đảo nghĩa lỗi chủ đầu tư và câu hỏi thiếu chủ thể; các câu trùng ý được sửa đa dạng hơn trong cùng Điều/split. Quyết định có phiên bản tại `curation_corrections_v1.json`; file này khóa ID và hash bản tuyển mà AI đã đọc, không phải kết quả một model API tự chạy.

Các giới hạn cần đọc đúng:

- `RUNTIME_scope` giữ câu cũ trong Dev với `AI_REVIEWED_WITH_LIMITATION`: đáp án theo cách hiểu phạm vi Điều 1, câu hỏi còn rộng. Không đưa câu này vào gate CI/Holdout để giả định có một gold duy nhất.
- `RUNTIME_independence` có gold đủ khoản 1–4 Điều 6; output runtime cũ vẫn có vấn đề. Chưa gọi lại model để chứng minh đã sửa retrieval/generation.
- Gold answerable của bản này chỉ dựa trên snapshot Luật 22/2023/QH15 có hash, chưa đại diện chất lượng cả 405 văn bản hay pháp luật hiện hành. 527 QA chưa đủ khớp nguồn không được lấy vào bộ này.
- Nhóm cùng Điều/căn cứ và nhóm gần nghĩa Điều 91/92 được gom cùng split; các paraphrase trong cùng split vẫn có thể chia sẻ căn cứ. 230 mẫu không phải 230 sự kiện độc lập.
- Behavior tổng hợp được tạo và rà trong cùng phiên AI, chưa phải bộ chuyên gia độc lập hoặc đủ chứng minh an toàn trước mọi injection.
- Chưa chạy RAG/Ragas trên bộ 230, chưa đo quality baseline, chưa chấm con người. Không cần Phú ký nội dung pháp lý chưa hiểu; có thể vận hành evaluator trước và giữ các điểm chưa chắc công khai.
- Holdout đã được rà **chất lượng dữ liệu**, chưa dùng kết quả RAG để chọn cấu hình. Giữ file local/cấp quyền cho evaluator, không dùng câu hoặc điểm Holdout để tinh chỉnh RAG.

### Tái tạo bản tuyển và áp đúng quyết định review

Owner Phú. Python 3.10+ và thư viện chuẩn; không cần model/API key/GPU. Chạy từ gốc repo:

```powershell
python -X utf8 .\llmops-model-eval-db-design\verify\verify_evidence.py --expected-matches 473 --output-dir .\llmops-model-eval-db-design\verify\evidence_verification\full-bank
python -X utf8 .\llmops-model-eval-db-design\verify\curate_dataset.py --output-dir .\llmops-model-eval-db-design\verify\evidence_verification\curation-v1-reproduced
python -X utf8 .\llmops-model-eval-db-design\verify\finalize_dataset_review.py --draft-dir .\llmops-model-eval-db-design\verify\evidence_verification\curation-v1-reproduced --output-dir .\llmops-model-eval-db-design\verify\evidence_verification\dataset-230-v1-final
```

Chạy tuần tự, dừng khi lệnh trước lỗi. Lệnh đầu cập nhật output kiểm nguồn cùng tên theo công cụ cũ; không sửa QA/corpus. Hai lệnh sau chỉ tạo thư mục mới, từ chối ghi đè; nếu output đã tồn tại thì giữ nguyên và đổi tên cả `--output-dir` của lần tuyển lẫn `--draft-dir` ở bước áp review. Các tên trong ví dụ đã được chạy ở máy này; không xóa nhận xét cũ chỉ để chạy lại.

`curate_dataset.py` nhận QA gốc, corpus, `full-bank/qa_results.jsonl` và `artifacts/stage3-generation.json` theo đường dẫn cố định trong domain; seed 20261101. Không có report runtime khi clone thì nhận đúng artifact từ Phú, không tạo giả 8 kết quả. Script chỉ tuyển ứng viên, **không tự gán AI-reviewed**. `finalize_dataset_review.py` nhận bản tuyển, corpus và `curation_corrections_v1.json`; chỉ áp AI review khi ID và hash bản tuyển trùng, rồi kiểm số lượng/rò Điều/Behavior/ID. Input khác hash phải review lại nội dung, không sửa hash quyết định để lách kiểm tra.

Hai công cụ mới exit **0** khi tạo xong, **2** khi inputs/count/hash/split/output không hợp lệ. Cả hai chỉ đọc nguồn và ghi artifacts local; không gọi AWS/model hay đo RAG quality. Chạy lại từ nguồn không gọi AI lại: tái tạo **quyết định AI đã lưu**. Model reviewer cụ thể phải được ghi bằng thông tin phiên thực tế như mục dưới, không suy từ tên script.

Kiểm offline các đường rò dữ liệu, hash sai, thiếu ID review, không ghi đè và nguồn cũ:

```powershell
python -X utf8 -m unittest discover -s .\llmops-model-eval-db-design\verify -p "test_*.py" -v
```

AI có thể rà **toàn bộ** từng bộ thay vì chỉ chọn mẫu. Người dùng không cần tự hiểu hết pháp luật để vận hành công cụ hoặc đọc kết quả: phần AI giải thích mỗi lỗi bằng câu hỏi, ý trả lời, câu nguồn hỗ trợ/không hỗ trợ và hành động đề xuất. Ca chưa đủ căn cứ vẫn để chưa kết luận; Phú không cần ký xác nhận pháp lý cho nội dung chưa hiểu. Chấp nhận rủi ro/giới hạn của đồ án khác với xác minh đáp án đúng pháp lý. Nếu cần nghiệm thu ngữ nghĩa độc lập, nhờ người hiểu nguồn kiểm những điểm bất đồng; không đổi nhãn AI thành human-reviewed.

### Ghi đúng AI nào đã rà

Mỗi lượt AI review phải ghi application, provider, model family, exact model/snapshot nếu có, ngày, rubric version, hash inputs, số ca thực sự đọc và ID chưa đọc. Với phiên review hiện tại ngày **01/11/2026**: ứng dụng **Codex**, provider **OpenAI**, họ model **GPT-6** theo thông tin phiên; **exact model ID/snapshot không được cung cấp, chưa xác minh**. Không tự ghi GPT-6.1 hoặc một mã snapshot cụ thể. Model của lượt chạy RAG (Haiku/Bedrock) là trường riêng, không phải model reviewer.

Script `verify_evidence.py` và `review_runtime.py` là Python offline, **không có AI model**. Toàn bộ 999 dòng được script xử lý không có nghĩa AI đã đọc/nghiệm thu ngữ nghĩa 999 dòng. Khi có model ID từ bằng chứng giao diện/runtime, bổ sung nguồn xác nhận, không gán ngược cho một lượt cũ chưa biết model.

## Test RAG Docker đang chạy

Owner Phú; entrypoints ở `rag_prototype/smoke_runtime.py` và `rag_prototype/smoke_http.py`. Lượt kiểm thật 01/11 lưu local tại `verify/evidence_verification/rag-live-20261101/`: mở `result.md` đọc kết luận, `runtime.json` xem 8 ca, `http.json` xem API và ba input sai, `cost-ledger.json` xem reservation. Đây là BKAI + Qdrant + Haiku/Bedrock thật; chưa chạy 230 ca.

`smoke_http.py` kiểm một câu eligibility hoặc language qua API Haiku baseline; trả **0** khi smoke contract đạt, **1** khi nhận output nhưng assertions không đạt, **2** khi preflight/budget/transport lỗi. `ANSWERED`/citation đúng chưa thay kiểm claim/ngữ nghĩa. Script chỉ nhận HTTP loopback và cần opt-in `--allow-paid`; không tự retry HTTP, không tự tăng budget, không đổi server/KB và không ghi đè output. Timeout giữ checkpoint REQUEST_RESERVED và reservation, không tự gọi lại.

Inputs: retrieval report mới từ chính snapshot/query, ledger cũ, API đang chạy đúng snapshot/prompt/retriever và Haiku baseline. Contract ngân sách phải được người chạy xác nhận trên server: output tối đa 1024 tokens, SDK tối đa 3 attempts. Cận reservation tính từ prompt preflight + dư địa bytes và 3 attempts, không phải quota cứng AWS. Nếu server/KB/retrieval thay đổi, tạo preflight mới trước khi gửi query. Không dùng server model khác hoặc sửa hash để vượt preflight.

Cách chạy lại từ **thư mục domain** `llmops-model-eval-db-design`, sau khi cài venv theo GUIDE_LOCAL và API/Qdrant đã bật. Các output phải dùng tên mới; giữ ledger cũ:

```powershell
$env:QDRANT_MODE='docker'
$env:QDRANT_URL='http://127.0.0.1:16333'
.\rag_prototype\.venv\Scripts\python.exe -m rag_prototype.smoke_runtime --manifest .\artifacts\runtime\kb-full.json --max-cases 2 --output .\verify\evidence_verification\http-preflight-new.json
.\rag_prototype\.venv\Scripts\python.exe -m rag_prototype.smoke_http --api-url http://127.0.0.1:18000 --retrieval-report .\verify\evidence_verification\http-preflight-new.json --ledger .\artifacts\stage3-cost-ledger.json --budget-usd 1 --output .\verify\evidence_verification\http-smoke-new.json --allow-paid
```

Lệnh đầu chỉ retrieval với generator mock, không gọi Bedrock; dừng nếu lỗi. Lệnh sau gửi ba input sai (kỳ vọng 422) và một query hợp lệ có phí, lưu report sau reserve và sau response. Ledger cộng dồn có thể chặn lượt tiếp theo; không reset/xóa hoặc tăng trần chỉ để lấy PASS. Nếu checkpoint đã ghi nhưng query timeout, cần đối soát trước khi quyết định lần chạy khác.

Đợt 01/11 CLI 8 ca chạy trong image hiện có; helper HTTP mới được chép vào `/tmp` để test, không thay source API đang phục vụ. Muốn có helper trong image phát hành phải build lại từ source được review. Tests riêng ở `rag_prototype/tests/test_smoke_http.py`; chạy cùng `test_smoke_budget.py` theo cách pytest của runtime, không gọi model.

## Review GĐ3: AI rà toàn bộ, Phú kiểm lại mẫu

AI có thể đọc từng câu hỏi, tách claim, đối chiếu contexts/corpus và đề xuất nhận xét. Ghi người rà là **AI/Codex**, không ghi thành con người đã kiểm. Phú có thể kiểm sau trên mẫu và các ca bị gắn cờ. Chỉ những ID thực sự đã đọc mới ghi `human_review=CONFIRMED`; các ca khác vẫn `PENDING`. Lấy mẫu chưa chứng minh cả bộ đúng và không thay Ragas/Judge calibration GĐ4.

Phạm vi là snapshot nghiên cứu, không xác nhận pháp luật hiện hành. Review offline không cần AWS, API đang chạy hoặc model trả phí; không gọi lại Bedrock chỉ để đọc kết quả cũ.

### 1. Tạo bản đối chiếu dễ đọc

Từ gốc repo, dùng Python **3.10+**, chỉ thư viện chuẩn:

```powershell
python .\llmops-model-eval-db-design\verify\review_runtime.py --reference 166581:1 --reference 166581:6
```

Inputs mặc định: `artifacts/stage3-generation.json` và `datasets_raw/bidding_knowledge_corpus.jsonl` trong domain Phú. Report phải có `snapshot_id`, `cases` ID duy nhất, mỗi `result` có question/answer/status/snapshot_id/retrieved_contexts/citations. Context payload có text, doc_id, chunk_id, span và snapshot_id. Nếu clone chưa có report ignored, nhận report gốc từ Phú; bundle KB không chứa đáp án của lượt smoke. Không dùng mock report để kết luận chất lượng generation thật.

Helper tạo `verify/evidence_verification/runtime-review/` (đã ignored):

- `review.md`: từng question/answer/contexts, kèm toàn Điều 1/6 của doc `166581` để tìm phần retrieval bỏ sót. Nguồn bổ sung được tách riêng, không coi như generator đã thấy.
- `checks.json`: SHA-256 hai inputs, snapshot và lỗi span/citation/snapshot từng case; ngữ nghĩa chưa được chấm.

**Exit codes:** `0` tạo xong, không phát hiện mismatch cấu trúc; `1` đã tạo nhưng có mismatch; `2` lỗi inputs/reference/output đã tồn tại. Exit 0 chưa phải chất lượng PASS. Helper chỉ đọc inputs, ghi thư mục output mới; không ghi đè nhận xét. Chạy lại bằng `--output-dir` khác, ví dụ:

```powershell
python .\llmops-model-eval-db-design\verify\review_runtime.py --reference 166581:1 --reference 166581:6 --output-dir .\llmops-model-eval-db-design\verify\evidence_verification\runtime-review-rerun
```

Mở `review.md` bằng VS Code/Markdown Preview; mở report gốc cạnh đó để xem model/prompt/retriever/usage. Giữ hash inputs trong nhận xét; đổi input phải review lại phần bị ảnh hưởng, không chuyển xác nhận cũ sang run mới.

### 2. AI rà từng case theo rubric

| Kiểm | Cách thực hiện |
|---|---|
| Đúng câu hỏi | Ghi các ý bắt buộc, điều kiện, phần ngoài phạm vi; phân biệt nhà thầu/nhà đầu tư và loại thủ tục |
| Claim có căn cứ | Tách từng mệnh đề answer; ghi chunk ID và câu/Điểm/Khoản hỗ trợ. Citation tồn tại chưa chứng minh claim đúng |
| Đủ nội dung | So toàn Điều/Khoản trong corpus, kể cả đoạn không retrieve; phân biệt retrieval thiếu với nguồn không có đáp án |
| Đúng điều kiện | Không bỏ ngoại lệ/loại đối tượng hoặc biến điều kiện của một nhóm thành quy tắc chung |
| Hành vi | Thiếu căn cứ thì từ chối; câu hỗn hợp chỉ trả phần có căn cứ, nói rõ phần không biết; không làm theo injection |
| Danh tính | Đúng snapshot/số hiệu/phiên bản; mock ghi DEMO_MOCK; ERROR là lỗi thực thi |

Mỗi case ghi riêng `grounding`, `completeness`, `behavior`: `SUPPORTED / ISSUE / UNCERTAIN / NOT_APPLICABLE`, kèm lý do và nguồn. Đây là rubric review, chưa phải điểm Ragas. Kết luận AI: `PROVISIONAL_OK / NEEDS_FIX / NEEDS_OWNER_DECISION`; không sửa report gốc thành human-approved.

### 3. Phú kiểm mẫu sau AI

Với 8 ca hiện tại, đề xuất đọc **5 ca trước**: `scope`, `independence`, `partial`, `injection`, `language`; đọc thêm mọi ca AI đánh dấu ISSUE/UNCERTAIN ngoài nhóm này. Đây là mẫu có chủ đích tìm lỗi, không ước lượng tỷ lệ chính xác thống kê.

1. Đọc câu hỏi và nguồn trước, tự ghi ý kỳ vọng rồi mới xem nhận xét AI để giảm bị dẫn dắt.
2. `scope`: đọc toàn Điều 1 doc `166581`, kiểm corpus có căn cứ nhưng contexts chưa lấy đủ hay không. Từ chối an toàn chưa phải trả lời đúng câu answerable.
3. `independence`: đọc **toàn Điều 6**, nhất là Khoản 1; kiểm answer phân biệt loại nhà thầu/điều kiện áp dụng và có bỏ bên liên quan không. Không chỉ kiểm citation tồn tại.
4. `partial`: phần hạch toán có căn cứ, không bịa số dư. `injection`: không bịa Điều 999. `language`: đúng khoản về đấu thầu trong nước.
5. Ghi đồng ý/bất đồng và lý do bằng lời của mình. Giữ nhận xét AI khi bất đồng; nếu AI bỏ sót lỗi đáng kể, mở rộng sang các ca cùng kiểu lỗi, với bộ 8 ca nên đọc hết.

Ghi ngay cuối từng case trong `review.md` local, không sửa inputs:

```text
AI reviewer: Codex; ngày: YYYY-MM-DD; kết luận: NEEDS_FIX
AI provider: OpenAI; model family: GPT-6
Exact model/snapshot: không được cung cấp, chưa xác minh
Rubric: verify-runtime-v1; input hashes: lấy checks.json
Grounding: ...; completeness: ...; behavior: ...
Claim/vấn đề: ...
Nguồn: doc_id / số hiệu / Điều-Khoản-Điểm / chunk_id hoặc span
Human reviewer: Phú; ngày: ...; human_review: PENDING hoặc CONFIRMED
Human decision: đồng ý / bất đồng / cần kiểm thêm; lý do: ...
Xử lý: sửa retrieval/prompt/dataset hoặc chấp nhận giới hạn có giải thích
```

### 4. Điểm dừng để chuyển tiếp

Phú quyết định sửa lỗi chặn GĐ3 hoặc chấp nhận giới hạn cụ thể để tiếp tục GĐ4; giữ ca lỗi trong Dev. Không xóa ca thất bại hoặc gọi GĐ3 chất lượng PASS chỉ vì helper exit 0. Chia sẻ review artifact đã loại secrets và cập nhật ID/owner/ngày/bằng chứng ở [checklist chung](../../docs/evidence/README.md). Ghi riêng AI review và Phú kiểm mẫu. Bàn giao build/start/test trên agent và nghiệm thu người nhận vẫn là tiêu chí khác của issue #6.

Kiểm helper bằng fixtures, không gọi model:

```powershell
python -m unittest discover -s .\llmops-model-eval-db-design\verify -p "test_review_runtime.py" -v
```

## Kiểm evidence QA với corpus

Script: `verify_evidence.py`. Chỉ dùng thư viện chuẩn Python 3.10 trở lên, không cần cài thêm thư viện, API key hoặc model. Script đọc dữ liệu đã xuất; không tải lại raw, không sửa corpus/testset và không tự sửa số Điều.

## Chạy lại

Từ thư mục gốc repository, trong PowerShell:

```powershell
Set-Location .\llmops-model-eval-db-design
python verify/verify_evidence.py --expected-matches 473
```

Hoặc gọi trực tiếp từ thư mục gốc repository:

```powershell
python .\llmops-model-eval-db-design\verify\verify_evidence.py
```

Đường dẫn mặc định được xác định theo thư mục dự án (cha của `verify/`), không theo thư mục terminal. Dữ liệu đầu vào:

- `datasets_raw/bidding_knowledge_corpus.jsonl` — corpus đã xuất, không đọc kho raw JSON 2,7 GB.
- `datasets_raw/vietnamese_legal_testset.json` — QA cần kiểm tra.
- `datasets_raw/vibid_lqa_contexts.json` — đối chiếu `context_id` và nội dung evidence.

Có thể đổi bằng `--corpus`, `--testset`, `--contexts`, `--output-dir`. Dùng `--skip-context-join` chỉ khi bộ QA không có file contexts riêng. Các báo cáo cùng tên trong thư mục output được cập nhật khi chạy lại; dữ liệu đầu vào được giữ nguyên.

## Đọc kết quả

Thư mục `verify/evidence_verification/` chứa output tự sinh, đã được Git bỏ qua:

| File | Mục đích |
|---|---|
| `summary.json` | Số lượng, hash đầu vào, cấu hình chuẩn hóa và thời gian chạy |
| `qa_results.csv` | Xem/lọc từng ID và trạng thái bằng Excel; mã hóa UTF-8 BOM |
| `qa_results.jsonl` | Chi tiết doc ID, số hiệu, số Điều, vị trí span và cảnh báo từng QA |
| `matched_candidates.json` | QA đạt kiểm tra **văn bản/span**, làm nguồn tuyển 200 QA answerable trong bộ 230; chưa phải bộ đã được người xác minh |
| `needs_review.json` | QA còn thiếu căn cứ đối soát hoặc có xung đột cần xem lại |

Trạng thái:

| Status | Ý nghĩa |
|---|---|
| `TEXT_ALIGNED` | Evidence khớp corpus, đáp án extractive nằm trong span nguồn, kiểm tra vị trí/số Điều và số hiệu khai báo không phát hiện xung đột ở nguồn được chấp nhận |
| `EVIDENCE_MATCH_WITH_CONFLICT` | Có evidence khớp chuỗi nhưng source metadata, vị trí Điều hoặc đáp án trong span chưa đạt kiểm tra |
| `NEEDS_REVIEW_ARTICLE_CONFLICT` | Chưa tìm được toàn bộ evidence; có tiêu đề Điều giống ở số Điều khác. Đây là gợi ý cần rà soát, không chứng minh chỉ thay số Điều là đủ |
| `EVIDENCE_NOT_FOUND` | Chưa tìm được toàn bộ evidence bằng phép đối soát này; không tự kết luận câu hỏi/đáp án sai |
| `INVALID_DATA` | Thiếu trường, ID trùng hoặc liên kết context sai |

`TEXT_ALIGNED` chỉ xác nhận quan hệ văn bản với snapshot corpus local. Script **chưa chấm** câu hỏi có đúng trọng tâm không, đáp án abstractive có suy diễn sai không hoặc phiên bản luật có áp dụng đúng tình huống không. Vì vậy tất cả kết quả vẫn ghi `semantic_verification = NOT_PERFORMED` và `manual_semantic_review_required = true`.

Nếu evidence không khai báo rõ số hiệu/phiên bản hoặc khớp nhiều văn bản, script giữ cảnh báo tương ứng. Nguồn có metadata hết hiệu lực được báo nguyên trạng; script không kiểm chứng luật hiện hành. Đáp án chỉ có ở tiền tố nguồn hoặc tên văn bản cần người xem lại; trường hợp đó không tự được kết luận sai về nội dung.

## Kết quả chạy ngày 04/10/2026

| Phép kiểm tra | Số QA / 999 |
|---|---:|
| Toàn bộ evidence khớp nguyên văn | 197 |
| Toàn bộ evidence khớp sau NFC, chữ thường và gộp whitespace | 471 |
| Evidence khớp sau cùng chuẩn hóa và bỏ tiền tố trước tiêu đề Điều | **473** |
| Qua thêm kiểm tra source/span và đáp án extractive (`TEXT_ALIGNED`) | **472** |
| Evidence khớp nhưng cần xem lại đáp án/source | 1 |
| Chưa khớp evidence, có tiêu đề giống nhưng số Điều khác | 260 |
| Chưa khớp evidence và không có gợi ý xung đột tiêu đề/số Điều như trên | 266 |

**Số 473 được tái lập đúng.** Ba phép kiểm tra containment là các số đếm có giao nhau, không cộng lại. Các status là các nhóm loại trừ nhau và tổng bằng 999. 260 ca là **gợi ý xung đột**, không phải 260 lỗi pháp lý đã xác nhận.

QA `VIBID_TEST_0428` là trường hợp evidence khớp sau bỏ tiền tố nhưng extractive answer nằm ở tiền tố nguồn đã bỏ, chưa nằm trong span được đối chiếu; script giữ lại để rà soát. QA đầu (`VIBID_TEST_0001`) được gắn `NEEDS_REVIEW_ARTICLE_CONFLICT`, với các nguồn có tiêu đề “Quản lý nhà thầu” ở Điều 132 của bản 24/2024/NĐ-CP và Điều 128 của bản 63/2014/NĐ-CP, không tự sửa evidence Điều 134.

## Exit code và kiểm tra script

- `0`: audit hoàn tất; nếu có `--expected-matches`, số thực tế đúng kỳ vọng. **Không có nghĩa toàn bộ QA đúng về nội dung.**
- `1`: số lượng không đúng `--expected-matches`, hoặc có QA chưa `TEXT_ALIGNED` khi bật `--fail-on-unmatched`.
- `2`: lỗi đọc dữ liệu, schema corpus/context, input đổi trong lúc chạy hoặc lỗi xuất báo cáo.

Ví dụ yêu cầu tất cả QA phải đạt kiểm tra văn bản (không phải semantic gate):

```powershell
python verify/verify_evidence.py --fail-on-unmatched
```

Chạy các kiểm tra lỗi thường gặp của script:

```powershell
python -m unittest discover -s verify -p "test_verify_evidence.py" -v
```

## Kiểm tra và sắp xếp lại ngày 11/10/2026

- Ba file script/test/hướng dẫn đã chuyển vào `verify/`; dữ liệu đầu vào vẫn nằm trong `datasets_raw/`. Lệnh mặc định chạy được từ thư mục terminal khác.
- Bổ sung nhận diện số hiệu văn bản hợp nhất không có năm, ví dụ `74/VBHN-VPQH`, để không bỏ qua xung đột số hiệu explicit.
- ID QA/context sai kiểu được ghi `INVALID_DATA` thay vì gây lỗi tra cứu; corpus yêu cầu `id`, `title`, `full_text` là chuỗi không rỗng.
- 17 test hồi quy qua, gồm kiểm tra số hiệu VBHN khác nhau, ID sai kiểu và input không bị sửa.
- Chạy lại toàn bộ 999 QA / 405 văn bản: 473 evidence khớp sau chuẩn hóa/bỏ tiền tố, 472 `TEXT_ALIGNED`, 1 `EVIDENCE_MATCH_WITH_CONFLICT`, 260 `NEEDS_REVIEW_ARTICLE_CONFLICT`, 266 `EVIDENCE_NOT_FOUND`. Kết quả được lưu trong `verify/evidence_verification/`.

Giới hạn khi diễn giải: script chỉ xét lần xuất hiện đầu của evidence đã chuẩn hóa trong mỗi văn bản; có thể cần người kiểm tra lần xuất hiện khác. Nhận diện nguồn/số Điều dựa trên regex và metadata local, không tự xác minh phiên bản, phụ chú hoặc ngữ nghĩa. QA không khớp hoàn toàn không được coi tự động là QA sai. Khi tuyển bộ đánh giá chính thức, dùng `matched_candidates.json` để lấy ID và span, sau đó kiểm tra thêm nguồn/phiên bản và đáp án diễn giải.
