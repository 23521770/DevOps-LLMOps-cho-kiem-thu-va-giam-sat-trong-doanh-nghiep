# Health Check Design — Enterprise RAG Platform

**Environment contract — 20/10/2026:** deploy app probes in each of `rag-dev`, `rag-staging`, `rag-production`; use [three-environment design](../../architecture/environments.md) for data/identity/promotion/acceptance. Synthetic checks carry trusted environment/traffic-class identity and are cost-limited. The YAML below illustrates staging only, not all three environments or a capacity commitment.

> **Cập nhật quyết định 20/10/2026:** người dùng chốt Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker) và Argo CD; bỏ EKS. Các ví dụ/platform alternatives cũ bên dưới giữ bối cảnh lịch sử, không mở lại lựa chọn nền tảng. Baseline chưa có HA control plane; cấu hình/replica và SLO chưa được nghiệm thu. Đọc [baseline ba EC2](../infrastucture/kubernetes-on-ec2.md) và [AWS constraints](../../architecture/aws-account-constraints.md).

> **Status:** Draft / Proposed Contract (not yet implemented or approved)  
> **Owner:** Phan Dinh Phuc — GitOps, SRE & Chaos Engineering  
> **Project:** RAG + DevSecOps + LLMOps + Observability  
> **Phases:** GD1 design (04/10/2026) → GD2 basic health-check implementation (11/10/2026)  
> **Last updated:** 2026-10-11  
> **Reviewers:** Tran Phu (RAG API), Lan (Infrastructure), Kiet (Observability), Tuong Van (CI/CD)  
> **Related design:** [GitOps/SRE boundary](README.md#reliability-contract), [SLI/SLO definitions](reliability-strategy.md#4-slislo-design--provisional-objectives)

## 1. Purpose and scope

Define **what “healthy” means**, the expected HTTP interface, the runtime reactions to probe failure, and a test plan for the RAG application. This is a **contract and validation plan**, not evidence that endpoints, Kubernetes or dashboards already exist.

The primary workload is the **RAG Query API** (`/ask` is a working assumption; actual route TBD). The **Document Ingestion Worker** is included as an extension once its processing model is known.

### Goals

1. Distinguish process survival, traffic readiness, external dependency status, and **end-to-end user success**.
2. Prevent failure of an external LLM provider or Vector DB from causing a mass restart of otherwise healthy API containers.
3. Make the runtime response to unhealthy instances predictable and testable.
4. Provide independent signals for monitoring and service-level objectives (SLOs).
5. Apply Kubernetes health contracts to the selected self-managed EC2 cluster; validate the example values against actual capacity.

### Non-goals

- Treating a green health endpoint or `Pod Running` as proof of answer accuracy or SLO compliance.
- Restarting workloads on *every* dependency error, transient slowdown, or HTTP 5xx.
- Creating a custom Kubernetes operator or fully automated incident-response system for GD2.
- Replacing request-level SLIs, tracing, logs, or RAG evaluation with health checks.

## 2. Health model: four separate questions

| Check | Question | Typical signal | Primary use |
|---|---|---|---|
| **Liveness** | Is this process still capable of making progress? | `GET /health/live` | Restart **this container** after sustained failure (Kubernetes). |
| **Readiness** | Can **this instance** safely receive new requests now? | `GET /health/ready` | Include/exclude this Pod from normal Service routing. |
| **Startup** *(optional)* | Has initialization completed? | `GET /health/startup` | Allow startup without premature liveness/readiness failures. |
| **Dependency diagnostics** | Which downstream component has a problem? | `GET /health/deps` | Investigate; **not** a direct liveness trigger. |
| **Synthetic user journey** | Can a client complete a meaningful `/ask` request? | External test client → `/ask` | User-experience monitoring, not a kubelet probe. |

**Rules:**

- A **liveness** failure should mean that restart is plausibly helpful. Do not call remote LLM or Vector DB in liveness.
- **Readiness** describes instance-local readiness: HTTP server available, critical initialization complete, and local resources needed to accept work available. Shared external outages should usually be represented through dependency diagnostics and user-journey SLIs rather than turning *all* replicas Unready.
- **Startup** is optional for fast-starting applications. It is useful when model initialization, configuration loading, or warm-up is legitimately slow.
- **Dependency diagnostics** should be bounded, low-cost, protected, and independent of the Kubernetes liveness decision.
- **Synthetic** checks should be limited in rate/cost, use a fixed test dataset and test credentials, and be kept separate from production user-traffic metrics.

### 2.1 Health relationships

```mermaid
flowchart TD
    K["Runtime / kubelet"] --> L["GET /health/live"]
    K --> R["GET /health/ready"]
    K --> S["GET /health/startup (optional)"]
    L -->|"sustained failure"| Restart["Restart affected container"]
    R -->|"failure"| Remove["Mark unready / remove from Service endpoints"]
    S -->|"still starting"| Wait["Hold liveness and readiness checks"]

    D["Dependency monitor"] --> X["GET /health/deps"]
    P["External synthetic prober"] --> Edge["Ingress / public entry point"]
    Edge --> Ask["POST /ask: Vector DB + LLM"]
    X --> Obs["Telemetry / troubleshooting"]
    Ask --> Obs
```

> The diagram depicts the **intended behavior** of a Kubernetes deployment. Readiness does **not** restart containers; liveness failure does **not** automatically demonstrate end-to-end service recovery. Startup is evaluated before liveness/readiness when configured.

## 3. HTTP endpoint contract (proposed)

Assume application listens on `0.0.0.0:8000` inside its container. Confirm the actual port and route prefix with **Tran Phu**. These `/health/*` paths are **custom application routes** and must be implemented or mapped to framework-native health endpoints.

| Method / route | Success | Unhealthy / pending | Response criteria | Intended caller |
|---|---|---|---|---|
| `GET /health/live` | `200` | `503` | Local process is alive and able to make progress. Never waits on remote services. | Runtime / kubelet |
| `GET /health/ready` | `200` | `503` | Initialization finished; this instance can accept new work. | Runtime / load balancer |
| `GET /health/startup` *(optional)* | `200` | `503` | One-time initialization finished. | Runtime / kubelet |
| `GET /health/deps` | `200` when required dependencies are healthy | `503` when required dependency check fails | Bounded diagnostic snapshot; downstream details restricted. | Internal troubleshooting / monitoring |
| `POST /ask` *(synthetic)* | Valid application result | Error, timeout, invalid result | Verified end-to-end path with a known test query. | External prober / test runner |

**Response-code nuance:** Kubernetes treats **HTTP 200–399** as a successful HTTP probe. Our application contract deliberately prefers **200 for pass** and **503 for fail**, with **no redirect or authentication challenge for kubelet endpoints**. A `302` or `401` must not accidentally indicate health.

### 3.1 Example responses

Successful local check:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{"status":"ok"}
```

Unavailable local readiness:

```http
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
Cache-Control: no-store

{"status":"not_ready"}
```

**Illustrative internal** dependency diagnostics:

```json
{
  "status": "degraded",
  "dependencies": {
    "vector_db": "unavailable",
    "llm_provider": "unknown"
  }
}
```

`/health/deps` in this example would return **503** when the required dependency is unavailable. Do not expose exception traces, hostnames, credentials, tokens, model prompts, or internal IPs to public callers. Use network access restrictions and a minimally detailed response; export deeper diagnostics through logs/metrics.

### 3.2 Endpoint implementation semantics

**`/health/live`:**

- A low-cost local operation with no remote network access, filesystem scans, full database queries, or CPU-heavy computation.
- Return `503` only for a local failure state where a restart is a useful remediation, such as a reliably detected deadlock / failed critical loop.
- If the HTTP handler itself is blocked, the probe times out and kubelet can detect sustained failure without a custom `503` response.
- External service failures, temporary queue backlog, and individual failed RAG requests **must not** make liveness fail by themselves.

**`/health/ready`:**

- Fail during application initialization or before required configuration is usable.
- Pass when the instance is able to handle incoming HTTP work according to the chosen API contract.
- Fail during a controlled shutdown/drain, when that behavior is implemented.
- Prefer a **stable** local signal rather than probing a shared LLM or Vector DB on every kubelet check.
- The team must explicitly decide whether any critical local dependency justifies failing readiness, considering the risk that all Pods become unready simultaneously.

**`/health/startup`:**

- Optional; add if initial boot legitimately needs a grace period.
- Return `503` while local initialization is incomplete, and `200` once initialized.
- Not a periodic dependency availability monitor; a startup probe succeeds once and stops running.

**`/health/deps`:**

- Separate component-level diagnostic status from Pod restart/removal decisions.
- Use short per-dependency timeouts, a concurrency limit and/or cached last-result to prevent health checks from overloading dependencies.
- Classify `healthy`, `degraded`, `unavailable`, and `unknown` if useful; document semantics for required vs optional dependencies.
- If downstream data cannot be obtained without causing traffic or paid LLM requests, report `unknown` or last-observed status instead of invoking expensive operations.

## 4. Failure scenarios and expected behavior

| Scenario | Liveness | Readiness | Dependencies / synthetic | Expected mitigation |
|---|---|---|---|---|
| Normal operation | `200` | `200` | Synthetic succeeds | Serve traffic normally. |
| API starting | Not evaluated yet if startup probe is active | Not evaluated yet if startup probe is active | Not required | Wait for initialization until configured startup limit. |
| Local initialization fails | May fail/timeout after startup window | `503` if evaluated | Synthetic fails | Investigate init failure; restart policy may apply. |
| Local process hangs/deadlocks | Timeout / `503` | May timeout / `503` | Synthetic fails | Restart affected container after repeated liveness failures. |
| Instance intentionally draining | Ideally `200` | `503` | Existing requests handled per shutdown policy | Stop *new* routing; allow in-flight requests a bounded grace period. |
| LLM provider timeout | **`200`** | Usually **`200`** | `/deps` degraded, `/ask` slow or fails | Enforce request deadline, bounded retries/fallback; alert on user impact. |
| Vector DB unavailable | **`200`** | Usually **`200`** | `/deps` 503, retrieval fails | Investigate dependency, avoid retry storm; do not restart all API Pods. |
| High CPU / traffic spike | Often `200` | May fail only if instance cannot accept work | Latency/SLO degradation | Investigate saturation; capacity/rate-limit controls. |
| Ingestion worker job fails | API health unaffected | API health unaffected | Job metrics reflect failure | Bounded job retry, idempotency, failed-job handling. |

These are **expected outcomes to validate**, not statements about the RAG code already deployed. In particular, an external outage can still warrant a service-level incident even when every Pod is `Ready`.

## 5. Kubernetes probe configuration (conditional deployment option)

The following is a **drop-in container-spec example** for a Kubernetes Deployment *once* the team confirms Kubernetes and implements the HTTP routes. This is **documentation**, not a deployed manifest.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: rag-api
  namespace: rag-staging
spec:
  replicas: 2 # Example only; adjust to capacity and availability requirements
  selector:
    matchLabels:
      app: rag-api
  template:
    metadata:
      labels:
        app: rag-api
    spec:
      terminationGracePeriodSeconds: 30
      containers:
        - name: rag-api
          image: ACCOUNT.dkr.ecr.REGION.amazonaws.com/rag-api@sha256:REPLACE_WITH_64_HEX_DIGEST
          ports:
            - name: http
              containerPort: 8000
          startupProbe:
            httpGet:
              path: /health/startup
              port: http
            periodSeconds: 5
            timeoutSeconds: 2
            failureThreshold: 30  # Roughly 150 seconds of attempts
          readinessProbe:
            httpGet:
              path: /health/ready
              port: http
            periodSeconds: 5
            timeoutSeconds: 2
            failureThreshold: 2
            successThreshold: 1
          livenessProbe:
            httpGet:
              path: /health/live
              port: http
            periodSeconds: 10
            timeoutSeconds: 2
            failureThreshold: 3
```

**Configuration notes:**

- `image`, namespace `rag-staging`, replicas and port are **placeholders**, not final deployment values. The GitOps/runtime owner should store the real manifest in the deployment directory, not inside `docs/`.
- Startup probe is enabled only if `/health/startup` is implemented. Otherwise **remove `startupProbe`** and tune initial startup behavior for the application.
- If a startup probe is present, Kubernetes postpones liveness/readiness until startup succeeds. Repeated startup failures eventually trigger a container restart; the configured budget is an *approximation*, not a guaranteed exact restart timestamp.
- `readinessProbe.failureThreshold: 2` after periodic failing checks marks the Pod not ready; it **does not restart** the container.
- `livenessProbe.failureThreshold: 3` may restart a container after sustained failed checks. Actual timing includes probe scheduling, timeouts, grace periods and runtime behavior.
- A replica count of `2` does not guarantee high availability if there is only one node, insufficient capacity, an unsafe disruption, or a shared dependency outage.
- The HTTP server must bind to an address reachable via **Pod IP** (typically `0.0.0.0`), not only `127.0.0.1`, for the kubelet HTTP probe in a normal Pod network.
- Tune timeouts and thresholds with observed cold-start/overload behavior; avoid probes that contribute to an outage under load.

### 5.1 Platform alternative: ECS or EC2

If the team decides against Kubernetes:

- Keep exactly the same application health API contract.
- Map **readiness/traffic eligibility** to the selected load balancer's target checks or platform-specific health mechanism.
- Map **process recovery** to ECS container health/task replacement or service manager/container restart policy, as actually configured.
- Validate differences explicitly: not all runtimes provide Kubernetes-equivalent startup/readiness semantics.
- Argo CD-specific flows in the architecture remain **out of scope** unless Kubernetes is selected.

## 6. Worker health considerations

The ingestion worker **may not host HTTP endpoints** and should not automatically copy all API probe definitions.

| Worker model | Recommended health strategy |
|---|---|
| Long-running queue consumer | Process health + consumer-loop progress/heartbeat metric; bounded job execution and shutdown. |
| Kubernetes `Job` / `CronJob` | Job completion/failure, deadline, retries/backoff and result verification. HTTP readiness is generally not meaningful for a non-serving batch Job. |
| In-process background tasks | Application health plus separate task status, backlog age, and completion metrics. |

**Important:** A live worker is not the same as a progressing job. The worker may be alive but stalled on a poisoned message; inspect job age, consumer progress, queue depth, failed-job count and end-to-end indexing result.

## 7. Observability interfaces and SLO boundaries

Health checks are **operational signals**. They do not replace the **user-facing SLO model** documented in [reliability strategy](reliability-strategy.md#4-slislo-design--provisional-objectives).

| Signal | Proposed source / metric | Interpretation | Owner |
|---|---|---|---|
| Pod target scrape health | Prometheus `up` | Scrape works; **not** proof application health. | Kiet |
| Ready / restart state | Kubernetes state metrics / events | Platform-local state. | Lan + Kiet |
| HTTP success/failure | `rag_requests_total{route,outcome}` | Availability SLI candidate. | Tran Phu + Kiet |
| Request duration | `rag_request_duration_seconds_bucket{route,le}` | Latency SLI candidate. | Tran Phu + Kiet |
| Dependency failures | `rag_dependency_requests_total{dependency,outcome}` | Diagnosis; supports alerts/runbooks. | Tran Phu + Kiet |
| Synthetic query | Separate `synthetic_rag_check_success` and duration metric | External user-journey signal. | Phuc + Kiet |
| Ingestion outcome | Job-state/age metrics | Pipeline reliability, not API liveness. | Tran Phu + Kiet |

Custom metric names are **proposals**. Exact application instrumentation, scope and labels must be agreed by the RAG and Observability owners. Do **not** place user IDs, raw questions, document IDs, API keys or other high-cardinality/sensitive values in metric labels.

**SLO boundary:** Proposed initial `/ask` availability target in the architecture is **99% over a rolling 28-day window**, subject to team approval and real measurements. A probe success rate or 30-minute test **cannot establish 28-day SLO compliance**. Synthetic measurements should not silently inflate the real-user good-event numerator.

## 8. GD2 validation plan and test cases

Tests should first run against a **local mock API** if the RAG implementation is incomplete, then run against the integrated API when available.

| ID | Setup / fault | Action | Expected result / evidence |
|---|---|---|---|
| HC-01 | Healthy process | `GET /health/live` | `200`; fast, minimal response. |
| HC-02 | Initialization complete | `GET /health/ready` | `200`. |
| HC-03 | Simulate local not-ready state | `GET /health/ready` | `503`; **no** forced restart solely from readiness. |
| HC-04 | Startup still initializing | `GET /health/startup` (if enabled) | `503`; startup probe blocks liveness/readiness until successful. |
| HC-05 | Kill/hang a disposable test process/container | Observe liveness/restart | Sustained liveness failure causes affected container restart (if Kubernetes). |
| HC-06 | Mock LLM provider unavailable | Check liveness, readiness, `/ask` | Local liveness remains `200`; synthetic `/ask` fails or degrades and is observable. |
| HC-07 | Mock Vector DB unavailable | Check liveness, `/deps`, synthetic | Local liveness stays `200`; diagnostic status indicates outage; no restart storm. |
| HC-08 | Remove one test API Pod | Observe Deployment / routing | Controller replaces Pod; remaining ready instance serves traffic if capacity allows. **This tests reconciliation, not liveness.** |
| HC-09 | Restore failed dependency | Retry known synthetic request | End-to-end query succeeds again; record recovery time. |
| HC-10 | Attempt unauthenticated public access to `/health/deps` | Request diagnostics via public edge | Endpoint blocked or sanitized; no secrets exposed. |

### 8.1 Local curl checks

```bash
BASE_URL=http://localhost:8000  # Replace with mapped local application URL

curl -i --max-time 3 "$BASE_URL/health/live"
curl -i --max-time 3 "$BASE_URL/health/ready"
# Only after optional endpoint exists:
curl -i --max-time 3 "$BASE_URL/health/startup"
```

Expected `200` for healthy and `503` for a deliberately simulated unhealthy state, as specified above. Never infer a test *passed* from a `curl` command that has not been executed.

### 8.2 Kubernetes checks (if applicable)

```bash
# Substitute actual namespace, deployment name and Pod name.
kubectl get deployment rag-api -n rag
kubectl get pods -n rag -o wide
kubectl describe deployment rag-api -n rag
kubectl describe pod <pod-name> -n rag
kubectl logs <pod-name> -n rag --previous  # Previous container logs after restart
kubectl get events -n rag --sort-by=.lastTimestamp
```

- Inspect Pod conditions (`Ready`), restart count, failed probe events, rollout status and functional request outcomes.
- A Pod deletion tests **Deployment reconciliation**, not liveness. To validate liveness, intentionally make its liveness endpoint fail on a **disposable, isolated test instance**.
- Keep test execution in an approved development/staging environment, never on a shared production service without explicit authorization.
- Clean up fault injection immediately after evidence collection.

### 8.3 End-to-end synthetic check (separate from kubelet probes)

**Example test contract (provisional):**

```http
POST /ask
Content-Type: application/json

{"question":"What is the purpose of a readiness probe?"}
```

Define actual request schema, authentication, expected success/timeout and a deterministic test dataset with Tran Phu. A fixed prompt alone does **not** guarantee a deterministic LLM answer; assert stable structural/availability properties and separately evaluate answer quality with LLMOps methods. Rate-limit synthetic traffic to control cost and avoid distorting SLI data.

## 9. Operational troubleshooting / runbook links

| Symptom | First checks | Responsible follow-up |
|---|---|---|
| `CrashLoopBackOff` | `kubectl describe pod`, `logs --previous`, startup probe timing, image/env vars | Lan + Tran Phu; Phuc validates policy. |
| `Running` but `0/1 Ready` | Readiness endpoint, initialization errors, Pod events, container port binding | Tran Phu + Phuc. |
| Every Pod ready, `/ask` failing | External synthetic, dependency timeouts, traces, request-level error metrics | Tran Phu + Kiet; Phuc checks user impact. |
| One target `up=0` | Prometheus target address/network and exporter availability | Kiet + Lan. |
| Many probe restarts during traffic spike | Expensive liveness checks, `timeoutSeconds`, CPU starvation, rate limits | Phuc + Lan + Tran Phu. |

More detailed incident runbooks will be added under `docs/engineering/gitops/runbooks/` in GD3–7. Each future alert should link to the corresponding runbook.

## 10. Responsibilities and GD2 handoff

| Owner | Action / acceptance |
|---|---|
| **Phan Dinh Phuc (SRE)** | Own this design, endpoint test plan, failure scenarios, and evidence review. |
| **Tran Phu (LLMOps/RAG)** | Confirm implementation language/framework, port, health routes, startup behavior, dependency errors, and `/ask` contract; implement agreed routes. |
| **Lan (Infrastructure)** | Confirm EC2/ECS/Kubernetes platform, runtime restart policy, networking and access to health checks. |
| **Kiet (Observability)** | Confirm collection of health/SLI metrics, synthetic probe results, and monitoring retention. |
| **Tuong Van (DevSecOps)** | Add safe CI smoke tests after app routes are implemented; ensure health endpoints do not leak information. |

### Definition of Done — GD2

- [ ] Route names, port, status-code semantics, and responsible implementer accepted by Tran Phu.
- [ ] `/health/live` and `/health/ready` exist and return correct responses in healthy and simulated-unhealthy states.
- [ ] Startup behavior decided (`/health/startup` implemented **or** explicitly not needed).
- [ ] Dependency failures do not indiscriminately fail liveness; test HC-06/HC-07 using mocks where possible.
- [ ] Runtime-specific probe/health configuration selected and tested on **the actual agreed compute platform**.
- [ ] Basic service health can be checked independently; evidence is saved (commands, result, environment, date).
- [ ] Owner/reviewer sign-off recorded in PR. Incomplete items are recorded as follow-up issues rather than marked complete.

## 11. Open decisions

| Decision / question | Owner | Status |
|---|---|---|
| Runtime: self-managed Kubernetes on 3 EC2 | Lan + Phuc | **Selected 20/10/2026; implementation pending** |
| Application framework, internal listening port, actual route prefix? | Tran Phu | **Open** |
| Can the app distinguish an unrecoverable local failure from a transient slow request? | Tran Phu + Phuc | **Open** |
| Does application startup require a dedicated startup probe? | Tran Phu + Lan | **Open** |
| Which dependency diagnostics are safe/cheap and how are they access-restricted? | Tran Phu + Lan | **Open** |
| Where does the external synthetic prober execute and store results? | Kiet + Phuc | **Open** |
| Worker model: consumer, Kubernetes Job, or in-process task? | Tran Phu + Lan | **Open** |
| `/ask` request/response schema and test credentials? | Tran Phu | **Open** |

## 12. References and design basis

- [SRE architecture baseline](README.md#reliability-contract) — the project's initial logical architecture and SLO assumptions.
- Google SRE Workbook, Chapter 2 — *Implementing SLOs*: user-centric reliability indicators and measurement boundaries.
- Google SRE Workbook, Chapter 3 — *SLO Engineering Case Studies*: external probing and user experience.
- Google SRE Workbook, Chapter 4 — *Monitoring*: symptoms vs diagnostics, metrics and operational signals.
- Google SRE Workbook, Chapter 5 — *Alerting on SLOs*: actionable alerts based on user-facing impact.
- Google SRE Workbook, Chapter 6 — *Eliminating Toil*: safe automation and eliminating recurring operational work.
- Google SRE Workbook, Chapter 7 — *Simplicity*: avoid adding unnecessary dependencies to health checks.
- Official Kubernetes documentation: [Liveness, Readiness, and Startup Probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/) and [Configure Liveness, Readiness and Startup Probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/).

> **Implementation status:** Everything in this document is a **proposed contract, manifest example, or planned test** unless a PR/issue and recorded test evidence explicitly shows otherwise.
