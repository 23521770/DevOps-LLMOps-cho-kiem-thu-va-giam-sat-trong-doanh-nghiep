# Kiểm tra triển khai CI/CD — 23–24/10/2026

**Phạm vi:** working tree nhánh `ci/aws-cicd` (nền `main` @ `5f21038`), chưa commit/push. Kiểm tra cục bộ bằng Docker trên Windows; **chưa chạy GitHub Actions thật, chưa apply AWS, chưa có cluster**. Thiết kế và cách vận hành: [pipeline.md](../../engineering/devsecops/pipeline.md).

## 1. Nguyên nhân root CI đỏ và cách sửa

Commit `1f0e287` ("Add infrastructure configuration") xóa thư mục `llmops-cicd-design/`, trong đó có `ci/quality_gate.py` (144 dòng) và `quality-policy.json`, nhưng chuyển nguyên `tests/test_quality_gate.py` sang `tests/`. Test này import `ci.quality_gate` nên root CI fail từ đó. Đã khôi phục hai file từ `e58b53b` (không sửa nội dung) và đổi `src/rag_app/_init__.py` thành `__init__.py`. `pyproject.toml` bổ sung `testpaths`/`pythonpath` để một lệnh `python -m pytest` chạy cả ba bộ test.

## 2. Kết quả thực chạy

Môi trường test: `python:3.11-slim@sha256:b7a9e5f6…` + git, cài torch CPU và `requirements_prototype.txt` y như job CI.

| Kiểm tra | Kết quả |
|---|---|
| `pip check` sau khi cài đủ pin | No broken requirements |
| `python -m pytest` (root + gate, RAG prototype mock, verify evidence, test release/promotion/audit) | **90 passed**, 18 subtests passed |
| CLI smoke `run_prototype.py --fast-test` | Exit 0, `DEMO_MOCK`, 4 contexts |
| `ruff check .` (E9/F63/F7/F82) | Sạch |
| Bandit (high severity, medium+ confidence) | Ban đầu 1 HIGH: B324 `hashlib.md5` trong mock embedding. Sửa bằng `usedforsecurity=False` (digest không đổi); sau sửa exit 0, 20 test prototype vẫn pass |
| pip-audit `--no-deps` | Phát hiện `--no-deps` **không đọc file lồng `-r`**: workflow audit thẳng `requirements_runtime.txt`. Runtime cũ có 10 advisory của `torch 2.7.1` (bản vá ở 2.8–2.13) và CVE-2026-114603 của `opentelemetry-api 1.33.1` (DoS qua header tracestate, bản vá 1.45.1) |
| Nâng `torch 2.14.1`, `opentelemetry-* 1.45.1` (người dùng chọn) | `pip check` sạch, **79 passed** (số test lúc đó), pip-audit: không còn lỗ hổng. Chưa chạy BKAI thật với torch mới |
| pip-audit sau khi thêm pin từ Trivy image (mục 4): runtime, prototype, observability, tools | Cả 4 file: No known vulnerabilities found |
| `delivery_records check` | Ba môi trường: `release.json` khớp component |
| kustomize v5.8.3 build + kubeconform v0.8.0 `-strict` | dev/staging/production: mỗi môi trường 5 resource hợp lệ; namespace, ConfigMap hash, image `repository@sha256`, patch tài nguyên đúng |
| actionlint 1.7.12 (kèm shellcheck) | 5 workflow, không lỗi |
| Logic `verify-releases` phân biệt promotion mới với rollback (repo git tạm, cùng đoạn shell) | Promotion mới → kiểm chặt; `git revert` về release cũ, push không có base, push không đổi release → kiểm cơ bản |
| Terraform 1.16.6 + AWS 6.69.1: `fmt -check`, `init -backend=false -lockfile=readonly`, `validate`, `test` (mock provider) | Đạt; **9/9 test**: trust đúng repo/main, ECR bất biến + scan, lifecycle giữ production trước staging trước candidate, publish chỉ ghi `candidates/` + `promotions/` (kể cả action wildcard), evaluate không push được, quyền Bedrock đúng danh sách, chặn account placeholder, repo wildcard, model wildcard. Đối chứng: cho publish ghi `bucket/*` thì test fail đúng chỗ |
| Trivy 0.76.1 `config` HIGH/CRITICAL | Ban đầu 2 HIGH: DS-0002 (`Dockerfile.observability` chạy root) đã sửa bằng user 10001; AWS-0132 (S3 SSE-S3 thay vì CMK) chấp nhận có phạm vi + hạn 31/12/2026 trong `.trivyignore.yaml`. Sau đó exit 0 |
| gitleaks 8.30.1 `dir` (cây hiện tại, 23 MB) | No leaks |
| gitleaks đối chứng: range `e58b53b..1f0e287` / `1f0e287..origin/main` | 1 leak (private key cũ, đúng kỳ vọng) / không leak: scanner thực sự phát hiện secret theo commit |

