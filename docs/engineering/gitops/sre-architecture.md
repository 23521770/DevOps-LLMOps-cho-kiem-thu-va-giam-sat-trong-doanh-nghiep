# SRE Architecture — Enterprise RAG Platform

**Environment contract — 20/10/2026:** [dev/staging/production design](../../architecture/environments.md) proposes three app namespaces on the shared three-EC2 cluster. Environment-scoped RBAC/data/network/quota and production PR approval are required; SLI/alerts use trusted environment + traffic-class labels. Staging Pod/dependency faults are scoped; node/CNI/etcd drills affect the whole cluster and need a maintenance window. No independent-cluster or HA claim.

> **Cập nhật quyết định 20/10/2026:** người dùng chốt Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker) và Argo CD; bỏ EKS. Các ví dụ/platform alternatives cũ bên dưới giữ bối cảnh lịch sử, không mở lại lựa chọn nền tảng. Baseline chưa có HA control plane; cấu hình/replica và SLO chưa được nghiệm thu. Đọc [baseline ba EC2](../infrastucture/kubernetes-on-ec2.md) và [AWS constraints](../../architecture/aws-account-constraints.md).

> **Status:** Draft / Proposed Design (not yet implemented or approved)  
> **Owner:** Phan Dinh Phuc — GitOps, SRE & Chaos Engineering  
> **Project:** RAG + DevSecOps + LLMOps + Observability  
> **Phase:** GD1 — SRE Architecture, Health Checks & Reliability Strategy  
> **Last updated:** 2026-10-11  
> **Reviewers:** Lan (Infrastructure), Tuong Van (DevSecOps), Tran Phu (LLMOps), Kiet (Observability)

## 1. Purpose

Define a **user-centric, measurable, and testable reliability architecture** for the group's RAG application. This document is the design baseline for health checks (GD2), monitoring and alerts (GD3–4), GitOps (GD5), and chaos/recovery validation (GD6–8).

This is an **architecture proposal**. It does not claim that AWS, Kubernetes, Argo CD, telemetry, or an SLO has already been deployed or met.

### Goals

1. Make critical user journeys and dependencies explicit.
2. Distinguish **service health**, **user-experienced reliability**, and **LLM answer quality**.
3. Define interfaces for health checks, SLI metrics, alerting, and incident response.
4. Recover from routine failures without unsafe or endless remediation loops.
5. Deploy approved changes reproducibly and validate recovery through controlled experiments.

### Non-goals for GD1

- Implementing the entire observability stack or RAG pipeline.
- Guaranteeing production-grade 99.9%+ reliability without measurement.
- Building a custom self-healing controller, service mesh, or multi-region system.
- Treating good HTTP status codes as proof of answer correctness.

## 2. Design Principles (Google SRE Workbook, Chapters 2–7)

| Chapter | Principle | Architectural implication |
|---|---|---|
| 2 — Implementing SLOs | Reliability is defined from the user's perspective. | Start with `/ask` availability and latency; document good/bad events. |
| 3 — SLO Case Studies | Begin small, then review and improve SLOs. | Provisional targets, baseline measurements, periodic review. |
| 4 — Monitoring | Collect actionable telemetry. | Metrics for symptoms, logs/traces for diagnosis; use synthetic checks. |
| 5 — Alerting on SLOs | Alert on meaningful error-budget threats. | Basic alerts first; multiwindow burn-rate alerts when data supports them. |
| 6 — Eliminating Toil | Eliminate repeated manual work safely. | Native platform recovery, repeatable deployment, runbooks, bounded retries. |
| 7 — Simplicity | Avoid unnecessary dependencies and workflows. | Keep the online query path small; standardize configs and ownership. |

## 3. System Context and Boundaries

### 3.1 Critical user journeys

- **Query:** User submits a question → RAG API retrieves relevant context → LLM generates a response → user receives a completed answer.
- **Ingestion:** User uploads a supported document → document is processed/indexed → document becomes available for retrieval.

The `/ask` journey is the **first reliability priority**. Ingestion reliability is a secondary objective, enabled when the background workflow is implemented.

### 3.2 Logical architecture

