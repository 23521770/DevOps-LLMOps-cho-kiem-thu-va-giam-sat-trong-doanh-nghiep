# Giao diện Chatbot Doanh nghiệp - RAG Enterprise Portal

Ứng dụng Web Chatbot hỗ trợ nhân viên các phòng ban trong doanh nghiệp tra cứu quy chế, văn bản pháp luật và thủ tục mua sắm / dự án nội bộ. Ứng dụng được thiết kế độc lập, đóng vai trò là client tương tác với **RAG Runtime API** (`127.0.0.1:18000`) và thu thập dữ liệu phục vụ vòng đời LLMOps.

---

## 🚀 Hướng dẫn Khởi chạy Toàn diện từ A - Z (Dành cho Người mới / Máy mới)

Toàn bộ quy trình từ lúc mới kéo code (clone repo) đến khi chạy được giao diện chatbot gồm 3 bước chuẩn:

```mermaid
flowchart LR
    B0["Bước 0: Tải KB Bundle<br>(GitHub Releases)"] --> B1["Bước 1: Bật Backend<br>(Docker Compose)"]
    B1 --> B2["Bước 2: Bật Web UI<br>(npm run dev)"]
```

---

### BƯỚC 0: Tải Knowledge Base Bundle từ GitHub Releases (Bắt buộc)

> 💡 **Vì sao cần bước này?**
> Do file dữ liệu vector snapshot (`collection.snapshot`) có dung lượng khoảng **148 MiB** (vượt giới hạn 100 MiB của GitHub cho Git thông thường), toàn bộ dữ liệu tri thức đã được đóng gói và phát hành trên **GitHub Releases** của repository.

1. Truy cập vào mục **Releases** trên GitHub của dự án và tải 3 file assets đính kèm:
   * `bundle.json`
   * `kb-manifest.json`
   * `collection.snapshot` (~148 MiB)
2. Đặt 3 file này vào đúng cấu trúc thư mục sau trong dự án:

```text
llmops-model-eval-db-design/
└── artifacts/
    └── kb-release/                     <-- Đặt 3 file trực tiếp vào đây
        ├── bundle.json
        ├── kb-manifest.json
        └── collection.snapshot
```

---

### BƯỚC 1: Khởi động Backend RAG Runtime (Docker)

> ⚠️ **Yêu cầu:** Đảm bảo **Docker Desktop** trên máy đang ở trạng thái **Running**.

Từ thư mục gốc của repository, mở terminal và thực hiện:

```powershell
# 1. Di chuyển vào thư mục chứa cấu hình runtime của RAG
cd llmops-model-eval-db-design/rag_prototype

# 2. Khởi chạy cụm container (Qdrant Vector DB + Tự động Restore KB + RAG API)
# Lựa chọn A: Chạy với Mock LLM (Không cần token AWS, miễn phí, kiểm thử nhanh)
$env:LLM_PROVIDER='mock'
docker compose -f compose.runtime.yaml up -d --wait rag-api

# HOẶC Lựa chọn B: Chạy với AWS Bedrock Claude 3.5 Haiku thật (Cần cấu hình AWS credentials)
$env:LLM_PROVIDER='bedrock'
docker compose -f compose.runtime.yaml up -d --wait rag-api
```

* **Cơ chế tự động:** Lệnh trên sẽ tự động bật Qdrant $\rightarrow$ chạy container `kb-restore` để nạp 3 file từ thư mục `artifacts/kb-release` vào Qdrant (405 văn bản / 21.904 chunks) $\rightarrow$ sau đó bật `rag-api` ở cổng `18000`.
* **Kiểm tra trạng thái backend:** Mở trình duyệt truy cập `http://127.0.0.1:18000/health/ready`. Nếu thấy `{"status":"ready", "snapshot_id":"..."}` là backend đã sẵn sàng!

---

### BƯỚC 2: Khởi động Giao diện Web (Frontend)

Mở một cửa sổ terminal mới từ thư mục gốc của repository:

```powershell
# 1. Di chuyển vào thư mục frontend
cd frontend

# 2. Cài đúng phiên bản trong package-lock.json
npm ci

# 3. Khởi chạy giao diện phát triển (Khuyên dùng khi chạy trên máy)
npm run dev
```

* **Truy cập ứng dụng:** Mở trình duyệt vào địa chỉ **`http://localhost:5173`**.
* Hệ thống đã cấu hình sẵn Reverse Proxy tự động chuyển tiếp API sang cổng `18000`, **hoàn toàn không gặp lỗi CORS**.

