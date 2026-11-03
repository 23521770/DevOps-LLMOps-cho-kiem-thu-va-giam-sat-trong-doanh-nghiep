# Việc của Phú — bàn giao CI và lộ trình GĐ3–GĐ8

**Owner:** Phú. **Ngày lập:** 25/10/2026. Theo phạm vi Phú vừa cung cấp; đây là hướng dẫn công việc, không phải bằng chứng hoàn thành. Trạng thái nghiệm thu chung chỉ cập nhật tại [checklist](../docs/evidence/README.md).

## Ưu tiên hiện tại — bàn giao contract CI

**Owner:** Phú ([@giaphu39](https://github.com/giaphu39)). **Cập nhật kế hoạch:** 01/11/2026. Mục tiêu issue: người khác clone source và chạy build/start/test thật trên agent **2 vCPU/4 GiB**, có PASS và FAIL có chủ đích. Hoàn thiện phần bàn giao này trước; không đợi làm xong GĐ4–GĐ8 mới giao source cho nhóm.

Đường đọc: [README runtime](rag_prototype/README.md) → [GUIDE_HANDOFF.md](rag_prototype/GUIDE_HANDOFF.md). Phú phát triển/demo từ source theo [GUIDE_LOCAL.md](rag_prototype/GUIDE_LOCAL.md). Các mục dưới đây là công việc dự kiến, không phải checklist nghiệm thu thứ hai; kết quả nghiệm thu chung vẫn tại [checklist](../docs/evidence/README.md).

| ID công việc | Đầu ra cần bổ sung | Owner/phối hợp | Bằng chứng cần có để nghiệm thu |
|---|---|---|---|
| HANDOFF-01 | Chốt lệnh cài dependencies, build image, start API và tests; inputs/config mẫu an toàn, thư mục chạy, exit code và cách chạy lại | Phú; Vân nhận lệnh | Người khác chạy từ clone sạch, gắn commit/image, logs và exit codes; hiện có Dockerfile/lock/CLI/Compose nhưng chưa xác nhận trên agent đích |
| HANDOFF-02 | Chốt smoke `rag-dev`: request/response schema, fixture có version, expected status và nguồn; BKAI + Qdrant thật, generator mock cho PR | Phú; Vân review | Một lượt PASS và một case FAIL có chủ đích trả exit khác 0; không dùng `echo` thay chạy ứng dụng, không gọi Bedrock/Judge trên mỗi PR |
| HANDOFF-03 | Đo toàn bộ job dưới giới hạn 2 vCPU/4 GiB: build, tải model, restore, startup và smoke; ghi RAM peak, disk, thời gian; chốt cache/cleanup | Phú; Vân cung cấp agent | Logs/số đo có điều kiện rõ ràng; RAM sau smoke trên laptop chưa đủ. Nếu không vừa phải tối ưu hoặc thống nhất cách build/cache với Vân |
| HANDOFF-04 | Chốt nơi nhận bundle/model cache, identity/hash và cách lấy từ CI; nguồn corpus/model/config có version; secrets ngoài Git | Phú; Phúc/Vân phối hợp | Người nhận lấy đúng bundle, restore/verify đạt; không phụ thuộc thư mục riêng trên laptop Phú. Không commit token, volumes hoặc dữ liệu nhạy cảm |
| HANDOFF-05 | Nối Jenkinsfile gọi lệnh thật và truyền exit code; tách PR nhanh khỏi evaluation đầy đủ | Vân sở hữu Jenkins; Phú hỗ trợ contract | Jenkins run PASS/FAIL và artifacts; evaluation có phí/bộ Dev/CI/Holdout thuộc GĐ4–GĐ5, không nằm trong smoke PR |
| HANDOFF-06 | Bàn giao image/runtime cho Lân; inputs/schema cấu hình dev cho Phúc để phối hợp manifest dev; chốt probes/storage/model access | Phú → Lân/Phúc | Người nhận xác nhận contract và kiểm môi trường đích. Argo CD tiếp tục sở hữu deploy; Phú không tự dựng AWS hoặc thay GitOps trong đợt tài liệu này |

### Kế hoạch thực hiện để chốt issue #6 — 01/11/2026

**Kết quả cần đạt:** một bản source/image có identity rõ ràng, người nhận chạy lại được install/build/start/test, có report PASS và FAIL chủ đích, đo được tài nguyên toàn job và Jenkins giữ exit code. Chỉ nghiệm thu đúng bằng chứng, không tick hoàn thành chỉ vì đã viết kế hoạch. Bảng HANDOFF-01–06 ở trên là tiêu chí; bảng dưới là thứ tự triển khai, không phải nguồn trạng thái thứ hai.

**Giữ phạm vi:** BKAI revision đã pin, Qdrant và Haiku/Bedrock hiện tại; corpus 405 văn bản và dataset ready 230 giữ nguyên. Gemini để thực nghiệm sau. Baseline Ragas đầy đủ, report adapter/quality gate GĐ5 và triển khai ba môi trường không nằm trên đường bắt buộc của issue này. Sửa lỗi runtime trên Dev; CI/Holdout không dùng tinh chỉnh.

| Bước / liên kết nghiệm thu | Việc làm và nơi thay đổi dự kiến | Đầu ra để chuyển bước | Người thực hiện / phụ thuộc |
|---|---|---|---|
| **0 — Chuẩn bị bản bàn giao**; HANDOFF-01/04 | Kiểm Git diff và phạm vi PR runtime, giữ thay đổi ngoài phạm vi. Đối chiếu lock/base image, corpus/snapshot, Release bundle đã có và model cache. Xác định source candidate sẽ được người nhận dùng; không gộp evaluator chưa nghiệm thu chỉ vì cùng working tree | Danh sách source/config/artifact và hash; rõ bản nào là candidate, bản API đang chạy còn v4. Chưa có commit/digest thì giữ là pending, không tự tạo số nhận diện | AI hỗ trợ local, Phú sở hữu PR. Vân xác định song song nhánh Jenkins/agent ở bước 5 |
| **1 — Sửa retrieval và kiểm runtime**; G3-P-01 | Điều tra ca independence thiếu điểm d khoản 1 Điều 6: candidate selection, top-k/dedup và dẫn chiếu trong nguồn. Mở rộng có giới hạn dựa trên metadata/căn cứ truy xuất, giữ source/snapshot filter và version retriever; không hard-code QA ID/gold hoặc tự nạp cả Điều vào prompt không giới hạn. Kiểm đường thiếu nguồn/khác số hiệu và không làm mất câu trả lời đủ căn cứ | Retrieval lấy đủ đoạn bắt buộc trong nguồn thật; tests hồi quy đạt; tám ca dùng đúng câu/version của Dev hiện tại được kiểm lại, có nhận xét claim/ngoại lệ/từ chối/citation. Chỉ gọi model sau khi retrieval/tests offline đạt | AI làm code/tests và AI review, Phú kiểm mẫu/giới hạn còn mở. Bước 0 trước |
| **2 — Chuẩn hóa smoke và exit code**; HANDOFF-01/02 | Gom tám ca smoke thành fixture nhỏ có version dưới domain runtime, đồng bộ hai câu scope/independence với Dev ready; tránh giữ hai bộ câu khác nhau trong `smoke_runtime.py` và evaluator. Mở rộng entrypoint có sẵn cho kiểm expected identity/status/citation/source. Tách unit fixtures, HTTP retrieval thật + generator mock, smoke Haiku có phí. FAIL chủ đích dùng fixture kỳ vọng sai trên API mock, không phá KB | PASS thật exit 0; sai assertion/expected snapshot trả exit 1; lỗi config/provider/transport/schema thực thi trả exit 2. Test subprocess kiểm exit code; HTTP 422 được mong đợi chỉ là kiểm schema đạt, không thay bằng chứng CLI/job thất bại | AI + Phú; Vân review giao diện/exit code. Bước 1 ổn định trước khi chốt fixture cuối |
| **3 — Đóng gói bản có thể tái lập**; HANDOFF-01/04 | Build image từ đúng source cuối, lock dependencies và base digest; chạy tests trong image rồi smoke/restart cùng image đó. Lưu image ID local; khi registry đã có thì lưu digest registry, không dùng tag `local` thay digest phát hành. Giữ Release KB cũ nếu recipe không đổi; recipe đổi thì tạo bundle/snapshot mới theo version, không sửa hash cũ. Cập nhật lệnh cài từ source/build/start/test và config mẫu tại GUIDE_HANDOFF | Fresh checkout/package từ đúng candidate không dựa `.env`, cache/venv/outputs riêng của Phú; bundle tải/nhận đúng hash, restore/verify đúng 405/21.904, health/version/query/restart đạt. Chứng cứ ghi commit hoặc source hash, image, KB, prompt/retriever, fixtures | AI chuẩn bị và kiểm local; Phú cung cấp artifact đã phát hành. Bước 2 trước; clean clone từ main chỉ có sau review/merge |
| **4 — Cách ly và đo job 2 vCPU/4 GiB**; HANDOFF-03 | Mở rộng Compose/runner trong domain runtime cho project, ports và volumes theo job, không chạm volumes laptop đang phục vụ. Tự động preflight inputs/disk, build → restore → start → smoke → collect artifacts → cleanup tài nguyên do job tạo. Đo cả build/model download/restore/startup/query/test, gồm process/BuildKit/containers và headroom agent; không chỉ giới hạn riêng container API ở 4 GiB | Run cold cache và warm cache có peak RAM, disk tăng/đỉnh, thời gian từng bước, CPU/exit codes, cache policy và trần disk đã chốt với Vân. Không OOM hoặc vượt 2 vCPU/4 GiB toàn job; có report fail khi vượt budget. Nếu chỉ đo laptop/single container thì vẫn chưa đạt agent | AI làm runner/checks và test fixture; Vân cung cấp agent thật/giới hạn disk. Bước 3 trước; có thể kiểm điều phối offline khi agent chưa sẵn sàng |
| **5 — Nối Jenkins và lưu bằng chứng**; HANDOFF-05 | Nhận đúng nhánh/README Jenkins từ Vân, dùng cùng entrypoints bước 2–4. Jenkins giữ lỗi, vẫn archive report/log và cleanup trong đường lỗi; không dùng echo, nuốt lỗi hoặc bật Bedrock secrets ở PR. Chạy hai lượt riêng: PASS và FAIL có chủ đích; paid smoke là luồng có quyền riêng | Jenkins PASS/FAIL có run URL, log/exit code và artifacts gắn đúng candidate, agent/caches và fixture. FAIL chủ đích làm job thất bại đúng nguyên nhân; thiếu inputs/transport/model lỗi cũng không được xanh | Vân sở hữu Jenkins, AI/Phú bàn giao contract và hỗ trợ tích hợp. Xác minh nền Jenkins có thể làm song song từ bước 0; nghiệm thu sau bước 4 |
| **6 — Người nhận nghiệm thu và review/merge**; HANDOFF-06 + toàn issue | Lân nhận image/start/storage/restore/probes/identity; Phúc nhận schema/env/Secret refs, volume/KB binding và resource measurements để hoàn thiện manifest dev qua GitOps. Người nhận chạy lại bản review; source được merge theo quy trình rồi người khác clone main đúng commit chạy lại build/start/test. Phúc review trước mọi thao tác cloud/cluster | Có xác nhận nhận contract và log tái lập từ main, đủ bằng chứng HANDOFF-01–06; comment tổng hợp vào issue/PR khi người dùng yêu cầu. Đủ tiêu chí mới đóng #6. Quá trình review/merge có thể đan xen bước 5, nhưng run cũ phải đối chiếu đúng commit cuối | Phú phối hợp Vân/Lân/Phúc; người nhận xác nhận thật. AI không thay danh tính người nhận, không tự commit/push/merge, gửi comment hay deploy cloud |

#### Quy tắc triển khai trong các bước trên

- **Chốt provider/budget trước lời gọi thật:** trần cumulative 5 USD đã được Phú cho phép, giữ nguyên ledger; cập nhật guard và tests cần thiết theo [nguồn quyền chi phí](../docs/evidence/README.md), không lấy số usage thấp để reset reservation. Ưu tiên kiểm retrieval không gọi model, sau đó chỉ smoke tối đa tám ca cùng phiên bản và một số request HTTP cần thiết. Chưa chạy Ragas 230 ca trong đợt đóng issue.
- **Tự động hóa cùng thay đổi:** mở rộng `smoke_runtime.py`/`smoke_http.py` và Compose trước; nếu cần runner thu tài nguyên/điều phối thì đặt trong `rag_prototype/`, có inputs, owner, cleanup phạm vi job, exit code và fixtures lỗi/rerun. Tên/file/giao diện cuối chốt khi triển khai, không tạo script placeholder ở bước lập kế hoạch. Thêm route `ops.ps1` chỉ khi đã có entrypoint thực, đồng thời cập nhật help/catalog/fixture tests.
- **Không ghi đè môi trường đang chạy:** Compose hiện dùng volumes tên cố định, đổi project name một mình chưa cách ly storage. Runner phải nhận diện tài nguyên của job; không `down -v`/xóa volume dùng chung, không force restore/index. Với cold-cache run, tạo cache/volume job mới; warm-cache run giữ cache do job sở hữu.
- **Tài nguyên phải đo đúng ranh giới:** một agent/VM thực sự 2 vCPU/4 GiB hoặc sandbox đã chứng minh bao trùm cả BuildKit và workload. Container API giới hạn 4 GiB trên Docker laptop 11,54 GiB không chứng minh toàn job đạt. Disk chưa có giới hạn từ issue: Vân chốt dung lượng workspace/cache/artifact và trần hữu hạn trước run; ghi cả image/layers/cache/model/KB/log, không chỉ snapshot. Nếu build không vừa, tối ưu hoặc thống nhất contract build/cache mới bằng bằng chứng, không âm thầm chuyển build sang máy lớn rồi báo cả job đạt.
- **Evidence và dữ liệu:** artifact local tiếp tục trong `verify/evidence_verification/`; khi làm runner sẽ khóa schema report và cấu trúc thư mục theo run ID, archive sang Jenkins artifact. Giữ cả run FAIL/ERROR, lệnh/cấu hình không secrets và hash inputs/source; reviewer AI ghi model thực biết được, không gán human-reviewed. Trạng thái chỉ cập nhật tại checklist chung; README domain giữ lệnh chạy, không nhân bản trạng thái.

#### Ai cần làm gì ngay?

**AI/Phú:** bắt đầu bước 0–2 tại local, chốt retrieval và bộ smoke trước khi rebuild bản bàn giao. Khi lập kế hoạch chỉ sửa tài liệu; kết quả thực thi các bước sau đó xem [checklist](../docs/evidence/README.md) và lệnh thật tại [contract CI](rag_prototype/README.md#chạy-job-ci-local). Không cần thêm dữ liệu tuyển, model embedding mới hay full evaluator để bắt đầu.

**Vân:** cung cấp nhánh/commit Jenkins nền và cấu hình agent CPU/RAM/disk/cache/quyền Docker; xác nhận đường tải bundle/cache vào CI. Không chờ xong runtime mới chuẩn bị các thông tin này.

**Lân/Phúc:** review trước contract image/runtime/config dev; xác nhận nguồn nhận artifact và người chạy lại. Deploy AWS/cluster do người phụ trách thực hiện sau review, Argo CD giữ quyền sở hữu workload.

**Ước lượng công sức lập kế hoạch:** bước 0–3 khoảng 1–2 ngày làm việc local nếu lỗi retrieval không đòi đổi index; bước 4–5 khoảng 0,5–1,5 ngày khi agent/Jenkins sẵn sàng. Review/merge/người nhận phụ thuộc lịch nhóm, không hứa ngày đóng issue trước khi đủ bằng chứng. Khi chưa có Jenkins/agent, có thể bàn giao source để review và ghi riêng phần nghiệm thu tích hợp còn thiếu.

**Phụ thuộc cần đối chiếu với Vân:** issue dẫn `infrastructure/jenkins/README.md`, nhưng đường dẫn đó chưa có trong checkout khi rà ngày **01/11/2026**. Có manifest bootstrap Jenkins dưới `gitops/bootstrap/`, chưa dùng sự tồn tại của manifest để kết luận Jenkins nền đã chạy hoặc biết contract agent. Cần xác định nhánh/commit chứa Jenkins nền và lệnh smoke trước khi tích hợp; chưa tạo tài liệu hoặc Jenkinsfile thay thế. Trạng thái PR/main trên GitHub chưa được kiểm lại trong đợt lập kế hoạch này.

**Phân biệt ba lượt chạy:** PR kiểm fixtures/hồi quy nhanh; smoke tích hợp chạy API với retrieval thật và generator mock; evaluation đầy đủ dùng runtime/model thật theo ngân sách ở GĐ4–GĐ5. Mock generator phải công khai qua trạng thái `DEMO_MOCK`; không coi đó là bằng chứng chất lượng sinh câu trả lời.

**Phạm vi kế hoạch bàn giao ngày 29/10:** tách contract source khỏi kiểm agent/Jenkins/deploy. Code evaluator triển khai sau nằm tại [evaluation](evaluation/README.md); kết quả và phần chưa đạt xem [checklist duy nhất](../docs/evidence/README.md). Khi thực hiện quy trình mới, mở rộng CLI/script cùng hướng dẫn; không dùng kế hoạch làm bằng chứng đã chạy.

## 1. Giữ đúng quy mô và phạm vi

| Hạng mục | Phạm vi cần hoàn thành |
|---|---|
| Knowledge Base (KB) | Nạp **405 văn bản: 5 core + 400 distractors** từ `datasets_raw/bidding_knowledge_corpus.jsonl`; không nạp QA/đáp án vào Qdrant |
| Dev | **50 QA** để tinh chỉnh và so cấu hình |
| CI / Regression | **50 QA** cố định để phát hiện suy giảm; không dùng làm tập tinh chỉnh |
| Holdout | **100 QA** giữ kín, chỉ chạy nghiệm thu sau khi khóa cấu hình |
| Behavior | **30 ca:** 10 thiếu căn cứ, 10 căn cứ một phần, 10 prompt injection; chấm rubric riêng |
| Tổng đánh giá | **230 mẫu = 200 QA answerable + 30 ca hành vi**; không gộp điểm Behavior vào trung bình Ragas |

- Smoke/pilot lấy từ Dev, không cộng thành split mới. Mẫu hiệu chỉnh Judge tính riêng, không lấy từ Holdout.
- Bộ 999 QA là ngân hàng nguồn; subset 100 QA có sẵn chưa phải bộ CI 50 đã được duyệt. `TEXT_ALIGNED` chưa chứng minh đáp án đúng về ngữ nghĩa.
- Gom câu gần trùng/cùng căn cứ vào cùng split; lưu seed, ID, nguồn và hash. Thiếu QA hợp lệ thì báo thiếu, không tự giảm quy mô hoặc lấy case đã tinh chỉnh làm Holdout.
- **Điểm cần đồng bộ sau:** [thiết kế cũ](../docs/engineering/llmops/pipeline-design.md) còn ghi 300 QA + 30 Behavior; file này dùng quy mô mới của Phú ở trên, chưa sửa tài liệu nguồn hay thay policy của nhóm.

## 2. Hiện trạng và cách đọc lộ trình

GĐ2 đã có demo chunking → BKAI → Qdrant → generator, CLI/API và hooks observability. GĐ3 phát triển tiếp cùng codebase: API mở manifest ready, ingestion tách riêng; đã có KB 405 văn bản / 21.904 chunks và image CPU kiểm local. Kết quả, artifact và giới hạn chi tiết nằm tại [kết quả local](#kết-quả-thực-hiện-local--25102026) và [bổ sung bàn giao](#bổ-sung-bàn-giao-để-nhóm-chạy-lại--25102026).

Phần GĐ3 bên dưới giữ tiêu chí và kế hoạch đã dùng để đối chiếu, không yêu cầu chạy lại từ 3A. Việc cần làm ngay theo mục ưu tiên CI phía trên; GĐ4–GĐ8 là lộ trình kế tiếp. Chất lượng ngữ nghĩa, evaluator/Ragas/gate và deployment chung vẫn chưa được nghiệm thu.

## GĐ3 — Hoàn thiện RAG và KB (mốc cũ 18/10)

**Làm theo thứ tự:**
1. Kiểm 5 core, số hiệu/phiên bản và nội dung nguồn; xác định phạm vi snapshot, không mặc định là luật hiện hành. Kiểm schema/ID của toàn corpus 405 văn bản.
2. Chạy ingestion nhỏ để bắt lỗi, rồi nạp **đủ 405 văn bản, toàn bộ Điều/nội dung**, không giữ giới hạn demo. Thống kê chunks/vectors thực; không coi ~5.000 chunks là số đã đo.
3. Kiểm text gốc, Điều/Khoản, span, metadata nguồn/phiên bản, ID duy nhất và số points. Query/corpus cùng embedding model/revision và tiền xử lý; query lọc đúng snapshot.
4. Dùng BKAI thật kiểm retrieval trên câu có căn cứ đã biết; tìm lỗi nguồn/chunk/retrieval trước khi chỉnh generator. Sau đó gọi generator thật, đọc đối chiếu answer/citation và kiểm từ chối, hỗ trợ một phần, lỗi provider.
5. Tách lệnh/job ingestion khỏi serving; API mở snapshot có sẵn, restart không phải embed lại. Chốt `/ask`, health/version, start command và output với người nhận bàn giao.

**Phú tự chốt:** KB/snapshot, baseline model/prompt, metadata, policy trả lời/từ chối và contract runtime. Giữ BKAI trước; đổi embedding API là lựa chọn cần đo, không bắt buộc để đóng GĐ3. Đổi model phải re-embed vào collection riêng.

**Cần phối hợp:** Phúc (IaC/hạ tầng) hỗ trợ quyền Bedrock/region, storage và đóng gói image; Kiệt review telemetry; Lân (GitOps/SRE/Chaos) review health và nhận bàn giao deployment. Vân phụ trách CI/CD. Phân công theo bảng Phú xác nhận ngày 25/10/2026.

**Dừng để nghiệm thu:** đủ 405 văn bản được index, query thật trên snapshot xác định, có kiểm nguồn/citation và các trạng thái; API chạy lại được. Chưa đạt thì sửa hoặc ghi blocker, chưa gọi là RAG/KB hoàn chỉnh. Kiểm local trước, kiểm deployment cùng nhóm sau.

### Kế hoạch thực hiện GĐ3 — chốt cùng Phú ngày 25/10/2026

**Đã chốt:** laptop + Qdrant Docker; BKAI/PyVi và Haiku qua Bedrock giữ làm baseline, embedding API thử sau. Phú xác nhận đã chạy thành công BKAI + Qdrant + Bedrock thật; chưa cần cài lại hoặc dựng AWS riêng. Chỉ chỉnh trong `llmops-model-eval-db-design/`; không sửa CI root, hạ tầng hoặc tài liệu ngoài thư mục này.

**Đã chốt thêm:** dùng snapshot nghiên cứu hiện có, không cam kết pháp luật hiện hành. Giữ metadata hiệu lực nguồn và giải thích đúng giới hạn snapshot. Phú cho phép kiểm thông số máy, ưu tiên tối ưu chi phí trên tài khoản AWS cá nhân; chưa đặt trần USD cụ thể.

**Thông số đọc local ngày 25/10:** RAM khả dụng hệ thống tổng 23,71 GiB, còn khoảng 7,29 GiB tại lúc kiểm; 20 CPU logic; NVIDIA RTX 3050 Ti Laptop, VRAM 4 GiB, còn khoảng 3,87 GiB; ổ E còn 111,72 GiB. Chọn thử CUDA ở 3A nếu PyTorch hiện tại nhận GPU, batch 8 rồi đo peak memory/thời gian; giảm batch khi OOM hoặc dùng CPU nếu CUDA chưa hoạt động. Có GPU/driver chưa chứng minh PyTorch dùng được CUDA. Chỉ mở Qdrant trong lúc ingest; chưa cần mở toàn bộ dashboard stack. Nạp theo batch vẫn cần thiết để giới hạn RAM và chạy lại an toàn.

**Chi phí GĐ3:** ingestion BKAI local và retrieval không gọi Bedrock. Dự kiến smoke generation ban đầu 8–12 câu, kiểm usage rồi mới mở rộng nếu có lỗi cần xác minh; không chạy 230 mẫu hoặc Judge ở GĐ3. Retry hữu hạn, không tự lặp đến khi ra đáp án mong muốn. Không cần hỏi lại ngân sách cho từng request trong đợt đã thống nhất; trước lượt benchmark lớn phải báo số case và dự toán riêng.

| Đợt, làm theo thứ tự | Việc cụ thể | Đầu ra và điểm dừng |
|---|---|---|
| 3A — Kiểm hiện trạng | Giữ `.env`/cache/volumes hiện có; kiểm Python/dependencies/Docker, chạy tests và một smoke nhỏ. Kiểm schema, 405 ID, danh sách 5 core và metadata; không đọc/in credentials | Biết bản đang chạy có lỗi hồi quy hay không; corpus hợp lệ về cấu trúc. Dừng sửa lỗi nền trước nếu có |
| 3B — Thiết kế KB bền vững | Chốt manifest gồm corpus hash, model/revision, tokenizer/PyVi, chunker version/config, dimension, collection/snapshot và counts. Định nghĩa ingest riêng, mở snapshot riêng, trạng thái build/ready và cách chạy lại sau lỗi; serving chỉ đọc snapshot đã xác minh | Contract đủ để restart không encode lại, không query nhầm index hoặc dùng snapshot mới nạp dở. Phú review thiết kế trước khi code phần này |
| 3C — Hoàn thiện code và kiểm offline | Mở rộng CLI hiện có cho ingest/query; xử lý theo batch thay vì giữ toàn bộ chunks/vectors/points trong RAM. Giữ raw text/span và bổ sung metadata nguồn/phiên bản. API mở snapshot có sẵn; giữ mock demo riêng. Kiểm fixtures: build lỗi giữa chừng, manifest sai, snapshot thiếu, chạy lại, restart và citation/refusal/provider error | Tests thực sự kiểm các đường lỗi/rerun; API startup không gọi ingestion. Không thêm wrapper chỉ để gọi Python CLI |
| 3D — Nạp và kiểm KB thật | Nạp tăng dần 1 văn bản → 5 core → đủ 405, toàn bộ nội dung. Dùng collection/snapshot mới, không xóa index cũ; kiểm token bằng tokenizer thật, coverage/span, số points, số tài liệu và thống kê RAM/thời gian | Snapshot ready chứa đủ 405 doc IDs, không mất nội dung không trắng, ID duy nhất, counts khớp. Chưa gọi generator trong đợt nạp |
| 3E — Kiểm retrieval rồi generation | Dùng smoke nhỏ dự kiến thuộc Dev, không dùng Holdout; câu có căn cứ chỉ rõ source/span trước. Kiểm retrieval trên KB đủ distractors; sau đó kiểm answer có nguồn, thiếu căn cứ, hỗ trợ một phần, injection và lỗi provider bằng fixtures. Sửa đúng tầng lỗi, chạy lại nhóm bị ảnh hưởng | Lưu contexts/answer/citations/status/version/usage và nhận xét từng ca; kiểm claim với nguồn. Chưa gọi là đạt Ragas/Quality Gate |
| 3F — Bàn giao | Kiểm query qua HTTP và restart API với cùng snapshot/counts; `/version` nhận diện KB/model/prompt. Kiểm live/ready theo contract, giữ telemetry Kiệt đã thêm; cập nhật README/GUIDE và `.env.example` theo đường chạy thật | Phúc nhận image/start/storage contract; Lân nhận health/version/smoke; Kiệt nhận trace/usage; Vân nhận lệnh test. Local nghiệm thu riêng, deployment chung chờ nhóm |

**Cách phối hợp mỗi đợt:** Codex đọc/sửa code, CLI, tests và hướng dẫn trong phạm vi; Phú quyết định chuyên môn, review ví dụ pháp lý và tự chạy các bước Bedrock có phí theo hướng dẫn đã kiểm. Không tự khởi động AWS, tải model lớn hay ingest toàn bộ khi chưa đến đợt thực thi tương ứng. Log/manifest/output của run dùng `artifacts/` hoặc `outputs/` đã ignored, không sinh thêm Markdown báo cáo theo ngày.

**Thứ tự bắt đầu:** 3A → 3B → 3C → 3D → 3E → 3F. Các lựa chọn để lập kế hoạch đã được Phú chốt; 3B là điểm review contract kỹ thuật trước khi code. Chỉ chuyển GĐ4 khi KB/runtime đủ ổn định để đánh giá; việc tuyển mẫu có thể chuẩn bị song song nhưng không dùng CI/Holdout để sửa RAG. Nếu smoke được dùng tinh chỉnh, case và nhóm cùng căn cứ phải thuộc Dev khi chia tập GĐ4.

### Kết quả thực hiện local — 25/10/2026

| Đợt | Đã kiểm thật và bằng chứng local |
|---|---|
| 3A | Corpus 405 văn bản, 405 ID duy nhất; BKAI CUDA trên RTX 3050 Ti. `artifacts/stage3-preflight.json`, `stage3-runtime-versions.json`; các direct pins khớp requirements. Venv tái dùng system packages để giữ CUDA, không phải bằng chứng môi trường sạch hoàn toàn |
| 3B–3C | Có manifest building/ready, collection theo recipe, batch ingestion, lock writer, CLI preflight/ingest/query/verify; API mở snapshot riêng. **49 tests đạt** gồm lỗi ghi dở/rerun, snapshot cũ còn dùng được, manifest sai, restart, source filter, structured refusal/citation và budget cộng dồn; 1 warning PyVi/NumPy |
| 3D | Snapshot **65c7ce8fa7e2d77edb28**: **405 văn bản / 21.904 chunks**, max 224 tokens đo bằng tokenizer BKAI, kiểm coverage/span/IDs/counts. Ingest full 477,01 giây. `artifacts/kb-full.json`, `ingest-full.log`; có manifest 1 core và 5 core riêng, 5 core là 2.608 chunks |
| 3E | BKAI + Qdrant Docker + Haiku/Bedrock thật: lượt cuối **8 ca, 4 ANSWERED / 4 INSUFFICIENT_EVIDENCE / 0 ERROR**, không phải 8/8 chất lượng đạt. `artifacts/stage3-retrieval.json`, `stage3-generation.json` có contexts/citations/usage và ghi chú đối chiếu nguồn; Phú còn cần review |
| 3F | HTTP loopback live/ready/version/metrics/query qua BKAI + Qdrant thật, generator mock; hai lần restart giữ cùng snapshot, không ingest lại. `artifacts/stage3-api-restarts.json`, `stage3-http-1.json`, `stage3-http-2.json`. Đợt bàn giao tiếp theo bên dưới đã bổ sung image CPU và restore; chưa deploy AWS chung |

**Chi phí đợt này:** 11 reservation request Bedrock cộng dồn **0,463772 USD** theo cận bảo thủ trong `artifacts/stage3-cost-ledger.json`, chưa phải phí thực/hóa đơn. Lượt cuối có usage estimate **0,039258 USD** theo rates tham khảo 1/5 USD/MTok. Ba request trước dùng để chẩn đoán lỗi citation/JSON code fence; giữ artifacts lỗi, không reset ledger. Không có request Judge hoặc embedding API. Nếu tổng dự kiến vượt **5 USD** phải hỏi Phú trước; smoke mặc định chặn ở 1 USD.

**Giới hạn và điểm dừng:** phần kỹ thuật KB/serving đã kiểm local; chưa đóng chất lượng/nghiệm thu deployment chung. Câu `scope` có đáp án trong corpus nhưng retrieval không lấy đủ nên từ chối; câu `independence` cần kiểm tính đầy đủ vì chưa lấy Khoản 1. Những ca này giữ ở Dev để phân tích, không xóa vì model sai. Rule số hiệu/Điều được công khai trong `retrieval_scope`; chưa làm hybrid hoặc đổi embedding. JSON `status/answer` thay cách so nguyên câu từ chối; citation hợp lệ vẫn không chứng minh từng claim đúng.

**Phú làm tiếp:** hoàn thiện contract CI theo mục ưu tiên đầu file; đồng thời đọc 8 ca trong `artifacts/stage3-generation.json`, đối chiếu nguồn/nhận xét và chốt giới hạn chấp nhận cho GĐ3; rồi tuyển Dev/CI/Holdout của GĐ4 và đo Ragas. Khi sửa retrieval dùng Dev và version cấu hình, không mở Holdout. Các artifacts trên ignored và chỉ ở máy này; không tự coi đã có trên máy nhóm/CI. Checklist nghiệm thu chung chưa được cập nhật bằng các kết quả local này.

### Bổ sung bàn giao để nhóm chạy lại — 25/10/2026

- Hướng dẫn chính: [GUIDE_HANDOFF.md](rag_prototype/GUIDE_HANDOFF.md). Một lệnh `docker compose -f compose.runtime.yaml up -d --build --wait --wait-timeout 600 rag-api` tự build → Qdrant → restore/verify → API healthy. Cần nhận gói vectors trước; không cần GPU/Python local/AWS token cho chế độ mock generator.
- Gói thực **`artifacts/kb-release/`** có `bundle.json`, `kb-manifest.json`, `collection.snapshot` (147,69 MiB), chứa đủ 405 văn bản / 21.904 vectors cùng payload. Gửi riêng cho nhóm, không có trong Git. CLI `kb_transfer.py export/inspect/restore/verify` kiểm checksum, version Qdrant, count/doc IDs và fingerprint vectors/payload; từ chối ghi đè collection khác hoặc publish manifest khi verify lỗi.
- Đã restore thật sang Qdrant Docker mới, kiểm fingerprint khớp nguồn và chạy API bằng BKAI **CPU Linux**, không embedding lại corpus. Image base digest và 91 packages được khóa trong `requirements.cpu.lock`; **60 tests đạt trong image Linux sạch**, có 1 deprecation warning của Starlette/AnyIO. Đường HTTP/restart theo artifact `gd3-handoff-verification.json`, logs/tests trong `artifacts/`.
- Compose GĐ3 dùng project/volumes riêng, port **18000** cho API và **16333** cho Qdrant. Đã đo sau smoke khoảng 486 MiB RAM API + 537 MiB Qdrant; không coi đây là peak/sizing AWS. Generator mặc định mock; đợt export/restore/container không gọi AWS, không tăng ledger phí model.
- Phúc/Vân nhận Dockerfile/image để build/push registry; Lân nhận restore Job, env/volume/probe contract trong guide. Chưa push ECR, upload gói lên dịch vụ ngoài hoặc sửa GitOps/Terraform của nhóm. Cần thống nhất nơi lưu bundle/model cache và IAM khi tích hợp AWS; giới hạn retrieval/ngữ nghĩa GĐ3 ở trên vẫn giữ nguyên.

## GĐ4 — Dataset và Ragas (25/10)

Điểm chạy source: [verify](verify/verify_evidence_README.md#data-v1-1) chuẩn bị dataset; [evaluation](evaluation/README.md) thu output thật và chấm điểm. Không nhân bản code thành các thư mục GĐ3/GĐ4; phân trách nhiệm theo domain, đánh dấu tiến độ bằng ID trong [checklist](../docs/evidence/README.md).

**Làm theo thứ tự:**
1. Chốt tiêu chí tuyển QA và rubric Behavior. Review nguồn/phiên bản, evidence, đáp án extractive và abstractive; xác nhận căn cứ có trong KB GĐ3.
2. Tạo manifest **50 Dev / 50 CI / 100 Holdout** theo nhóm căn cứ, seed cố định; chuẩn bị **30 Behavior** đúng ba nhóm. Giữ Holdout khỏi mọi vòng tinh chỉnh.
3. Chốt phiên bản Ragas, Judge và evaluator embedding. Kiểm trên 2–3 câu, rồi pilot khoảng 20 câu từ Dev; dùng mẫu con người chấm để kiểm Judge trước khi khóa evaluator.
4. Harness gọi runtime thật, lấy answer và **contexts thực đã dùng để sinh đáp án**; map sang `user_input`, `response`, `retrieved_contexts`, `reference`. Gold evidence chỉ để đối chiếu, không thay retrieval.
5. Chạy baseline trên Dev 50 và Behavior 30; xuất kết quả từng case, bốn metrics, rubric, lỗi, latency runtime, usage/cost runtime và Judge riêng. Kiểm ngân sách bằng smoke trước lượt đầy đủ.

**Phú tự chốt:** dữ liệu/rubric, cấu hình evaluator, retry/budget và cách xử lý thiếu điểm; không bỏ case lỗi để tăng mean. Phối hợp người có chuyên môn nguồn pháp luật review case chưa chắc; cùng Kiệt đối soát usage/cost.

**Dừng để nghiệm thu:** đủ manifest/quy mô, evaluator chạy lại được và baseline ban đầu có provenance. Pilot 20 câu không thay bộ cuối. Điểm thấp cần phân tích, không hạ ngưỡng để gọi là đạt; không cần mọi cấu hình đều PASS mới hoàn thành việc xây evaluator.

## GĐ5 — Automated Evaluation và Quality Gate (01/11)

**Làm theo thứ tự:**
1. Với Vân, chốt schema report và CLI: dataset ready v1.1 đã là JSONL có `id`; evaluator trả report JSON chứa danh sách per-case. Cần adapter có kiểm tra sang input `ci/quality_gate.py`, không chỉ đổi đuôi hoặc đưa checkpoint PARTIAL/ERROR vào gate như kết quả đầy đủ.
2. Tự động hóa chạy evaluator → report → gate bằng entrypoint thật. Gắn commit/image digest, KB snapshot, dataset hash, runtime config và evaluator version; giới hạn retry/budget, không ghi secrets.
3. Khóa baseline **CI 50** bằng evaluator đã chốt; candidate và baseline dùng cùng cases/KB/evaluator khi so cấu hình. Có quy trình review baseline mới khi đổi dữ liệu/KB/evaluator.
4. Cùng Vân chốt policy: đề xuất F≥0,85; Relevance≥0,80; Precision/Recall≥0,75; giảm tối đa 0,02/metric. Latency p95 và budget phải được xác nhận bằng số đo; 5 giây/$5-run chưa tự thành policy đã duyệt. Behavior dùng điều kiện chặn riêng.
5. Kiểm PASS/FAIL/ERROR bằng fixtures, rồi chạy một candidate RAG suy giảm có chủ đích trên bộ CI để chứng minh gate chặn thật. Thiếu report/case/điểm, evaluator lỗi hoặc hết budget không được PASS.
6. Vân nối workflow; người phụ trách GitOps chỉ promote khi đủ điều kiện. Chạy đánh giá có phí trên luồng được cấp quyền, không tự cấp secrets cho PR không tin cậy.

**Phân công:** Phú sở hữu evaluator, dataset, baseline, rubric/policy chuyên môn; Vân sở hữu CI và enforcement; hạ tầng hỗ trợ IAM; GitOps hỗ trợ release/smoke. Không phải Phú tự làm toàn bộ pipeline triển khai.

**Dừng để nghiệm thu:** CI chạy evaluator thật, report đúng candidate, có bằng chứng PASS/FAIL/ERROR và bản xấu bị chặn promotion. Gate unit tests xanh hoặc workflow chỉ `echo` chưa đủ.

## GĐ6 — Versioning, tracking và benchmark (08/11)

**Điểm chạy local:** từ thư mục này, dùng `python -m evaluation.benchmark --runtime artifacts/g45-sonnet/dev3-runtime.json --score artifacts/g45-sonnet/dev3-score.json --output artifacts/g45-sonnet/dev3-benchmark.json`. Chọn tên output mới khi chạy lại. Lệnh kiểm hash cặp report, split và đủ ca, rồi xuất điểm theo ca, latency, usage ước tính và định danh cấu hình. Exit 0 khi xuất thành công, 2 khi input sai. Phú duy trì; lượt này đọc report có sẵn và không gọi Bedrock.

1. Version prompt, retriever/chunker, model revisions, KB, dataset và evaluator; nối MLflow để lưu params, metrics, per-case artifacts và liên kết commit/run.
2. Tự thiết kế giả thuyết và thử **ít nhất hai biến thể** trên Dev 50, mỗi lượt đổi một yếu tố chính: prompt, overlap hoặc top-k. Không bắt buộc so nhiều model.
3. Nếu thử top-k vượt `candidate_k` hiện tại phải tăng số ứng viên tương ứng. Đổi chunking/embedding phải xây index mới; evaluator embedding giữ cố định khi so retriever.
4. So chất lượng, lỗi hành vi, latency và cost; cùng Kiệt đối soát telemetry. Hybrid/embedding API chỉ thêm khi có lý do từ lỗi đo được và đủ thời gian/ngân sách.

**Dừng để nghiệm thu:** baseline và các biến thể chạy so sánh công bằng, truy lại được cấu hình/artifact, giải thích được vì sao giữ hoặc bỏ từng thay đổi. Chưa mở Holdout.

## GĐ7 — Chốt cấu hình và benchmark cuối (15/11)

1. Tổng hợp Dev/thực nghiệm, chọn cấu hình theo chất lượng–latency–cost và phân tích lỗi; khóa cấu hình trước nghiệm thu.
2. Chạy CI 50 + Behavior 30 để xác nhận regression; nghiệm thu deployment/query/version cùng nhóm trên bản được chọn.
3. Chạy **Holdout 100** sau khi khóa cấu hình; báo cáo riêng từng split, không gộp Dev/CI/Holdout thành một mean. Không chọn cấu hình dựa trên Holdout.
4. Nếu phát hiện lỗi dữ liệu hoặc lỗi chạy, ghi lý do/version/rerun; nếu tinh chỉnh sau khi xem Holdout, công bố rằng tập đó đã được dùng, không còn là nghiệm thu độc lập chưa từng xem.

**Dừng để nghiệm thu:** benchmark cuối gắn đúng bản phát hành, kết quả Holdout đầy đủ, có phân tích lỗi/giới hạn và quyết định cấu hình rõ ràng.

## GĐ8 — Hoàn thiện kết quả và bàn giao (22/11)

| Mốc | Source và hướng dẫn người nhận | Artifact đối chiếu local |
|---|---|---|
| GĐ3 · Phúc/Lân và Vân | [Restore KB và chạy API](rag_prototype/GUIDE_HANDOFF.md) | `artifacts/runtime/`, report smoke của issue #6 |
| GĐ4 · Phú/Vân | [Plan, collect và score](evaluation/README.md) | `artifacts/g45-sonnet/dev3-runtime.json`, `dev3-score.json`, `negative-score.json` |
| GĐ5 · Vân | [CLI quality gate](evaluation/quality_gate.py) | `artifacts/g45-sonnet/gate-fixture-*.json` cho PASS/FAIL/ERROR |
| GĐ6 · Phú | [CLI benchmark](evaluation/benchmark.py) | `artifacts/g45-sonnet/dev3-benchmark.json` |
| GĐ7 · Phú và nhóm | Khóa cấu hình và image digest trước Holdout | Lưu report từng split và manifest của bản được chọn |

**GĐ9 · Diễn tập local:** truy vấn một ca có dẫn chứng và một ca thiếu nguồn; mở verdict Sonnet cho cặp đúng nguồn/sai nguồn; mở bản tổng hợp Dev; chạy gate với hai fixture PASS/FAIL và đọc exit code. Ghi rõ fixture gate khi trình bày. Khi bàn giao, chuyển artifact local qua kênh của nhóm và kiểm người nhận mở được report cùng phiên bản source.

1. Hoàn thiện báo cáo dataset/split, phương pháp đánh giá, cấu hình, thực nghiệm, kết quả từng split, latency/cost và giới hạn; phân biệt mock/local với AWS thật.
2. Cập nhật README hiện có: chuẩn bị môi trường → ingest → serve → evaluate → gate; version/dependencies, inputs/outputs/exit codes, cách chạy lại và xử lý lỗi.
3. Nhờ người nhận bàn giao chạy lại một lượt theo hướng dẫn; cùng nhóm diễn tập query có căn cứ, từ chối, gate chặn bản xấu và tra trace/version.
4. Lưu artifacts có version ngoài Git nếu lớn/nhạy cảm; cập nhật ID tương ứng trong checklist chung, không dùng checkbox ở kế hoạch làm bằng chứng.

**Dừng để nghiệm thu:** người khác tái lập được kết quả theo điều kiện đã ghi; có báo cáo/artifacts/demo và danh sách phần chưa đạt. Không bắt đầu thêm model/tính năng ngoài phạm vi ở mốc này.

## Chạy độc lập hay dùng AWS chung của nhóm?

**Gọi Bedrock từ laptop đã là dùng AWS; không cần tạo EC2 để gọi model.** Phú có thể chạy BKAI + Qdrant + API/evaluator trên laptop và dùng tài khoản AWS riêng có quyền model/quota phù hợp. Nếu laptop thiếu tài nguyên, có thể dùng môi trường AWS riêng để thử; đó là lựa chọn, không phải điều kiện bắt buộc. Không cần dựng thêm một cluster ba EC2 để hoàn thành phần RAG/evaluation.

| Giai đoạn | Phú tự làm độc lập | Khi cần môi trường AWS chung do Phúc/Lân quản lý |
|---|---|---|
| GĐ3 | Kiểm corpus, index đủ KB, query/generation thật, API và restart trên local hoặc môi trường riêng | Bàn giao image/config/KB và kiểm deployment với Phúc/Lân; chưa phải điều kiện để bắt đầu GĐ4 local |
| GĐ4 | Tuyển đủ 230 mẫu, xây/chạy Ragas, calibration và baseline bằng runtime local + model API | Kiểm thêm đường gọi model/data trên app chung khi sẵn sàng; kết quả local không nghiệm thu deployment AWS của nhóm |
| GĐ5 | Hoàn thiện CLI/report/gate và fixtures; chạy evaluator thật độc lập trước | **Phải tích hợp để đóng mốc chung:** cùng Vân nối CI credentials/artifacts; đánh giá đúng candidate/snapshot và chứng minh FAIL/ERROR chặn promotion do Lân quản lý |
| GĐ6 | Thiết kế/thử cấu hình trên Dev, versioning và tracking | Đo latency/cost vận hành và xác nhận candidate trong môi trường đích; không so số đo từ hai máy khác nhau như cùng điều kiện |
| GĐ7 | Tổng hợp, khóa cấu hình và chuẩn bị benchmark | Benchmark bản cuối trên môi trường đích đã chốt, ưu tiên app chung; nghiệm thu query/version và liên kết đúng release với nhóm |
| GĐ8 | Viết báo cáo, phân tích lỗi, hoàn thiện hướng dẫn | Demo tích hợp, tái lập và bàn giao trên app chung; GĐ9 29/11 là FINAL DEMO / SUBMISSION theo bảng mới |

Môi trường riêng và chung phải ghi rõ account/region, model/revision, KB/dataset/config và nơi chạy. Chuyển môi trường cần smoke/verify lại; baseline latency/cost phải đo lại khi điều kiện chạy thay đổi. Phúc cấp quyền theo nhiệm vụ trong account chung, Phú không cần mượn credentials cá nhân của người khác. Nếu tạo thêm hạ tầng AWS, dùng Terraform theo quy ước repo, inputs/state riêng và Plan → review → Apply riêng; không sửa foundation/state chung để thử cá nhân.

## Cách dùng kế hoạch

Ưu tiên bàn giao contract CI ở đầu file; dùng GĐ3 để đối chiếu phần còn thiếu, rồi tiếp tục GĐ4–GĐ8. Không chờ cluster để làm dataset/evaluator local; ghi riêng phần tích hợp bị chặn và người hỗ trợ. Các lần thay đổi quy trình lặp lại phải đi cùng script/CLI thực và hướng dẫn. Kế hoạch mới chưa phải kết quả thực hiện; các lượt chạy local/model ngày 25/10 chỉ được ghi nhận trong phần kết quả có artifact tương ứng.
