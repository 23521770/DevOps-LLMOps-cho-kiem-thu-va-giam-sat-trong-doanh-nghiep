# High-level architecture: vòng vận hành LLMOps

**Bổ sung ba môi trường 20/10:** xem [sơ đồ topology và flow chi tiết](environments.md). Candidate dev tích hợp nội bộ được smoke trước evaluation; gate kiểm soát promotion staging/production. Sơ đồ tổng quát bên dưới gom ba môi trường thành một khối runtime; không thể hiện ba cluster hoặc ba lần build.

**Foundation, cập nhật 23/10:** Terraform quản lý AWS, [Ansible từ WSL](../engineering/infrastucture/ansible-bootstrap.md) cấu hình Ubuntu/bootstrap cluster, Argo CD nhận workload sau handoff. Các hình dưới giữ mức flow LLMOps; sơ đồ chi tiết Terraform → Ansible → Argo nằm trong tài liệu Ansible. Phạm vi automation và kết quả local/remote theo [checklist](../evidence/README.md); chưa có cluster được nghiệm thu.

**Nhóm:** 5 — NT548.R11. **Ngày cập nhật tài liệu:** 21/10/2026; hình flow LLMOps giữ bản 20/10.\
**Trạng thái:** kiến trúc đích đề xuất; không phải sơ đồ xác nhận hạ tầng đã chạy.\
**Phạm vi:** quản lý thay đổi, evaluation, quality gate, GitOps, vận hành và học từ phản hồi. RAG được giữ là một khối ứng dụng; Phú quyết định implementation, model/provider sau.

## 1. Các bản sơ đồ

| File | Dùng khi nào? |
|---|---|
| [Excalidraw chỉnh sửa được](diagrams/llmops-high-level.excalidraw) | Mở trong Excalidraw để sửa khối, nhãn, mũi tên và bố cục |
| [Mermaid source](diagrams/llmops-high-level.mmd) | Xem/sửa logic dưới dạng text hoặc mở bằng Mermaid editor |
| [PNG](diagrams/llmops-high-level.png) | Xem nhanh trên GitHub hoặc chèn vào tài liệu/slides |
| [SVG](diagrams/llmops-high-level.svg) | Phóng lớn hoặc xuất hình vector |

Hai bản thể hiện cùng 13 khối và 15 quan hệ logic. Excalidraw dùng bố cục ba hàng; Mermaid nhóm thành bốn miền trách nhiệm. Hai dải ghi chú dưới bản Excalidraw mô tả nền tảng và traceability dùng chung; chúng không phải hai bước gọi đồng bộ trong flow.

![High-level architecture LLMOps của nhóm 5](diagrams/llmops-high-level.png)

## 2. Mermaid