---

### BƯỚC 3 (Tùy chọn): Đóng gói Docker cho Frontend (Môi trường DevOps/Production)

Image runtime dùng Nginx Alpine ghim digest. Dockerfile ghim BusyBox (`busybox`, `busybox-binsh`, `ssl_client`) ở `1.37.0-r34` và OpenSSL (`libcrypto3`, `libssl3`) ở `3.5.10-r0`, theo phiên bản có trong repository Alpine của image nền và đã được đối chiếu với report Trivy cho CVE-2026-38754 cùng các CVE OpenSSL liên quan. Khi Alpine thay phiên bản hoặc bỏ package này, build có thể dừng; review phiên bản/image nền mới và quét lại, không bỏ qua bước quét. Sửa Dockerfile chưa chứng minh Jenkins hoặc image đã đạt; bằng chứng chạy thực tế nằm trong [checklist](../docs/evidence/README.md).

> 💡 **Lưu ý:** Bước này **chỉ cần khi đi nộp bài, đóng gói sản phẩm hoặc deploy lên Kubernetes**. Khi đang phát triển hoặc demo trên máy local, bạn chỉ cần dùng `npm run dev` ở Bước 2.

```powershell
cd frontend

# 1. Đóng gói ứng dụng thành Docker container Nginx siêu nhẹ
docker build -t enterprise-chat-portal:v1.0 .

# 2. Chạy container giao diện trên cổng 3000
# RAG API đang chạy trên máy Windows ở cổng 18000.
docker run -d --name chat-portal `
  -e RAG_API_UPSTREAM=host.docker.internal:18000 `
  -p 3000:80 `
  enterprise-chat-portal:v1.0
```

* Truy cập sản phẩm đóng gói tại: `http://localhost:3000`.
* Trên Kubernetes không cần truyền biến trên nếu Service backend tên `rag-api`
  và mở cổng `8000`; đây là giá trị mặc định của image.

### Thử frontend local với RAG dev trên cluster

Owner: Phúc. Cách này chỉ dành cho demo nội bộ: **frontend chạy trên laptop**, còn RAG API và Qdrant chạy trên Kubernetes. Không tạo frontend Deployment, LoadBalancer hay Service công khai. Cần ba EC2/cluster đang chạy, RAG API `Ready`, SSH key đã nạp trong WSL và host key control plane đã được xác minh. Public IP và đường dẫn known-hosts có thể đổi theo phiên; dùng giá trị đã đối soát, không lấy IP cũ trong tài liệu.

Trong Ubuntu WSL, từ gốc repo, giữ terminal này mở:

```bash
bash infrastructure/kubernetes/scripts/rag/open-api-tunnel.sh <PUBLIC_IP_CONTROL_PLANE> <KNOWN_HOSTS_FILE>
```

Thay hai chỗ trong `<>` bằng giá trị thật. Script kiểm UID cluster Sydney, Service `rag-dev/rag-api`, SSH host key và mở tunnel `127.0.0.1:18000` tới Service; không sửa cluster. `Ctrl+C` đóng tunnel. Cổng 18000 đang dùng, sai host/key hoặc Service sẽ dừng; exit khác 0 nghĩa là chưa mở được. Khi EC2 đổi public IP hoặc SSH agent mất key, đối soát lại phiên rồi chạy lại, không tắt kiểm host key.

Trong PowerShell, từ `frontend/` đã cài `npm ci`:

```powershell
npm run dev -- --host 127.0.0.1 --strictPort
```

Mở `http://127.0.0.1:5173/`; giữ terminal Vite mở, `Ctrl+C` dừng. Cờ `--host` chỉ cho máy local truy cập. Từ gốc repo, `pwsh -NoProfile -File ./frontend/scripts/Test-ClusterDemo.ps1` kiểm readiness/version `dev` + `mock`, rồi gửi một câu hỏi thử qua proxy và kiểm snapshot/sources. `FRONTEND_CLUSTER_SMOKE_OK` là exit 0; lỗi trả exit 1. Script không in câu trả lời và không chủ động chọn Bedrock. Bộ test giao diện/nguồn cùng smoke mock không chứng minh chất lượng câu trả lời pháp lý hay quyền truy cập production.

