# Lịch sử review RAG và tích hợp CI

**Phạm vi:** tổng hợp review ngày 10–11/10 và audit repository ngày 16/10/2026. Lưu phát hiện, kết quả và giới hạn để giải thích tiến độ; không chạy lại code/model trong lần gộp tài liệu. Hiện trạng theo [checklist](../../evidence/README.md); Phú quyết định implementation/model/provider.

<a id="prototype-10-10"></a>
## Prototype — 10/10/2026

GĐ2 được xác nhận là demo flow. Bản trước sửa chạy 2 tests đạt và mock end-to-end; corpus 405 văn bản. Review tái hiện văn bản không có tiêu đề Điều bị cắt còn 1.200/3.010 ký tự; nạp văn bản đầu có 276 chunks nhưng còn 268 points do 8 ID trùng. Còn lỗi dotenv chưa nạp, tên model không khớp, provider lỗi trả chuỗi thành công, tiền xử lý hai nhánh không thống nhất và fallback sang mock.

Theo ghi chú cập nhật của đợt đó, bản sửa đã thêm token chunking/span/snapshot/ID theo vị trí, dotenv, model config, citation checks và trạng thái lỗi. BKAI + Qdrant Docker có chạy thử ở đợt sửa; không có đủ evidence generator/judge thật để nghiệm thu chất lượng. **Không dùng các lỗi trước sửa làm kết luận cho source mới.**

Các giới hạn còn cần kiểm sâu: heuristic Điều/phụ chú, citation ID chưa chứng minh từng claim được hỗ trợ, query cần ingest trước, context budget theo generator và retention KB.

<a id="alignment-11-10"></a>
## Tích hợp RAG–CI/CD — 11/10/2026

Môi trường Python 3.11.9/Windows, không tải model hoặc gọi API trả phí trong lượt review.

| Phép kiểm | Kết quả lịch sử |
|---|---|
| Prototype pytest | 18 passed, 1 warning PyVi/NumPy, exit 0 |
| Unittest phần CI/CD ở snapshot riêng lúc đó | 16 passed, exit 0; không phải root CI hiện tại |
| Mock smoke | 1 văn bản, 10 Điều, 62 chunks, 4 contexts, DEMO_MOCK, exit 0 |
| Dữ liệu | 405 văn bản; 999 QA; subset CI 100 QA là JSON array với question_id |
| Policy fixture | PASS khi F/R = 0,875 và P/C = 0,725; baseline 0,9/0,75, giảm 0,025 mỗi metric; chỉ hạ minimum_cases xuống 2 cho fixture |
| Schema fixture | Object theo thiết kế bị gate từ chối do thiếu top-level status=completed; nhiều trường chưa map |

Những chỗ cần thống nhất:

- Schema/runtime/case report và CLI evaluation chưa nối; không tạo evaluator giả chỉ để CI xanh.
- Policy chỉ kiểm mức giảm tương đối có thể cho candidate dưới ngưỡng tuyệt đối qua gate; cần một policy/rubric được Phú/Vân chốt.
- CI phải cài đúng package/dependencies, chạy đúng paths, tách PR không secrets khỏi trusted evaluation.
- Authentication Bedrock local không tự chuyển thành runner CI credentials/role; generator/judge cần quyền và region/profile đúng.
- Dataset array/question_id khác JSONL/id: cần exporter/manifest/hash và độ phủ KB, không chỉ đổi đuôi file.
- Runtime identity khác evaluator identity; thiếu trace/cost instrumentation và cần tách latency query khỏi thời gian judge.

Token count trong mock là ước lượng. SDK mock, Qdrant memory và fixture gate không chứng minh model access, grounding, Qdrant server hoặc deployment. Flow promote hiện hành theo [CI/CD design](../../engineering/devsecops/ci-cd-design.md), không dùng trigger/publish của bản thiết kế cũ.

<a id="repository-16-10"></a>
## Repository — 16/10/2026

Snapshot main `f1757ae9ea9f9cc0e2fde28a008ed326094dfb2c`, docs local chưa commit. Đợt này rà 17 Python files, bốn workflows, hai Compose, 20 notebook cells và bốn dataset xuất; không chạy notebook hoặc đọc corpus như thẩm định pháp luật.

Môi trường Python 3.12.6 với venv temp, pytest 8.4.2; direct pins phục vụ mock. Không cài/tải stack model thật. Kết quả:

| Phép kiểm | Kết quả lịch sử |
|---|---|
| Verify unittest | 17 passed, exit 0 |
| Đối soát toàn bộ corpus/QA | 999 QA / 405 văn bản; expected-matches 473, exit 0 |
| Root pytest chỉ cài pytest | Collection fail vì thiếu rag_app và ci |
| Root với PYTHONPATH=src | Riêng chunking 4 passed; toàn root vẫn collection fail do thiếu ci.quality_gate |
| Prototype pytest | 18 passed, 46,30 giây, exit 0; mock/fixtures, memory/local Qdrant |
| Mock smoke | 62 chunks, 4 contexts, DEMO_MOCK, exit 0 |
| Python AST | 17 file parse hợp lệ; không thay chạy tests/import |

Tổng **18 + 17 + 4 = 39 tests ở các bộ riêng**, không phải root CI xanh. Prototype pin pytest 9.1.1 khác range root <9, cần thống nhất dependency. CI security/evaluation/deploy còn echo; app Dockerfile/API/GitOps/telemetry chưa có bằng chứng ở snapshot đó. Kết luận “chưa có Terraform” ngày 16/10 đã lỗi thời đối với working tree sau này.

Dữ liệu và các mức TEXT_ALIGNED/source/span/semantic review tra tại [verify guide](../../../llmops-model-eval-db-design/verify/verify_evidence_README.md); không đổi ID/dataset trong đợt gộp docs. Citation bibliography từng lệch năm, cần đối chiếu dataset card và bài báo gốc khi viết báo cáo.

Không gọi AWS/model, chạy GitHub Actions, build full image hoặc benchmark chất lượng trong đợt 16/10. Các kết quả này không được tự nâng thành chứng nhận cho commit/môi trường mới.
