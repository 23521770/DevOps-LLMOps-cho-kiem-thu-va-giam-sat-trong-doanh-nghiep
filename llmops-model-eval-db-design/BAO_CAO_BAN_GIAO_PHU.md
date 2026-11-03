# Báo cáo thực hiện và bàn giao RAG/LLMOps của Phú

**Phạm vi** · Đồ án NT548 nhóm 5, từ KB và RAG API đến evaluation và quality gate. Báo cáo phục vụ người nhận bàn giao. Trạng thái nghiệm thu chung theo [checklist nhóm](../docs/evidence/README.md).

## 1. Hệ thống hoạt động thế nào

Văn bản luật theo snapshot nghiên cứu được chia đoạn, nhúng bằng BKAI Bi-Encoder và index trong Qdrant. Khi có câu hỏi, RAG truy xuất đoạn liên quan rồi gọi Claude Haiku 4.5 qua Bedrock để sinh câu trả lời có trích dẫn hoặc từ chối khi thiếu căn cứ.

Bộ evaluator lưu câu trả lời và đoạn nguồn mà runtime thực sự dùng. Ragas gọi Claude Sonnet 4.5 để đo mức bám nguồn, độ liên quan câu trả lời, độ chính xác và độ bao phủ truy xuất. Các ca Behavior được chấm riêng theo rubric. Gate so report của candidate với baseline CI để xác định suy giảm.

## 2. Kết quả đã thực hiện