## 3. Chưa kiểm được và lý do

- GitHub Actions thật (OIDC, cache GHA, quyền `GITHUB_TOKEN` push `main`/tạo PR): cần push nhánh và chạy trên repo.
- AWS: chưa apply `ci-delivery`; `ci/delivery-config.json` đang `enabled: false` nên Deploy dừng sau build/scan/smoke.
- Evaluation thật và gate PASS: chưa có evaluator (`evaluation/run.py`), nên staging/production vẫn bị chặn đúng thiết kế.
- BKAI thật với torch 2.14.1: LLMOps chạy lại bước 3 trong [GUIDE](../../../llmops-model-eval-db-design/rag_prototype/GUIDE.md).

## 4. Image runtime

Build `docker build -f deployment/Dockerfile --build-arg SOURCE_COMMIT=5f21038…` trên base `python:3.11-slim` (Debian 13.7), torch `2.14.1+cpu`, khoảng 2,2 GB khi giải nén.

| Kiểm tra | Kết quả |
|---|---|
| Trivy 0.76.1 `image` HIGH/CRITICAL, `--ignore-unfixed` (lần 1) | **Exit 1, 6 HIGH** ở gói Python bắc cầu mà pip-audit `--no-deps` không thấy: `starlette 0.46.2` (CVE-2025-62727, CVE-2026-48818, CVE-2026-54283; bị `fastapi 0.115.12` chặn ở `<0.47`), `filelock 3.32.3` (CVE-2026-112940; lấy từ mirror của index PyTorch), `setuptools 79.0.1` của base image chứa `jaraco.context 5.3.0` và `wheel 0.45.1` vendored (CVE-2026-23949, CVE-2026-24049) |
| Cách sửa | `fastapi 0.162.0`; ghim `starlette 1.9.0`, `filelock 4.2.4`, `setuptools 84.2.1` trong `requirements_runtime.txt`. Không gỡ được setuptools vì `torch 2.14.1` khai báo cần nó. Service đã dùng `lifespan`, hợp với Starlette 1.x |
| Trivy `image` sau sửa | **Exit 0**. Còn 44 HIGH ở gói OS Debian chưa có bản vá (bỏ qua bởi `--ignore-unfixed`, chỉ theo dõi). SBOM CycloneDX tạo được (~300 KB) |
| Trivy quét bản `docker save` (`--input`, không mount docker socket, như workflow Deploy) | Tarball 477 MB; exit 0, nhận diện Debian 13.7 và gói Python; SBOM tạo được |
| `pip check` trong image | No broken requirements |
| Smoke HTTP: `--read-only --tmpfs /tmp --tmpfs /var/cache/rag:uid=10001,gid=10001`, mock embedding + mock LLM + Qdrant memory | `python -m ci.smoke_test` đạt: ready, `/version` có `release_id` = commit build, `/ask` trả `DEMO_MOCK` với 4 contexts, `/metrics` có `rag_requests_total`. Process chạy uid/gid 10001, `HOME=/var/cache/rag`, Docker HEALTHCHECK `healthy` |

Chưa kiểm: tải và chạy model BKAI thật (`USE_MOCK_EMBEDDING=false`, như cấu hình staging/production) trên root filesystem read-only. Cache model nằm ở `/var/cache/rag/hf` (emptyDir 2 Gi trong manifest).