Kiểm guard không cần cloud: trong WSL chạy `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_open_rag_api_tunnel.py -v`; trên PowerShell chạy `pwsh -NoProfile -File ./frontend/tests/Test-ClusterDemo.ps1`. Test dùng SSH/API giả, kiểm từ chối sai cluster/service và chặn gửi câu hỏi khi provider hoặc snapshot không khớp.

### Chuẩn bị frontend trong Kubernetes dev

Owner: Phúc. Source đang review ở `gitops/apps/frontend/dev/`: Kustomize render ConfigMap Nginx có hash, Deployment một replica và Service ClusterIP. Nginx chạy UID 101, cổng 8080, root filesystem chỉ đọc; `/api/` chuyển tới `rag-api.rag-dev.svc.cluster.local:8000`. ConfigMap đổi nội dung làm đổi tên và Pod template. Frontend không nhận credential Bedrock; đăng nhập trên giao diện hiện chỉ phục vụ demo.

Hai manifest `gitops/bootstrap/rag-frontend-dev-{project,application}.yaml` dự kiến giao ba object cho một Application Argo riêng, Sync thủ công. Không thêm frontend vào Application RAG API hiện có. Playbook `86-bootstrap-frontend.yml` tách Plan/Apply/Verify cho hai object Argo; `87-sync-frontend.yml` chuẩn bị ba object workload qua Argo với Plan/Apply/Verify riêng. Trạng thái triển khai và bằng chứng được ghi tại [checklist](../docs/evidence/README.md). Service ClusterIP không mở internet; cách truy cập demo sau deploy phải kiểm riêng.

Kiểm image và báo cáo Trivy đã tạo trước đó bằng Python tại gốc repo trên Windows:

```powershell
python frontend/scripts/verify_frontend_candidate.py --evidence-dir "$env:LOCALAPPDATA\nt548\frontend-candidate-336e19d"
```

Script chỉ đọc archive và report ngoài Git, đối chiếu digest và revision, từ chối scan/DB quá 72 giờ hoặc có HIGH/CRITICAL. `FRONTEND_CANDIDATE_VERIFIED` chỉ xác nhận bằng chứng tại thời điểm kiểm, không khẳng định tình trạng ECR hoặc triển khai. Nếu quá hạn cần quét lại, không tự bỏ qua gate. Suite giả lập: `python -m unittest discover -s frontend/tests -p test_frontend_image_proof.py -v`.

Trong WSL đã chuẩn bị inventory, host keys và SSH agent, chạy Plan bootstrap:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/86-bootstrap-frontend.yml -e frontend_action=plan
```

Plan chỉ kiểm và dùng server dry-run. Chỉ sau khi source review và có trên `main`, chạy lại Plan, đọc `source_sha256` và `cluster_state_sha256`; Apply riêng với `-e frontend_action=apply -e frontend_expected_source_sha=<SHA_SOURCE> -e frontend_expected_state_sha=<SHA_STATE>`, rồi Verify riêng với `-e frontend_action=verify`. Không sao chép SHA cũ. `FRONTEND_BOOTSTRAP_VERIFIED` chỉ xác nhận Project/Application, chưa Sync hay chạy Pod. Nếu lỗi hoặc `PARTIAL_APPLY_REVIEW_REQUIRED`, đối chiếu object trước khi lập Plan mới, không force/rollback. Bộ guard mock: `python -m unittest discover -s infrastructure/kubernetes/tests -p test_bootstrap_frontend_gitops.py -v`.

Sau bootstrap Verify và khi Argo đã compare đúng main, Sync frontend lần đầu dùng playbook 87. Bằng chứng archive/report/DB phải nằm ngoài Git, dưới 72 giờ và đúng digest; script đối chiếu AWS account, region và image ECR bằng profile chỉ đọc. Ví dụ trong WSL đã nạp SSH agent, inventory và host keys:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/87-sync-frontend.yml \
  -e frontend_sync_action=plan \
  -e 'frontend_evidence_dir=/mnt/c/Users/MSi/AppData/Local/nt548/frontend-candidate-336e19d' \
  -e 'frontend_ca_bundle=C:/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem'
```

