# Thiết kế Giao diện Chatbot Doanh nghiệp cho Nền tảng LLMOps

> **Trạng thái:** Bản thiết kế kiến trúc và giao diện người dùng
> **Phạm vi:** Ứng dụng Web Chatbot nội bộ (`frontend/`) kết nối trực tiếp với RAG Runtime hiện hữu
> **Mục tiêu:** Cung cấp giao diện tra cứu chính sách, thủ tục mua sắm/dự án cho nhân viên doanh nghiệp, đồng thời tạo kênh thu thập phản hồi (feedback) và quan sát (observability) phục vụ vòng đời LLMOps.

---

## 1. Bối cảnh & Nguyên tắc Thiết kế

### 1.1. Bối cảnh Nghiệp vụ
* Hệ thống RAG doanh nghiệp phục vụ tra cứu văn bản quy định, thủ tục mua sắm và quy chế dự án (hiện sử dụng tập dữ liệu quy phạm pháp luật/đấu thầu làm corpus nghiệp vụ mẫu).
* Hệ thống hiện đã có container backend RAG (`rag-runtime-rag-api-1`) chạy tại `127.0.0.1:18000` với đầy đủ pipeline retrieval (Qdrant), generation (Claude/Bedrock/Mock) và telemetry.
* Cần một giao diện web trực quan, thân thiện cho nhân viên các phòng ban sử dụng, có persona giả lập để trình diễn góc nhìn UI và gắn kết với các mục tiêu kiểm thử - giám sát của đồ án.

### 1.2. Nguyên tắc Kỹ thuật (DevOps/LLMOps Constraints)
1. **Tái sử dụng tối đa:** Sử dụng trực tiếp container `rag-api` đang chạy ở port `18000`, **không chỉnh sửa bất kỳ dòng code backend nào** (`service.py`, `pipeline.py`).
2. **Ranh giới thành phần:** Toàn bộ mã nguồn giao diện đặt trong `frontend/` ở thư mục gốc monorepo. Frontend có dependency, test và image riêng nhưng vẫn phải đi qua security gate dùng chung của CI.
3. **Không lỗi CORS:** Sử dụng cơ chế Proxy (Vite dev proxy khi chạy local, Nginx reverse proxy khi chạy container) để chuyển tiếp `/api/ask` sang `http://127.0.0.1:18000/ask`.
4. **Persona demo tại client:** Danh sách persona và phiên hiện tại nằm trong React State/LocalStorage. Cơ chế này không xác minh danh tính và không bảo vệ API; authentication/RBAC thật phải được backend/IdP thực thi trước khi mở cho người dùng thật.

---

## 2. Kiến trúc Hệ thống & Luồng Dữ liệu

```mermaid
flowchart TD
    subgraph Client ["Trình duyệt Nhân viên"]
        UI["React SPA (Port 5173 / 80)"]
    end

    subgraph FrontendApp ["Thư mục độc lập: frontend/"]
        Proxy["Vite Proxy / Nginx Reverse Proxy"]
        MockStore["Mock User & Session Store (LocalStorage)"]
    end

    subgraph ExistingRuntime ["RAG Runtime Container (Đang chạy)"]
        RAGAPI["FastAPI: rag-api (127.0.0.1:18000)
        - POST /ask
        - GET /version
        - GET /health/ready"]
        Qdrant["Vector Store: Qdrant (127.0.0.1:16333)"]
        LLM["Model: Bedrock / Claude / Mock"]
    end

    UI <--> MockStore
    UI -->|"1. Gửi câu hỏi /api/ask"| Proxy
    Proxy -->|"2. Forward tới port 18000"| RAGAPI
    RAGAPI <--> Qdrant
    RAGAPI <--> LLM
    RAGAPI -->|"3. JSON (Answer, Sources, Citations, Latency)"| Proxy
    Proxy -->|"4. Render UI phong phú"| UI
```

### Phân rã dữ liệu từ API `/ask` lên Giao diện:
* `answer`: Nội dung câu trả lời từ LLM (được render Markdown).
* `status`: Trạng thái xử lý (`ANSWERED`, `INSUFFICIENT_EVIDENCE`, `DEMO_MOCK`, `ERROR`).
* `citations`: Danh sách trích dẫn trực tiếp được LLM viện dẫn (Tên văn bản, Điều, Khoản, `chunk_id`).
* `sources`: Các đoạn văn bản liên quan được trích xuất từ Qdrant (kèm điểm số tương đồng `score`).
* `latency_ms`: Độ trễ truy vấn (hiển thị badge thời gian phản hồi cho kỹ sư LLMOps).
* `token_usage`: Số lượng token input/output.
* `snapshot_id` & `model_version`: Phiên bản tri thức và mô hình đang phục vụ.