```mermaid
flowchart TB
    Client["User / API Client"] --> Edge["Public Endpoint / Ingress"]
    Edge --> API["RAG API"]
    API --> Retrieve["Retrieval Module"]
    Retrieve --> Vector["Vector Database"]
    API --> LLMClient["LLM Client"]
    LLMClient --> Provider["External LLM Provider"]

    Client -->|"Upload document"| API
    API -.->|"Optional async ingestion"| Queue["Job Queue / Job Store"]
    Queue -.-> Worker["Ingestion Worker"]
    Worker -.-> Vector

    API -.-> Telemetry["Metrics / Structured Logs / Traces"]
    Worker -.-> Telemetry
    Telemetry --> Observe["Observability Platform"]
    Probe["External Synthetic Prober"] -->|"Test /ask end-to-end"| Edge
    Probe -.-> Observe
```

**Important:** Boxes represent *logical responsibilities*, not mandatory microservices. `Retrieval Module` and `LLM Client` may run inside one application. A queue and worker are optional until async ingestion is needed. The cloud compute platform is not finalized.

### 3.3 Proposed Kubernetes deployment extension (conditional)

```mermaid
flowchart LR
    Dev["Source Repository"] --> CI["GitHub Actions: test / scan / build"]
    CI --> Registry["Image Registry"]
    CI --> PR["Approved GitOps Manifest PR"]
    PR --> Git["GitOps Repository"]
    Git --> Argo["Argo CD"]
    Argo --> Cluster["Kubernetes Cluster"]
    Registry -.-> Cluster
    Cluster -->|"Application metrics"| Prom["Prometheus"]
    Prom --> Grafana["Grafana"]
    Prom --> AM["Alertmanager"]
    AM --> Owner["Responder / Runbook"]
```

**Deployment decision — updated 20/10/2026:** Kubernetes on three self-managed EC2 instances and Argo CD are selected. This is Kubernetes on EC2, not plain EC2 without Kubernetes. Initial topology is one control plane and two workers; no control-plane HA claim. Bootstrap, etcd/PKI recovery and AWS integration must be validated.

## 4. Reliability Components and Ownership

| Component / contract | Responsible | Phuc's role |
|---|---|---|
| AWS compute, IAM, networking, Terraform | Lan | Review failure domains and runtime capabilities. |
| CI, security scanning, image publishing | Tuong Van | Define promotion handoff to deployment configuration. |
| RAG API, Vector DB interaction, ingestion | Tran Phu | Specify health endpoints, error semantics, test injection points. |
| Prometheus, Grafana, Phoenix, telemetry storage | Kiet | Specify required SLI metrics, alerts, and evidence. |
| SLOs, incident policy, probes, GitOps, chaos tests | **Phan Dinh Phuc** | Design, implement in later phases, coordinate validation. |

**Shared contracts:** Health routes and RAG errors must be implemented in the application; Phuc owns their specifications and end-to-end verification. Kiet owns telemetry infrastructure; Phuc owns SLO semantics and reliability alert policy. All changes to system-level deployment decisions require team review.

## 5. Health Check Architecture

| Check | Example interface | Meaning | Action on failure |
|---|---|---|---|
| Liveness | `GET /health/live` | Process is running and not irrecoverably stuck. | Container restart may be appropriate. |
| Readiness | `GET /health/ready` | This instance can safely receive new traffic. | Stop routing new traffic to the instance. |
| Startup (optional) | `GET /health/startup` | Application initialization has completed. | Delay liveness/readiness enforcement during startup. |
| Dependency diagnostics | `GET /health/deps` | Bounded status of Vector DB / LLM dependencies. | Investigate; do not blindly restart all pods. |
| Synthetic user journey | `POST /ask` via test client | End-to-end ability to answer a known test question. | Record user-impacting failure and potentially alert. |

**Proposed HTTP contract:** Return `200` for a passing check; `503` (or another documented non-2xx response) when unhealthy. Protect internal diagnostic details from public clients. Use strict timeouts on dependency probes.

### Probe rules