Các đường dẫn là ví dụ cho máy Phúc; thay theo máy thực. `FRONTEND` Plan kiểm image, nguồn Git, owner, RAG, cluster và dùng dry-run; không deploy. Apply riêng với `frontend_sync_action=apply` cùng `frontend_expected_source_sha` và `frontend_expected_state_sha` của Plan mới; Verify riêng với `frontend_sync_action=verify`, giữ hai tham số evidence/CA. `FRONTEND_DEPLOYMENT_VERIFIED` chỉ kiểm Argo, object, image và readiness; chưa kiểm HTTP. Không force/prune; lần đầu chỉ tạo đủ ba object, nếu thấy một phần/đã có object thì dừng đối soát. Nếu `FRONTEND_SYNC_UNCERTAIN`, không tự retry. Khi report quá hạn phải scan lại, không tự bỏ gate. Test offline: `python -m unittest discover -s infrastructure/kubernetes/tests -p test_sync_frontend_dev.py -v`.

Sau Verify, thử proxy từ frontend tới RAG dev **mock** bằng `python3 infrastructure/kubernetes/ansible/scripts/smoke_frontend_dev.py --host <PUBLIC_IP_CONTROL_PLANE> --known-hosts <FILE_HOST_KEYS_DA_XAC_MINH>`. Script dùng SSH pin host key, xác nhận cluster, Argo, RAG mock và owner/Pod trước khi gửi câu hỏi; chỉ xuất số contexts/sources và snapshot, không in response/secret. `FRONTEND_PROXY_SMOKE_OK` không chứng minh truy cập từ ngoài cluster hoặc chất lượng câu trả lời pháp lý; provider có thể đổi giữa các lần kiểm, nên không chạy song song rollout/đổi provider. Test fixture: `python -m unittest discover -s infrastructure/kubernetes/tests -p test_smoke_frontend_dev.py -v`.

Để mở giao diện từ laptop sau khi Service frontend đã Verify, dùng phiên WSL có key EC2 và known-hosts đã xác minh:

```bash
bash infrastructure/kubernetes/scripts/rag/open-api-tunnel.sh <PUBLIC_IP_CONTROL_PLANE> <KNOWN_HOSTS_FILE> frontend
```

Giữ terminal mở rồi vào `http://127.0.0.1:18080/` trên laptop; `Ctrl+C` đóng tunnel. Script kiểm cluster UID, Service ClusterIP, selector/cổng và owner Argo, chỉ bind localhost; không tạo Ingress hay mở internet. Không truyền `frontend` thì hành vi API cũ vẫn giữ cổng 18000. Fixture kiểm hai chế độ và chặn sai owner: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_open_rag_api_tunnel.py -v`. Đường tunnel demo không cung cấp cơ chế đăng nhập thật.

Kiểm render và chạy thử proxy với backend giả ngay tại laptop (không gọi Bedrock/AWS):

```powershell
kubectl kustomize gitops/apps/frontend/dev
python frontend/scripts/smoke_kubernetes_frontend.py
```

Chạy tại gốc repo, cần Docker Desktop và image local `nt548-frontend:review-336e19d` khớp digest đã review. Script tạo network cùng hai container tạm, thử health, HTML và chuyển `/api/ask` thành `/ask`, sau đó dọn; exit 0 và `FRONTEND_LOCAL_SMOKE_OK` là đạt. Lỗi trả khác 0; kiểm Docker/image rồi chạy lại. Nếu bị đóng cưỡng bức có thể còn container/network tên `nt548-fe-*`, `nt548-backend-*` hoặc `nt548-fe-test-*` của lần thử; đối chiếu trước khi dọn. Test này không kiểm Kubernetes, DNS cluster, Argo hoặc backend thật. DNS của Service RAG phải hoạt động lúc Nginx khởi động; kiểm lại trên cụm khi triển khai.

Để thử **đúng archive mới đã build/scan trên CI**, [fetch_ci_image.py](scripts/fetch_ci_image.py) lấy một file từ đường dẫn artifact CI được giới hạn qua SSH host key đã xác minh, so kích thước và SHA-256; output là file mới ngoài repo. Xem `python frontend/scripts/fetch_ci_image.py --help` để truyền IP live, host-key alias đã đối chiếu, known_hosts/key/agent socket trong WSL, đường dẫn artifact, kích thước và SHA lấy từ report đã review. SSH lỗi hoặc hash sai bị chặn, file tải dở được dọn. Không gửi key qua CLI hoặc chat.

Từ PowerShell tại checkout có đúng commit cấu hình GitOps đã review, sau khi lấy file:

```powershell
python frontend/scripts/smoke_kubernetes_frontend.py `
  --image 'nt548-frontend:review-9b06188b8644' `
  --archive "$env:LOCALAPPDATA\nt548\THU_MUC_ARCHIVE\candidate.tar" `
  --archive-sha256 'sha256:cbef47ef5b3ba68739b605f5cd6a83f7db97b38d8aa67036f25de6b71fbac783' `
  --config-sha256 'sha256:85ba1e72f89af5977d3d52470de23119f2ddf027b3d08379c1aa8af498fc119b' `
  --expected-commit '9b06188b8644a55935e613cd614e030663251949'
```

