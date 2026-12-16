# Observability và FinOps

**Owner:** Dương Gia Kiệt. Phối hợp: Phú (API/LLM usage), Phúc (SLI/alert/recovery), Lân (capacity/AWS cost).
**Trạng thái:** source GitOps observability đã được chuẩn bị theo Kustomize; chưa Apply/Sync hoặc nghiệm thu trên Kubernetes/AWS cho đến khi Plan/Apply/Verify hoàn tất.
**Bàn giao ba môi trường:** dùng [environments.md](../../architecture/environments.md). Labels `environment=dev|staging|production` và `traffic_class=user|synthetic|evaluation` phải đến từ cấu hình/scrape đáng tin, không từ request header. Dashboard/SLI/alerts filter riêng theo environment; lỗi staging không được tính thành lỗi production.

Shared backend cần quyền đọc nội dung phù hợp, không chỉ nhãn. Kiệt cùng Phú/Phúc nghiệm thu ENV-09 và theo dõi production khi fault staging.

## 1. Kiến trúc đã được nối trong repository

```text
HTTP /ask
  ├─ JSON log: request_id, trace_id, env, release, outcome, latency, error code
  ├─ OpenTelemetry spans → Phoenix (OTLP/HTTP)
  │    rag.ask
  │      ├─ rag.validation
  │      ├─ rag.query_embedding
  │      ├─ rag.qdrant_retrieval
  │      ├─ rag.context_construction
  │      └─ rag.llm_generation
  └─ Prometheus metrics ← /metrics
       ├─ request/error/latency + stage/dependency latency
       ├─ input/output tokens + usage unknown
       └─ runtime token-cost estimate, only when usage and rates are known

node-exporter → Prometheus → Grafana dashboard / alert rules
```

Các implementation nằm trong `llmops-model-eval-db-design/rag_prototype/`:

- `service.py`: FastAPI `/ask`, `/health/live`, `/health/ready`, `/version`, `/metrics`.
- `pipeline.py`: spans quanh các bước retrieval/generation; luồng CLI cũ vẫn chạy nếu không truyền telemetry.
- `observability.py`: OTLP exporter có queue/batch/timeout hữu hạn; metrics, trace ID, JSON completion log và tính token cost.
- `compose.yaml` + `observability/`: Phoenix, Prometheus, Grafana, node-exporter, datasource, dashboard và alert rules.

Trace/log mặc định **không ghi câu hỏi, prompt, context, answer hoặc credentials**. `trace_id` là ID của OpenTelemetry context thật; response cũng báo `trace_sampled` để không khẳng định trace đã được lưu khi sampler loại bỏ nó. Model, prompt version, KB snapshot, environment, release, outcome, retrieved count, latency và token usage (nếu có) được gắn vào trace. Không dùng request/user/document IDs làm metric labels.

## 2. Chạy thử local trên Windows

Đọc phần Docker trong [RAG Prototype GUIDE](../../../llmops-model-eval-db-design/rag_prototype/GUIDE_LOCAL.md). Bộ observability chạy API mock trong container để Prometheus scrape qua Docker network; không cần mở API ra LAN. Trước hết vào `llmops-model-eval-db-design\rag_prototype` và copy `.env.example` thành `.env` nếu chưa có.

Trong `rag_prototype\.env`, đặt cấu hình demo không gọi model trả phí:

```dotenv
USE_MOCK_EMBEDDING=true
LLM_PROVIDER=mock
ENVIRONMENT=dev
RELEASE_ID=local-observability
RAG_TRAFFIC_CLASS=synthetic
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://localhost:6006/v1/traces
OTEL_TRACES_SAMPLER_ARG=1.0
LLM_PRICING_USD_PER_1M_TOKENS_JSON={}
```

Tại terminal thứ nhất, từ thư mục chứa `compose.yaml`, build và bật stack:

```powershell
cd llmops-model-eval-db-design\rag_prototype
docker compose -f compose.yaml --profile observability up --build -d
docker compose -f compose.yaml --profile observability ps
```

Các UI chỉ bind localhost:

