# Làm đồ án DevOps có ý nghĩa: từ một thay đổi đến bằng chứng vận hành

**Thiết kế môi trường cập nhật 20/10:** [dev → staging → production](../architecture/environments.md) là ba app env bắt buộc trên một cluster/ba EC2 đề xuất. Local/CI không thay dev triển khai; production nhận cùng candidate đã được đánh giá và staging acceptance, qua PR review độc lập. Demo/các kịch bản dưới đây đọc cùng acceptance matrix ENV-01–ENV-12.

**Đối tượng:** nhóm 5, NT548.R11; thành viên mới học DevOps và người review đồ án.\
**Ngày nghiên cứu:** 16/10/2026. **Trạng thái:** hướng dẫn và rubric đề xuất, chưa phải kết quả nghiệm thu.\
**Owner đề xuất:** cả nhóm; người điều phối do nhóm thống nhất. Mỗi phần cần người nhận bàn giao review.\
**Bối cảnh:** RAG prototype hiện có; hướng AWS/Kubernetes trên EC2/Argo CD; Free account plan, còn $200 credit theo xác nhận của người dùng.

Tài liệu này trả lời **đồ án cần chứng minh điều gì và cách thể hiện**. Chi tiết triển khai nằm trong [kiến trúc](../architecture/overview.md), [kế hoạch tuần](execution-plan.md) và thiết kế chuyên môn. Hiện trạng có bằng chứng nằm ở [audit 16/10](../archive/reports/rag-review-history.md#repository-16-10); không suy từ các flow bên dưới rằng nhóm đã triển khai xong.

Đọc nhanh: [mục tiêu và triết lý](#1-đồ-án-này-cần-chứng-minh-điều-gì) → [flow phát hành](#4-flow-đầy-đủ-từ-yêu-cầu-tới-cải-thiện) → [ba câu chuyện demo](#5-ba-câu-chuyện-demo-tạo-thành-bằng-chứng-thuyết-phục) → [việc cần làm trước](#9-từ-hiện-trạng-repo-nên-làm-gì-trước). Chuẩn bị bảo vệ/phỏng vấn: đọc [rubric](#2-giảng-viên-và-người-review-senior-sẽ-nhìn-vào-đâu), phương pháp đo và câu hỏi ở cuối.

Phần chuyên sâu về vòng đời ứng dụng LLM nằm ở [LLMOps lifecycle](../engineering/llmops/llmops-lifecycle.md): release identity, evaluation, KB activation, vận hành và feedback. Bản brainstorm ngày 17/10 giữ implementation RAG cho bước sau và không tự thay policy/deadline hiện có.

## 1. Đồ án này cần chứng minh điều gì?

**Nhóm có thể cùng nhau đưa một thay đổi có ích tới người dùng, kiểm soát rủi ro, biết kết quả sau khi phát hành và cải thiện cách làm từ bằng chứng.**

Ví dụ: nhóm thay prompt để câu trả lời về đấu thầu trích dẫn rõ hơn. Người xem cần theo được thay đổi đó từ yêu cầu, code, review, kiểm thử, đánh giá RAG, triển khai, truy vấn thực tế đến kết quả quan sát. Nếu thay đổi làm chất lượng giảm, hệ thống phải giải thích vì sao chặn. Nếu có sự cố, nhóm phải khôi phục được và ghi lại việc sẽ cải thiện.

Năm câu hỏi dùng để tự kiểm tra:

1. **Có ích gì?** Ai dùng, họ cần kết quả nào, điều gì đang bất tiện hoặc dễ sai?
2. **Đưa thay đổi ra sao?** Có quy trình chung, ít thao tác dễ nhầm và người khác thực hiện được không?
3. **Dựa vào đâu để tin?** Test, security checks và đánh giá chất lượng có kiểm tra đúng phiên bản không?
4. **Khi chạy thật thì sao?** Nhóm thấy lỗi, độ trễ, chi phí và biết cách phục hồi không?
5. **Lần sau tốt hơn thế nào?** Phản hồi có trở thành issue, test hoặc thay đổi quy trình cụ thể không?

### 1.1. Ba nguyên tắc để hiểu triết lý

Gene Kim mô tả Three Ways gồm flow, feedback và học hỏi/thử nghiệm liên tục. Bảng sau diễn giải ngắn; cách áp dụng là đề xuất riêng cho nhóm. [Nguồn: The Three Ways](https://itrevolution.com/articles/the-three-ways-principles-underpinning-devops/).

| Nguyên tắc | Hiểu đơn giản | Áp dụng vào nhóm 5 |
|---|---|---|
| Flow | Công việc đi được từ yêu cầu đến người dùng | Làm thay đổi nhỏ; API/report có contract; tích hợp sớm; ghi thời gian chờ bàn giao |
| Feedback | Biết vấn đề sớm và đưa thông tin về đúng người | PR test nhanh; gate nêu case lỗi; trace chỉ ra stage chậm; alert có người xử lý |
| Learning | Dùng kết quả để cải thiện lần tiếp theo | Sau lỗi có test hồi quy; sau demo chọn một nút thắt để sửa; so sánh trước/sau |

Vì vậy, nhóm thực hành triết lý ngay khi thống nhất giao diện, review thay đổi, xử lý build đỏ và học từ lỗi. Việc tìm hiểu lý thuyết và việc xây dựng đồ án có thể diễn ra cùng nhau.

### 1.2. Đầu ra cuối kỳ có thể phát biểu thế nào?

> Nhóm xây dựng và thực nghiệm một quy trình phát hành ứng dụng RAG trên AWS/Kubernetes trên EC2: truy vết từ commit đến release, đánh giá trước promotion, quan sát sau triển khai, kiểm chứng phục hồi và đo chi phí. Nhóm báo cáo kết quả trong phạm vi lab và dữ liệu thực đã kiểm tra.

Đây là mục tiêu. Chỉ chuyển thành lời khẳng định đã hoàn thành khi có bằng chứng tương ứng.

## 2. Giảng viên và người review senior sẽ nhìn vào đâu?

Giảng viên thường cần một bài toán rõ, lập luận thiết kế và thực nghiệm đủ để đánh giá kết luận. Khi xem hồ sơ intern, góc nhìn kỹ thuật hữu ích là kiểm tra người làm có hiểu đường đi của thay đổi, tự chẩn đoán lỗi, giải thích quyết định và phối hợp được không. Đây là hai góc nhìn đề xuất, không đại diện cho rubric chính thức của môn học hoặc mọi doanh nghiệp.

### 2.1. Rubric tự đánh giá đề xuất — 100 điểm

| Tiêu chí | Điểm gợi ý | Bằng chứng theo góc nhìn giảng viên | Năng lực intern thể hiện |
|---|---:|---|---|
| Bài toán và giá trị | 10 | Use case, rủi ro, tiêu chí thành công | Nói rõ vì sao làm và ai hưởng lợi |
| Phối hợp và dòng công việc | 15 | Issue, PR review, contract, demo tích hợp | Bàn giao cho đồng đội, sửa theo phản hồi |
| Build/test/security và tái tạo | 15 | Fresh setup, test thật, ca bị chặn, quyền phù hợp | Tự debug pipeline và môi trường |
| Đánh giá RAG và phương pháp thực nghiệm | 20 | Dataset có căn cứ, baseline, case outputs, giới hạn kết luận | Phân biệt lỗi dữ liệu, lỗi chương trình và chất lượng model |
| Release và GitOps | 15 | Commit → digest → Git revision → workload; rollback | Hiểu đúng phiên bản đang chạy, điều kiện promotion |
| Quan sát và phục hồi | 15 | Request/trace, alert, timeline lỗi và query sau phục hồi | Tìm nguyên nhân, chọn biện pháp xử lý và kiểm chứng |
| Chi phí, học hỏi và khả năng tiếp quản | 10 | Cost record, quyết định cải tiến, người khác chạy lại | Biết đánh đổi, ghi tài liệu và chia sẻ kiến thức |
| **Tổng** | **100** | | |

Với mỗi hàng, tự phân ba mức: **mới mô tả**, **đã chạy nhưng bằng chứng còn thiếu**, **đã chạy và người khác kiểm tra lại được**. Chưa chấm điểm hiện tại của nhóm bằng bảng này; cũng không lấy số tool, số commit hoặc số trang tài liệu làm điểm thay thế.

### 2.2. Điều gì làm người review tin người thực hiện?

- Chọn một PR và giải thích từ vấn đề ban đầu tới request sau triển khai.
- Mở được log lỗi và chỉ ra giả thuyết, cách kiểm tra, kết quả sửa.
- Giải thích một đánh đổi thật: vì sao dùng port-forward trước ALB, hoặc vì sao chưa thêm GPU/cache/HPA.
- Cho đồng đội chạy lại hướng dẫn và ghi những chỗ họ bị vướng.
- Nói rõ phần cá nhân thực hiện, phần người khác làm và phần chưa kiểm chứng.

Một lần sửa được pipeline hỏng có chẩn đoán rõ là bằng chứng năng lực thực hành đáng dùng trong phần bảo vệ.

## 3. Nhóm có phải development ứng dụng và cả stack không?

**Có. Nhóm đang phát triển cả sản phẩm RAG và cách đưa sản phẩm đó vào vận hành.**

| Phần nhóm xây dựng | Ví dụ công việc thực tế | Kết quả phục vụ ai? |
|---|---|---|
| Ứng dụng | API, retrieval, prompt, citation, lỗi có cấu trúc, timeout | Người hỏi và người tích hợp ứng dụng |
| Khả năng kiểm thử/vận hành của ứng dụng | Mock provider, health, metrics, trace, tách ingestion khỏi query | CI, người đánh giá và người xử lý sự cố |
| Hệ thống phân phối | Build, test, scan, evaluator/gate, promotion, manifests | Các thành viên đưa thay đổi tới môi trường demo |
| Hạ tầng và dữ liệu | IaC, identity/network/storage, KB version, backup/restore | Người vận hành và người dựng lại môi trường |
| Cách làm việc | Issue, review, tiêu chí bàn giao, incident review | Cả nhóm |

Nhóm tích hợp GitHub Actions, Kubernetes tự quản lý trên ba EC2, Argo CD, Qdrant và các công cụ quan sát để tạo khả năng trên; không cần tự viết lại những sản phẩm đó. Một API RAG có module rõ và một đường triển khai đủ kiểm chứng phù hợp hơn việc mở rộng kiến trúc trước khi các phần nối được với nhau.

DORA nhấn mạnh khả năng test/deploy độc lập và contract rõ; lựa chọn công nghệ mới không tự tạo ra những khả năng này. Áp dụng ở quy mô nhóm là mỗi người có thể kiểm tra phần mình qua contract/mock, đồng thời thường xuyên tích hợp vào một kết quả chung. [Nguồn: Loosely coupled teams](https://dora.dev/capabilities/loosely-coupled-teams/).

### Từ vựng để đọc flow

| Từ | Ý nghĩa trong đồ án |
|---|---|
| Candidate | Bản ứng dụng chuẩn bị đem kiểm tra, chưa được chấp nhận phát hành |
| Artifact | Đầu ra được lưu và định danh, như image hoặc evaluation report |
| Digest | Mã băm định danh nội dung image cụ thể |
| Promotion | Chấp nhận một bản đã đủ điều kiện để đưa vào môi trường đích |
| KB version | Phiên bản kho tri thức mà RAG dùng để truy hồi |
| Trace | Dấu vết các bước xử lý của một request, giúp tìm chỗ chậm/lỗi |
| SLI / SLO | Chỉ số đo mức phục vụ / mục tiêu đã thống nhất cho chỉ số đó |

## 4. Flow đầy đủ: từ yêu cầu tới cải thiện

Đây là flow **đích đề xuất** cho nhóm, triển khai dần theo mục 9.

```mermaid
flowchart TB
    A["Yêu cầu hoặc vấn đề từ người dùng"] --> B["Issue nhỏ và tiêu chí nghiệm thu"]
    B --> C["Development, test local và PR"]
    C --> D{"CI nhanh và review đạt?"}
    D -->|Chưa đạt| C
    D -->|Đạt| E["Merge trusted source vào main"]
    E --> F["Build và scan image candidate; lưu digest"]
    F -->|Build và security đạt| DV["Dev: promotion PR / Argo / smoke"]
    DV --> G["Evaluation đúng image, KB và config"]
    F -->|Lỗi hoặc policy không đạt| X
    G --> H{"Quality gate"}
    H -->|FAIL hoặc ERROR| X["Giữ staging/production; đưa lỗi về issue"]
    X --> B
    H -->|PASS| I["PR staging → acceptance → PR production được duyệt"]
    I --> J["Review rồi merge desired state"]
    J --> K["Argo staging/production trên cluster EC2 chung"]
    K --> L{"Rollout và query smoke đạt?"}
    L -->|Đạt| M["Quan sát request, quality, latency và cost"]
    L -->|Không đạt| N["Điều tra, rollback hoặc mitigation phù hợp"]
    M -->|Sự cố| N
    M -->|Phản hồi hoặc yêu cầu mới| B
    N --> O["Xác nhận query phục hồi; ghi bài học"]
    O --> B
```

### 4.1. Mỗi bước phải trả lời được câu hỏi nào?

| Bước | Người và việc tự động phối hợp | Bằng chứng tối thiểu |
|---|---|---|
| 1. Chọn thay đổi | Người nhận issue và người sử dụng chốt kết quả mong muốn | Issue có ví dụ input/output và điều kiện đạt |
| 2. Development | Người viết sửa code/prompt/config, thêm test cần thiết, chạy local | Diff nhỏ và kết quả kiểm tra có thể lặp lại |
| 3. Push/PR | Push nhánh làm CI chạy; người khác review | Run gắn đúng SHA; nhận xét đã xử lý |
| 4. CI nhanh | Cài package đúng, chạy đủ suite mock/contract; lint và security theo policy | Test report; lỗi làm check thất bại thực sự |
| 5. Merge main | Review code; main chứa phiên bản đã tích hợp | Commit cụ thể. Chưa đồng nghĩa đã được phát hành |
| 6. Candidate | Build một image, test/scan image đó; đưa registry candidate nếu cần | Image digest + nguồn commit + scan/build report |
| 7. Evaluation | Trusted job chạy đúng candidate với KB/config/dataset đã pin; generator/judge thật trong budget | Case outputs, evaluator identity, counts, cost và gate reason |
| 8. Promotion | Gate PASS cho phép đề xuất desired state mới; người review chốt | PR manifest/release descriptor; không rebuild image |
| 9. Reconcile | Argo CD lấy desired state đã merge và áp dụng vào Kubernetes tự quản lý trên EC2 | Git revision, image digest, config/KB version đang dùng |
| 10. Verify | Kiểm tra rollout/probes và gọi query thực qua đường truy cập lab | Response đúng contract, citation/source phù hợp, request/trace ID |
| 11. Observe | Theo dõi service và phản hồi người sử dụng | Lỗi/latency, trace, token/cost, release context |
| 12. Improve | Tạo issue cải tiến từ sự cố, đánh giá hoặc nút thắt | Có owner, thay đổi/test tiếp theo và phép đo lại |

DORA xem CI là thực hành tích hợp thường xuyên kèm phản hồi nhanh và sửa build hỏng. Với nhóm, một workflow chỉ cài pytest nhưng bỏ sót suite quan trọng chưa đáp ứng mục tiêu đó. [Nguồn: Continuous integration](https://dora.dev/capabilities/continuous-integration/).

### 4.2. Push, merge và deploy là các mốc khác nhau

- **Push nhánh:** chia sẻ thay đổi và kích hoạt kiểm tra; có thể có lỗi cần sửa.
- **Merge source:** thay đổi đã qua review/CI code. Trong flow này, evaluation có phí chạy sau merge và trước promotion.
- **Publish candidate:** image có thể đã nằm trong registry nhưng chưa được phép phục vụ.
- **Promotion/deploy:** chỉ thay desired state khi có bằng chứng gate phù hợp.
- **Release được xác nhận:** rollout và query kiểm tra đã đạt; sau đó tiếp tục quan sát.

Nếu nhóm cần một lần review trước promotion, đó vẫn là thiết kế continuous delivery hợp lệ. DORA phân biệt khả năng phát hành an toàn theo nhu cầu với continuous deployment đưa mọi thay đổi đủ điều kiện ra tự động. Không cần tự động hóa quyết định cuối để chứng minh toàn bộ năng lực của đồ án. [Nguồn: Continuous delivery](https://dora.dev/capabilities/continuous-delivery/).

PR chưa tin cậy chạy kiểm tra không cần cloud/LLM secrets; job có quyền AWS hoặc gọi model thật chỉ chạy trong ngữ cảnh được kiểm soát. Không ghép checkout code PR chưa tin cậy với trigger có đặc quyền để tiện lấy secrets. [Nguồn: GitHub Secure use](https://docs.github.com/en/actions/reference/security/secure-use).

### 4.3. Vì sao phải biết chính xác bản đang chạy?

Image digest định danh nội dung image; tag có thể đổi đích. Nhóm đề xuất deploy theo digest để nối bằng chứng evaluation với workload. [Nguồn: Kubernetes Images](https://kubernetes.io/docs/concepts/containers/images/).

Với RAG, release cần ràng buộc thêm **prompt/config và KB version**, cùng liên kết đến dataset/evaluator/policy/report đã dùng để chấp nhận. Nếu prompt nằm trong image thì version của nó đi cùng image; nếu nằm ngoài image thì cần checksum/version trong descriptor. Giữ phiên bản cũ trong cửa sổ rollback.

GitOps có desired state khai báo, có lịch sử phiên bản, được agent pull và reconcile liên tục. Vì vậy demo cần cho thấy Git revision điều khiển phiên bản nào; biểu tượng Argo CD trên sơ đồ chưa thể hiện đủ quy trình. [Nguồn: OpenGitOps Principles](https://opengitops.dev/).

Đổi KB cần chuẩn bị/kiểm tra KB mới trước rollout. Đổi IaC cần plan/review, quyền và vòng đời resource riêng; không mặc định chạy `terraform apply` ở mọi push ứng dụng. Rollback image không tự đảo ngược migration hoặc khôi phục dữ liệu đã mất. Chi tiết nằm ở [architecture](../architecture/overview.md).

### 4.4. Điều gì xảy ra khi một bước không đạt?

| Tình huống | Kết quả mong muốn của flow |
|---|---|
| Unit/contract test hoặc security policy không đạt | Không merge/promote theo gate tương ứng; hiển thị nguyên nhân |
| Evaluation hoàn tất, chất lượng giảm quá policy | FAIL; không cập nhật GitOps release |
| Report thiếu case, judge lỗi, hết budget, baseline không tương thích | ERROR; giữ release cũ, không biến thành PASS |
| Chỉ có output mock | Dùng chứng minh logic/luồng; không duyệt chất lượng release thật |
| Rollout xanh nhưng query lỗi | Release chưa được xác nhận; điều tra và mitigation/rollback phù hợp |
| Một run cũ hoàn tất sau run mới | Không được vô tình ghi đè desired state của release mới; kiểm tra SHA/revision khi promotion |

Baseline đầu tiên phải được đo thật và review riêng trước khi dùng làm mốc. Sau đó không tự thay baseline mỗi khi candidate FAIL. Dataset/evaluator/budget còn lệch giữa các docs hiện có phải được chốt cùng nhau, theo [audit](../archive/reports/rag-review-history.md#repository-16-10).

## 5. Ba câu chuyện demo tạo thành bằng chứng thuyết phục

Các kịch bản dưới đây là **kế hoạch thực nghiệm**. Chọn input và biến thể trên Dev set trước; khi trình bày phải phân biệt fixture, mock, model thật và fault injection.

### 5.1. Câu chuyện A — một thay đổi có ích đi hết flow

**Nhu cầu:** người dùng cần câu trả lời có nguồn rõ hơn và nhóm cần tra được request khi có lỗi.

1. Chọn một cải tiến nhỏ: bổ sung metadata/correlation hoặc cải thiện prompt sau khi thử trên Dev.
2. Mở issue, PR; đồng đội review contract và test.
3. CI đạt, tạo candidate; evaluation xác nhận điều kiện đã chốt.
4. Promotion PR trỏ đúng digest/config/KB; Argo reconcile.
5. Gửi query, mở response/citation và trace tương ứng; đối chiếu release đang chạy.

**Bằng chứng:** một chuỗi link/ID từ issue → PR → CI → evaluation → GitOps revision → query. Người xem hiểu thay đổi đã tạo ra kết quả gì, ai kiểm tra và ở đâu.

### 5.2. Câu chuyện B — chương trình vẫn chạy nhưng RAG kém đi

**Nhu cầu:** phát hiện suy giảm nội dung mà build và unit tests có thể chưa thấy.

1. Giữ một release tốt đã xác nhận.
2. Chọn biến thể đã đo trên Dev có regression. Ví dụ giảm retrieved contexts có thể làm thiếu căn cứ cho câu nhiều Điều; chỉ dùng ví dụ này nếu phép đo thực sự cho thấy giảm.
3. Candidate có thể build/test kỹ thuật thành công nhưng evaluation FAIL.
4. Mở các case thay đổi rõ, source contexts, điểm/rubric và lý do gate.
5. Đối chiếu GitOps/workload: release tốt vẫn được giữ, không có promotion của candidate lỗi.

**Bằng chứng:** gate chặn đúng một regression thực trên bộ mẫu đã đóng băng. Không sửa score/report để làm cảnh FAIL; fixture chỉ dùng chứng minh logic gate và được ghi nhãn riêng.

Ca judge timeout/thiếu case là một kiểm tra ERROR bổ sung: phải chặn, nhưng không gọi đó là chứng minh quality regression. Chất lượng cần case/reference đáng tin cậy; danh mục Ragas có nhiều metric/biến thể nên phải chốt implementation dùng thật. [Nguồn: Ragas metrics](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/).

### 5.3. Câu chuyện C — quan sát, xử lý và xác nhận phục hồi

**Nhu cầu:** biết hệ thống ảnh hưởng người dùng ra sao khi gặp lỗi.

1. Ghi trạng thái ban đầu, release và một query thành công.
2. Trong namespace thử nghiệm, bật fault config có thời hạn để adapter kiểm thử trả chậm; dùng mock provider để kiểm soát chi phí và phạm vi.
3. Gửi cùng loại query; quan sát deadline/error, metrics và trace chỉ ra lỗi ở stage provider. Kiểm tra liveness không kéo cả hệ thống vào vòng restart do lỗi bên ngoài.
4. Revert fault config trong desired state, để Argo reconcile; hoặc dùng biện pháp khôi phục đã thiết kế cho cơ chế inject đó.
5. Xác nhận lại query, phiên bản/config, trace và alert resolve; ghi thời điểm từng bước.
6. Tạo issue/test cải tiến, chẳng hạn kiểm tra timeout hoặc thông báo lỗi rõ hơn.

Ghi đây là **thử nghiệm gây lỗi có kiểm soát**, không phải sự cố production đã quan sát. Cấu hình fault chỉ tồn tại ở môi trường kiểm thử, không phải cách bỏ qua quality gate cho release người dùng.

**Bằng chứng:** phát hiện được, chẩn đoán có căn cứ, phục hồi đúng nguyên nhân và query chạy lại. Nếu provider thật đang outage, rollback image không mặc nhiên sửa được provider; biện pháp xử lý phải phù hợp nguyên nhân.

Một postmortem ngắn nên có ảnh hưởng, timeline, nguyên nhân góp phần, biện pháp và action items. Google SRE nhấn mạnh học từ hệ thống thay vì quy lỗi cá nhân. [Nguồn: Postmortem Culture](https://sre.google/sre-book/postmortem-culture/).

## 6. Đo những gì để biết đồ án có tiến bộ?

Nhóm nên tách số đo quy trình phát hành, số đo phục vụ người dùng và số đo chất lượng/chi phí RAG. Một biểu đồ CPU không trả lời đủ cả ba nhóm câu hỏi.

### 6.1. Dòng thay đổi — tham khảo DORA

Hướng dẫn DORA hiện trình bày **năm** metric. Bảng dưới tóm tắt; số đo trên Kubernetes lab trên EC2 của nhóm phải ghi là proxy trong lab, vì định nghĩa DORA gốc nói tới production. [Nguồn: DORA metrics](https://dora.dev/guides/dora-metrics/).

| Metric | Ý nghĩa |
|---|---|
| Change lead time | Từ commit đến deployed ở production |
| Deployment frequency | Tần suất deployment trong một khoảng thời gian |
| Failed deployment recovery time | Thời gian phục hồi deployment lỗi cần can thiệp ngay |
| Change fail rate | Tỷ lệ deployment cần can thiệp ngay sau triển khai |
| Deployment rework rate | Tỷ lệ deployment ngoài kế hoạch do incident production |

Áp dụng cho lab: ghi rõ mốc bắt đầu/kết thúc, số deployment và denominator. Giữ thống kê lỗi inject riêng với lỗi ngoài dự kiến. Không xếp hạng “elite” hoặc so năng suất cá nhân từ vài buổi demo.

Nhóm có thể bắt đầu bằng một release ledger thủ công: ngày, issue/PR, commit, run ID, digest, GitOps revision, config/KB, thời điểm deploy, kết quả query, can thiệp và liên kết evidence. Chưa cần viết dịch vụ thu thập DORA riêng.

Đo thêm thời gian CI phản hồi, thời gian chờ review/bàn giao và số thao tác thủ công. Đây là số đo chẩn đoán quy trình của nhóm, không gọi tất cả là DORA metrics. Ví dụ CI chạy ba phút nhưng chờ người duyệt hai ngày thì nút thắt cần xem là thời gian chờ.

### 6.2. Người dùng và vận hành

Google SRE đề xuất xây SLI/SLO quanh trải nghiệm người dùng và cách đo cụ thể. Với đồ án, bắt đầu từ query hoàn tất hợp lệ và độ trễ, rồi ghi cửa sổ quan sát và khoảng mất đo. [Nguồn: Implementing SLOs](https://sre.google/workbook/implementing-slos/).

Đề xuất dữ liệu thực nghiệm của nhóm: số query hợp lệ/thất bại, latency kèm số mẫu/tải, thời gian phát hiện/phục hồi từng lần, và query sau restore. Test 15 phút chỉ báo cáo 15 phút; không xác nhận SLO 28 ngày. Một lần phục hồi là một số đo, chưa đủ tính “mean” cho mọi sự cố.

### 6.3. RAG và chi phí

Ghi metrics/rubric đã pin, nhóm câu hỏi, ca từ chối/citation, lỗi thực thi và usage generator/judge riêng. Kiểm tra claim quan trọng bằng reference và review nội dung; mock output không phải phép đo chất lượng model.

Đối với chi phí, ghi cả token, retry và hạ tầng lab; phân biệt ước tính theo usage với Billing/credit. Chi phí mỗi query hoặc mỗi evaluation run giúp đánh giá hiệu quả cùng chất lượng và độ trễ. FinOps đặt giá trị, trách nhiệm sử dụng và đánh đổi cost/quality/speed vào quyết định kỹ thuật. [Nguồn: FinOps Principles](https://www.finops.org/framework/principles/).

## 7. Phần nghiên cứu nên có thiết kế thực nghiệm thế nào?

Đề xuất hai câu hỏi nghiên cứu vừa sức:

| Câu hỏi | Cách kiểm tra | Có thể kết luận gì? |
|---|---|---|
| Quality gate có nhận ra regression mà test kỹ thuật chưa nhận ra không? | Giữ dataset/evaluator, chạy candidate tốt và biến thể regression thật; đối chiếu test kỹ thuật, report và promotion | Khả năng phát hiện/chặn trên các biến thể và bộ mẫu đã thử |
| Một cải tiến quy trình có giảm thời gian chờ/thao tác mà vẫn giữ kiểm soát release không? | Đo trước/sau một cải tiến cụ thể, như tự cập nhật promotion PR hoặc thống nhất lệnh test; giữ cách tính và workload tương đương | Thay đổi quan sát được trong quy trình lab, với giới hạn cỡ mẫu |

Với thực nghiệm RAG, pin KB/dataset/evaluator và concurrency; thay một yếu tố ở mỗi so sánh hoặc nói rõ khi nhiều yếu tố cùng đổi. Lưu cả kết quả lỗi/không cải thiện. Nếu ngân sách cho phép, lặp các lần đo tương đương và báo phân bố; không chỉ chọn lần chạy đẹp nhất. Judge có dao động, nên temperature 0 không được coi là bảo đảm tái lập tuyệt đối.

Tập Dev phục vụ thử/tinh chỉnh; bộ gate và tập đánh giá cuối có ranh giới đã chốt. Không xem câu trả lời trên Holdout rồi sửa prompt và tiếp tục gọi kết quả đó là đánh giá độc lập. Số lượng câu, ngưỡng và budget không tự được quyết định lại bởi tài liệu này.

Báo cáo mỗi thí nghiệm: **giả thuyết → điều kiện → biến thay đổi → cách đo → kết quả → giới hạn → quyết định tiếp theo**. Nếu chỉ có một lần demo, trình bày như case study thực nghiệm; chưa suy rộng thành hiệu quả cho mọi hệ thống doanh nghiệp.

## 8. Năm thành viên phối hợp ra sao để thể hiện DevOps?

DORA mô tả văn hóa hợp tác, trách nhiệm chung và phản hồi có thể sử dụng được. Áp dụng vào nhóm là mỗi người có owner chuyên môn nhưng cùng chịu trách nhiệm với kết quả chạy được. [Nguồn: Generative organizational culture](https://dora.dev/capabilities/generative-organizational-culture/).

| Vai trò giữ theo kế hoạch | Phần sở hữu | Người nhận phải kiểm tra được gì? |
|---|---|---|
| Lân — IaC/Infrastructure | Môi trường, Docker/runtime, quyền/network/storage, cost inventory | Phú/Vân chạy được image; Phúc rollout/restore được theo hướng dẫn |
| Vân — DevSecOps/CI-CD | CI thật, security, artifact, nối evaluator và promotion | Phú đọc được report; Phúc có đúng release cần deploy |
| Phú — RAG/LLMOps | API/KB, evaluator, dataset/baseline, hành vi model | Vân gọi được CLI/report; Kiệt instrument; Phúc kiểm tra health/query |
| Kiệt — Observability/FinOps | Metrics/trace/cost và dữ liệu chẩn đoán | Người khác tìm được request lỗi và hiểu khoản chi |
| Phúc — GitOps/SRE | Probe/SLI, desired state, rollout/rollback và thử nghiệm lỗi | Cả nhóm xác nhận query phục hồi và biết điều gì cần cải thiện |

### 8.1. Ví dụ một issue được viết để bàn giao

**Tiêu đề:** Trả lỗi provider timeout có request ID và quan sát được.

- **Kết quả mong muốn:** query không treo vô hạn; client nhận lỗi đúng contract, người vận hành tìm được request tương ứng.
- **Owner:** Phú; Kiệt/Phúc phối hợp; Vân review cách kiểm thử trong CI. Đây là ví dụ, nhóm chốt issue thực sau.
- **Input:** schema lỗi/deadline đã thống nhất; mock provider trả chậm.
- **Nghiệm thu:** test lỗi/deadline qua; liveness giữ semantics; metric/trace xuất hiện đúng; query bình thường sau khi bỏ lỗi; GUIDE cập nhật.
- **Bàn giao:** PR, lệnh test, output mẫu đã bỏ thông tin nhạy cảm và giới hạn chưa kiểm tra.

Đầu việc này đi qua app, quan sát, CI và reliability. Một người chịu trách nhiệm hoàn thành; các phần phối hợp có contract, không giao thêm toàn bộ việc tích hợp cho người làm SRE.

### 8.2. Nhịp làm việc tối thiểu đề xuất

1. Đầu tuần chọn một kết quả tích hợp; chia issue nhỏ và ghi dependency/người nhận.
2. Khi thay đổi contract, người dùng contract review ngay; dùng mock để tiếp tục phần độc lập.
3. Khi build chung đỏ, cùng ưu tiên khôi phục đường tích hợp; không để đến tuần cuối mới nối.
4. Cuối tuần demo kết quả và phần lỗi/chưa có; mỗi tuần có một người khác thực hiện theo hướng dẫn.
5. Chọn một nút thắt hoặc lỗi để cải thiện ở tuần sau, rồi đo lại.

Không cần ép mọi PR có đủ năm người duyệt. Cần đúng reviewer, thông tin bàn giao dùng được và một người dự phòng hiểu cách chạy phần quan trọng.

## 9. Từ hiện trạng repo, nên làm gì trước?

Theo [audit 16/10](../archive/reports/rag-review-history.md#repository-16-10), nhóm có prototype và công cụ dữ liệu; root CI còn thiếu module, workflow chuyên biệt là khung, API/container/IaC/GitOps/telemetry chưa tích hợp trong source. Đây là thứ tự đề xuất, không thay lịch deadline trong [execution plan](execution-plan.md).

| Chặng | Hoàn thành đến đâu thì chuyển tiếp? | Đầu ra nhóm review |
|---|---|---|
| 0. Khôi phục nền đáng tin | Xử lý vấn đề private key đã ghi trong audit; thống nhất package/Python/dependencies; CI chạy đúng suite và có ca fail thật | Fresh setup + root CI có bằng chứng; phân loại rõ mock và real |
| 1. Một luồng local đủ tích hợp | API query, health, image, Qdrant, config/KB có phiên bản; instrumentation ban đầu | Thành viên khác chạy được query và tìm lỗi theo ID |
| 2. Một release Kubernetes lab trên EC2 | Kiểm kê hạ tầng đã có; dựng/đối chiếu IaC; Argo nhận desired state; đúng digest; query/storage check | Chuỗi commit → workload và thao tác quay về release cũ có kiểm tra |
| 3. Gate chất lượng RAG thật | Dataset có căn cứ, model access, cost pilot, baseline/policy/schema thống nhất; PASS/FAIL/ERROR đều được thử | Kịch bản regression bị chặn; release tốt được promotion |
| 4. Đo và cải thiện | Kịch bản phục hồi, cost ledger, đo trước/sau một cải tiến và người khác chạy lại | Báo cáo thực nghiệm, runbook và bộ demo có evidence |

Các chặng có thể chồng lấn phần độc lập. Chặng 2 có thể dùng mock để tích hợp hạ tầng, nhưng **chưa được gọi là release đã đạt quality RAG thật** cho tới khi chặng 3 hoàn tất.

Với Free plan/$200, giữ một cluster Kubernetes trên ba EC2 dùng chung với ba app env tách biệt và lịch sử dụng có dự toán. Instrument ứng dụng trước, đưa backend quan sát lên dần theo tài nguyên đo. Port-forward là đường truy cập đủ cho demo kỹ thuật nội bộ khi nhóm có quyền; URL public, ALB/NAT, GPU hoặc managed stack cần quyết định riêng. Không tăng số dịch vụ chỉ để làm sơ đồ lớn hơn. Áp dụng [AWS constraints](../architecture/aws-account-constraints.md), bao gồm expiry và chi phí khi cluster chờ giữa các buổi.

Phần gây ấn tượng nên ưu tiên hoàn thành là **một thay đổi có thể truy vết, một regression thật bị chặn và một lần phục hồi có xác nhận**, rồi tăng độ sâu ở những phần này.

## 10. Chuẩn bị evidence và demo bảo vệ

### 10.1. Bộ bằng chứng cho mỗi kịch bản

Một trang case study có đủ các trường sau là điểm bắt đầu hữu ích:

```text
Mục tiêu / giả thuyết:
Ngày, môi trường và phạm vi:
Issue / PR / source commit:
CI run / image digest:
Config / KB / dataset / evaluator / policy version:
GitOps revision / release đang chạy:
Các mốc thời gian và lệnh hoặc thao tác đã thực hiện:
Query / request ID / trace hoặc log tương ứng:
Kết quả mong đợi / kết quả thực tế / PASS-FAIL-ERROR:
Token, chi phí đã biết và phần chưa xác định:
Giới hạn / bài học / issue tiếp theo / owner:
```

Giữ log/report cần thiết cùng hash và liên kết; không chỉ chụp dashboard. Không đưa private key, token hoặc payload nhạy cảm vào evidence. Một manifest mẫu và một report mẫu không được trình bày như kết quả chạy.

Khi có kết quả, cập nhật ID trong [checklist chung](../evidence/README.md), ghi ngày/commit/môi trường/lệnh và dẫn artifact đã kiểm soát. Không tạo Markdown audit riêng cho mỗi lượt kiểm; incident hoặc quyết định lớn mới cần bản ghi diễn giải riêng.

### 10.2. Kịch bản khoảng 15 phút đề xuất

| Khoảng thời gian | Trình bày / thao tác | Điều người xem nhận được |
|---|---|---|
| 0–2 phút | Bài toán, giới hạn $200, sơ đồ một vòng thay đổi | Hiểu mục tiêu và quyết định phạm vi |
| 2–5 phút | Theo một PR tốt tới release/query, mở đúng run/report | Thấy đường đi và phiên bản có bằng chứng |
| 5–8 phút | Candidate regression, case lỗi và gate; release tốt vẫn giữ | Hiểu giá trị riêng của LLMOps |
| 8–12 phút | Fault trong lab, trace/alert, khôi phục và query lại | Thấy năng lực vận hành và chẩn đoán |
| 12–15 phút | Số đo, chi phí, cải tiến trước/sau và giới hạn | Đánh giá được kết quả và cách nhóm học |

Thời gian CI/evaluation phụ thuộc workload thật. Với run dài, chuẩn bị kết quả đã chạy trước cùng đúng commit/run ID và nói rõ thời điểm; phần live tập trung vào query, đối chiếu release hoặc thao tác phục hồi đã tập trước. Không mô tả một replay/video là toàn bộ pipeline vừa chạy live.

Một người kể câu chuyện chính; người phụ trách từng phần trả lời sâu khi cần. Cả nhóm hiểu đường đi chung và vị trí các bằng chứng, không chỉ đọc thuộc phần tool của mình.

## 11. Những câu hỏi nên tự trả lời trước khi bảo vệ

| Câu hỏi reviewer có thể hỏi | Cách chuẩn bị trả lời |
|---|---|
| Tại sao gọi đây là DevOps? | Chỉ ra flow, phản hồi, phối hợp và một cải tiến có số đo |
| Unit test xanh thì còn cần evaluation làm gì? | Mở case build/test qua nhưng câu trả lời thiếu căn cứ hoặc regression |
| Model/judge lỗi hoặc hết credit thì pipeline thế nào? | Trình bày ERROR, budget và release không được promotion |
| Làm sao biết image được đánh giá là image đang chạy? | Đối chiếu digest, config/KB và GitOps revision |
| Argo Synced/Healthy có đủ kết luận không? | Mở query kiểm tra và dữ liệu quan sát sau rollout |
| Vì sao rollback mà vẫn có thể lỗi? | Nêu dependency/data/config và biện pháp phục hồi phù hợp |
| Kubernetes/EC2 và Argo CD đã giúp gì trong kết quả của nhóm? | Nêu khả năng tái tạo/reconcile/version/recovery đã thử cùng chi phí và giới hạn |
| Em đã trực tiếp làm phần nào? | Mở PR/issue/evidence cá nhân và phần phối hợp, nói rõ việc chưa làm |
| Số đo này có chứng minh production readiness không? | Nêu đúng môi trường lab, dữ liệu, tải, thời gian và các rủi ro còn lại |

Một câu giới thiệu dùng sau khi đã nghiệm thu có thể là: “Em phụ trách …; đã phối hợp với … để đưa thay đổi từ … tới …; kiểm chứng bằng …; kết quả đo là … trong điều kiện …; giới hạn còn lại là …”. Điền số thực từ evidence.

## 12. Căn cứ nghiên cứu và ranh giới của tài liệu

Các nguồn chính đã được dẫn ngay tại phần sử dụng: Gene Kim/IT Revolution về Three Ways; DORA về CI, CD, tổ chức và metrics; OpenGitOps về desired state; Kubernetes về digest; GitHub về bảo vệ workflows; Google SRE về SLO/postmortem; Ragas về metrics; FinOps Foundation về cost/value.

Rubric 100 điểm, các chặng triển khai, ba câu chuyện demo, lịch 15 phút và cách giao việc là **tổng hợp/đề xuất áp dụng cho nhóm**, không phải tiêu chuẩn bắt buộc của các nguồn. Chúng không tự thay policy kỹ thuật hoặc quyết định kiến trúc đã được nhóm review. Mọi nội dung PASS, khả năng phục hồi, số đo và mức chi phải được thay bằng bằng chứng thực tế khi triển khai.
