# Reliability Strategy — Enterprise RAG Platform

**Environment contract — 20/10/2026:** use [three-environment acceptance matrix](../../architecture/environments.md). Keep production on its approved release while dev/staging change; all SLI ratios and alert windows are evaluated for one environment/traffic class. Scope faults to staging resources and monitor production; node/SG/CNI/etcd failures share the cluster failure domain.

> **Cập nhật quyết định 20/10/2026:** người dùng chốt Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker) và Argo CD; bỏ EKS. Các ví dụ/platform alternatives cũ bên dưới giữ bối cảnh lịch sử, không mở lại lựa chọn nền tảng. Baseline chưa có HA control plane; cấu hình/replica và SLO chưa được nghiệm thu. Đọc [baseline ba EC2](../infrastucture/kubernetes-on-ec2.md) và [AWS constraints](../../architecture/aws-account-constraints.md).

> **Status:** Draft / Proposed design — not yet approved or implemented  
> **Owner:** Phan Dinh Phuc — GitOps, SRE & Chaos Engineering  
> **Project:** RAG + DevSecOps + LLMOps + Observability  
> **Phase:** GD1 — SRE Architecture, Health Checks & Reliability Strategy  
> **Last updated:** 2026-10-11  
> **Reviewers:** Lan (Infrastructure), Tuong Van (DevSecOps), Tran Phu (LLMOps), Kiet (Observability)

## 1. Purpose and Decision Status