- **Do not call the external LLM provider in liveness.** External outage must not create a restart storm.
- Readiness primarily reflects **local ability to serve** and necessary initialization; any checks of shared dependencies must be carefully justified to avoid removing every instance at once.
- Kubernetes readiness removes unready Pods from normal Service traffic routing; it **does not by itself restart containers**.
- A healthy Pod is **not proof** that `/ask` succeeds. Use synthetic monitoring and request-level SLIs.
- For EC2/ECS, translate these contracts into the platform's load-balancer or task/container health mechanisms.

### Health flow

```mermaid
flowchart TD
    Check["Platform health check"] --> Type{"Which check?"}
    Type --> Live["Liveness"]
    Type --> Ready["Readiness"]
    Live -->|"Repeated failure"| Restart["Restart affected container"]
    Ready -->|"Failure"| Out["Stop sending new requests to instance"]
    Type --> Start["Startup (if needed)"]
    Start --> Init["Wait for initialization within limit"]
    UserTest["Synthetic /ask"] --> SLI["Independent end-to-end signal"]
```

## 6. SLI/SLO Architecture (Provisional)

SLO targets below are **initial design candidates**, **not approved commitments**. Final values require user-impact discussion and representative measurements.

| User journey | SLI specification | Proposed target / window | Data source |
|---|---|---|---|
| `/ask` availability | Good eligible query requests / all eligible query requests | **99%** over rolling **28 days** | Prefer edge/Ingress counters plus application metrics. |
| `/ask` latency | Eligible requests completed successfully with a full answer in **≤15 s** / all eligible requests | **95%** over rolling **28 days** | End-to-end response duration metric. |
| Document ingestion (optional) | Eligible documents indexed and searchable in **≤5 min** / all eligible documents | **95%** over an agreed window | Job status and completion timestamps. |

### Event definitions and measurement boundaries

- `eligible request`: a valid query received at the publicly measured service boundary. Exclude client-invalid requests by a documented rule, **not** by quietly removing service failures.
- `good availability event`: request completes with a valid API-level result, not a server-side error/timeout.
- `bad availability event`: server failure, service/unavailable response, upstream timeout, or a missing completion where it can be measured.
- HTTP `200` with an empty or malformed response **may be bad** if it violates the published API contract; answer **factual correctness** is evaluated separately by the LLMOps team.
- For streaming responses, clearly separate **time to first token** and **time to complete answer**. The above latency candidate uses full completion.
- Server-only instrumentation cannot see requests dropped by the Ingress. Combine it with edge and/or synthetic signals where possible; document coverage gaps.

### Error budget

For a request-based availability SLO:

```text
SLI                  = good_eligible_requests / total_eligible_requests
allowed_error_ratio  = 1 - SLO_target
error_budget_events  = total_eligible_requests * allowed_error_ratio
budget_consumed      = observed_bad_requests / error_budget_events
```

Example: With 10,000 eligible requests and a 99% SLO, up to 100 bad events fit within the budget. With 60 bad events, 60% of the budget has been consumed. Low traffic and missing data require explicit handling.

### Error budget policy (initial proposal)

- **Within budget:** Continue approved changes with release verification.
- **Rapid burn / at risk:** Investigate user impact, limit high-risk releases, prioritize mitigation.
- **Budget exhausted:** Pause nonessential risky changes, address primary failure sources, document exceptions and ownership.
- **Review:** Use weekly engineering reviews, update SLO targets only with evidence and team agreement.

## 7. Observability and Alerting Interfaces

| Signal | Proposed metric / source | Primary owner |
|---|---|---|
| Request good/bad outcomes | `rag_requests_total{route,outcome}` | Tran Phu + Kiet |
| End-to-end query latency | `rag_request_duration_seconds_bucket{route,le}` | Tran Phu + Kiet |
| Dependency timeout/failure | `rag_dependency_requests_total{dependency,outcome}` | Tran Phu + Kiet |
| Ingestion completion/failure | `rag_ingestion_jobs_total{status}` | Tran Phu + Kiet |
| Platform health | `up`, restart count, pod/task status, node/container resources | Lan + Kiet |
| Trace correlation | trace ID and request ID in structured logs/traces | Tran Phu + Kiet |
| Synthetic journey | Synthetic success, failure, and duration | Phuc + Kiet |

Metric names are **proposals**; they must match the final application instrumentation. Avoid high-cardinality labels such as `user_id`, `document_id`, free-form queries, and `request_id`. Keep diagnostic IDs in logs/traces under appropriate privacy controls.

