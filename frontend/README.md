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