```mermaid
%%{init: {"theme":"base","flowchart":{"htmlLabels":true,"wrappingWidth":460,"nodeSpacing":35,"rankSpacing":55},"themeVariables":{"fontFamily":"Arial, sans-serif","fontSize":"20px"}}}%%
%% High-level target architecture. RAG internals and provider are intentionally abstract.
%% Shared foundation: Terraform, IAM/OIDC, storage/backup and lab budget.
%% All stages retain versioned release/evaluation/deployment/request evidence.
flowchart TB
    subgraph CHANGE["01 · THAY ĐỔI VÀ PHIÊN BẢN"]
        direction TB
        GIT["GIT / GITHUB<br/>Code · prompt/config · KB manifest<br/>Issue · PR · review"]
        CI["CI / BUILD<br/>GitHub Actions · test · security<br/>Docker: build một lần"]
        CAND["CANDIDATE BẤT BIẾN<br/>ECR digest · descriptor · dev smoke nội bộ<br/>Prompt/config · model · KB/index version"]
        GIT --> CI --> CAND
    end

    subgraph CONTROL["02 · EVALUATION VÀ RELEASE CONTROL"]
        direction TB
        ASSETS["BỘ ĐO CÓ VERSION<br/>Dataset đã review · baseline<br/>Evaluator/judge · rubric · policy"]
        EVAL["CONTINUOUS EVALUATION<br/>Evaluator / Ragas: Phú chốt<br/>Quality · latency · cost · case outputs"]
        GATE{"QUALITY GATE<br/>Identity · evidence · policy<br/>PASS / FAIL / ERROR"}
        EXP["EXPERIMENT TRACKING<br/>MLflow: so sánh các cấu hình<br/>Params · metrics · report references"]
        HOLD["FAIL / ERROR: KHÔNG PROMOTION<br/>Giữ staging và production<br/>Trả lý do và case lỗi về issue"]
        ASSETS --> EVAL --> GATE
        EVAL -. "Run metadata / kết quả" .-> EXP
        GATE -->|FAIL / ERROR| HOLD
    end

    subgraph DELIVERY["03 · TRIỂN KHAI VÀ PHỤC VỤ"]
        direction TB
        DESIRED["PROMOTION QUA GIT<br/>PR staging → PR production được duyệt<br/>Pin đúng image/config/KB đã đạt gate"]
        DEPLOY["GITOPS / AWS EC2 LAB<br/>Một cluster · 3 EC2 · 3 app env<br/>Argo CD · smoke · rollback bộ tương thích"]
        RAG["RAG APPLICATION<br/>API · health · release metadata<br/>Chi tiết / model / provider: Phú quyết định"]
        DESIRED --> DEPLOY --> RAG
    end

    subgraph LEARN["04 · QUAN SÁT VÀ HỌC HỎI"]
        direction TB
        OBS["OBSERVABILITY<br/>Phoenix traces · Prometheus/Grafana/alerts<br/>Quality mẫu · lỗi · latency · usage/cost"]
        REVIEW["HUMAN REVIEW / TRIAGE<br/>Feedback hoặc sự cố → phân loại lỗi<br/>Review nhãn → issue và case hồi quy"]
        OBS --> REVIEW
    end

    CAND -->|Đúng bộ candidate| EVAL
    GATE -->|PASS + phê duyệt| DESIRED
    RAG -. "Traces / metrics / feedback" .-> OBS
    OBS -. "Sự cố: mitigation / recovery" .-> DEPLOY
    REVIEW -. "Issue / giả thuyết tiếp theo" .-> GIT
    REVIEW -. "Case đã review, version mới" .-> ASSETS

    classDef change fill:#e7f5ff,stroke:#1c7ed6,color:#17324d,stroke-width:2px;
    classDef control fill:#fff9db,stroke:#e67700,color:#4d3500,stroke-width:2px;
    classDef gate fill:#ffec99,stroke:#e67700,color:#4d3500,stroke-width:3px;
    classDef release fill:#f3f0ff,stroke:#7950f2,color:#3b236f,stroke-width:2px;
    classDef rag fill:#243b53,stroke:#102a43,color:#ffffff,stroke-width:3px;
    classDef observe fill:#e6fcf5,stroke:#099268,color:#124b3d,stroke-width:2px;
    classDef blocked fill:#fff5f5,stroke:#e03131,color:#7d1d1d,stroke-width:2px;
    class GIT,CI,CAND change;
    class ASSETS,EVAL,EXP control;
    class GATE gate;
    class DESIRED,DEPLOY release;
    class RAG rag;
    class OBS,REVIEW observe;
    class HOLD blocked;
```

## 3. Cách đọc sơ đồ

1. **Thay đổi có version:** Git giữ code/prompt/config và manifests. CI kiểm thử, scan và build candidate; image digest và candidate descriptor xác định bộ chuẩn bị đánh giá. Dev nội bộ nhận candidate qua PR/Argo và smoke trước evaluation, được gom trong ô candidate của sơ đồ.
2. **Đánh giá trước phát hành:** evaluator chạy đúng candidate, dataset/baseline và thước đo đã định danh. Report giữ kết quả từng case; MLflow là hướng tracking để so sánh experiments.
3. **Gate và promotion:** chỉ PASS kèm phê duyệt mới đi tới PR desired state. FAIL/ERROR giữ release staging/production hiện tại và đưa lý do/case lỗi về issue. Image trong ECR/dev chưa đồng nghĩa được phục vụ ở staging/production.
4. **GitOps và runtime:** Argo reconcile staging rồi production sau evidence và PR approval; một cluster/ba EC2, ba app env/data/binding riêng. Smoke/query/version phải được xác minh; khi cần phục hồi phải khớp cả ứng dụng, config và KB/index.
5. **Quan sát và học:** request tạo telemetry có release/trace identity. Feedback/sự cố được triage; con người review nhãn trước khi tạo case hồi quy hoặc dataset version mới. Một vòng tiếp theo bắt đầu từ issue/giả thuyết có căn cứ.