### Alert strategy

1. **GD3 — Basic operational alerts:** app/probe down, monitoring target missing, elevated error rate. Separate notification failures from application failures.
2. **GD4 — SLO-based alerts:** use burn rate derived from the agreed SLO and multiwindow, multi-burn-rate conditions.
3. **Routing:** warning/ticket for slow sustained degradation; urgent page-equivalent notification for fast, significant error-budget burn.
4. **Actions:** every alert links to a dashboard and runbook; deduplicate related notifications.

For a **99% SLO** (allowed error ratio `0.01`), a starting fast-burn rule may require error ratio `> 14.4 * 0.01` in **both 1h and 5m** windows; a slower rule may require `> 6 * 0.01` in **both 6h and 30m** windows. These thresholds must be **evaluated for expected traffic** and are not substitutes for detecting full outages of low-traffic services. A separate synthetic check can help with low-traffic visibility without inflating the real-user SLI.

## 8. Failure Handling and Recovery

| Failure | Detection | First-line mitigation | Recovery verification |
|---|---|---|---|
| API process crash | Runtime events, probe failure | Platform restart/recreate; maintain desired replica count if supported | Ready instance + successful `/ask`. |
| API instance unready | Readiness failure | Stop routing to instance; inspect reason | Readiness restored and request success. |
| External LLM timeout | Dependency metrics, logs, synthetic failure | Deadline, bounded retry/backoff for safe requests; clear fallback/error | Completion time and success rate recover. |
| Vector DB unavailable | Retrieval errors and probe result | Avoid unbounded retries; recover dependency; human escalation | Retrieval works; no retry storm. |
| Ingestion worker crash | Job state / worker events | Bounded retries with idempotency and failed-job handling | Document searchable; no duplicate indexing. |
| Unhealthy new release | Release annotation, SLI regression | Revert approved GitOps commit / platform rollback | Version, health, and user journey verified. |

**Safety constraints:** limit retries, prevent parallel destructive remediation, make operations idempotent where relevant, establish human fallback, and verify recovery through a user journey (not just `Running` state). Restoring an image does **not** automatically roll back database migrations or data changes.

## 9. GitOps Deployment Flow (GD5; Kubernetes-dependent)

```mermaid
sequenceDiagram
    actor Developer
    participant CI as CI / Security Gates
    participant Registry as Image Registry
    participant Git as GitOps Repository
    participant Argo as Argo CD
    participant K8s as Kubernetes
    participant Obs as SLO Monitoring
    Developer->>CI: Merge application changes
    CI->>CI: Test, scan, build
    CI->>Registry: Push immutable image tag/digest
    CI->>Git: Propose image digest update (PR)
    Developer->>Git: Review and approve manifest PR
    Argo->>Git: Watch approved desired state
    Argo->>K8s: Reconcile Deployment
    K8s->>Obs: Expose health and service metrics
    Obs-->>Developer: Validate rollout / alert on regression
```

**Policies:** do not put plaintext secrets in Git; use protected review/merge rules; prefer immutable image digests; keep application and deployment ownership clear; record revision for rollback. An unhealthy rollout requires an explicit revert/rollback decision (unless a separately designed and tested automatic rollback mechanism exists).

## 10. Chaos and Reliability Validation (GD6–8)

Experiments run only in an approved **staging/test environment** with test data and a documented abort/cleanup plan.

| Experiment | Hypothesis | Fault injection | Proof / evidence |
|---|---|---|---|
| Single API Pod lost | Other instances keep serving; controller restores desired state. | Delete one test Pod with replicas configured. | Pod events, available replicas, query success, recovery time. |
| LLM provider delay | Requests time out within a bounded deadline without retry storm. | Mock LLM returns delayed/error responses. | Latency, errors, retry count, alert, recovery. |
| Vector DB interruption | RAG fails predictably and recovers after dependency returns. | Temporarily disconnect test DB / inject controlled errors. | Dependency error metrics, logs, restored retrieval. |
| Bad application image | Deployment issues become detectable and reversible. | Deploy a deliberately unhealthy test revision. | Rollout state, alert/health, revert, functional check. |

