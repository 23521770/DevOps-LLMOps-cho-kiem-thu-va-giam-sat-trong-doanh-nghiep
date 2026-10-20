# Rà soát và đồng bộ thiết kế ba môi trường — 20/10/2026

**Phạm vi:** audit tài liệu và thiết kế theo yêu cầu giảng viên có dev, staging, production. Đây không phải evidence ba môi trường đã triển khai. Working tree đã có thay đổi tài liệu từ các lượt trước; giữ lại và sửa tiếp, không commit/push hoặc thay runtime.

## 1. Phạm vi rà soát và kết luận trước khi sửa

Rà toàn văn để đối chiếu môi trường trong **49 file Markdown của repository, tổng 9.912 dòng trước lượt sửa**, gồm docs và hướng dẫn cạnh prototype. Đọc các phần kiến trúc/network/state, CI/CD, data/evaluation, SRE và kế hoạch liên quan; trích nội dung đọc được từ HTML export `pipeline-design.html` (2.357.742 bytes; 31.149 ký tự nội dung không tính style/script). Kiểm tra Mermaid nguồn/scene high-level và cấu hình bốn GitHub workflows/Compose hiện có. Không coi ảnh hoặc HTML cũ là nguồn quyết định mới, không đọc private keys/credentials.

**Kết luận ban đầu: đã nhắc staging/production, nhưng chưa có thiết kế ba môi trường thống nhất.** Các chỗ lệch cụ thể:

| Tài liệu trước sửa | Vấn đề | Cách xử lý |
|---|---|---|
| `architecture/overview.md` §12.4 | Chỉ `rag-staging`; `rag-demo` tùy chọn làm sau | Đổi sang ba env bắt buộc với app/data/config/quyền riêng |
| `project/execution-plan.md` §4.2, GĐ4–GĐ5 | Local là dev; production/namespace thứ hai tùy chọn | Dev phải triển khai thật; bổ sung ba env, owner/acceptance và hạn bù nếu chậm |
| `devsecops/ci-cd-design.md` | Có PR staging→production nhưng thiếu dev; evaluate trước publish khác candidate-by-digest | Viết lại flow ba env; giữ nội dung bản cũ trong archive |
| Bản CI/CD cũ so với LLMOps | Schema `cases[]`, 30 case/1 USD khác các đề xuất RAG; dễ tạo hai contract | Bản hiện hành trỏ một contract kiến trúc; schema/ngưỡng do Phú/Vân chốt sau pilot |
| Terraform practical guide | Root/tag/state `lab`; nói một môi trường và future dev/prod roots | Root `shared` chỉ dựng một foundation/ba EC2; ba app env do GitOps quản lý |
| Toolchain/high-level/DevOps/lifecycle | Một runtime/promotion tổng quát, chưa tách dev smoke và hai promotion gates | Cập nhật flow/diagrams, liên kết môi trường và trách nhiệm |
| SRE/health/observability | Chưa có contract theo ba env; YAML namespace `rag` | Staging example rõ phạm vi, env labels/SLI riêng, fault cluster-wide có lịch riêng |
| RAG pipeline budget | Có phân bổ $20 cũ khác trần model $15 để review trong AWS constraints | Dẫn về một bảng trần kế hoạch hiện hành; chưa coi là budget đã duyệt |
| Archive/reports/HTML/hướng dẫn local | Có bối cảnh cũ, không mô tả môi trường cloud hiện hành | Giữ evidence lịch sử; thêm chỉ dẫn ở mục lục và prototype/reference thay vì sửa kết quả cũ |

## 2. Thiết kế sau sửa