---

## 3. Thiết kế Persona Giả lập & Ma trận Hiển thị

Hệ thống định nghĩa 4 nhóm người dùng đại diện cho các phòng ban thực tế trong doanh nghiệp:

| Username | Tên hiển thị | Phòng ban | Vai trò & Trọng tâm nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `nv_muahang` | Nguyễn Văn An | Phòng Mua sắm & Cung ứng | Tra cứu quy trình mua hàng, hạn mức chỉ định thầu, mẫu hồ sơ chào hàng. |
| `nv_duan` | Trần Thị Bình | Ban Quản lý Dự án | Tra cứu tiêu chuẩn kỹ thuật dự án, điều kiện hợp đồng. |
| `nv_phapche` | Lê Hoàng Cường | Phòng Pháp chế & Tuân thủ | Thẩm định pháp lý, soi chiếu căn cứ điều luật, rà soát tính hợp pháp của trích dẫn. |
| `quanly_dept` | Phạm Minh Đức | Trưởng phòng Kế hoạch | Nắm bắt nhu cầu tra cứu của phòng ban, rà soát các câu hỏi thiếu căn cứ. |
| `admin_llmops` | Đỗ Gia Huy | Kỹ sư LLMOps / DevOps | Giám sát runtime, latency, model version, snapshot ID và test hệ thống. |

### Ma trận Chức năng theo Persona (không phải RBAC)

Ma trận chỉ mô tả phần UI ẩn/hiện. Không dùng nó làm bằng chứng phân quyền:
client có thể bị sửa và RAG API hiện chưa kiểm vai trò ở phía server.

| Tính năng / Màn hình | Nhân viên Nghiệp vụ<br>(`nv_muahang`, `nv_duan`) | Chuyên viên Pháp chế<br>(`nv_phapche`) | Trưởng bộ phận<br>(`quanly_dept`) | Kỹ sư LLMOps<br>(`admin_llmops`) |
| :--- | :---: | :---: | :---: | :---: |
| **Đăng nhập & Lưu phiên làm việc** | ✅ | ✅ | ✅ | ✅ |
| **Gợi ý Prompt theo chuyên môn** | Mua sắm / Dự án | Thẩm định luật | Nghiệp vụ chung | Kỹ thuật / Test |
| **Hỏi đáp RAG & Đọc Markdown** | ✅ | ✅ | ✅ | ✅ |
| **Xem trích dẫn căn cứ (Citations)** | Thẻ tóm tắt | Soi chi tiết từng chunk | Thẻ tóm tắt | Thẻ kỹ thuật |
| **Đánh giá câu trả lời (Feedback $\pm$)** | ✅ | ✅ (Kèm gắn nhãn sai lệch) | ❌ | ❌ |
| **Xuất trích dẫn pháp lý (Copy Citation)** | ❌ | ✅ | ✅ | ❌ |
| **Xem Lịch sử tra cứu phòng ban** | ❌ (Chỉ xem của mình) | ❌ (Chỉ xem của mình) | ✅ (Xem toàn phòng) | ✅ (Toàn hệ thống) |
| **Bảng điều khiển LLMOps (Telemetry)** | ❌ | ❌ | ❌ | ✅ (Đầy đủ chỉ số) |
| **Thanh đổi User nhanh (Quick Switcher)** | ❌ | ❌ | ❌ | ✅ (Phục vụ demo) |

---

## 4. Đặc tả Chi tiết các Use Case (Use Case Specifications)