**Experiment lifecycle:** Hypothesis → Baseline → Limit blast radius → Inject fault → Observe detection → Recover → Verify user journey → Record result and improvement action.

Report **detection time** and **recovery time** for each run; calculate MTTD/MTTR only after multiple runs. Distinguish actual service recovery from mere process restart. For synthetic demonstration with limited history, do not claim a 28-day SLO has been proven.

## 11. Milestones and Deliverables

| Phase / deadline | Phuc deliverable | Evidence |
|---|---|---|
| GD1 — 04/10 (overdue) | `docs/engineering/gitops/sre-architecture.md`, health design, reliability strategy | Reviewed diagrams and contracts. |
| GD2 — 11/10 | Health endpoints and basic health monitoring | HTTP tests, runtime/probe results. |
| GD3 — 18/10 | Service health monitoring and basic alerts | Metrics, firing/resolving alert test. |
| GD4 — 25/10 | SLI/SLO definitions and burn-rate alerts | SLO doc, queries, alert rule tests. |
| GD5 — 01/11 | GitOps reconciled deployment | Argo CD sync/health, approved update and revert. |
| GD6 — 08/11 | Controlled failure injection | Experiment plans and raw results. |
| GD7 — 15/11 | Reliability and recovery validation | Measurements, failures, improvement decisions. |
| GD8 — 22/11 | Final SRE/Chaos documentation | Report, runbooks, integrated demo checklist. |
| GD9 — 29/11 | Final demonstration | End-to-end validated evidence. |

Dates are taken from the current team plan; this file does **not** indicate that milestones have been completed.

## 12. Open Decisions / Blockers

| Decision | Owner(s) | Needed by | Status |
|---|---|---|---|
| Compute platform: self-managed Kubernetes on 3 EC2 | Lan + Phuc | 1 control plane + 2 workers; size/network/bootstrap details pending | **Selected 20/10/2026; not deployed** |
| Public `/ask` route, HTTP error schema, streaming mode | Tran Phu | GD2–3 | **Open** |
| Is ingestion async? Queue and worker runtime? | Tran Phu + Lan | Before ingestion SLI | **Open** |
| SLO thresholds and what counts as good/bad | Phuc + Tran Phu + team | GD4 | **Proposed** |
| Metrics endpoints/names, Prometheus access and retention | Kiet + Tran Phu | GD3–4 | **Open** |
| Image registry, tag/digest, manifest promotion method | Tuong Van + Lan + Phuc | GD5 | **Open** |
| Chaos test environment and safe rollback authority | Lan + team | GD6 | **Open** |

## 13. GD1 Architecture Acceptance Criteria

- [ ] System boundary and two critical user journeys documented.
- [ ] Component diagram and owners reviewed by the team.
- [ ] Health-check contract accepted by the RAG developer.
- [ ] SLO specifications, assumptions, and measurement gaps documented.
- [ ] Alerting, recovery, GitOps, and chaos flows described.
- [ ] Deployment platform dependency and unresolved decisions explicitly recorded.
- [ ] Architecture document submitted via PR; team feedback resolved.

## 14. Related Documents (to be written in later phases)

- `docs/engineering/gitops/health-checks.md` — Endpoint contracts, probes, and test cases.
- `docs/engineering/gitops/reliability-strategy.md` — SLI/SLOs, policy, dependency and failure analysis.
- `docs/engineering/gitops/slo.md` — Approved SLI/SLO definitions, measurements, and review process.
- `docs/engineering/gitops/alerting.md` — Alert rules, severity and notification routing.
- `docs/engineering/gitops/runbooks/` — Diagnosis, mitigation, and escalation procedures.
- `docs/engineering/gitops/chaos/` — Hypotheses, safety plans, execution logs, and results.
- `docs/engineering/gitops/architecture.md` — GitOps repository, Argo CD, drift and rollback details.

### Reference basis

This proposal applies concepts from **Google SRE Workbook, Chapters 2–7** (Implementing SLOs; SLO Engineering Case Studies; Monitoring; Alerting on SLOs; Eliminating Toil; Simplicity) to the team's project plan. The architecture, thresholds, metrics names and ownership contracts are **project proposals**, not direct prescriptions from the book.
