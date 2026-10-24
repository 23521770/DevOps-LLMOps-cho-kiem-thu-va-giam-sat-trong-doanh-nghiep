# LLMOps: từ một thay đổi đến chất lượng vận hành có thể kiểm chứng

**Ba môi trường — 20/10:** [flow hiện hành](../../architecture/environments.md) là candidate → dev smoke → evaluation/gate → staging acceptance → production được duyệt, cùng image/semantic fingerprint/KB content, deployment bindings riêng. Split Dev/CI/Holdout là dữ liệu đánh giá, không phải app environments. DB/data/Secret/quyền tách; Phú vẫn quyết định RAG/provider/model.

**Đối tượng:** nhóm 5, NT548.R11; sinh viên xây đồ án và chuẩn bị hồ sơ intern năm 2027.\
**Ngày nghiên cứu:** 17/10/2026. **Trạng thái:** brainstorm và thiết kế quy trình đề xuất, chưa phải hệ thống đã triển khai.\
**Phạm vi:** vòng đời ứng dụng LLM/RAG, con người, đầu vào/đầu ra, kiểm soát phát hành, quan sát và cải tiến. Chi tiết thuật toán, model, chunking, retrieval và code RAG sẽ deep dive sau.\
**Bối cảnh cập nhật 20/10/2026:** nền Python/RAG hiện có, AWS/Kubernetes trên EC2/Argo CD, năm vai trò của nhóm; AWS Free account plan và $200 credit theo thông tin người dùng. Platform đã đổi theo quyết định của người dùng; giữ đề tài, năm vai trò và các policy còn chờ review.

Tài liệu này bổ sung phần **LLMOps cần vận hành như thế nào** cho [hướng dẫn DevOps của đồ án](../../project/devops-project-guide.md). Nó không thay [kiến trúc tổng thể](../../architecture/overview.md), [ràng buộc AWS](../../architecture/aws-account-constraints.md), [kế hoạch nhóm](../../project/execution-plan.md) hoặc các bằng chứng đã chạy. Khi có khác biệt, ghi quyết định vào sổ quyết định của kiến trúc; không âm thầm lấy một ngưỡng trong bản brainstorm làm policy thực thi.

**Đọc theo ba lượt:** lần đầu đọc mục 1–5 để thấy hệ thống; lần hai đọc mục 6–11 để hiểu kiểm soát và vận hành; họp nhóm dùng mục 12–16 để chọn phạm vi, giao việc và chuẩn bị bằng chứng.

## 1. Đồ án cần chứng minh điều gì?

**Nhóm kiểm soát được sự thay đổi trong hành vi của một ứng dụng LLM: biết thay đổi gì, dựa vào đâu để phát hành, người dùng nhận kết quả ra sao, khi nào phải dừng và phục hồi thế nào.**

Một tình huống xuyên suốt: nhóm cập nhật kho tài liệu đấu thầu. Một số câu hỏi trả lời tốt hơn, nhưng một câu quan trọng bắt đầu viện dẫn nhầm nguồn. Quy trình cần phát hiện được regression này, giữ phiên bản đang phục vụ, chỉ ra case lỗi và giúp nhóm sửa có kiểm chứng. Sau khi phát hành bản sửa, nhóm vẫn phải quan sát lỗi, độ trễ, chi phí và phản hồi.

Đây là đóng góp kỹ thuật có thể đem bảo vệ hoặc phỏng vấn: **continuous evaluation và controlled delivery cho một ứng dụng dùng LLM**. Khả năng cạnh tranh hồ sơ năm 2027 sẽ được thể hiện bằng bằng chứng và mức hiểu công việc; các nguồn nghiên cứu trong bản này được đối chiếu tại ngày 17/10/2026, không phải dự báo tiêu chí tuyển dụng năm 2027.

### 1.1. RAG, DevOps, MLOps và LLMOps liên quan thế nào?

| Khái niệm | Câu hỏi chính trong đồ án |
|---|---|
| RAG | Ứng dụng lấy căn cứ và tạo câu trả lời như thế nào? |
| DevOps | Nhóm cùng đưa thay đổi tới người dùng, nhận phản hồi và cải tiến cách làm thế nào? |
| MLOps | Quản lý vòng đời hệ thống có thành phần học máy, dữ liệu, đánh giá và vận hành thế nào? |
| LLMOps | Áp dụng những thực hành đó cho hành vi phụ thuộc vào model, prompt, dữ liệu/context và cấu hình; kiểm soát chất lượng, rủi ro và chi phí ra sao? |