### Nhóm 1: Nhân viên Nghiệp vụ (`nv_muahang`, `nv_duan`)
* **UC-01: Tra cứu bằng Prompt gợi ý nhanh:** Nhân viên chọn danh mục câu hỏi mẫu (ví dụ: *"Quy trình lựa chọn nhà thầu dưới 100 triệu gồm những bước nào?"*) để gửi câu hỏi nhanh mà không cần soạn thảo.
* **UC-02: Nhận câu trả lời kèm trạng thái tin cậy:** Giao diện hiển thị rõ ràng câu trả lời đã được chắt lọc, kèm biểu tượng trạng thái xanh (`ANSWERED` - Đủ căn cứ) hoặc vàng (`INSUFFICIENT_EVIDENCE` - Chưa có quy định cụ thể).
* **UC-03: Đánh giá chất lượng phục vụ (Feedback Thumbs Up/Down):** Nhân viên bấm Like/Dislike. Dữ liệu này được lưu lại để phục vụ tập đánh giá cải tiến mô hình trong LLMOps.

### Nhóm 2: Chuyên viên Pháp chế (`nv_phapche`)
* **UC-04: Tra cứu chuyên sâu có chỉ định văn bản:** Đặt câu hỏi có kèm số hiệu văn bản (ví dụ: *"Theo Nghị định 85/2025/NĐ-CP, việc công khai kế hoạch mua sắm quy định tại điều nào?"*). RAG pipeline tự động lọc theo scope.
* **UC-05: Kiểm tra nguồn trích lục (Deep Citation Inspection):** Nhấp vào từng thẻ trích dẫn để xem trực tiếp đoạn văn bản gốc trong KB (`chunk_id`, số hiệu văn bản, Điều, Khoản).
* **UC-06: Gắn cờ cảnh báo lỗi căn cứ (Flag Hallucination):** Báo cáo khi phát hiện câu trả lời không khớp với điều luật trích dẫn.
* **UC-07: Sao chép trích dẫn chuẩn pháp lý (Export Legal Citation):** Bấm nút 1-click để copy câu trả lời kèm đầy đủ danh sách văn bản viện dẫn phục vụ soạn thảo văn bản nội bộ.

### Nhóm 3: Trưởng bộ phận (`quanly_dept`)
* **UC-08: Theo dõi lịch sử tra cứu của phòng ban:** Xem danh sách các vấn đề mà nhân viên trong phòng đang gặp phải khi thực hiện nghiệp vụ mua sắm/dự án.
* **UC-09: Thống kê các vùng kiến thức thiếu căn cứ:** Xem danh sách các câu hỏi nhân viên hỏi nhưng hệ thống báo `INSUFFICIENT_EVIDENCE` để kịp thời ban hành quy chế nội bộ bổ sung.

### Nhóm 4: Kỹ sư LLMOps / DevOps (`admin_llmops`)
* **UC-10: Giám sát Telemetry & Runtime:** Xem trực tiếp trên giao diện:
  * Model ID: `us.anthropic.claude-haiku-4-5-20251001-v1:0`
  * Snapshot ID: `65c7ce8fa7e2d77edb28`
  * Độ trễ phản hồi (`latency_ms`) và số lượng Token sử dụng.
* **UC-11: Giám sát Sức khỏe Dịch vụ (Health Probe):** Hiển thị trạng thái kết nối container (`/health/live`, `/health/ready`).
* **UC-12: Chuyển đổi định danh nhanh (Demo Role Switcher):** Cho phép giảng viên/người chấm đồ án đổi qua lại giữa các nhân viên để thử nghiệm quyền hạn mà không phải đăng xuất nhiều lần.

---

## 5. Thiết kế Giao diện Người dùng (UI/UX)

Giao diện được xây dựng bằng **React + TailwindCSS + Lucide Icons**, phong cách hiện đại, tối giản và chuyên nghiệp:

### 5.1. Màn hình Đăng nhập (`LoginPage.tsx`)
* Ô chọn persona theo username, không có mật khẩu giả và không tự đăng nhập.
* Danh thiếp chọn nhanh nhân viên (1-Click Login Cards):
  * Thẻ 1: Nguyễn Văn An — Nhân viên Mua sắm
  * Thẻ 2: Lê Hoàng Cường — Chuyên viên Pháp chế
  * Thẻ 3: Phạm Minh Đức — Trưởng phòng Kế hoạch
  * Thẻ 4: Đỗ Gia Huy — Kỹ sư LLMOps (Admin)

### 5.2. Màn hình Làm việc Chatbot (`ChatPage.tsx`)
* **Thanh Sidebar bên trái:**
  * Thẻ hồ sơ nhân viên (Avatar, Tên, Chức danh, Phòng ban).
  * Danh mục Prompt gợi ý theo chuyên môn của nhân viên đó.
  * Lịch sử các phiên hỏi đáp gần nhất.
  * Nút "Đăng xuất" và nút "Xóa lịch sử chat".