Thay thư mục archive theo kết quả fetch; hash/commit trên chỉ là ví dụ của candidate ngày 30/11, không tái dùng cho bản khác. Script kiểm hash archive/config trước load, từ chối ghi đè tag khác, xác minh lại config từ Docker save; kiểm config GitOps khớp commit. Chỉ chạy khi còn ít nhất 768 MiB RAM Windows, hai container giới hạn 96 MiB, bind localhost và bị dọn cùng network sau thử; image đã load được giữ lại để review. Không dùng Bedrock hoặc thay cluster. `FRONTEND_LOCAL_SMOKE_OK` không chứng minh Kubernetes hay provider thật. Fixture: `python -m unittest discover -s frontend/tests -p test_ci_image_runtime.py -v`.

### Kiểm tra trước khi tạo image

```powershell
npm ci
npm run lint
npm test
npm run typecheck
npm run build
```

`npm ci` không tự ý sửa lock file, phù hợp cho CI. `.dockerignore` loại
`node_modules`, `dist` và file local khỏi build context nên package Windows
không thể ghi đè package Linux trong image.

## Giới hạn bảo mật của bản demo

Danh sách người dùng, phiên hiện tại và các cờ vai trò đều nằm trong trình
duyệt. Chúng chỉ thay đổi cách **hiển thị** để demo; người dùng có thể sửa
LocalStorage hoặc JavaScript, vì vậy đây **không phải authentication hay
RBAC**. Không công khai frontend/RAG API cho người dùng thật cho đến khi có
IdP/backend session và kiểm quyền phía server.

---

## 👥 Persona demo & Ma trận hiển thị theo vai trò

Hệ thống định nghĩa 5 persona giả lập đại diện cho các phòng ban. Các mục bên
dưới là cá nhân hóa UI, không phải quyền truy cập được server bảo vệ:

| Vai trò / Tài khoản | Phòng ban & Chức danh | Nhóm câu hỏi ưu tiên | Đặc quyền & Tính năng giao diện |
| :--- | :--- | :--- | :--- |
| **`nv_muahang`**<br>(Nguyễn Văn An) | Phòng Mua sắm & Cung ứng | **Mua sắm & Đấu thầu** (Hạn mức chỉ định thầu, biểu mẫu chào hàng, bảo đảm dự thầu) | • Giao diện người dùng cuối sạch sẽ, tóm tắt quy trình.<br>• Không hiển thị thông số kỹ thuật nội bộ (Telemetry). |
| **`nv_duan`**<br>(Trần Thị Bình) | Ban Quản lý Dự án & Đầu tư | **Quản lý Dự án & Đầu tư** (Tiêu chuẩn kỹ thuật gói thầu, điều kiện hợp đồng, tổng thầu) | • Tập trung vào tra cứu tiêu chuẩn kỹ thuật và điều kiện nghiệm thu. |
| **`nv_phapche`**<br>(Lê Hoàng Cường) | Phòng Pháp chế & Tuân thủ | **Pháp chế & Soi chiếu Luật** (Thời hạn giải quyết kiến nghị, hủy thầu, điều khoản luật) | • **Đặc quyền:** Nút *Sao chép căn cứ pháp lý* để dán vào tờ trình thẩm định.<br>• **Đặc quyền:** Soi sâu toàn bộ các đoạn văn bản liên quan trong ngữ cảnh Qdrant.<br>• **Đặc quyền:** Xem nguyên văn từng dòng từng chữ của văn bản gốc trong modal. |
| **`quanly_dept`**<br>(Phạm Minh Đức) | Trưởng phòng Kế hoạch & Mua sắm | **Quản lý & Nghiệp vụ chung** (Tổng quan quy trình, vùng kiến thức thiếu căn cứ) | • Nắm bắt các câu hỏi nghiệp vụ thường gặp của nhân viên.<br>• Sao chép căn cứ pháp lý tổng hợp. |
| **`admin_llmops`**<br>(Đỗ Gia Huy) | Nhóm Kỹ sư DevOps & LLMOps | **Kiểm thử LLMOps & Guardrails** (Edge cases, câu hỏi bẫy ngoài kho tri thức) | • **Độc quyền:** Thanh *LLMOps Telemetry Monitor* ở chân trang (Model ID, Snapshot Hash, Latency thời gian thực, Token in/out, Trace ID).<br>• Kiểm thử các chốt chặn an toàn (Quality Gates) chống hallucination. |