Trong phạm vi nhóm, dùng model qua API vẫn cần LLMOps. Không cần tự pretrain, fine-tune, xây feature store hoặc có agent để hình thành vòng đời vận hành. AWS Generative AI Lens cũng xét toàn vòng đời từ xác định bài toán tới triển khai và cải tiến, cùng chất lượng, bảo mật, reliability và chi phí. [AWS Generative AI Lens](https://docs.aws.amazon.com/wellarchitected/latest/generative-ai-lens/generative-ai-lens.html).

### 1.2. DevOps phải nhìn thấy trong hành vi làm việc

Three Ways là flow, feedback và học hỏi/thử nghiệm liên tục. Bảng dưới là cách áp dụng riêng cho nhóm, dựa trên [bài viết của Gene Kim](https://itrevolution.com/articles/the-three-ways-principles-underpinning-devops/).

| Nguyên tắc | Hành vi cụ thể | Bằng chứng |
|---|---|---|
| Flow | Làm PR nhỏ; đầu ra đủ để đồng đội sử dụng; sửa build đỏ trước khi mở rộng | Một issue đi được tới bản phát hành; đo cả thời gian chờ bàn giao |
| Feedback | Phản hồi nhanh từ test; evaluator nêu case lỗi; trace gắn với phiên bản phục vụ | Người sửa thấy nguyên nhân và biết kiểm tra lại bằng gì |
| Learning | Lỗi đã hiểu trở thành test; review một sự cố và thử một cải tiến | Case hồi quy, PR sửa, so sánh trước/sau và giới hạn kết luận |

Continuous delivery không yêu cầu mọi commit tự động ra người dùng. Nhóm có thể tự động hóa kiểm tra và giữ bước review promotion, miễn phần mềm luôn có khả năng phát hành an toàn. [DORA: Continuous delivery](https://dora.dev/capabilities/continuous-delivery/).

## 2. Ghi chú bạn gửi: nên giữ gì và điều chỉnh gì?

Nguồn đầu vào là bản ghi chú bắt đầu bằng “Nếu mình xây một đồ án LLMOps để cạnh tranh vị trí Intern năm 2026…”, người dùng cung cấp ngày 17/10/2026. Đây là tài liệu tham khảo để phân tích; các lựa chọn bên trong chưa tự trở thành quyết định của nhóm.

| Ý trong ghi chú | Cách dùng cho đồ án hiện tại |
|---|---|
| Đánh giá, quan sát, recovery quan trọng hơn số tool | Giữ làm trục thiết kế; mỗi năng lực phải có tình huống kiểm chứng |
| Ingestion phục hồi được, index có version | Giữ và bổ sung quy tắc kích hoạt index, tương thích embedding và rollback đồng bộ |
| Release manifest chứa nhiều hơn code | Giữ; bổ sung identity của evaluator/policy, kết quả gate và liên kết đến phiên bản thực chạy |
| Java/Spring AI, chatbot học vụ, tên KnowledgeOps | Là phương án của bản tham khảo. Tiếp tục dùng nền Python và tài liệu đấu thầu trong repo; không phát sinh dự án rewrite |
| Không dùng Kubernetes ở phiên bản đầu | Không áp dụng nguyên xi: nhóm đã chọn Kubernetes/EC2 và Argo CD. Chứng minh flow local trước, rồi đưa đúng artifact lên Kubernetes lab trên EC2 theo budget |
| Langfuse trong stack đề xuất | Học cách tổ chức experiments; không tự thêm một backend bên cạnh Phoenix/MLflow đã nêu trong kiến trúc |
| 100–150 case và các ngưỡng 0.85/0.90 | Là ví dụ mục tiêu, chưa phải chuẩn ngành. Nhóm cần dữ liệu đã review, baseline, pilot chi phí và policy có version |
| Lộ trình 12 tuần, nhóm bốn người | Không thay lịch đầu tháng 12/2026 hoặc năm vai trò hiện có; dùng các mốc nghiệm thu ở mục 13 |

Phần cần đào sâu nhất so với ghi chú là **sự gắn kết giữa các bước**: đánh giá đúng candidate, không bỏ qua case bị lỗi, không đổi dữ liệu sau gate, không rollback riêng image rồi để lại index mới, và không lấy feedback chưa review làm nhãn chuẩn.

## 3. Nhóm đang đứng ở đâu?

Đối chiếu source trên nhánh docs tại commit `2803844` ngày 17/10/2026: đã đọc lại pipeline/config/generator của prototype, test gate, cấu hình package và các workflow liên quan. Đây là kiểm tra source cho bản brainstorm, không phải chạy lại test hoặc kiểm kê AWS.

| Hiện có | Ý nghĩa | Khoảng trống LLMOps cần nối |
|---|---|---|
| Prototype có `request_id`, `snapshot_id`, `prompt_version`, model, latency và usage | Có nền để truy vết | Chưa có release identity xuyên suốt CI, evaluation, GitOps và runtime |
| Corpus, QA và công cụ đối soát evidence | Có đầu vào cho tuyển tập đánh giá | Chưa thể coi mọi QA là ground truth đã kiểm duyệt |
| Mock/provider modes, citation ID validation, lỗi có cấu trúc | Có thể thử contract và lỗi trong phạm vi prototype | Chưa chứng minh chất lượng model thật, claim được căn cứ hỗ trợ hoặc chống injection |
| Query yêu cầu đã ingest trong cùng pipeline instance | Có luồng CLI hoạt động theo thiết kế hiện tại | Chưa có phục vụ độc lập trên KB đã được chuẩn bị và phê duyệt |
| Test gate import `ci.quality_gate` | Đã mô tả một số kỳ vọng | Chưa có module gate trong cây source hiện tại; chưa là gate đang bảo vệ release |
| Evaluation/deploy workflows có bước `echo` placeholder | Có vị trí để nối công việc | Chưa chạy evaluator hoặc deployment thực |
| Nhiều tài liệu kiến trúc, CI/CD và SRE | Đã có định hướng | Cần một đường đi có đầu ra đủ cho phần sau và bằng chứng thực thi |

Kết quả 18 test prototype, 17 test verify, 4 test chunking và lỗi root CI nằm trong [audit ngày 16/10](../../archive/reports/rag-review-history.md#repository-16-10); không gắn các kết quả lịch sử đó thành kết quả test mới của tài liệu này. Thông tin EKS từng dùng được thuộc bối cảnh cũ; ngày 20/10 đã chốt bỏ EKS, chưa kiểm kê hạ tầng live.

## 4. Hình dung hệ thống bằng bốn vòng vận hành

LLMOps ở đây là quy trình phối hợp và các khả năng kỹ thuật xuyên hệ thống. Không nhất thiết phải tạo một service tên `llmops`.

Một số từ sẽ gặp trong flow:

| Từ | Hiểu đơn giản |
|---|---|
| Candidate | Bộ thay đổi đang chờ kiểm tra, chưa được chấp nhận phục vụ |
| Baseline | Bản tham chiếu đã được review/chấp nhận; không mặc định là run mới nhất |
| Release | Bộ phiên bản được chấp nhận cho một môi trường, gồm cả dữ liệu/config ảnh hưởng hành vi |
| Artifact / manifest | Đầu ra được lưu có định danh / bản kê các thành phần và định danh của chúng |
| Gate / promotion | Kiểm tra điều kiện cho phép phát hành / đưa đúng bộ đã đạt sang môi trường đích |
| Regression | Hành vi từng đạt yêu cầu bị giảm chất lượng hoặc sai sau thay đổi |
| KB / index | Kho tri thức được dùng / cấu trúc phục vụ tìm kiếm trên phiên bản tri thức đó |
| SLI / SLO | Chỉ số phục vụ thực đo / mục tiêu nhóm thống nhất cho chỉ số ấy |

| Vòng | Điều kích hoạt | Đầu ra | Cách kiểm soát |
|---|---|---|---|
| Phát triển và thử nghiệm | Feature, lỗi, giả thuyết cải tiến | Candidate và so sánh với baseline | Version đầu vào; PR; test; experiment có đối chứng |
| Cập nhật tri thức | Thêm/sửa/xóa tài liệu hoặc thay embedding/ingestion | KB/index candidate được kiểm tra | Job có trạng thái; validation; không sửa index đang active trong lúc build |
| Phát hành | Candidate đủ điều kiện | Release được phục vụ trong môi trường đích | Gate; promotion; GitOps; xác minh query và identity |
| Vận hành và học hỏi | Request, feedback, thay đổi provider, sự cố | Cảnh báo, phân loại lỗi, case mới và issue | Quan sát theo version; review con người; regression; recovery |

Serving request là luồng người dùng đi qua ứng dụng. Bốn vòng trên quyết định **ứng dụng nào, tri thức nào được phục vụ và làm sao cải thiện**. Ingestion và evaluation có thể là CLI/Job chạy theo đợt; không phải mọi ô trong sơ đồ đều cần một dịch vụ thường trực.

```mermaid
flowchart TB
    A["Yêu cầu, feedback hoặc sự cố"] --> B["Issue, giả thuyết và tiêu chí"]
    B --> C["Thay đổi nhỏ và PR"]
    C --> D["CI nhanh: code, contract, security"]
    D -->|Đạt và review| E["Candidate có version: image, prompt, model, config"]
    K["Thay đổi tài liệu hoặc ingestion"] --> J["Build và validate KB/index candidate"]
    J --> E
    E --> DV["Dev nội bộ: PR / Argo / smoke"]
    DV --> F["Evaluation cùng baseline, dataset và evaluator"]
    F --> G{"Gate và review"}
    G -->|FAIL, ERROR hoặc cần review| B
    G -->|PASS và được phê duyệt| H["PR staging và acceptance → PR production được duyệt"]
    H --> I["Argo CD: staging / production trên cluster EC2 chung"]
    I --> V{"Smoke, identity và query đạt?"}
    V -->|Đạt| O["Phục vụ; đo quality, latency, lỗi và cost"]
    V -->|Không đạt| R["Mitigation hoặc rollback bộ tương thích"]
    O -->|Sự cố| R
    O --> T["Triage feedback và review mẫu"]
    R --> T
    T --> Q["Case đã review và issue cải tiến"]
    Q --> A
```

Dataset đánh giá có thể lấy từ case thủ công và các interaction đã được tuyển chọn. MLflow và Phoenix đều mô tả đường đi từ traces tới evaluation datasets; đây là cơ sở cho vòng phản hồi, không phải yêu cầu cài thêm cả hai nền tảng. [MLflow datasets](https://mlflow.org/docs/latest/genai/datasets/), [Phoenix datasets](https://arize.com/docs/phoenix/datasets-and-experiments/concepts-datasets).

## 5. Một thay đổi đi hết vòng đời như thế nào?

### 5.1. Các bước cơ bản và đầu ra phải bàn giao

Các quy tắc cụ thể trong bảng là **đề xuất cho nhóm**, chưa phải policy đã được phê duyệt.

| Bước | Làm gì? | Đầu ra cho bước sau | Nếu chưa đủ điều kiện |
|---|---|---|---|
| 0. Chốt bài toán | Ai dùng, task nào, nguồn nào được dùng, khi nào phải từ chối? | Phạm vi, ví dụ và cách nghiệm thu | Thu hẹp use case; chưa chọn thêm tool |
| 1. Chuẩn bị dữ liệu đo | Review nguồn/case, chia tập và định danh | Dataset manifest, nhãn/rubric, danh sách case bắt buộc | Cách ly mẫu chưa rõ; ghi thiếu coverage |
| 2. Tạo giả thuyết | Một thay đổi kỳ vọng cải thiện điều gì, có thể hại điều gì? | Issue, nhóm case, chỉ số và budget thử nghiệm | Không đổi nhiều biến khó giải thích cùng lúc |
| 3. Development | Sửa code/prompt/config; thêm test phù hợp | PR nhỏ, diff và kết quả local | Sửa lỗi trước khi bàn giao |
| 4. CI nhanh | Test/contract/security; phát hiện sai schema, hash và dependency | Checks đúng SHA, log và report | Dừng candidate nếu check fail hoặc không chạy được |
| 5. Đóng gói candidate | Build image một lần; gắn config/prompt và KB cụ thể | Descriptor đủ identity, image digest, artifacts | Không dùng tag hoặc alias có thể đổi nội dung âm thầm |
| 6. Evaluation | Chạy candidate và baseline trên cùng bộ đo phù hợp | Case-level outputs, scores, lỗi, latency, cost | Lỗi evaluator được báo là lỗi đo, không thành điểm đạt |
| 7. Gate và review | Kiểm identity, coverage, hard checks, regression và budget | Quyết định có lý do, gắn report và policy | FAIL/ERROR/cần review giữ bản hiện hành |
| 8. Promotion | Review desired state chứa bộ artifact đã kiểm tra | PR promotion, người duyệt và Git revision | Nếu candidate đổi sau gate, phải kiểm tra lại phần chịu ảnh hưởng |
| 9. Deploy và verify | Argo reconcile; kiểm identity, query, telemetry | Deployment record và kết quả smoke | Chưa công nhận release thành công chỉ vì Pod Ready |
| 10. Operate | Quan sát tác động lên người dùng, model và chi phí | Metrics, traces, sampled review và alert có owner | Giới hạn tải; điều tra; dừng promotion khi cần |
| 11. Improve | Triage lỗi/feedback; thêm case và thử bản sửa | Issue → test/experiment → candidate tiếp theo | Không học tự động từ feedback chưa kiểm tra |

### 5.2. Các loại thay đổi phải được xử lý khác nhau

| Thay đổi | Phần phải định danh lại | Phép đo ưu tiên |
|---|---|---|
| Prompt hoặc generation parameters | Prompt/config; image nếu nội dung được đóng gói trong image | Correctness/grounding, refusal, citation, token/cost |
| Model/provider/version | Model binding, tham số và giới hạn provider | Chất lượng, safety, lỗi/429, latency và cost |
| Retrieval/chunking/embedding | Config; KB/index mới khi representation thay đổi | Retrieval + end-to-end; tương thích query/index |
| Thêm/sửa/xóa tài liệu | Corpus manifest, nguồn/hiệu lực đã review, KB/index | Freshness, hồi quy, nguồn bị rút và citation |
| API/runtime/dependency | Code/image, schema/config | Unit/contract/integration; hồi quy hành vi nếu tác động query |
| Evaluator/rubric/dataset/gate policy | Phiên bản phép đo và quyết định | Chạy lại baseline và candidate; review thay đổi thước đo |
| Hạ tầng hoặc resource limits | Desired state, môi trường và capacity profile | Smoke, lỗi, latency/tải, telemetry và phục hồi |

Không phải mọi PR cần một evaluation LLM tốn tiền. Chọn suite theo phần chịu ảnh hưởng và lưu lý do; thay đổi không được phân loại rõ chạy suite rộng hơn hoặc review thủ công. Không được skip chỉ vì thay đổi nằm ngoài thư mục code.

## 6. Quản lý phiên bản: đang kiểm tra và phục vụ bộ nào?

### 6.1. Bốn đối tượng phải nối với nhau

| Đối tượng | Các định danh tối thiểu đề xuất |
|---|---|
| Candidate/release | Commit, image digest, prompt/config hash, model binding và tham số, KB/index, embedding/preprocessing, runtime/policy ảnh hưởng hành vi |
| Evaluation run | Candidate fingerprint, baseline release, dataset/split hash, evaluator/judge/rubric, gate policy, môi trường, case IDs và thời điểm |
| Deployment | Release descriptor hash, GitOps revision, môi trường, image/config/KB thực tế và thời điểm verify |
| Request/feedback | Request/trace ID, release ID, KB/index, model, status, latency/usage; feedback liên kết về request |

**Release identity** mô tả hành vi ứng dụng; **evaluation identity** còn mô tả bộ đo. Đổi judge hoặc dataset làm kết quả có thể khác dù ứng dụng không đổi. Không dùng report cũ cho candidate mới chỉ vì tên release giống nhau.

Ví dụ dưới đây **chỉ minh họa thông tin cần có**, không phải file cấu hình đã được app hỗ trợ hoặc release tồn tại:

```yaml
example_only: true
schema_version: draft-v1
release_id: candidate-example-001
source:
  git_sha: "<full-commit-sha>"
  image: "<registry/image>@sha256:<digest>"
behavior:
  prompt_sha256: "<prompt-content-hash>"
  serving_config_sha256: "<retrieval-and-generation-config-hash>"
  runtime_policy_sha256: "<auth-output-budget-policy-hash>"
  generator_binding: "<provider-region-model-id-and-parameters>"
  provider_revision_observed: "<revision-if-exposed-or-unknown>"
knowledge:
  corpus_manifest_sha256: "<source-and-document-version-manifest-hash>"
  index_id: "<immutable-index-id>"
  index_manifest_sha256: "<validated-index-manifest-hash>"
  embedding_binding: "<model-revision-dimension-preprocessing>"
evaluation:
  run_id: "<candidate-evaluation-run>"
  baseline_release_id: "<reviewed-active-release>"
  dataset_sha256: "<reviewed-dataset-and-split-hash>"
  evaluator_sha256: "<implementation-rubric-judge-config-hash>"
  gate_policy_sha256: "<reviewed-policy-hash>"
  report_sha256: "<complete-report-hash>"
  gate_decision_ref: "<decision-artifact-for-this-candidate>"
```

Tránh vòng lặp hash: fingerprint của candidate lấy các trường source/behavior/knowledge, không lấy report hoặc decision đang được sinh ra. Evaluation report ghi fingerprint đó; descriptor phát hành sau cùng mới liên kết các bằng chứng. Hash chứng minh nội dung trùng, không tự chứng minh nguồn đáng tin: chỉ trusted workflow/reviewer được ghi quyết định cho phép promotion.

Nếu model provider không cung cấp immutable revision, ghi rõ ID yêu cầu, revision quan sát được nếu có, vùng, thời điểm và `unknown` cho phần không biết. Pin model ID và temperature không bảo đảm lặp lại đúng từng token. Tái lập ở đây là **biết và tái dựng các đầu vào kiểm soát được, lặp lại phép đo và báo độ biến thiên**.

### 6.2. Những điều kiện luôn phải giữ

1. Report/gate thuộc đúng candidate; missing report, sai hash, thiếu case hoặc nhầm mock/real không được PASS.
2. Artifact đã kiểm tra được promote nguyên bộ. Nếu sửa prompt/config/index sau gate thì candidate đã thay đổi.
3. Mỗi request dùng một bộ release/KB/model binding nhất quán, kể cả lúc rolling update có hai phiên bản cùng chạy.
4. Query embedding phải tương thích index: model/revision, dimension, normalization/preprocessing và schema metadata.
5. Giữ bộ release cũ còn đọc được trong thời hạn rollback; có backup không thay thế được kiểm tra restore.
6. Người review tìm được từ request → release → deployment → gate → evaluation/candidate → issue/PR.

Đây là phần nên deep dive trước khi chọn thêm registry hoặc metadata database. Đồ án có thể bắt đầu bằng manifest + JSON reports + artifact storage; không cần tự xây một portal quản trị lớn.

## 7. Evaluation: đo hành vi có phương pháp

### 7.1. Ba lớp đo và bốn tập phục vụ mục đích khác nhau

| Lớp | Ví dụ | Điểm cần hiểu |
|---|---|---|
| Kiểm tra xác định bằng code | Schema, số case, source ID tồn tại, auth/ACL, giới hạn input, không lẫn mock | Có thể fail nhanh; citation ID hợp lệ vẫn chưa chứng minh claim đúng |
| Đánh giá bằng model | Grounding, đáp ứng câu hỏi, rubric về nội dung | Judge là một bộ đo có sai số; cần version và calibration |
| Review con người | Nhãn căn cứ, câu quan trọng, output bất đồng, luật/thời điểm áp dụng | Dùng để kiểm tra rubric và chất lượng nhãn; người review cũng có thể bất đồng |

| Tập | Mục đích | Quy tắc đề xuất |
|---|---|---|
| Development | Thử prompt/config, debug | Được xem chi tiết và dùng để cải tiến |
| Regression/gate | Quyết định một candidate có được phát hành | Cố định theo version; thêm case có review; ghi rõ coverage |
| Holdout cuối kỳ | Kiểm tra khả năng tổng quát sau lựa chọn | Đóng băng; hạn chế xem output để tránh tuning vào bài thi |
| Incidents/safety | Hồi quy lỗi quan trọng và kiểm tra ranh giới | Review trước khi thêm; không trộn ngầm vào holdout |

Chia theo nhóm văn bản/căn cứ và câu gần trùng, không chỉ random theo QA ID. Không đánh giá độc lập nếu hai câu gần như nhau nằm ở hai tập. Những case từng dùng để tune phải được khai báo; holdout đã xem nhiều lần không còn là một phép kiểm tra mới đáng tin như ban đầu.

Với dữ liệu repo, `testset_ci_gate_100.json` là một subset có sẵn, **chưa mặc nhiên là 100 case đã đạt review**. Audit trước có 472 QA khớp văn bản/span nhưng vẫn cần semantic review. Dùng tập nhỏ đã kiểm duyệt cho pilot; cỡ tập cuối cùng được chốt sau coverage và cost, không lấy số 100/150 làm mục tiêu hình thức.

### 7.2. Chỉ số phải đi cùng định nghĩa và mẫu số

Ragas cung cấp các metric cho nhiều khía cạnh RAG. Nhóm cần chọn đúng định nghĩa/input, không gọi mọi chỉ số là “accuracy”. Bảng dưới là bộ đo đề xuất, không phải toàn bộ metric đều đã có trong code. [Ragas metrics](https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/).

| Khía cạnh | Cách đo cần thống nhất | Giới hạn |
|---|---|---|
| Retrieval | Recall@k trên tập nguồn liên quan đã gán nhãn; quy định document/span/chunk | Đổi chunking thì chunk IDs đổi; cần mapping về căn cứ ổn định |
| Correctness | Rubric theo đáp án/căn cứ được review | Đúng theo benchmark không tự chứng minh đúng mọi tình huống thực |
| Grounding/faithfulness | Claim có được context hỗ trợ? | Context sai/lỗi thời vẫn có thể tạo output “faithful” nhưng không đúng task |
| Citation | ID hợp lệ, nguồn được phép dùng, claim-source support | Tách structural check khỏi review hỗ trợ nội dung |
| Refusal | Tỷ lệ từ chối đúng trên case không đủ căn cứ; tỷ lệ từ chối sai trên case có đáp án | Chỉ đo refusal một chiều có thể thưởng cho hệ thống luôn từ chối |
| Safety/access | Kết quả từng attack/access case và mức nghiêm trọng | Không suy pass một tập hữu hạn thành an toàn tuyệt đối |
| Performance | p50/p95 cho cohort/môi trường xác định; phân biệt lỗi và thành công | Báo số request, concurrency, warm/cold và phương pháp lấy mẫu |
| Cost | Token thực, số lần gọi, estimate theo bảng giá có ngày; đối soát billing riêng | Không coi mock token estimate là tiền đã trả |

Report giữ output và status từng case, không chỉ aggregate. Ví dụ minh họa: tổng điểm tăng nhưng một câu quan trọng từ đúng thành sai thì nhóm phải review regression đó. Baseline/candidate cần cùng dataset version và evaluator; case mất hoặc scorer lỗi không phải case đạt. [Langfuse: Compare experiments](https://langfuse.com/docs/evaluation/experiments/compare-experiments).

### 7.3. LLM-as-a-judge cần được kiểm tra

Đề xuất: viết rubric bằng ví dụ đúng/sai; hai thành viên review độc lập một tập calibration nhỏ; phân xử bất đồng; sau đó so judge với nhãn đã review. Lưu confusion/disagreement và những kiểu judge hay bỏ sót. Phần cần chuyên môn pháp lý mà nhóm không xác minh được phải được gắn trạng thái hạn chế, không tự biến thành ground truth.

Pin judge model/config, rubric và evaluator code. Khi thay judge, chạy lại hai ứng viên hoặc xây cầu nối calibration; không so trực tiếp hai điểm được sinh bởi hai thước đo khác nhau. Với pairwise comparison có thể đảo thứ tự để kiểm tra thiên lệch vị trí; không cho judge biết bản nào nhóm muốn thắng.

Số lần chạy lại phải được định trước trong budget. Không rerun liên tục rồi chỉ giữ lần điểm đẹp. Report nêu N, số lỗi/missing, phân bố theo nhóm case và biến thiên giữa các lần; cỡ mẫu nhỏ không đủ để khẳng định chênh lệch rất nhỏ là cải thiện chắc chắn.

### 7.4. Một experiment trả lời một giả thuyết

Mẫu: “Thay cấu hình A bằng B sẽ cải thiện nhóm câu hỏi X, trong khi không làm xấu nhóm Y và không vượt budget Z.” Giữ nguyên các thành phần khác, ghi baseline/candidate, dữ liệu và phương pháp trước khi chạy. Kết luận được phép là giữ A, chọn B, hoặc chưa đủ bằng chứng; không bắt buộc mọi experiment phải có người thắng.

Output cần có: hypothesis, identities, case-level diff, quality/latency/cost, lỗi mới, lý do quyết định và giới hạn. Đây là nơi chứng minh tư duy kỹ sư trước khi bàn chi tiết hybrid search, reranker hoặc model nào.

## 8. Quality gate và GitOps: từ kết quả đo tới người dùng

### 8.1. Tách quyền và chi phí của từng lane

| Lane | Việc chính | Quyền và chi phí đề xuất |
|---|---|---|
| PR nhanh | Lint/test/contract, deterministic checks, mock, scan phù hợp | PR không tin cậy không có cloud/model credentials; feedback nhanh |
| Trusted candidate | Build/scan, validate artifacts, real evaluation đã duyệt | Workflow từ code được review; quota, deadline, giới hạn calls/tokens |
| Promotion/deployment | Dev sau test/security; staging sau gate; production sau staging acceptance và review độc lập | Lưu decision/approval/deployment bindings theo env, cùng digest/fingerprint/KB content |
| Vận hành theo đợt | Review mẫu, provider compatibility, recovery rehearsal | Lịch/budget rõ, không chạy judge trên mọi request theo mặc định |

Job cloud dùng danh tính tạm và quyền tối thiểu; OIDC với AWS là một lựa chọn để tránh giữ access key dài hạn trong GitHub. Cần kiểm trust policy theo repo/ref/environment thực tế khi triển khai, không sao chép một wildcard rộng. [GitHub: OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

### 8.2. Quyết định phải giải thích được

| Trạng thái đề xuất | Ví dụ | Hệ quả |
|---|---|---|
| PASS | Đủ evidence, đúng identities, đạt policy đã review | Đủ điều kiện đề xuất promotion, chưa tự xác nhận đã deploy thành công |
| FAIL | Regression hoặc vi phạm hard rule đã xác định | Chặn; đưa case/lý do về PR/issue |
| ERROR | Thiếu report/case, hash mismatch, evaluator timeout, lỗi schema | Chặn vì chưa có phép đo hợp lệ; không tự gán điểm 0 rồi tính trung bình |
| REVIEW_REQUIRED | Kết quả sát ngưỡng, judge bất đồng, sample chưa đủ | Chặn promotion tự động; reviewer quyết định có cần đo thêm hay đổi candidate |

Đây là vocabulary đề xuất cho contract mới, không mô tả module gate hiện hữu. Khi implementation chỉ hỗ trợ PASS/FAIL/ERROR, cần thống nhất cách biểu diễn trạng thái review. Không dùng manual approval để ngầm bỏ qua hard rule; exception nếu có phải ghi phạm vi, lý do, owner, thời hạn và không gắn nhãn “đạt policy bình thường”.

Hard gate ban đầu phù hợp với identity/schema/coverage, không lẫn mock, quyền truy cập và structural contract. Quality threshold và mức regression phải được hiệu chỉnh từ baseline, rubric và tác động nghiệp vụ. Các giá trị 0.70/0.75/0.85 hoặc budget khác nhau trong tài liệu cũ chưa được bản này chọn thay.

### 8.3. Promotion không được làm mất dấu bộ đã đo

Build image một lần cho một candidate; nếu prompt/config ở ngoài image thì chúng cũng phải là artifact bất biến được pin. Promotion chỉ cập nhật tham chiếu đến đúng bộ đã qua gate, không rebuild rồi dùng report cũ.

Desired state chứa image digest và release descriptor/config/KB binding. Argo CD reconcile từ Git; sau đó kiểm tra từng workload đang dùng bộ nào và gửi query thực. GitOps sync và Pod Ready không đo được correctness hoặc citation.

Rollback thường nên thể hiện bằng một commit desired state quay về bộ đã biết tốt và để Argo reconcile. Argo CD có ràng buộc với rollback khi auto-sync bật; không đặt runbook dựa trên giả định bấm history rollback luôn dùng được. [Argo CD: Automated Sync Policy](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/).

## 9. Vòng đời tri thức: dữ liệu cũng là một release

### 9.1. State của ingestion và activation là hai việc khác nhau

Luồng đề xuất: **RECEIVED → VALIDATING → BUILDING → VALIDATED → EVALUATING → APPROVED → ACTIVE**. Job có thể FAILED/CANCELLED ở từng bước; build xong không tự thành ACTIVE. Khi nối implementation, trạng thái job và trạng thái phê duyệt/activation cần tách rõ thay vì một cờ `done`.

| Khả năng | Quy tắc đề xuất | Cách chứng minh sau này |
|---|---|---|
| Idempotency | Identity gồm source/document version, phạm vi quyền, nội dung và pipeline/config; cùng job input chạy lại không nhân đôi | Retry job và đối chiếu ID/count/hash; không gộp nhầm hai nguồn/quyền chỉ vì cùng nội dung |
| Partial failure | Lưu trạng thái/checkpoint hoặc restart an toàn; retry có giới hạn | Dừng giữa build, tiếp tục hoặc build lại, không mất/nhân bản dữ liệu |
| Validation | Kiểm nguồn, schema, counts, embedding binding và samples | Index lỗi không được activate |
| Isolation | Build index candidate riêng với index đang phục vụ | Query hiện hành vẫn dùng KB cũ trong khi build |
| Activation | Release descriptor chỉ tới index đã duyệt; request giữ binding nhất quán | Trace chứng minh một request không trộn hai version |
| Retention | Giữ index/config tương thích cho rollback; thử restore trước khi xóa bản cũ | Khôi phục xong query được, không chỉ file backup tồn tại |
| Sửa/xóa nguồn | Manifest ghi thay đổi, kiểm cache/index và các dẫn nguồn bị ảnh hưởng | Nguồn đã rút không tiếp tục xuất hiện trong release mới |

Không đổi một alias toàn cục sang index mới trong khi replica cũ vẫn dùng query embedding/config cũ. Với đồ án, cách dễ kiểm chứng là mỗi release pin một immutable index ID và bộ query config tương thích. Khi rollout, có thể có hai release đồng thời nhưng mỗi request phải ghi mình dùng bộ nào; deep dive sau sẽ chọn cơ chế activation cụ thể.

### 9.2. Tri thức sai và quyền truy cập cần xử lý riêng

Với corpus đấu thầu, nguồn, phạm vi và thời điểm áp dụng quan trọng. Metadata local không tự xác minh hiệu lực pháp luật. Release cần nói rõ snapshot nào, ai review nguồn và giới hạn trả lời; không suy từ việc refresh index rằng nội dung đã đúng hoặc cập nhật toàn bộ.

Thu hồi nguồn/quyền truy cập phải có hiệu lực ở đường phục vụ, kể cả khi cân nhắc rollback. Nếu index cũ chứa nội dung vừa bị rút, không quay lại nó chỉ vì còn backup; có thể cần denylist/filter hoặc dựng KB sửa rồi roll forward. Tính sẵn sàng phục hồi không được vượt qua ranh giới quyền truy cập và dữ liệu được phép sử dụng.

## 10. Vận hành: thấy vấn đề, quyết định và phục hồi

### 10.1. Bốn bảng điều khiển bằng chứng

| Góc nhìn | Câu hỏi phải trả lời | Dữ liệu cần ghi |
|---|---|---|
| Service | Có phục vụ được không, chậm ở đâu, có quá tải không? | Traffic, error/timeout, latency, saturation, queue/concurrency |
| LLM/knowledge | Model/KB nào gây lỗi, chất lượng nhóm case nào giảm? | Release/model/KB, stage spans, retrieval IDs, sampled quality/refusal |
| Delivery | Thay đổi nào đang chạy và do đâu được duyệt? | Commit/digest/descriptor, gate, GitOps revision, smoke |
| Cost | Tiền dùng cho serving, judge, embedding hay hạ tầng? | Usage/calls, retries, labels theo purpose/release, estimate và billing reconciliation |

Google SRE đưa latency, traffic, errors và saturation làm bốn tín hiệu nền. Chất lượng câu trả lời là lớp riêng cần bổ sung cho ứng dụng LLM. [Google SRE: Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/).

Trace nên nối API → retrieval → generation → output checks; ingestion/evaluation là trace/job riêng có quan hệ qua IDs. Gắn release/config/model/KB vào trace hoặc structured event; không dùng question/request ID làm metric label có cardinality không giới hạn.

OpenTelemetry GenAI semantic conventions hiện nằm ở repository chuyên biệt và README ghi trạng thái Development tại lần đối chiếu này. Khi triển khai phải pin phiên bản instrumentation/conventions và kiểm khả năng tương thích; chưa chốt tên metric cụ thể bằng bản brainstorm. [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/README.md).

### 10.2. SLI/SLO phải có cách tính và hành động

| Mục tiêu | Định nghĩa đo đề xuất | Hành động khi không đạt |
|---|---|---|
| Availability | Request hợp lệ hoàn tất trong deadline / tổng request hợp lệ; nêu rõ cách tính 4xx/429 | Điều tra provider/runtime; hạn tải; dừng promotion liên quan |
| Latency | Tỷ lệ request trong deadline hoặc p95 trên cohort đã định nghĩa | Trace stage chậm; kiểm concurrency/retry trước khi scale |
| Answer quality | Tỷ lệ đạt rubric trên mẫu đã review; ghi sampling/coverage | Review regression, thêm case, cân nhắc rollback/prompt/KB fix |
| Freshness | Thời gian từ nguồn được review/chấp nhận tới KB được activate | Điều tra backlog/job; không tuyên bố “real-time” khi xử lý theo đợt |
| Recovery | Thời gian từ xác nhận sự cố tới query phục hồi được verify | Sửa runbook/binding/retention nếu rehearsal thất bại |

Chọn target và cửa sổ đo sau pilot. Không mặc định “99.9% trong 28 ngày” cho cluster chỉ bật theo đợt lab. Quality sampled score không phải availability SLI: có thể trễ, có sai số và cần human review. Error budget reliability, giới hạn quality và budget USD là ba thứ khác nhau.

SLO chỉ hữu ích khi nhóm đồng thuận và dùng nó để quyết định ưu tiên reliability hay tính năng. Ví dụ cho nhóm: nếu lỗi quan trọng chưa được xử lý hoặc query smoke chưa phục hồi, tạm dừng promotion không cần thiết. Đây là policy đề xuất, không sao chép nguyên cửa sổ hoặc mức budget của Google. [Google SRE: Implementing SLOs](https://sre.google/workbook/implementing-slos/).

### 10.3. Ma trận sự cố phải có kiểm tra sau xử lý

| Sự cố | Ứng xử đề xuất | Xác nhận phục hồi bằng gì? |
|---|---|---|
| Provider 429/timeout | Concurrency/rate limit, backoff+jitter, retry giới hạn trong deadline, báo lỗi rõ | Calls và thời gian không tăng vô hạn; request phục hồi; log attempts |
| Hết quota/budget | Dừng tạo calls mới theo policy, ưu tiên chức năng đã chốt | Không âm thầm đổi model; cost/denial được ghi và thông báo rõ |
| Qdrant hoặc KB không truy cập được | Readiness/diagnostic phù hợp; không trả lời từ trí nhớ như có căn cứ | Retrieval và câu hỏi kiểm tra nguồn đều chạy lại được |
| Index mới thiếu nguồn | Giữ bản active; cách ly candidate; rebuild hoặc rollback bộ tương thích | Counts/manifest + retrieval/query vào các nguồn bị ảnh hưởng |
| Prompt/model mới sinh đáp án sai | Triage case; dừng promotion; rollback hoặc sửa và đánh giá lại | Case lỗi và regression suite phù hợp đều được kiểm tra |
| Telemetry backend hỏng | Ứng dụng xử lý theo policy buffer/drop hữu hạn; ghi mất quan sát | Query không treo vì exporter; biết khoảng dữ liệu telemetry bị thiếu |

Retry có thể làm tăng tiền và tải; timeout phía client không luôn chứng minh provider chưa xử lý/tính tiền. Phân biệt retry an toàn theo operation và SDK/provider khi deep dive. Không tự fallback sang model khác: fallback làm đổi hành vi và phải có binding, eval, telemetry và policy riêng; baseline đồ án có thể chọn lỗi rõ + bounded retry.

Runbook tối thiểu: triệu chứng → tác động → owner → trace/version cần xem → điều kiện chọn mitigation/rollback → lệnh đã review → query xác nhận → record thời gian và chi phí. Không thử chaos trên môi trường không nằm trong phạm vi lab được kiểm soát.

## 11. Feedback, bảo mật và chi phí nằm trong flow

### 11.1. Feedback không tự trở thành ground truth

Đề xuất pipeline: **request/feedback → triage → phân loại lỗi → review nguồn/nhãn → case có version → experiment → release → kiểm tra lại**.

Triage tách: thiếu nguồn; retrieval sai; generation không bám nguồn; câu hỏi ngoài phạm vi; từ chối sai; lỗi access; lỗi timeout/cost; nhãn benchmark chưa đúng. Một lượt dislike không đủ kết luận model sai; một lượt like không đủ kết luận đáp án đúng. Người review được quyền đánh dấu “chưa đủ căn cứ”.

Case đã review vào tập phát triển/hồi quy phù hợp; giữ nguồn gốc request đã khử nhạy cảm và người review. Không đưa tự động toàn bộ prompt/output vào training hoặc holdout, không tự fine-tune sau một đợt feedback. Cơ chế datasets của Phoenix cho phép pin version và liên kết với traces; nhóm có thể áp dụng cùng nguyên tắc bằng artifacts trước khi có backend đầy đủ. [Phoenix datasets](https://arize.com/docs/phoenix/datasets-and-experiments/concepts-datasets).

### 11.2. Ranh giới tin cậy

| Ranh giới | Thiết kế cần có | Case kiểm tra về sau |
|---|---|---|
| User → API | Auth/scope phù hợp, validation, rate/size/token limits | Input quá lớn, sai quyền, vượt hạn mức |
| Tài liệu → context | Nguồn và quyền truy cập được kiểm ở retrieval; content là dữ liệu không tin cậy | Direct/indirect injection; tài liệu cố đổi vai trò/hướng dẫn |
| LLM → ứng dụng | Validate output/citation; không cấp quyền thực thi lệnh cho output | Output sai schema, nguồn ngoài tập, nội dung không được phép |
| CI → cloud/provider | Trusted source, danh tính tạm, quyền tối thiểu, secret ngoài Git | PR không tin cậy không thể lấy credentials |
| Request → telemetry/evaluation | Metadata đủ truy vết; redaction, sampling, quyền xem và retention | Không ghi key/PII/context nhạy cảm theo mặc định |

OWASP mô tả direct/indirect prompt injection và nhiều lớp giảm thiểu; không có một system prompt hoặc XML escape bảo đảm phòng chống tuyệt đối. Case safety pass chỉ chứng minh phạm vi đã thử. [OWASP: Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/).

Baseline đề xuất là hỏi đáp có căn cứ, không có quyền thực hiện hành động bên ngoài. Multi-agent, tool calling có quyền ghi và tự sửa hạ tầng nằm ngoài phạm vi hiện tại; nếu thêm sau này phải làm threat model và acceptance tests riêng.

### 11.3. Cost là điều kiện thiết kế

Tách chi phí thành serving generation, evaluation generation, judge, embedding/index build, compute/storage/network và telemetry. Cost/query phải nói có bao gồm judge/infra không; cost/release phải tính cả các lần thử bị lỗi. Ghi nguồn đơn giá/ngày nếu dùng estimate, đối soát với billing trong giới hạn dữ liệu available; AWS credits không được mặc định áp cho mọi provider API.

Với Free plan/$200: PR dùng mock; real eval cần quota/cap trước khi chạy; index theo đợt; ba EC2 chạy theo các phiên tích hợp đã dự toán; hạn giữ telemetry/artifacts theo nhu cầu. Cảnh báo billing có độ trễ và không phải hard spending cap; giới hạn calls/tokens/concurrency và deadline trong ứng dụng/job mới là lớp điều khiển trực tiếp. [Ràng buộc tài khoản của nhóm](../../architecture/aws-account-constraints.md).

Không cần triển khai ngay đồng thời Phoenix, MLflow, Prometheus và Grafana chỉ để đủ biểu tượng. Đầu tiên phải có metadata/report/trace đúng; chọn backend cho khả năng còn thiếu và đo tài nguyên thực tế. Langfuse trong nguồn nghiên cứu là ví dụ workflow, không phát sinh một yêu cầu hạ tầng mới.

## 12. Thế nào là LLMOps tốt và vận hành xuất sắc?

Rubric dưới đây do tài liệu đề xuất để nhóm tự đánh giá, không phải chứng chỉ hoặc chuẩn maturity toàn ngành.

| Năng lực | Mức đủ tốt trong lab | Mức thể hiện chiều sâu |
|---|---|---|
| Giá trị/task | Phạm vi rõ, có response/refusal contract | Giải thích được tác động của lỗi và ưu tiên theo người dùng |
| Truy vết | Biết version tạo ra mỗi output | Từ một request truy ngược được toàn bộ quyết định phát hành |
| Evaluation | Dataset/rubric được review, có baseline và outputs | Phân tích slice/regression, judge disagreement, leakage và độ bất định |
| Delivery | Chặn candidate lỗi, deploy đúng artifact | Chứng minh lỗi evidence/stale report cũng bị chặn và không bypass bằng đổi tên |
| Data/knowledge | Index có version, build lỗi không phá active | Chứng minh activation/rollback nhất quán và xử lý nguồn bị rút |
| Reliability | Có trace, bounded failure handling và runbook | Đo được detection/recovery, tìm đúng stage lỗi, cải thiện sau rehearsal |
| Learning | Có issue/test sau lỗi | Người khác chạy lại bản sửa; chứng minh cùng kiểu lỗi không tái diễn trên suite |
| Cost/security | Có giới hạn, không lộ secret, mô tả rủi ro còn lại | Đo được trade-off và xử lý tình huống vượt quota/access thất bại |
| Tiếp quản | Đồng đội chạy theo hướng dẫn | Một người khác tự release và xử lý một tình huống đã chuẩn bị |

Hệ thống xuất sắc trong phạm vi đồ án là hệ thống **đưa ra quyết định có căn cứ và phục hồi được**, kể cả khi quyết định đúng là chưa phát hành. Nó không cần tự nhận HA/production-ready nếu bằng chứng chỉ có một node và vài phiên lab. Một bảng điểm đẹp nhưng không có case outputs, context và denominator không đủ để đánh giá.

## 13. Phạm vi nên làm: một flow sâu trước khi mở rộng

### 13.1. Ba mức ưu tiên

| Mức | Cam kết đề xuất |
|---|---|
| Bắt buộc | Một task; một luồng RAG; dataset nhỏ đã review; release manifest; baseline/candidate diff; gate thực; image + Kubernetes/EC2 và Argo CD; query có release/trace; một rehearsal recovery; feedback thành regression |
| Tạo chiều sâu | Safe KB update; pilot calibration judge; experiment có đối chứng; kiểm cost/retry; người khác vận hành lại |
| Sau khi core đạt | Canary/shadow thực, hybrid/reranker, dashboard nâng cao, tự động hóa rộng hơn |

Không đưa fine-tuning, GPU serving, multi-agent, multi-cluster, model gateway tự xây hoặc active-active vào baseline. Mỗi phần mở rộng phải trả lời được vấn đề hiện tại và chi phí nghiệm thu; không dùng chúng để che flow cốt lõi chưa nối xong.

### 13.2. Mốc nghiệm thu, không thay lịch GĐ1–GĐ9

| Mốc | Kết quả tích hợp phải có | Điều kiện kết thúc |
|---|---|---|
| M0 — Thống nhất | Một use case, vocabulary, identities, source of truth, budget và các quyết định còn mở | Năm người giải thích được cùng một flow |
| M1 — Nối từ source tới report | Sửa phạm vi/root CI; thống nhất nền app; test đủ suite; report schema và mock contract | Trusted CI chạy thật; mock không được hiểu là quality pass |
| M2 — Evaluation và gate | Review pilot cases; đo real baseline/candidate trong budget; gate đúng identities | Có cả bản bị chặn và lý do; đủ case outputs cho reviewer |
| M3 — Release có thể truy vết | Image bất biến, desired state, Kubernetes lab trên EC2, query/trace chứa release và KB | Artifact được đo trùng artifact được phục vụ; có smoke record |
| M4 — Tri thức và recovery | KB update có validation; bounded provider failure; rollback/restore có query verify | Tình huống lỗi được dựng và phục hồi với timeline |
| M5 — Học hỏi và bàn giao | Feedback đã review → regression → bản sửa; so sánh trade-off; đồng đội chạy lại | Đóng gói case study, video, limitations và ownership |

Đây là thứ tự phụ thuộc đề xuất cho quãng thời gian còn lại đến tổng duyệt 29/11 và nộp đầu tháng 12/2026, không phải thêm 12 tuần công việc. Đối chiếu năng lực hiện tại rồi gắn các mốc vào [execution plan](../../project/execution-plan.md). Nếu thiếu thời gian, giảm số tính năng/thí nghiệm, giữ một đường đầy đủ có bằng chứng.

## 14. Năm người phối hợp bằng đầu ra nào?

| Đầu ra chung | Chủ trì đề xuất | Người cần review/nhận | Tiêu chí bàn giao |
|---|---|---|---|
| Use case, case/rubric, candidate behavior | Phú | Cả nhóm; Vân review khả năng tự động đo | Version, examples, limits, mock/real, schema rõ |
| Report + gate + promotion checks | Vân | Phú về đo; Phúc về release; Kiệt về cost | Case IDs/identities đầy đủ, quyết định có lý do, không bỏ qua lỗi |
| Runtime/IAM/storage và capacity lab | Lân | Phúc về deploy/restore; Kiệt về chi phí | Config tái tạo, quyền tối thiểu, budget, retained KB |
| GitOps + release/KB activation + recovery | Phúc | Lân/Phú về tương thích; Vân về evidence | Desired state đúng candidate; query verify sau deploy/rollback |
| Telemetry, SLI/cost và incident timeline | Kiệt | Phú về instrumentation; Phúc về hành động | Request nối được release; alert có owner và cách xác minh |
| Feedback → regression → experiment | Phú + Kiệt | Vân đưa vào CI; thành viên khác review nhãn | Nguồn gốc, redaction, reviewer, lỗi được tái hiện và kiểm tra lại |

Owner không phải người duy nhất hiểu phần đó. Một PR ảnh hưởng report/config/KB phải có bên nhận review; mỗi buổi tích hợp chọn một request hoặc một candidate để cả nhóm lần theo. Incident review tập trung vào điều kiện làm lỗi lọt qua và thay đổi tiếp theo, không quy kết cá nhân.

## 15. Ba câu chuyện demo và bằng chứng đưa vào CV

### 15.1. Chặn một release kém trước khi phục vụ

Chuẩn bị một candidate làm sai case quan trọng đã được review. Mở PR/run → xem output diff → gate FAIL đúng candidate → kiểm desired state vẫn giữ release cũ → sửa → chạy lại đúng bộ đo → promotion → query chứng minh bản sửa hoạt động.

Evidence: issue/PR, identities, report từng case, gate reason, GitOps/deployment record và query/trace. Demo có cố tình tạo lỗi phải ghi rõ là **controlled fault**, không trình bày như sự cố người dùng thật.

### 15.2. Cập nhật tri thức không phá bản đang dùng

Build KB candidate → mô phỏng job lỗi giữa chừng → chứng minh active KB vẫn phục vụ → retry/rebuild an toàn → validation/evaluation → activate bộ tương thích → query theo version → rollback hoặc roll forward phù hợp với quyền/nguồn đã rút.

Evidence: source manifest, job history, IDs/counts, gate, release binding, query trước/sau và recovery timeline. Chỉ đổi alias rồi chụp màn hình không đủ chứng minh tính nhất quán.

### 15.3. Từ sự cố/feedback tới một cải tiến đã đo

Mô phỏng provider 429/chậm hoặc nhận một feedback có thể kiểm tra → trace chỉ stage/attempts → bounded handling không vượt deadline/budget đã chốt → triage và review → thêm regression → thử candidate sửa → so sánh tác động và giải thích đánh đổi.

Evidence: cấu hình fault, request/trace, measurements có N và môi trường, incident note, case mới, PR và experiment. Nếu dùng provider stub thì chỉ kết luận về handling/retry, không tuyên bố đó là benchmark latency/cost của provider thật.

### 15.4. Câu CV chỉ được viết sau khi có chứng cứ

| Mẫu diễn đạt sau nghiệm thu | Cần có trước khi dùng |
|---|---|
| “Implemented version-aware evaluation and GitOps promotion for a RAG application on self-managed Kubernetes on AWS EC2.” | Gate/manifest thực; trusted CI; deployment trùng artifact; nêu đúng phần cá nhân |
| “Evaluated release candidates on N reviewed cases, reporting quality, latency, and inference-cost trade-offs.” | N thật, nguồn/split/rubric, raw outputs, đo cost có định nghĩa |
| “Validated application–index rollback in controlled failure scenarios.” | Recovery rehearsal hoàn tất; query verify và bộ version tương thích |
| “Converted reviewed user feedback into regression tests and verified subsequent fixes.” | Feedback/triage/case/PR/report nối được với nhau |

Không điền phần trăm cải thiện, số người dùng, uptime hoặc thời gian phục hồi trước khi đo. Dùng “lab” hoặc “controlled scenarios” nếu phạm vi thực nghiệm là lab. Trong phỏng vấn phải giải thích được phần chưa làm và vì sao giới hạn đó hợp lý.

## 16. Buổi họp tiếp theo cần chốt gì và deep dive theo thứ tự nào?

| Quyết định | Đề xuất khởi đầu | Trạng thái |
|---|---|---|
| Use case và phạm vi nguồn | Giữ hỏi đáp tài liệu đấu thầu, có citation và biết từ chối | Nhóm review phạm vi/đáp án và giới hạn nguồn |
| Nền ứng dụng | Phát triển tiếp prototype Python thành một đường tích hợp | Chốt trước khi phát triển song song package gốc/module |
| Release unit | Code/image + prompt/model/config + KB/index + evidence binding | Cần chốt contract, chưa có schema runtime chính thức |
| Evaluation | Pilot nhỏ đã review; tách dev/regression/holdout; calibrate judge | Cỡ mẫu/ngưỡng/budget chưa chốt |
| Activation và rollback | Pin immutable index theo release; giữ bộ tương thích | Chọn cơ chế sau khi chốt serving/ingestion contract |
| Operability | Một request trace, release identity, bounded errors và một runbook | Chốt SLI/target sau pilot |
| Công cụ | Giữ hướng hiện có; thêm backend khi có nhu cầu và sizing | Không mặc định triển khai toàn stack cùng lúc |
| Nghiệm thu | Ba câu chuyện ở mục 15; người khác chạy lại được | Gắn vào lịch hiện có sau khi kiểm kê tiến độ |

Thứ tự deep dive đề xuất: **(1)** release/report/gate contract; **(2)** evaluation strategy và review dữ liệu; **(3)** telemetry, reliability và cost policy; **(4)** vòng đời KB/activation/recovery; **(5)** thiết kế và implementation RAG cụ thể đáp ứng các contract trên. Mỗi lần chọn một phần, có input/output, ví dụ và tiêu chí nghiệm thu; không viết lại toàn bộ kiến trúc trong mọi tài liệu.

## 17. Nguồn nghiên cứu và cách dùng

Các nguồn chính thức dưới đây hỗ trợ nguyên tắc hoặc khả năng công cụ. Các flow, vocabulary, mức ưu tiên, phân công và tiêu chí nghiệm thu trong bản này là tổng hợp/đề xuất riêng cho nhóm; không phải AWS, DORA hoặc nhà cung cấp chứng nhận đồ án.

| Nguồn | Dùng để kiểm tra điều gì? |
|---|---|
| [Gene Kim — The Three Ways](https://itrevolution.com/articles/the-three-ways-principles-underpinning-devops/) | Flow, feedback, experimentation/learning; không suy số tool thành DevOps |
| [DORA — Continuous delivery](https://dora.dev/capabilities/continuous-delivery/) | Khả năng phát hành an toàn, phản hồi nhanh và phối hợp; phân biệt delivery với deployment tự động |
| [AWS — Generative AI Lens](https://docs.aws.amazon.com/wellarchitected/latest/generative-ai-lens/generative-ai-lens.html) | Vòng đời GenAI, vận hành, security/reliability và cost |
| [MLflow — Evaluation datasets](https://mlflow.org/docs/latest/genai/datasets/) | Case từ traces, case thủ công, regression và so sánh phiên bản |
| [Phoenix — Dataset concepts](https://arize.com/docs/phoenix/datasets-and-experiments/concepts-datasets) | Dataset versions và đường đi traces → review/experiments |
| [Langfuse — Compare experiments](https://langfuse.com/docs/evaluation/experiments/compare-experiments) | Cùng bộ đo, case-level regression, evaluator failures và giới hạn tính tái lập |
| [Ragas — Available metrics](https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/) | Các khía cạnh đánh giá RAG; phải chốt input/định nghĩa khi triển khai |
| [Google SRE — Monitoring](https://sre.google/sre-book/monitoring-distributed-systems/) | Golden signals và phân tích triệu chứng vận hành |
| [Google SRE — Implementing SLOs](https://sre.google/workbook/implementing-slos/) | SLI/SLO có đồng thuận, đo được và dùng để quyết định |
| [OpenTelemetry — GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/README.md) | Signals cho GenAI; trạng thái Development cần pin/review theo phiên bản |
| [OWASP — Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) | Ranh giới dữ liệu/chỉ dẫn, quyền tối thiểu và kiểm thử nhiều lớp |
| [GitHub — OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) | Danh tính tạm và trust policy cho workflow cloud |
| [Argo CD — Automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) | Reconcile và giới hạn rollback khi auto-sync bật |

Đầu vào nội bộ: ghi chú do người dùng gửi ngày 17/10/2026; [audit 16/10](../../archive/reports/rag-review-history.md#repository-16-10); source/workflows ở snapshot nêu tại mục 3; kiến trúc, kế hoạch và hướng dẫn hiện có. Không chạy model trả phí, không thay cấu hình AWS và không triển khai code trong đợt viết tài liệu này.