Nguồn chính: [dev, staging và production](../../architecture/environments.md), bổ sung A21 trong [overview](../../architecture/overview.md#20-sổ-quyết-định-kiến-trúc-và-phần-còn-mở).

- Một account/VPC/cluster trên **ba EC2 tổng cộng**, 1 control plane + 2 worker; không EKS. Ba namespace đề xuất `rag-dev`, `rag-staging`, `rag-production`.
- Mỗi env có app/Service/data/PVC/config/Secret/SA/binding riêng. Argo có ba Applications/AppProjects; RBAC/NetworkPolicy/quota phải được enforce và kiểm tra allow/deny. Platform được chia sẻ có giới hạn.
- Candidate sau test/security → dev smoke → trusted isolated evaluation/gate → PR staging/acceptance → PR production review độc lập → Argo/production verify. Giữ cùng image/semantic fingerprint/KB content, binding theo env.
- Một foundation Terraform state `nt548/shared/infrastructure.tfstate`, bootstrap state riêng. Không apply root ba EC2 ba lần; nếu có state cũ cần migration thật có review.
- Telemetry/SLI/cost theo env và traffic class. Fault staging chỉ nhắm resource staging; node/CNI/SG/etcd chung cluster là maintenance drill riêng.
- E1–E7 giao việc cho Lân/Vân/Phú/Kiệt/Phúc; ENV-01–ENV-12 là acceptance kế hoạch. Ba namespace trống không đủ; nghiệm thu phải có ba app environments query được trong cùng phiên lab.

**Làm rõ sau phản hồi người dùng ngày 20/10:** giảng viên chưa quy định cách tách ba môi trường. Vì vậy shared cluster/ba namespace tiếp tục là phương án nhóm đề xuất theo ràng buộc ba EC2; không còn ghi việc xác nhận ba cluster như một câu hỏi đang chờ. Cần nghiệm thu isolation và promotion thực tế, không suy giảng viên đã phê duyệt topology hoặc hệ thống đã chạy.

## 3. Kiểm tra tài liệu thực chạy

Các mục dưới đây ghi phép kiểm tài liệu và giới hạn, không thay evidence runtime. Script audit đọc tracked/untracked Markdown, kiểm link/anchor/fences, snapshot hashes, HCL và scene; không dựa riêng vào `git diff --check` vì lệnh đó không bao phủ file untracked.

| Phép kiểm | Kết quả |
|---|---|
| Markdown/link/anchor/code fences | 52 Markdown sau sửa, 459 liên kết nội bộ và 54 anchors hợp lệ; fences cân bằng; không có lỗi ở lượt xác minh cuối |
| Mermaid parse + render bằng Mermaid 12.2.0/Chrome headless | 29/29 sơ đồ Markdown render được; bao gồm flow/topology ba môi trường và bản archive CI/CD |
| High-level Mermaid → Excalidraw/SVG/PNG | 13 semantic nodes, 15 edges khớp; 69 native elements, 0 raster images; scene editable, không có page errors |
| Kiểm tra trực quan | Đã mở PNG high-level và preview topology ba môi trường; không thay preview render thành kết quả AWS |
| Terraform embedded files | Trích đúng 27 file mẫu hiện tại, gồm 24 `.tf` và 3 `.example`; không tạo `infra/` thật trong repository |
| Terraform 1.16.6 Linux amd64, AWS Provider 6.69.1 trên Ubuntu/WSL | ROOT A `infra/bootstrap` và ROOT B `infra/environments/shared`: fmt check, init `-backend=false`, validate JSON đều exit 0; mỗi root 0 errors/0 warnings; modules format check exit 0 |
| AWS backend/credentials/plan/apply/destroy/migration | Không chạy; WSL validation tắt metadata và không dùng AWS credential/config thật |
| Runtime/CI approval/environments/RAG quality/capacity/cost | Chưa triển khai/kiểm tra ở lượt sửa docs; ENV-01–ENV-12 vẫn là kế hoạch |

Windows plugin TLS issue của lượt Terraform trước giữ nguyên trong [báo cáo cũ](terraform-guide-validation-2026-10-20.md); không chạy lại hoặc giả định đã sửa Windows. WSL lần này validate đúng root `shared`, độc lập với kết quả root `lab` cũ.

## 4. Bảo toàn và phần còn mở

Không xóa file nào trong snapshot trước lượt sửa; 49 Markdown ban đầu vẫn có đường dẫn tương ứng, bổ sung ba Markdown mới: thiết kế môi trường, archive CI/CD và báo cáo này. Nội dung CI/CD cũ được giữ tại [archive](../../archive/ci-cd-design-before-three-environments-2026-10-20.md), chỉ chỉnh relative links và thêm nhãn lịch sử. **14 file lịch sử giữ nguyên hash**, gồm bảy archive nội dung, sáu báo cáo đã có và HTML export; README mục lục có cập nhật chỉ dẫn. Cấu trúc `docs/` vẫn đúng sáu thư mục project/architecture/engineering/evidence/reference/archive.

Chưa sửa code Python, GitHub workflows, Compose, dataset hoặc cấu hình cloud. Chưa fetch/pull/merge/commit/push; branch đang là `main`, có sẵn thay đổi docs từ trước và các thay đổi mới của lượt này. Không có nhận định remote đã thay đổi vì chưa fetch trong task audit docs.

Tài liệu đã thống nhất **thiết kế môi trường** và ghi rõ giảng viên chưa quy định cách tách. Còn mở phần nhóm review và triển khai: region/network/CNI/storage/identity, capacity/sizing/cost/credit-expiry live, provider/RAG và schema/ngưỡng/policy cuối, GitHub approval enforcement. Không đồng nhất thiết kế đã viết với hệ thống đã đồng bộ khi chạy thực tế.

Xem [mục lục](../../README.md), [CI/CD hiện hành](../../engineering/devsecops/ci-cd-design.md), [Terraform guide](../../engineering/infrastucture/terraform-practical-guide.md) và [execution plan](../../project/execution-plan.md).