This document defines **how the team will evaluate, defend, and improve the reliability of the RAG application**. It complements the [SRE architecture](README.md#reliability-contract) and [health-check specification](health-checks.md).

Reliability in this project means that a user can complete a critical task successfully and within an acceptable time—not merely that a container is `Running`, a Kubernetes Pod is `Ready`, or a monitoring endpoint responds with `200`.

**Design goals**

1. Define user-facing SLIs, provisional SLOs, and a written error-budget policy.
2. Specify failure handling, recovery constraints, and ownership for critical dependencies.
3. Describe monitoring and alerting requirements shared with the Observability team.
4. Establish safe GitOps release, incident response, and chaos-validation policies.
5. Turn reliability measurements into concrete engineering decisions.

**Non-goals at GD1**

- Guaranteeing any availability percentage before representative measurements exist.
- Deploying Prometheus, Kubernetes, Argo CD, or a complete chaos platform from this document alone.
- Treating HTTP success as proof of factual accuracy, grounding, or faithfulness of LLM answers.
- Requiring microservices, a queue, a service mesh, or multi-region failover without a demonstrated need.

> **Platform decision — 20/10/2026:** self-managed Kubernetes on three EC2 instances and Argo CD are selected. One control plane plus two workers is a lab topology; control-plane recovery is part of the plan, not an HA claim.

---

## 2. Design Principles and Source Rationale

| Google SRE Workbook chapter | Core principle | Strategy decision |
|---|---|---|
| **2 — Implementing SLOs** | SLOs are user-centric, measurable, and actionable. | Define eligible/good/bad events, observation boundaries, and an error-budget policy. |
| **3 — SLO Engineering Case Studies** | Begin with useful, simple objectives; inspect real user impact. | Start with `/ask`, add synthetic checks and scheduled SLO reviews. |
| **4 — Monitoring** | Monitor symptoms first; retain diagnostics for investigation. | Metrics for service outcomes, logs/traces for root cause, probes for outside-in checks. |
| **5 — Alerting on SLOs** | Alert on significant, ongoing error-budget consumption. | Basic alerts first, then multiwindow/multi-burn-rate rules with low-traffic safeguards. |
| **6 — Eliminating Toil** | Eliminate repeated manual recovery without creating new risk. | Native workload recovery, bounded retry, reproducible releases, human fallback. |
| **7 — Simplicity** | Reduce unnecessary components and failure pathways. | One clear online query path, documented dependencies, one owner for each retry policy. |

**Guiding hierarchy:**

```text
User journey succeeds?
    -> Can we measure the result reliably?
        -> Is the target being met?
            -> Is the error budget being consumed too quickly?
                -> What is the safest mitigation?
                    -> Did the user journey recover?
                        -> What should we change permanently?
```

## 3. System Boundary and Critical User Journeys

### 3.1. User journeys

| Priority | Journey | Completion criterion | Main failure sources |
|---|---|---|---|
| **P0 — first objective** | Ask a question (`/ask`) | Eligible request receives an API-valid, complete answer within the chosen deadline. | Edge/API failure, Vector DB unavailability, LLM timeout, resource exhaustion. |
| **P1 — when implemented** | Upload and ingest a document | Eligible document is successfully indexed and retrievable by the deadline. | Extraction/embedding failure, worker crash, queue backlog, Vector DB write error. |
| **Supporting** | Deploy a new version | Approved version rolls out and can serve the critical journey without unacceptable degradation. | Bad release, wrong configuration, readiness failure, schema incompatibility. |

The **online `/ask` path** is the first SLO boundary. Ingestion is handled as a separate pipeline SLI to avoid hiding an indexing failure behind a successful HTTP upload acknowledgment.

### 3.2. Dependency model

```mermaid
flowchart LR
    User[User / Client] --> Edge[Ingress / Public API Endpoint]
    Edge --> API[RAG API]
    API --> Retrieve[Retrieval Module]
    Retrieve --> Vector[Vector Database]
    API --> LLM[LLM Client]
    LLM --> Provider[External LLM Provider]
    API -.-> Queue[Optional Queue / Job Store]
    Queue -.-> Worker[Ingestion Worker]
    Worker -.-> Vector
    API -.-> Telemetry[Metrics / Logs / Traces]
    Worker -.-> Telemetry
    Synthetic[Synthetic Probe] --> Edge
```

Each box is a **logical role**, not necessarily a distinct deployed microservice. The team should confirm the exact service inventory and operational ownership before GD3.

### 3.3. Failure domains and principles

- **Shared dependency:** Two healthy API replicas can both fail to answer queries if they use the same unavailable Vector DB or LLM provider.
- **Retry amplification:** Retries across multiple tiers can multiply traffic during an outage. Assign a single primary retry owner and use an overall request deadline.
- **Separation of concerns:** Platform checks control local process recovery; synthetic checks and SLIs measure the complete user journey.
- **No circular startup dependency:** Do not make API liveness depend on an external service that in turn requires the API for startup or configuration.
- **No implicit availability promise:** Two replicas are not enough to claim high availability unless capacity, routing, failure domains, and shared dependencies have been considered.

---

## 4. SLI/SLO Design — Provisional Objectives

Targets below are **design candidates**. This section is the detailed SLI/SLO source linked from the [GitOps/SRE overview](README.md#reliability-contract); the group must approve targets after collecting a baseline. A short demo is **not** evidence of meeting a 28-day SLO.

### 4.1. SLO candidates

| Service / journey | SLI specification | Proposed SLO | Measurement window | Priority |
|---|---|---|---|---|
| RAG query availability | Good eligible `/ask` requests / total eligible `/ask` requests | **99%** | Rolling **28 days** | P0 |
| RAG query latency | Eligible `/ask` requests with a **successful, complete answer in <=15 s** / total eligible `/ask` requests | **95%** | Rolling **28 days** | P0 |
| Document ingestion, optional | Eligible documents **indexed and searchable in <=5 min** / total eligible documents | **95%** | To be agreed; candidate rolling **7 days** | P1 |

Latency SLI counts unsuccessful requests as **not good**. This prevents failures being dropped from the latency denominator and avoids improving the latency score simply by failing slow queries. Also report p95/p99 completion time as **diagnostic metrics** where useful; a percentile chart and an event-ratio SLO are not identical definitions.

### 4.2. Request eligibility and good/bad events

An *eligible request* is a valid user query that reaches the **selected SLI measurement boundary**, ideally the public edge. Set an explicit policy for client-invalid requests; exclude them only when the rule is documented and consistently implemented.

| Event | Availability | Latency | Notes |
|---|---|---|---|
| Valid query, API-valid complete answer, <=15 s | Good | Good | Assumes the answer contract has been validated. |
| Valid query, API-valid complete answer, >15 s | Good | Bad | Slow request still consumes latency budget. |
| 5xx / server-side processing failure | Bad | Bad | Includes failures caused by downstream dependencies. |
| Upstream LLM timeout or Vector DB timeout | Bad | Bad | Do not label provider failure as a successful user response. |
| `200` with missing/invalid required response fields | Bad when contract violated | Bad | Requires application-level outcome classification. |
| Invalid input rejected by documented client-validation rule | Excluded from eligible population | Excluded | Count separately for operational diagnosis. |
| Request blocked before reaching API | Bad **if observable and eligible** | Bad | Needs Ingress/client-side measurement; application counters alone may miss it. |
| Client disconnect / cancellation | Explicit policy needed | Explicit policy needed | Classification depends on who caused cancellation and user impact. |
| Synthetic check | **Separate signal** | **Separate signal** | Do not silently mix with real-user events. |

**Important distinction:** A valid API response is not necessarily a faithful answer. **Answer correctness, retrieval relevance, faithfulness, and RAGAS evaluation** belong to Tran Phu's LLMOps quality work; they may become quality SLIs in a later iteration but are not assumed by the initial availability SLO.

**Streaming decision:** If `/ask` uses SSE/token streaming, define *time to first token* and *time to full answer* separately. This document's latency candidate uses **full answer completion**. The exact HTTP path and response schema are still pending confirmation.

### 4.3. Specification vs implementation

- **SLI specification:** What the user experiences (good query response, full answer within threshold, indexed document by deadline).
- **SLI implementation:** Where and how these events are collected (Ingress metrics, application counters, job timestamps, or external prober).
- **Coverage gap:** Application-only metrics miss failures that never reach the application. Log, proxy and synthetic signals complement each other but must not be blended into one numerator without explicit weighting and boundaries.

**Proposed metric contract**, to be reviewed with Tran Phu and Kiet:

```text
rag_requests_total{route="/ask",outcome="good|bad"}
rag_request_duration_seconds_bucket{route="/ask",le="..."}
rag_dependency_requests_total{dependency="vector_db|llm",outcome="..."}
rag_ingestion_jobs_total{status="completed|failed|..."}
synthetic_rag_check_success{scenario="ask_smoke"}
```

These are **custom metric name proposals**, not existing instrumented data. The `rag_requests_total` SLI series must increment **once per eligible request** with exactly one terminal outcome. For latency SLI implementation, additionally export an explicit count of *good-within-15s* events or derive an equivalent, validated count from the chosen boundary; verify that errors and timeouts remain in the denominator. Avoid labels containing user IDs, document IDs, raw prompts, or request IDs.

### 4.4. Error-budget arithmetic

For request-based availability:

```text
availability_sli       = good_requests / total_eligible_requests
allowed_bad_fraction   = 1 - availability_slo
allowed_bad_events     = total_eligible_requests * allowed_bad_fraction
observed_bad_events    = total_eligible_requests - good_requests
budget_consumed_ratio = observed_bad_events / allowed_bad_events
budget_remaining       = allowed_bad_events - observed_bad_events
burn_rate              = observed_bad_fraction / allowed_bad_fraction
```

**Worked example — illustrative data, not measured:**

- SLO = 99%, so allowed bad fraction = **1%**.
- 10,000 eligible `/ask` requests within a defined window permit **100** bad events.
- After 60 bad events, observed availability = **99.4%**; **60%** of budget is consumed and **40 requests** of budget remain.
- If recent observed error ratio is **6%**, the instantaneous/selected-window burn rate is **6x** relative to the 99% SLO.

On a rolling, request-based SLO, total traffic changes as the window moves; budget is calculated using the **actual eligible requests in that same window**. The number of remaining allowable bad events can be fractional as a mathematical threshold, even though events are discrete. Handle `total_eligible_requests = 0`, missing metrics and low-traffic intervals as distinct **no-data / insufficient-sample** states, not 100% success.

### 4.5. Reporting windows

- **Operational SLO:** rolling 28 days, chosen for consistent weekday/weekend composition.
- **Weekly review:** operational action items, notable incidents, budget trends.
- **Quarterly summary:** long-term engineering and capacity priorities, when data is available.
- **Short-duration demo:** a separate, explicitly labeled experimental window; never claim it proves 28-day compliance.

Prometheus must retain sufficient raw or recorded history for any 28-day calculation. Retention and recording-rule design are shared with Kiet.

---

## 5. Error Budget Policy — Proposed Team Agreement

### 5.1. Actions by service state

| State | Trigger / interpretation | Proposed team action | Responsible role |
|---|---|---|---|
| **Healthy** | SLO met; no meaningful high-burn condition | Continue reviewed releases; keep normal tests and monitoring. | Developers + SRE |
| **At risk** | Fast/slow burn-rate alert or recurring user-impacting incident | Triage incident; evaluate impact, reduce risky changes, consider rollback, prioritize a reliability fix. | SRE coordinates; service owner fixes |
| **Exhausted** | Measured budget consumed >=100% over agreed window | Suspend nonessential high-risk changes until mitigation/review; prioritize reliability defects and recovery work. | Team lead + service owner + SRE |
| **Measurement unreliable** | Data missing, low sample, broken instrumentation | Diagnose observability; rely on independent probe/user reports; **do not** declare success from missing data. | Kiet + Phuc + Tran Phu |

A deploy freeze is a **team decision**, not an automatic side effect of reaching a numeric threshold. Critical security patches or reliability repairs may still proceed with explicit approval and rollback plans.

### 5.2. Exception and escalation process

1. Phuc identifies the issue using SLI results, synthetic monitoring, and incident evidence.
2. Tran Phu assesses application behavior; Kiet validates telemetry; Lan checks infrastructure; Tuong Van inspects release/CI context.
3. The team selects mitigation and names the incident owner.
4. Any exception to the release restriction requires a documented reason, approver, risk acceptance, and verification plan.
5. After recovery, the team creates a short incident review and tracks corrective work.

### 5.3. Change and review rules

- Do **not** change the SLO target merely to hide an outage or quiet an alert.
- Review initial SLO definitions frequently (candidate: monthly), then less often when mature.
- Compare known incidents and user complaints against SLI drops. Improve SLI coverage when a user-facing failure is invisible to the objective.
- Record target changes, rationale, measurement method, reviewers, and effective dates in the future `docs/engineering/gitops/slo.md`.

---

## 6. Monitoring, Alerting and Diagnosis Strategy

### 6.1. Signal hierarchy

| Layer | Questions answered | Candidate signals | Owner |
|---|---|---|---|
| **User journey** | Can a user query successfully? | `/ask` good/bad, full-completion latency, synthetic check | Phuc (definition), Tran Phu + Kiet (instrumentation) |
| **Application** | Which dependency or stage is failing? | LLM/Vector DB timeout rate, queue backlog, structured errors | Tran Phu + Kiet |
| **Runtime** | Is a workload stalled or restarting? | Replica readiness, restarts, CPU/memory, job failures | Lan + Kiet |
| **Tracing / diagnosis** | Where was the delay introduced? | Request/trace ID, Phoenix traces, service logs | Kiet + Tran Phu |
| **Release context** | Did a deployment precede the incident? | Image digest, Git SHA, Argo CD sync/health, deploy annotation | Tuong Van + Phuc |

`up == 1` proves that Prometheus can scrape a target; it does **not** prove the user journey is healthy. Likewise, liveness/readiness probes are runtime controls, not the SLO measurement itself. See [health-checks.md](health-checks.md).

### 6.2. Alert evolution by milestone

**GD3 — basic alerts (18/10):** Application externally unavailable, repeated request failures, and monitoring target no-data. Distinguish *application down* from *metrics exporter unreachable*.

**GD4 — SLO-aware alerts (25/10):** Use multiwindow, multi-burn-rate rules on a verified eligible-request error ratio. Suggested starting logic for **99% SLO**:

| Alert level | Long window | Short window | Burn rate threshold | Equivalent error ratio threshold |
|---|---|---|---|---|
| Fast burn / urgent | 1 hour | 5 minutes | 14.4x | >14.4% |
| Slow burn / urgent | 6 hours | 30 minutes | 6x | >6% |
| Slow sustained / ticket | 3 days | 6 hours | 1x | >1% |

The principle is that **both the long and short window must exceed the applicable threshold**. The shorter window helps stop an alert when the problem is no longer active. Thresholds are **starting examples adapted from Google SRE Workbook Chapter 5**; production suitability depends on traffic and the team's response expectations.

Pseudocode (not a ready-to-deploy Prometheus rule):

```text
fast_burn = (error_ratio_1h > 14.4 * 0.01)
        AND (error_ratio_5m > 14.4 * 0.01)
slow_burn = (error_ratio_6h > 6 * 0.01)
        AND (error_ratio_30m > 6 * 0.01)
urgent_alert = fast_burn OR slow_burn
```

**Low traffic:** One failure among very few requests can create an extreme apparent burn rate; zero requests may hide total unavailability. Combine request-rate signals with **separate** synthetic checks, minimum-sample awareness, and actionable business impact. Synthetic requests must not silently pad the real-user SLI denominator.

### 6.3. Alert hygiene

- Every actionable alert should include **service, symptom, severity, runbook, dashboard, and owner**.
- Group/deduplicate alerts from the same incident; avoid paging separately for every failing replica when the impact is shared.
- Suppress less urgent notifications when a higher-severity alert represents the same incident.
- Avoid long `for:` durations as a substitute for SLO burn-rate logic: they can delay detection of severe outages and reset on intermittent failures.
- Keep noisy resource alerts informational unless linked to user impact, capacity danger, or a well-defined response.
- Test expression behavior using recorded/synthetic time series before promoting rules.

---

## 7. Failure Model, Mitigation and Recovery

### 7.1. Primary failure scenarios

| ID | Scenario | Detection | First response / mitigation | Recovery proof |
|---|---|---|---|---|
| **F-01** | API process exits or deadlocks | Runtime event, liveness probe, external check | Restart affected instance by platform policy; escalate repeated crashes | Ready/healthy + successful `/ask`; no repeat crash |
| **F-02** | One API instance not ready | Readiness fails | Remove instance from new traffic; inspect init/config/resources | Readiness restored + edge request success |
| **F-03** | LLM provider timeout | Dependency timeout metric, `/ask` latency, synthetic failure | Apply deadline, safe bounded retry/fallback or clear error; investigate provider | Full `/ask` returns within policy; error ratio recovers |
| **F-04** | Vector DB unavailable | Retrieval failures, dependency metrics | Avoid retry storm; restore DB/network; human escalation if needed | Known test retrieval and `/ask` pass |
| **F-05** | Ingestion worker crash/job poison | Job failures, backlog age, heartbeat/progress | Bounded retries, idempotency, failed-job review | Document is indexed exactly as expected |
| **F-06** | High load / resource saturation | p95/p99 latency, CPU/memory, 429/5xx, backlog | Rate limit, adjust concurrency/capacity, protect dependencies | Latency and success signals recover |
| **F-07** | New release breaks requests | Deploy marker, error-rate regression, synthetic check | Halt rollout and revert approved code/config revision | Correct revision, healthy rollout, `/ask` passes |
| **F-08** | Monitoring target fails | `up=0`, scrape or pipeline error | Inspect telemetry path; use independent checks | Metric collection restored and gaps documented |

### 7.2. Defense-in-depth controls

**Timeouts and retry**

- Define a maximum end-to-end deadline for `/ask`; each dependency call consumes part of that budget.
- Retry only transient, safe/idempotent operations; use **bounded attempts**, exponential backoff with jitter, and a concurrency cap where needed.
- Do not retry independently at every layer. Guard against amplification and provider rate limits.
- When the LLM provider is unavailable, **return a clear controlled failure** rather than a fake successful answer. Any degraded mode must be documented and measurable.

**Workload recovery**

- Kubernetes option: use startup/readiness/liveness probes and Deployment reconciliation as specified in `health-checks.md`; validate replica capacity and failure domains.
- ECS/EC2 option: map the same contracts onto actual task/service-manager and load-balancer health behavior; document semantic differences.
- Keep **external dependency outages out of liveness** so they do not create mass restarts.
- Worker retry requires job-state ownership and idempotency. A restarted process does not prove an ingestion job finished correctly.

**Release recovery**

- Promote an immutable image version/digest after CI and security checks.
- Require review of the GitOps manifest change before deployment where supported.
- Validate rollout against probes **and** real/synthetic `/ask` performance; stop or revert a harmful rollout.
- Reverting application Git state does **not** automatically roll back database schema migrations or changed data.

**Human fallback**

- Use manual escalation for uncertain/dangerous remediation, repeated failure, missing telemetry, potential data loss, or actions affecting multiple workloads.
- Record actions and verify restored user behavior before closing the incident.

### 7.3. Recovery flow

```mermaid
flowchart TD
    Detect[Detect symptom / SLO impact] --> Assess[Identify blast radius and risk]
    Assess --> Decision{Safe predefined action?}
    Decision -->|Yes| Mitigate[Bounded automatic or guided mitigation]
    Decision -->|No| Human[Escalate to incident owner]
    Mitigate --> Verify[Verify readiness and critical /ask journey]
    Human --> Verify
    Verify --> Result{Recovered?}
    Result -->|Yes| Review[Record evidence and root-cause follow-up]
    Result -->|No| Human
```

**Do not equate "Pod recreated" with "service recovered."** Measure whether the important user journey succeeds again.

---

## 8. GitOps and Deployment Reliability (GD5, Conditional)

For Kubernetes, the proposed responsibility split is:

```text
Source change
  -> GitHub Actions (test, SAST/SCA, build, image scan)
  -> Immutable image in registry
  -> Reviewed image-digest change in GitOps repository
  -> Argo CD reconciles Kubernetes desired state
  -> Health checks + SLI / synthetic verification
  -> Accept release, investigate, or revert Git state
```

**Controls:** protected PR review, reproducible manifests, image pinning, separate secrets management, runtime access least privilege, drift visibility, and documented rollback authority.

If infrastructure instead uses ECS/EC2, preserve **versioned declarative deployment and auditable promotion**, but do not label a non-Kubernetes pipeline "Argo CD GitOps" without a compatible runtime and integration. Record the agreed alternative in an Architecture Decision Record.

The **release owner** is Tuong Van for CI/security, Lan for runtime infrastructure, and Phuc for GitOps/rollout reliability. Review the handoff before implementation.

---

## 9. Chaos Engineering and Reliability Validation

### 9.1. Experiment safety contract

Experiments are restricted to an **approved staging/test environment** with test data. Each experiment must specify:

1. Hypothesis and expected user-facing behavior.
2. Baseline traffic and starting health state.
3. Fault mechanism, duration, affected components, and **blast-radius limit**.
4. Abort conditions, rollback command/owner, and a maximum execution window.
5. Metrics, logs, traces, and timestamps to capture.
6. Recovery verification and a written pass/fail result.

Do not inject destructive failures into shared production resources or external services without authorization. Prefer a mock LLM and isolated test Vector DB.

### 9.2. Initial experiment matrix

| Test | Hypothesis | Controlled fault | Key measurements | Pass criteria (proposed) |
|---|---|---|---|---|
| **CH-01: API replica loss** | Another ready replica can serve `/ask`; desired replicas recover. | Delete one disposable Pod in staging, **only if Kubernetes is selected**. | Available replicas, request success, replacement time. | Query remains accessible (given sufficient capacity); replica restored. |
| **CH-02: LLM timeout** | API terminates requests within a configured deadline and does not retry without limit. | Delay/fail mock LLM responses. | Request error ratio, completion time, retries, alert behavior. | Bounded failure + visible SLI impact + clean recovery. |
| **CH-03: Vector DB outage** | Failure is detected without restarting all API instances. | Temporarily block isolated test DB connection. | Liveness, dependency errors, synthetic outcome, recovery. | Liveness remains local, errors observable, `/ask` recovers after restore. |
| **CH-04: Bad deployment** | Reverting the approved deployment revision restores the user journey. | Deploy a deliberately failing application revision in staging. | Image digest, deploy/rollback times, `/ask` success. | Desired version restored and end-to-end check passes. |

**Important:** Deleting a Pod validates **controller reconciliation**, not liveness-triggered restart. To test liveness, make the liveness endpoint fail on an isolated disposable instance and inspect kubelet restart events.

### 9.3. Measurement definitions

```text
detection_delay       = time_detected - time_fault_started
alert_delay           = time_alert_fired - time_fault_started
recovery_time         = time_user_journey_restored - time_fault_started
manual_interventions  = count of human actions necessary to restore service
```

For **one run**, report the measured delays rather than calling them MTTD or MTTR. Calculate **MTTD** and **MTTR** only across a documented collection of comparable incidents or repeat runs, with clear start/end definitions. Include workload volume, error percentage, and any SLI impact in the test window.

**Acceptance standard:** No experiment passes solely because Pods return to `Running`; the user-facing verification must succeed and logs/metrics must corroborate the result.

---

## 10. Operational Process, Toil and Simplicity

### 10.1. Incident workflow

```text
Signal detected
  -> Confirm impact (metrics / synthetic / user report)
  -> Assign incident owner and severity
  -> Assess blast radius and recent changes
  -> Execute safe mitigation or rollback
  -> Validate the critical user journey
  -> Record timeline, error-budget cost, root cause, follow-up tasks
```

Draft runbooks under `docs/engineering/gitops/runbooks/` when operational scenarios are implemented. Each runbook must identify symptoms, commands or dashboard views, rollback steps, safety checks, escalation owner, and verification.

### 10.2. Toil reduction policy

Track repeated manual tasks in the project's issue tracker or an operations log:

| Candidate toil | Proposed intervention | Measurement |
|---|---|---|
| Manually restarting the same API process | Fix root cause; use native runtime restart | Restarts requiring human action/week |
| Repeating failed ingestion jobs by hand | Bounded retry + durable job status | Manual reprocesses/week |
| Hand-editing deployment config | Reviewed versioned configuration / GitOps | Manual deployment steps/release |
| Triaging duplicate alerts | Grouping, severity policy and runbooks | Nonactionable alerts/week |

Prefer **eliminating the underlying recurring fault** to endlessly automating cleanup of its symptoms. Measure estimated human minutes saved and new risks introduced by automation; build only when benefit justifies implementation and maintenance.

### 10.3. Architectural simplicity review

Before adding a service, queue, cache, sidecar, controller, or new monitoring stack, ask:

- Which measurable requirement cannot be met by the current architecture?
- Does the new component add a critical dependency, retry layer, or failure domain?
- Can existing components or native platform capabilities solve the problem more simply?
- How will the component be operated, upgraded, observed, and recovered?
- Can a new team member explain the full `/ask` call graph and deploy process?

---

## 11. Ownership and Cross-Team Contract

| Area | Lead | Required handoff to Phuc |
|---|---|---|
| Infrastructure / AWS / Terraform | **Lan** | Deployment platform decision, failure domains, workload restart support, test environment. |
| CI/CD and security | **Tuong Van** | Image registry/digest, security gates, approved release promotion flow. |
| RAG application / LLMOps | **Tran Phu** | `/ask` contract, health routes, outcome metrics, timeouts, injectable mock dependencies, worker status. |
| Observability / FinOps | **Kiet** | Prometheus scrape/retention, dashboards, synthetic probe data, alert routing, trace correlation. |
| Reliability objectives / GitOps / chaos | **Phan Dinh Phuc** | SLI definitions, error budget policy, runbook expectations, GitOps validation, experiment plans/results. |

**Shared design decisions require review by affected owners.** The SRE owner should not change an application contract, security gate, or infrastructure platform unilaterally.

## 12. Phase Plan and Deliverables

| Phase / deadline | Scope owned by Phuc | Evidence / deliverable | Status |
|---|---|---|---|
| **GD1 — 04/10** | SRE boundary, health-check design, reliability strategy | [GitOps/SRE overview](README.md), `health-checks.md`, **this file**, design review | **Documentation draft; review pending** |
| **GD2 — 11/10** | Health endpoints and basic service checks | Endpoint tests, runtime health configuration, command output | **Implementation not verified** |
| **GD3 — 18/10** | Service monitoring and basic alerting | Scrape evidence, basic rules, alert test | Planned |
| **GD4 — 25/10** | SLI/SLO and actionable alerting | Approved `slo.md`, error-budget rules, Grafana SLO panels | Planned |
| **GD5 — 01/11** | GitOps / release reliability | GitOps PR, sync, health and rollback evidence | Planned / depends on platform |
| **GD6 — 08/11** | Chaos and recovery experiments | Hypotheses, approved fault injection, raw observations | Planned |
| **GD7 — 15/11** | Reliability validation | Repeated test results, detection/recovery times, action items | Planned |
| **GD8 — 22/11** | Final SRE/Chaos documentation | Final reliability report, runbooks, integrated demo script | Planned |
| **GD9 — 29/11** | Final demonstration | End-to-end evidence of monitored failure and validated recovery | Planned |

Deadlines come from the team plan. A document being created does **not** mean the phase's implementation or sign-off is complete.

---

## 13. Minimum Definition of Done (GD1)

- [ ] Critical journeys and external dependencies reviewed by the team.
- [ ] `99% / 28d` availability and `95% <=15s / 28d` latency confirmed as **provisional** targets, or replaced with documented alternatives.
- [ ] Eligible, good and bad event definitions reviewed with Tran Phu and Kiet.
- [ ] Error-budget response policy discussed and named owners identified.
- [ ] Failure scenarios, safe mitigation and user-facing recovery verification documented.
- [ ] Kubernetes vs ECS/EC2 decision recorded (or explicit blocker accepted).
- [ ] Health-check strategy is aligned with [`health-checks.md`](health-checks.md).
- [ ] Review feedback resolved via Pull Request; no unverified claims marked as completed.

## 14. Open Questions and Risks

| Item | Why it matters | Owner | Current state |
|---|---|---|---|
| Self-managed Kubernetes on 3 EC2 | Probe/GitOps controls apply; bootstrap/PKI/etcd recovery must be added. | Lan + Phuc | **Selected 20/10/2026; validation pending** |
| `/ask` exact path and streaming behavior | Defines eligibility, completion time, and safe test contract. | Tran Phu | **Open** |
| Good/bad request contract | Determines whether API 200 with invalid payload is counted bad. | Tran Phu + Phuc | **Open** |
| Ingestion model and job deadline | Determines optional pipeline SLI and idempotent retry design. | Tran Phu + Lan | **Open** |
| Real-user metrics at edge | Determines SLI coverage for requests that never reach the API. | Kiet + Lan | **Open** |
| Prometheus retention and test data | Determines whether 28-day reporting is possible. | Kiet | **Open** |
| Alert recipient and escalation method | Determines whether alerts are actionable. | Phuc + team | **Open** |
| Chaos staging isolation and stop authority | Required before introducing any controlled failure. | Lan + Phuc | **Open** |
| SLO target approval | Prevents treating guesses as business commitments. | Team / product representative | **Not approved** |

## 15. Related Documents and References

**Internal documents**

- [SRE architecture](README.md#reliability-contract) — Logical architecture and component boundaries.
- [Health checks](health-checks.md) — Endpoint contracts, runtime probes, and HC-01–HC-10 validation plan.
- `docs/engineering/gitops/slo.md` — Future approved SLO specifications and reporting definitions.
- `docs/engineering/gitops/error-budget-policy.md` — Future separately approved policy if the team decides to split the policy from this draft.
- `docs/engineering/gitops/alerting.md` — Future operational alert rules and notification routing.
- `docs/engineering/gitops/chaos/` — Future experiment plans and evidence.
- `docs/engineering/gitops/architecture.md` — Future GitOps implementation design.

**Reference basis:** *Google SRE Workbook*, Chapters 2–7: Implementing SLOs; SLO Engineering Case Studies; Monitoring; Alerting on SLOs; Eliminating Toil; Simplicity. The general SRE principles come from these chapters. The RAG architecture, targets, metric names, alert thresholds and test scenarios in this document are **project-specific proposals**, not direct guarantees or mandated settings from the book.

> **Implementation status:** No claim in this document implies that the described SLO, telemetry, runtime, GitOps or chaos controls have already been implemented or tested.