---

## ✨ Tính năng Nổi bật

* **Giao diện chuẩn phong cách Google Gemini:**
  * Sidebar bên trái: Thương hiệu `RAG Enterprise`, nút `+ Cuộc trò chuyện mới`, và lịch sử phiên chat gần đây.
  * Chỉ khi người dùng thực sự gửi câu hỏi thì phiên chat mới được tạo và lưu trữ (không sinh phiên rỗng).
  * Popup xác nhận an toàn trước khi xóa bất kỳ phiên chat nào.
* **Bộ lướt câu hỏi nghiệp vụ (Interactive Prompt Carousel):**
  * Tự động ưu tiên nhóm câu hỏi theo chuyên môn của nhân viên đang đăng nhập.
  * Phân loại theo 4 danh mục: *Mua sắm & Đấu thầu*, *Quản lý Dự án & Đầu tư*, *Pháp chế & Soi chiếu Luật*, *Kiểm thử LLMOps & Guardrails*.
  * Hỗ trợ nút mũi tên Trái `‹` / Phải `›` lướt mượt mà qua các câu hỏi và 1-click gửi ngay.
* **Xem Nguyên văn Bản gốc (Raw Text Inspection):**
  * Mỗi trích dẫn đều có nút **"👁️ Xem nguyên văn bản gốc"**.
  * Bấm vào sẽ mở popup hiển thị nguyên văn từng câu chữ được lưu trong payload của Qdrant vector chunk, hỗ trợ đối chiếu thực tế.
* **Menu Tài khoản Tinh tế (Top-Right User Menu):**
  * Hiển thị avatar mềm mại, tên, chức danh và phòng ban.
  * Tích hợp menu chuyển đổi vai trò nhanh (`Switch Role`) kèm icon nhận diện.
  * Nút Đăng xuất tài khoản an toàn.
* **Vòng lặp Phản hồi LLMOps (Feedback Loop):**
  * Cụm nút Thumbs Up / Thumbs Down để người dùng chấm điểm chất lượng câu trả lời, làm dữ liệu đánh giá cho pipeline CI/CD.

---

## 📁 Cấu trúc Mã nguồn Thư mục `frontend/`

```text
frontend/
├── package.json               # Cấu hình dependencies (React 18, Vite, TailwindCSS)
├── vite.config.ts             # Proxy chuyển tiếp /api -> http://127.0.0.1:18000
├── Dockerfile                 # Đóng gói image Nginx phục vụ web
├── nginx.conf                 # Cấu hình reverse proxy cho Docker
├── README.md                  # Hướng dẫn chi tiết này
└── src/
    ├── types/                 # Kiểu dữ liệu TypeScript (User, Privileges, Message, Citation)
    ├── data/                  # Mock Users với bảng phân quyền và Prompt Categories
    ├── context/               # AuthContext quản lý phiên đăng nhập và switch role
    ├── services/              # Client gọi các endpoint /ask, /version, /health/ready
    ├── components/
    │   ├── Sidebar.tsx        # Thanh bên: brand doanh nghiệp, new chat, lịch sử sessions
    │   ├── PromptCarousel.tsx # Thanh lướt câu hỏi mẫu theo phân nhóm và role
    │   ├── UserMenu.tsx       # Menu góc trên bên phải: user info, switch role, logout
    │   ├── ChatMessage.tsx    # Bong bóng chat, markdown và feedback like/dislike
    │   ├── CitationBox.tsx    # Accordion trích dẫn & modal xem nguyên văn bản gốc
    │   └── TelemetryBar.tsx   # Thanh chỉ số kỹ thuật (dành riêng cho Kỹ sư LLMOps)
    └── pages/
        ├── LoginPage.tsx      # Màn hình đăng nhập & thẻ chọn nhanh 1-Click
        └── ChatPage.tsx       # Giao diện làm việc Chatbot chính
```