| Mốc | Cách làm và kết quả | Bằng chứng |
|---|---|---|
| GĐ3 · KB và runtime | Index **405 văn bản, 21.904 đoạn**. Có snapshot Qdrant, image CPU và API. Đã kiểm build, restore, start, 8 HTTP smoke, restart và cleanup local. Có ca truy vấn Haiku thật và thử FAIL bằng snapshot sai. | [Hướng dẫn bàn giao runtime](rag_prototype/GUIDE_HANDOFF.md), [job CI local](rag_prototype/README.md#chạy-job-ci-local) |
| GĐ4 · Dữ liệu kiểm thử | Chuẩn bị dataset v1.1 **230 ca**, gồm **50 Dev, 50 CI, 100 Holdout, 30 Behavior**. Có rubric, manifest, kiểm schema, hash và đoạn dẫn chứng. | [Hướng dẫn xác minh dữ liệu](verify/verify_evidence_README.md#data-v1-1) |
| GĐ4 · Pilot | Chạy đủ **20 Dev**. 19 ca chấm đủ metric, 1 ca từ chối sai kỳ vọng. Đã sửa đầu vào bộ chấm để giữ số hiệu văn bản và lưu từng verdict. Cùng câu trả lời đúng nguồn, faithfulness đổi từ 0 lên 1 sau sửa; đối chứng sai nguồn đạt 0. | [Pilot 20 Dev](artifacts/g45-sonnet/pilot-dev20-final.json), [đối chứng sai nguồn](artifacts/g45-sonnet/negative-score.json) |
| GĐ4 · Baseline | **50 Dev** có 44 ca đủ metric, 6 ca từ chối sai kỳ vọng. **30 Behavior v3** có 20 đạt, 9 sai trạng thái và 1 rớt rubric. Dev có lượt chấm bù với cap Sonnet khác nhau; report giữ thông tin theo ca. | [Dev 50](artifacts/g45-sonnet/baseline-dev50-final.json), [Behavior 30 v3](artifacts/g45-sonnet/behavior-baseline/score-v3.json) |
| GĐ5 · Baseline CI và gate | Pin Haiku 4.5 cap 1.024 và Sonnet 4.5 cap 8.192. Đã chạy **50 CI**, gồm 41 ca đủ metric, 9 ca từ chối sai kỳ vọng và 0 lỗi thực thi. Gate local trả **0** khi so baseline với chính nó, **1** với report giả lập suy giảm và **2** khi thiếu ca. | [Config CI](evaluation/config/evaluator.ci.sonnet.v1.json), [tổng kết CI 50](artifacts/g45-sonnet/ci50/summary.json) |
| GĐ6 · Benchmark | Có CLI tổng hợp điểm, độ trễ, usage và định danh cấu hình từ cặp report khớp hash. Đã chạy trên mini pilot 3 Dev. So sánh hai biến thể và tracking MLflow còn mở. | [CLI benchmark](evaluation/benchmark.py), [report mẫu](artifacts/g45-sonnet/dev3-benchmark.json) |
| GĐ7–GĐ9 · Đánh giá cuối và bàn giao | Có hướng dẫn và kịch bản diễn tập local. Còn khóa bản cuối, chạy Holdout 100, xác nhận tái lập trên môi trường đích và demo chung. | [Lộ trình và bảng bàn giao](TO_DO_STAGE.md) |

| Điểm Ragas | Dev 44 ca đủ điểm | CI 41 ca đủ điểm | Gate CI đủ 50 ca |
|---|---:|---:|---:|
| Bám nguồn | 0,948 | 0,958 | 0,785 |
| Độ liên quan câu trả lời | 0,695 | 0,643 | 0,528 |
| Độ chính xác truy xuất | 0,845 | 0,789 | 0,647 |
| Độ bao phủ truy xuất | 0,989 | 0,939 | 0,770 |

Gate tính ca từ chối sai kỳ vọng bằng 0. Ngưỡng suy giảm 0,05 là mức diễn tập local, chờ duyệt trước khi áp dụng. Usage ước tính từ report là khoảng 4,69 USD cho Dev 50, gồm lượt chấm bù, và 4,21 USD cho CI 50. Đối chiếu chi phí thực tế trên tài khoản AWS.

## 3. Cách người nhận chạy lại

1. **Khôi phục KB và smoke API.** Nhận bundle KB, manifest và hash từ Phú. Làm theo hướng dẫn runtime để restore Qdrant, build/start image và chạy smoke. Lưu commit, digest, snapshot ID, exit code và log. Chạy case snapshot sai để kiểm đường FAIL. [Hướng dẫn runtime](rag_prototype/GUIDE_HANDOFF.md)
2. **Chạy evaluation.** Từ thư mục `llmops-model-eval-db-design/`, dùng môi trường Python evaluator riêng, dataset v1.1 đúng manifest và KB đã restore. Chạy `python -m evaluation plan`, rồi `collect` và `score` theo README. Với CI, truyền `--split ci --config evaluation/config/evaluator.ci.sonnet.v1.json` cho cả hai lệnh. Dùng quyền Bedrock ngoài Git, ledger đúng lịch sử và thư mục output mới. [Lệnh và điều kiện chạy](evaluation/README.md#plan--collect--score)
3. **Kiểm gate.** Dùng report score 50 CI của baseline và candidate cùng dataset và config. Chạy `python -m evaluation.quality_gate --baseline <baseline.json> --candidate <candidate.json> --max-drop <ngưỡng-đã-duyệt>`. Lưu report, mã thoát và digest của image đã được kiểm. [Hướng dẫn gate](evaluation/README.md#chạy-thử-so-sánh-report-gđ5)

## 4. Bàn giao cho ai

| Người nhận | Gói cần nhận từ Phú | Việc cần xác nhận |
|---|---|---|
| **Vân · Jenkins và quality gate** | Lệnh build/restore/smoke, fixture PASS/FAIL, config CI đã pin, baseline CI 50 và hash, CLI gate, quy ước exit code, ví dụ report. | Chạy trên agent mục tiêu 2 vCPU/4 GiB, lưu log và artifacts; duyệt ngưỡng với Phú; chứng minh Jenkins chặn candidate suy giảm thật có image digest. |
| **Lân · Runtime trên hạ tầng** | Dockerfile hoặc image đã review, digest khi publish, bundle KB/snapshot, lệnh restore, contract health/version và yêu cầu storage. | Xác nhận nhận đúng bundle và runtime; kiểm restore, probe và query ở môi trường đích cùng Phúc. |
| **Phúc · Cấu hình dev và GitOps** | Schema biến môi trường, Secret refs, volume/KB binding, probe và yêu cầu tài nguyên; contract query/health/version. | Nối cấu hình dev qua GitOps và xác minh app dùng đúng image/snapshot sau deploy. |
| **Kiệt · Observability** | Ví dụ report latency, usage, model ID, request ID và phiên bản runtime. | Cùng Phú đối soát trace, độ trễ và chi phí trong benchmark GĐ6. |
| **Phú · Dữ liệu và chất lượng** | Giữ corpus, manifest, dataset/rubric, report gốc, bảng điểm và ghi chú lỗi theo version. | Rà lỗi retrieval và verdict, benchmark biến thể trên Dev, khóa cấu hình trước khi mở Holdout, chuẩn bị báo cáo và demo cuối. |

Các file trong `artifacts/` là bằng chứng local. Gửi bundle và report qua kênh nhóm đã thống nhất, kèm hash và phiên bản source để máy khác tái lập. Giữ credentials và cấu hình thật ngoài Git. Trước khi đóng issue #6 hoặc GĐ5, cần log Jenkins của agent đích và xác nhận của người nhận. Lượt gate local hiện kiểm logic bằng baseline thật và report giả lập; bằng chứng candidate thật và Jenkins còn mở.