Nét liền biểu diễn chuyển bước hoặc phục vụ. Nét đứt biểu diễn metadata, telemetry hoặc phản hồi. Sơ đồ mô tả quan hệ logic; không yêu cầu mỗi khối là một microservice hoặc mọi đường nối là lời gọi đồng bộ.

## 4. Những ràng buộc cần giữ

| Ràng buộc | Ý nghĩa đối với triển khai |
|---|---|
| RAG là một khối chưa thiết kế sâu trong sơ đồ này | Không chốt chunking, retriever, vector DB, embedding, model/provider hoặc framework thay Phú |
| Evaluation không phải gate | Evaluator tạo evidence; gate kiểm identity, coverage và policy rồi quyết định khả năng promotion |
| Promotion dùng đúng bộ đã đánh giá | Pin image/config/model binding/KB; không rebuild hoặc đổi nội dung ngầm sau gate |
| Phục hồi bộ tương thích | Không rollback riêng image khi KB/config không còn khớp; phải query verify sau xử lý |
| Feedback cần review | Không tự coi like/dislike hoặc output model là ground truth; không tự fine-tune từ feedback |
| Evidence có định danh xuyên suốt | Nối release → candidate/config/KB/model → dataset/evaluator/policy/report → GitOps revision → request/trace |
| Nền tảng dùng chung | Terraform, IAM/OIDC, storage/backup và giới hạn tài nguyên hỗ trợ các miền; không chạy lại mọi thành phần ở mỗi PR |
| Free account plan / $200 theo thông tin người dùng | Công cụ/backend và dịch vụ cloud phải được xác minh quyền, quota và cost; không mặc định bật toàn stack thường trực |

Phoenix, MLflow, Prometheus/Grafana, Ragas và các artifact/backend trong sơ đồ là hướng thiết kế hiện có, chưa phải xác nhận đã tích hợp hoặc đã được nghiệm thu. Model/provider do Phú chốt vẫn phải cung cấp identity/config và tuân thủ giao diện bàn giao của nhóm.

## 5. Người sở hữu các điểm bàn giao

| Phần | Chủ trì / phối hợp |
|---|---|
| CI, image/evidence và gate/promotion checks | Vân; Lân hỗ trợ registry/runtime, Phú cung cấp evaluator contract |
| Candidate behavior, KB manifest, dataset và evaluation | Phú; Vân review khả năng tự động kiểm tra |
| Hạ tầng, quyền và storage | Lân; phối hợp Phúc về GitOps/recovery, Kiệt về tài nguyên/cost |
| Desired state, rollout, smoke và recovery | Phúc; phối hợp Lân/Phú về bộ tương thích |
| Telemetry, cost, feedback và triage | Kiệt; Phú review nhãn/evaluation, Phúc phối hợp incident/recovery |

## 6. Chỉnh sửa và đọc tiếp

- Tải file `.excalidraw` rồi mở trong Excalidraw; các khối, chữ và mũi tên là phần tử native, không phải ảnh chụp của Mermaid.
- Sửa logic ở `.mmd`, cập nhật Mermaid block trong tài liệu này và đối chiếu lại các quan hệ trong Excalidraw. Khi sửa bản Excalidraw, xuất lại PNG/SVG; preview không tự cập nhật từ source.
- Giữ sơ đồ ở mức high level. Chi tiết RAG, schema hợp đồng và hướng dẫn từng công cụ được bổ sung tại tài liệu chuyên môn thay vì nhồi vào một hình.
- [Bản đồ công cụ](toolchain-map.md), [kiến trúc tổng thể](overview.md), [vòng đời LLMOps](../engineering/llmops/llmops-lifecycle.md), [ràng buộc AWS](aws-account-constraints.md).

Sơ đồ được xuất/kiểm tra bằng API của [Excalidraw](https://docs.excalidraw.com/docs/@excalidraw/excalidraw/api/utils/export) và [Mermaid](https://mermaid.js.org/config/setup/mermaid/interfaces/Mermaid.html). Các công cụ vẽ chạy trong thư mục tạm ngoài repo; đợt này không cài tool vào ứng dụng hoặc thay hạ tầng AWS.