* **Khu vực Nội dung Chat ở giữa:**
  * Header: Tiêu đề "Trợ lý Pháp chế & Quy chế Mua sắm Doanh nghiệp".
  * Khung tin nhắn:
    * Bong bóng câu hỏi của nhân viên.
    * Hộp trả lời của Trợ lý AI (hỗ trợ Markdown, in đậm, danh sách).
    * Khối Accordion có thể thu gọn/mở rộng: **Căn cứ & Nguồn trích dẫn (Citations & Sources)** với các nhãn màu rõ ràng (Tên luật, Điều, Khoản, Độ liên quan).
    * Hàng nút hành động: Nút Like/Dislike, nút Copy câu trả lời.
  * Thanh nhập liệu: Ô nhập câu hỏi, phím tắt Enter để gửi, nút gửi có hiệu ứng loading khi đang chờ RAG trả lời.
* **Thanh Trạng thái LLMOps (Góc trên bên phải / Footer):**
  * Dành cho vai trò LLMOps/Admin: Badge hiển thị `Model: Claude Haiku`, `Snapshot: 65c7ce8...`, `Latency: 6.5s`, `Status: Ready`.

---

## 6. Cấu trúc Thư mục Triển khai (`frontend/`)

```text
frontend/
├── package.json                   # React 18, Vite, TailwindCSS, Lucide-react
├── vite.config.ts                 # Cấu hình proxy /api -> http://127.0.0.1:18000
├── tsconfig.json
├── index.html
├── Dockerfile                     # Multi-stage build (Node build -> Nginx Alpine)
├── nginx.conf                     # Nginx proxy pass sang container RAG
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── index.css                  # Tailwind styles
    ├── types/
    │   ├── user.ts                # Định nghĩa User, Role, Department
    │   └── chat.ts                # Định nghĩa Message, Source, Citation, AskResponse
    ├── data/
    │   ├── mockUsers.ts           # Dữ liệu 5 mock users chuẩn doanh nghiệp
    │   └── promptTemplates.ts     # Bộ câu hỏi mẫu phân theo từng phòng ban
    ├── context/
    │   └── AuthContext.tsx        # React Context quản lý phiên đăng nhập
    ├── services/
    │   └── ragApi.ts              # Gọi API /api/ask, /api/version, /api/health/ready
    ├── components/
    │   ├── Sidebar.tsx            # Thông tin user, prompts mẫu, history
    │   ├── ChatMessage.tsx        # Hiển thị tin nhắn và format Markdown
    │   ├── CitationBox.tsx        # Hiển thị accordion trích dẫn văn bản/điều luật
    │   ├── TelemetryBar.tsx       # Hiển thị thông số runtime (chỉ hiện cho Admin)
    │   └── QuickRoleSwitcher.tsx  # Thanh chuyển đổi vai trò nhanh để demo
    └── pages/
        ├── LoginPage.tsx          # Màn hình đăng nhập
        └── ChatPage.tsx           # Màn hình chat chính
```

---

## 7. Kế hoạch Triển khai Thực hiện (Checklist)

1. [ ] **Khởi tạo thư mục `frontend/`:** Cài đặt Vite + React + TypeScript + TailwindCSS.
2. [ ] **Cấu hình Reverse Proxy:** Thiết lập proxy trong `vite.config.ts` để gọi trực tiếp `http://127.0.0.1:18000` mà không bị CORS.
3. [ ] **Xây dựng Data & State:** Tạo `mockUsers.ts`, `promptTemplates.ts`, và `AuthContext.tsx`.
4. [ ] **Phát triển Màn hình Login:** Màn hình đăng nhập kèm nút chọn nhanh nhân viên để demo.
5. [ ] **Phát triển Màn hình Chat:** Bong bóng tin nhắn, Accordion hiển thị căn cứ luật/trích dẫn, nút like/dislike.
6. [ ] **Tích hợp Thanh Telemetry LLMOps:** Hiển thị latency, token usage, model version lấy từ response `/ask`.
7. [ ] **Đóng gói Docker:** Viết `Dockerfile` và `nginx.conf` cho ứng dụng giao diện.
8. [ ] **Kiểm thử End-to-End:** Kiểm tra trực tiếp với container `rag-runtime-rag-api-1` đang chạy trên máy.