| Thành phần | URL | Dùng để |
|---|---|---|
| Phoenix | http://localhost:6006 | Tìm trace theo `trace_id` |
| Prometheus | http://localhost:9090/targets | Xác nhận scrape targets `rag-api` và `node` là UP |
| Grafana | http://localhost:3000 | Dashboard **RAG Observability / FinOps**; lần đầu `admin/admin`, đổi mật khẩu ngay |
| Qdrant | http://localhost:6333/dashboard | Qdrant prototype |
| RAG API | http://localhost:8000/docs | API mock local; chỉ bind localhost |

Compose mặc định vẫn chỉ khởi động Qdrant như trước; các thành phần observability ở profile `observability`. `node-exporter` trong Docker Desktop đo Linux VM của Docker, **không phải Windows host thật**. Trên EC2 cần cài/chạy exporter trên host Linux theo hạ tầng đã duyệt và giới hạn port truy cập trong mạng monitoring.

Gửi một request từ terminal:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/ask `
  -ContentType 'application/json' `
  -Body '{"question":"Tư cách hợp lệ của nhà thầu được quy định như thế nào?"}'
```

**Mock là kiểm tra đường đi telemetry, không phải câu trả lời RAG thật.** Nó không sinh token nên không tạo token cost. Response cần có `request_id`, `trace_id`, `trace_sampled`; `/metrics` cần có request count, latency, build info và các histogram stage. Mở trace trong Phoenix, dashboard trong Grafana và `/targets` trong Prometheus để xác nhận cả ba backend đang nhận dữ liệu.

Kiểm tra health:

```powershell
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
Invoke-WebRequest http://localhost:8000/metrics
```

`/health/live` không gọi Qdrant/LLM; readiness chỉ trả 200 sau khi app khởi tạo và nạp sample xong. Kết thúc stack bằng:

```powershell
docker compose -f compose.yaml --profile observability down
```

Volumes được giữ lại. Không dùng `down -v` trừ khi chủ động muốn xóa dữ liệu Phoenix, Prometheus, Grafana và Qdrant local.

## 3. Metrics và dashboard

Metric names hiện được instrument:

| Metric | Ý nghĩa |
|---|---|
| `rag_requests_total` | Một terminal event cho mỗi truy vấn hợp lệ đến API |
| `rag_eligible_requests_total` | Population truy vấn hợp lệ dùng cho SLI |
| `rag_good_within_latency_target_total` | Request non-mock hoàn tất trong latency target cấu hình |
| `rag_request_duration_seconds` | Histogram độ trễ toàn request |
| `rag_stage_duration_seconds` | Histogram validation, embedding, Qdrant retrieval, context và generation |
| `rag_dependency_requests_total` | Kết quả các stage phụ thuộc được instrument |
| `rag_llm_tokens_total` | Provider-reported input/output tokens; `usage_role=runtime` |
| `rag_usage_unknown_total` | Thiếu token usage hoặc thiếu đơn giá; không giả định bằng 0 |
| `rag_llm_cost_usd_total` | Token-cost tính được với usage đầy đủ và bảng giá có cấu hình |
| `rag_inflight_requests` | Request đang xử lý |
| `rag_build_info` | Environment/release identity, không gắn release vào mọi time series |

Prometheus giữ metrics tối đa 7 ngày hoặc 2 GB trong compose local. Alert rules phát hiện mất scrape, error ratio cao, p95 vượt 15 giây và usage/price unknown. **15 giây và error ratio 5% là ngưỡng khởi đầu trong lab**, không phải production SLO đã được nhóm phê duyệt. Compose chưa cấu hình Alertmanager routing/người nhận; kiểm tra rule không đồng nghĩa alert đã gửi/resolve.

Dashboard có request/error/latency, stage latency, good-request ratio, CPU/RAM node, token rate, token cost đã biết, unknown usage, release identity và liên kết Phoenix. Datasource Prometheus được provisioning tự động.

## 4. Cost/FinOps: phần nào có số, phần nào chưa

- **Có thể tính:** runtime LLM token cost khi API nhận được input/output token count và có đơn giá USD/1 triệu token đúng model.
- **Mặc định không có giá:** `{}`. Dashboard sẽ không có sample chi phí nếu chưa có metric; đây không chứng minh request miễn phí. Lỗi thiếu usage/đơn giá được đếm riêng; không gán mức giá giả định.
- **Chưa nối nguồn:** chi phí AWS thực tế (EC2, EBS, snapshot, S3/ECR, IPv4/network/egress, dịch vụ khác), usage từ judge/evaluation của Phú, thuế/credit và hóa đơn thực.
- Vì vậy dashboard hiện là **FinOps starter cho runtime token**, chưa phải tổng chi phí dự án/hóa đơn AWS. Cần Lân xác minh account/region/credit và nguồn Billing; Phú bàn giao evaluator token usage; nhóm thống nhất model price có nguồn, ngày hiệu lực, tiền tệ và vai trò. Không báo cáo tổng cost cho đến khi các nguồn đó được nối và đối soát.

`LLM_PRICING_USD_PER_1M_TOKENS_JSON` nhận map theo model:

```json
{
  "exact-model-id": {
    "input": 0,
    "output": 0,
    "source": "verified pricing URL or record",
    "as_of": "YYYY-MM-DD"
  }
}
```

Thay `0`, source và date bằng dữ liệu đã xác minh **trước khi dùng**; 0 ở đây chỉ mô tả schema, không phải giá. Service từ chối bảng giá thiếu đơn giá input/output, nguồn hoặc ngày `YYYY-MM-DD`. Ghi region, model/version và đơn vị USD/1 triệu token trong run/evidence đi cùng cấu hình. Nếu chưa tra được giá, để `{}`.

## 5. Giới hạn còn lại trước khi gọi là hoàn tất nhóm

1. Bản Kubernetes dùng emptyDir cho Prometheus/Phoenix/Grafana để kịp demo; mất dữ liệu khi Pod bị thay thế. Chưa gọi đây là retention production.
2. Chưa có kiểm thử chạy stack trên EC2/Kubernetes; compose local chỉ là smoke test cho đến khi Argo Verify đạt.
3. Mẫu `environment=dev` local không chứng minh tách dữ liệu/quyền hoặc ENV-09 trên ba app environments. Cần chạy request riêng dev/staging/production và lưu bằng chứng theo [acceptance matrix](../../architecture/environments.md#11-acceptance-matrix-bằng-chứng-để-báo-cáo-với-thầy).
4. CloudWatch log shipping, quyền đọc Phoenix, retention Phoenix, TLS/auth ingress và Alertmanager receiver cần cấu hình theo hạ tầng/mạng được nhóm duyệt.
5. Chưa tích hợp metrics usage từ evaluator/judge, AWS Cost Explorer/CUR hoặc billing verification.
6. Chưa đủ cửa sổ đo để khẳng định SLO 28 ngày. Số liệu demo chỉ đại diện khoảng demo.

Mỗi kết quả thực chạy cần ghi commit, ngày, environment, lệnh/kịch bản, expected/actual, exit code, artifact/hash và giới hạn; không lưu secrets. Theo [evidence guide](../../evidence/README.md), thiết kế hoặc dashboard mẫu không phải evidence triển khai.

Chỉ đưa stack lên theo tài nguyên/ngân sách đã đo.

## Tài liệu liên quan

- [Observability, SLO và cost contract](../../architecture/overview.md#14-observability-và-experiment-tracking)
- [Reliability, health và SLO](../../architecture/overview.md#15-reliability-health-và-slo)
- [Capacity và chi phí](../../architecture/overview.md#16-capacity-scaling-và-chi-phí)
- [Checklist hiện trạng OBS/REL](../../evidence/README.md)
- [Ràng buộc AWS/credit](../../architecture/aws-account-constraints.md)
- [Kế hoạch nhóm và mốc bàn giao](../../project/execution-plan.md)
- [Hướng dẫn chạy prototype](../../../llmops-model-eval-db-design/rag_prototype/GUIDE_LOCAL.md)
