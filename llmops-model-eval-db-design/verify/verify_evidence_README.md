# Kiểm tra evidence của QA với corpus

Script: `verify_evidence.py`. Chỉ dùng thư viện chuẩn Python 3.10 trở lên, không cần cài thêm thư viện, API key hoặc model. Script đọc dữ liệu đã xuất; không tải lại raw, không sửa corpus/testset và không tự sửa số Điều.

## Chạy lại

Trong PowerShell:

```powershell
Set-Location E:\08_Project\DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep\llmops-model-eval-db-design
python verify/verify_evidence.py --expected-matches 473
```

Hoặc chạy bằng đường dẫn đầy đủ từ bất kỳ thư mục nào:

```powershell
python "E:\08_Project\DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep\llmops-model-eval-db-design\verify\verify_evidence.py"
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
| `matched_candidates.json` | QA đạt kiểm tra **văn bản/span**, làm nguồn ứng viên để tuyển 300; chưa phải bộ đã được người xác minh |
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
