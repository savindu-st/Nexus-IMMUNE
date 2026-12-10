# Phase 8 — Product and Pilot Readiness: Implementation Plan

**Version 1.0** · **2026-12-09**

| Field | Value |
|---|---|
| Status | **Implemented locally and verified** — see [`phase-8-report.md`](phase-8-report.md); owner sign-off and environment-dependent drills remain separate |
| Parent plan | [`docs/implementation-plan.md`](../implementation-plan.md) |
| Architecture | [`docs/architecture.md`](../architecture.md) v3.1, §3.2, §7, §10, §11, §13 |
| Phase | 8 — Product and pilot readiness |
| Entry state | Phase 7 signed off at `a0b1d2c`; migration head `0018`; `make verify-phase7` passes; Phase 7 findings published |
| Scheduling | Exit-gated; no calendar deadline |
| Owner decisions | §14 must be confirmed before any gate-affecting work |

> This plan turns Phase 8 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 8 makes IMMUNE **runnable by a reviewer and trustworthy to an operator**. It completes
> the operator console and Query contract, wires the real demo path through Compose, adds the
> real-WMS adapter boundary and pilot security, exercises the runbook, and assembles the pilot
> package.
>
> Phase 8 does **not** improve the detector, retrain models, reopen either holdout, change the
> frozen event contract, or claim real-WMS production readiness. The Phase 7 primary precision
> failure (0.665049), count-efficiency failure (−33.86%), profile-B shift finding (11.68
> points), learning exploratory result and performance finding (4,378.983 s) remain published
> unchanged and are carried into the pilot limitations.

## 1. Objective

Deliver a demo a reviewer can run from a clean checkout and a pilot package an operator can
trust:

1. **Complete the operator console.** A queue, case detail, evidence cards, provisional/final
   markers, plan revisions, capacity math, deferred/suppressed reasons, learning/fitness panel,
   audit view and scenario player. The console is API-driven and read-only for stock-changing
   decisions.
2. **Finalize the Query API.** Confirm cursor pagination on every collection endpoint, RFC 7807
   errors on every failure path, and CI validation of the UI against the committed Query
   OpenAPI contract.
3. **Make the demo turnkey.** `docker compose up --build --wait` seeds 7-day slices, plays all
   demo scenarios through the real gateway path, and leaves the UI with cases, plans, evidence,
   learning and audit data. The demo works offline.
4. **Implement the real-WMS boundary.** A read adapter for task context and an HTTP write
   adapter with credentials, external idempotency and query-before-retry. Verify it against a
   deterministic fake WMS, including timeout, lost acknowledgement and duplicate delivery.
5. **Add pilot security.** Generic OIDC bearer authentication, RBAC claim mapping, TLS
   termination, an external-secret provider abstraction, and audit-head anchoring.
6. **Complete pilot operations.** Archive-before-delete retention scheduling, backup/restore,
   managed-PostgreSQL PITR guidance, DLQ replay, projection rebuild and maintenance-window
   online swap, approval-SLA procedures, dashboards and alerts.
7. **Exercise the runbook.** Run the local drills, record Docker-only and managed-service drills
   as `pass` or `not_run`, and never claim an unexercised pass.
8. **Publish the pilot package.** Same images, managed PostgreSQL, OIDC, TLS, external secrets,
   backup/PITR, deployment guidance and a Kubernetes/Helm path that is documented, not built.
9. **Make the final assisted-mode decision.** A new ADR supersedes ADR-0022 only if a real
   shadow period supplies the required evidence. Otherwise real-WMS assisted writes remain
   **NO-GO** and the adapter is recorded as contract-verified against a fake WMS only.
10. **Satisfy the definition of done.** `make eval` produces the demo evaluation report and
    `make verify-replay` passes; the full Phase 7 statistical report remains the signed
    evidence and is not re-scored. `make verify-phase8` passes, audit replay works, runbook
    drills pass or are explicitly `not_run`, and the known-limitations section is complete.

## 2. Entry conditions and Phase 7 carry-over

Phase 8 starts only when `docs/phases/phase-7-report.md` is signed off and the Phase 7 gate is
recorded. Both hold as of 2026-12-09.

| Existing state | Phase 8 treatment |
|---|---|
| Phase 7 signed off at `a0b1d2c`; `make verify-phase7` passes; **87** DB tests, **355** non-DB tests, head `0018` | Input. Do not rerun or reopen the holdout |
| Primary holdout precision **0.665049** (0.618932–0.708738) → **fail**; recall **0.856250** (0.815625–0.893750) → pass | Publish unchanged in the demo, pilot package and known limitations. No detector tuning in Phase 8 |
| Count efficiency **−33.86%** (95% CI −56.76% to −12.04%) → **fail** | Publish unchanged. The pilot package must not claim value superiority |
| Profile-B holdout precision **0.548293**, recall **0.786458**; precision drop **11.6755 points** → **finding** | Report profile A/B separately in the demo; no merged claim |
| Reference workload **4,378.983 s** (72.98 min) → **finding**; 600 s target missed | Carry the finding. Phase 8 does not claim the evaluation performance target; optional remediation is separate |
| Learning-on/frozen/strong-baseline identical; learning holdout **sealed**; result **exploratory** | Keep sealed. Do not open it without a separate signed access record. Do not claim learning lift |
| Stress/chaos **partial by owner deferral** (50×/100× load and Docker notification/WMS-ack drills) | Close them in Phase 8 if the owner reverses the deferral; otherwise keep the partial finding explicit |
| UI is a minimal stdlib server-rendered page (`src/immune/ui/placeholder.py`); Query API has 30+ endpoints | Complete the console; validate every UI call against the Query OpenAPI; keep the UI API-only |
| `contracts/openapi/query.v1.yaml` exists; FastAPI generates a separate app schema; no conformance test | Add a path/method/schema conformance check and RFC 7807 tests |
| Compose workers are stubs: worker idles, simulator emits nothing, scenario player not wired | Add a deterministic scenario player, a seed job and a maintenance role; keep the process boundaries real |
| WMS is the in-memory `StubWmsWriter`; task context is JSON-file only; ADR-0022 says **NO-GO** for real WMS | Add HTTP read/write adapters, a fake WMS harness and a shadow-period harness; keep real-WMS writes disabled |
| `IMMUNE_AUTH_MODE=demo` header only; OIDC returns `AUTH_NOT_CONFIGURED`; no TLS, no secret provider | Add OIDC, RBAC mapping, TLS termination and env/file secret providers; demo stays explicit and localhost-only |
| `ops.retention_policy` exists; archive/DLQ/rebuild CLI exists; no retention scheduler and no online swap | Add a maintenance worker, scheduled archive-before-delete, backup/restore and a maintenance-window swap |
| Audit chain is local; no external anchor | Add an append-only anchor ledger and `immune-maintenance audit-anchor`; verify on demand |
| Runbook is a Phase 2–5 placeholder; threat model is Phase 0-scoped | Rewrite the runbook and threat model for demo and pilot; exercise the drills |
| CI has lint/type/unit/property/contract/golden/db/eval/detection/triage/learning/phase7/replay/compose/security | Add `ui`, `wms`, `pilot`, `demo` and `phase8` jobs; update branch protection |
| Event contract v1 is frozen; `sim_truth` is sealed by grants | No event change; no truth-contract change; keep the diagnostic limitation explicit |

### 2.1 Phase 7 findings that Phase 8 must not hide

- **Precision.** The primary holdout precision gate failed. The gap is unresolved cases: 0
  false positives and 138 unresolved on the primary cell. Phase 8 may improve evidence
  closure and UI visibility, but must not re-score the holdout or drop unresolved cases from
  the denominator.
- **Count efficiency.** Triage lost to the ABC baseline at the 1.0 budget. The demo may show
  the curve; it must label it a negative finding.
- **Distribution shift.** Profile-B precision drops 11.68 points, over the pre-registered
  10-point limit. The demo must show profile A and B separately.
- **Learning.** Phase 6/7 does not retrain detectors. The learning-on/off arms are identical by
  construction; the holdout is sealed. The console may show plumbing, not lift.
- **Performance.** The full reference workload misses 600 s. Phase 8 does not re-run or claim
  the evaluation target; it may add a separate demo-startup budget.
- **Chaos.** The 50×/100× load and Docker notification/WMS-ack drills are deferred. If they
  remain deferred, the Phase 8 gate records the same partial status rather than a pass.
- **Truth diagnostic.** The all-truth sweep reconstructs quantity and negative-available
  differences only. A full physical/observed lot-expiry ledger remains a separate decision
  (§14, item 12).

## 3. Scope

### 3.1 In scope

- Query API finalization: cursor pagination, RFC 7807, OpenAPI conformance, UI contract
  validation, examples and error catalogue.
- Operator console: queue, case detail, evidence, plan/capacity, deferred/suppressed reasons,
  learning/fitness, audit, scenario player, health and empty/error states.
- Demo-only scenario control endpoints and a deterministic scenario player.
- Seeded 7-day demo slices, a Compose `seed` job, a Compose `simulator` player and a turnkey
  `make demo-up`.
- Real-WMS read and write adapters, credentials, external idempotency, query-before-retry,
  timeout/unknown mapping, a fake WMS server and a shadow-period harness.
- OIDC verification, RBAC claim mapping, TLS termination, secret provider abstraction and
  audit-head anchoring.
- Retention scheduling, archive-before-delete, backup/restore, PITR guidance, DLQ replay,
  projection rebuild, maintenance-window online swap and approval-SLA procedures.
- Prometheus alert rules and a Grafana dashboard in a `pilot` Compose profile; metric-name
  validation in CI.
- Migration `0019` for the audit anchor ledger and the recovery-ledger drill kinds.
- ADRs, full runbook, threat model, demo script, known limitations, pilot package and
  Kubernetes/Helm path documentation.
- `make verify-phase8`, CI jobs, branch-protection entries, `immune:phase8` Compose and a
  Phase 8 report.

### 3.2 Out of scope

- New detector families, model retraining, V-detector/clonal evolution, or any change to the
  frozen detector arm.
- Reopening the detection or learning holdout; post-unseal tuning; changing the Phase 7
  protocol, matcher, thresholds or calibration.
- Event-contract changes. Query API v1 stays backward compatible; a breaking change requires
  v2 and N-1 support under ADR-0007.
- Multi-warehouse, broker, cluster deployment, autoscaling, multi-tenant routing or a new
  database role.
- A full physical/observed lot-expiry ledger unless the owner decides GO in §14; that would be
  a separate truth-contract increment with its own migration and gate.
- Claiming real-WMS production readiness without a real site shadow period and a superseding
  ADR.
- Replacing the simulator with a live WMS read feed. The read adapter supplies task context
  only; the demo remains simulated.
- A Streamlit rewrite unless the owner chooses it in §14. The existing UI is already
  API-driven, dependency-free and testable.
- Solving the Phase 7 precision/count-efficiency findings as a Phase 8 gate. They are carried
  as published limitations; remediation is a separate track.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event timestamps; simulated time only; the demo is offline.
- The demo runs through Docker Compose on one host; the pilot is one instance with managed
  PostgreSQL.
- A real WMS site may not be available in this environment. The adapter contract is verified
  against a fake WMS; a real shadow period is recorded `not_run` unless a site is supplied.
- A managed PostgreSQL PITR environment may not be available. The local `pg_dump`/`pg_restore`
  drill is required; managed PITR is documented and recorded `not_run` if absent.
- OIDC is generic (issuer, audience, JWKS). No vendor-specific identity provider is required
  for the gate; a local RSA/JWKS fixture is the test IdP.
- TLS is terminated at a reverse proxy in the `pilot` Compose profile. The application binds
  localhost only; the demo stays HTTP on localhost.
- Secrets are injected as environment variables or mounted files in the demo/pilot profiles.
  A managed secret manager is documented as the production path, not implemented as a
  vendor client.
- Audit anchoring is an append-only local ledger plus an optional file/webhook sink. No
  blockchain or managed audit service is required.
- Retention is 90 days by default; archive-before-delete; the application role never receives
  `DELETE`.
- The Phase 7 findings, the sealed learning holdout and the synthetic-simulator limitation
  remain true throughout Phase 8.

### 3.4 Tooling and dependencies

- **No new UI runtime.** Keep the stdlib server-rendered UI unless §14 decides otherwise. This
  avoids a browser build step and a new dependency; the UI remains API-only.
- **OIDC:** add `pyjwt[crypto]` (or an equivalent maintained JWT library) and pin it in
  `uv.lock`. Use a local JWKS fixture in tests; no network at test time.
- **Observability:** add Prometheus and Grafana only in the `pilot` Compose profile, with
  pinned images. The demo stack stays lean.
- **Backup:** use the `pg_dump`/`pg_restore` clients already present in the PostgreSQL image;
  no new Python dependency.
- **New test markers:** `ui`, `wms`, `pilot`, `demo`, `phase8`, `runbook`.
- **New Make targets:** `test-ui`, `test-wms`, `test-pilot`, `test-demo`, `test-phase8`,
  `test-openapi`, `runbook-drills`, `demo-up`, `demo-down`, `demo-reset`, `pilot-up`,
  `pilot-down`, `verify-phase8`.
- **New CI jobs:** `ui`, `wms`, `pilot`, `demo`, `phase8`.

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D8.1** | Query API v1 finalization | Cursor pagination on every collection, RFC 7807 on every error, OpenAPI conformance test, examples |
| **D8.2** | Operator console | Queue, case, plan, learning, audit and scenario pages; UI contract test; accessibility and empty/error states |
| **D8.3** | Turnkey demo | `docker compose up --build --wait` seeds and plays 7-day slices; all demo scenarios; offline; two-run hash equality |
| **D8.4** | Scenario player | Deterministic player, demo-only control API, pause/resume/reset, persisted offset, audit trail |
| **D8.5** | Real-WMS adapters | HTTP task-context and write adapters; external idempotency; query-before-retry; fake-WMS fault tests |
| **D8.6** | Assisted-mode evidence | Shadow-period harness and report; zero invariant violations; final ADR (GO fake-WMS test; real-WMS GO only with real-site evidence, otherwise NO-GO) |
| **D8.7** | Pilot security | OIDC verification, RBAC mapping, TLS proxy, secret provider, audit anchor; negative tests |
| **D8.8** | Pilot operations | Retention scheduler, archive-before-delete, backup/restore, PITR guidance, DLQ, projection swap, approval SLA |
| **D8.9** | Dashboards and alerts | Prometheus rules and Grafana dashboard in the `pilot` profile; metric-name validation |
| **D8.10** | Runbook drills | Local drills pass; Docker/managed drills `pass` or `not_run`; no unexercised claim |
| **D8.11** | Documentation and pilot package | Full runbook, threat model, demo script, known limitations, deployment/security/backup/assisted-mode/Kubernetes docs |
| **D8.12** | ADRs and migration `0019` | ADR-0031..0037; audit anchor ledger; recovery drill kinds; grants and invariant tests |
| **D8.13** | Verification and CI | `make verify-phase8`, CI `ui`/`wms`/`pilot`/`demo`/`phase8`, `immune:phase8`, branch protection |
| **D8.14** | Phase 8 report and sign-off | `docs/phases/phase-8-report.md` with every gate `pass`/`fail`/`finding`/`not_run` |

### 4.1 Traceability to the delivery plan

| Delivery-plan Phase 8 work | This plan |
|---|---|
| UI: queue, case detail, evidence cards, provisional/final markers, plan revisions, capacity math, deferred/suppressed reasons, audit view, fitness/learning panel, scenario player | §5.2 (UI), with API support in §5.1 |
| API: finalize Query OpenAPI, cursor pagination, RFC 7807, validate UI against the Query contract in CI | §5.1 (API) |
| Documentation: architecture, event contract, evaluation protocol, ADRs, runbook, demo script, known limitations | §5.7 (DOC) |
| Operations: one-command Compose with seeded 7-day slices; 90-day retention with archive-before-delete and tested restore; DLQ, projection rebuild, approval-SLA procedures; dashboards and alerts | §5.3 (DEMO), §5.6 (OPS) |
| Pilot package: same images, managed PostgreSQL, OIDC, external secrets, TLS, backup/PITR; document the Kubernetes/Helm path; assisted-mode go/no-go and shadow evidence | §5.4 (WMS), §5.5 (SEC), §5.7 (DOC) |
| Final verification: `make eval`, `make verify-replay`, runbook drills, definition of done | §5.8 (VER), §12 |

### Phase 8 exit gate

- [ ] The Query API v1 contract is final; every collection endpoint has cursor pagination and
      every error path returns RFC 7807 `application/problem+json`. Bounded configuration lists
      (detectors, learning status) may return a complete documented list. The FastAPI app and
      the committed spec agree on paths, methods and named schemas in CI.
- [ ] Every UI API call appears in the Query or demo OpenAPI; the UI contract test fails on an
      unknown path or missing schema. The UI imports no domain, application or adapter module.
- [ ] The console renders the queue, case detail, evidence cards, provisional/final markers,
      plan revisions, capacity math, deferred/suppressed reasons, learning/fitness, audit and
      scenario pages from seeded data. It has empty, error and unavailable-API states.
- [ ] `docker compose up --build --wait` from a clean checkout seeds and plays all demo
      scenarios without manual steps; the UI shows cases, plans, evidence, learning and audit
      data; the demo works offline.
- [ ] The scenario player is deterministic: two runs of the same scenario produce the same
      canonical action-log and state hashes; pause/resume/reset is idempotent; reset never
      deletes the event log or audit rows.
- [ ] The real-WMS write adapter passes fake-WMS tests for success, timeout, lost
      acknowledgement, duplicate delivery, 5xx, 409 and malformed response; a retry never
      double-writes; query-before-retry is exercised; credentials never appear in logs.
- [ ] The real-WMS read adapter supplies expected GTINs with timeouts, retries, cache and an
      explicit degraded mode; no task reference or GTIN enters an event field that the frozen
      contract forbids.
- [ ] The shadow-period harness records zero unapproved writes, 100% evidence cards, approval
      SLA and shadow/assisted parity on the fake WMS. A real-site shadow period is recorded
      `not_run` if no site exists; real-WMS assisted writes remain **NO-GO**.
- [ ] OIDC mode rejects missing, expired, wrong-issuer, wrong-audience, wrong-algorithm and
      unknown-role tokens; the demo header is refused in OIDC mode; RBAC and separation of
      duties still hold; approver identity remains confined to the approval audit table.
- [ ] TLS is terminated at the pilot proxy; the app is not publicly exposed; HSTS and security
      headers are set; the demo remains localhost-only HTTP.
- [ ] Secrets come from environment or mounted files in the pilot profile; missing required
      secrets fail closed; the secret scan is clean; no token, password or key appears in logs,
      reports, images or fixtures.
- [ ] The audit chain verifies; the anchor ledger is append-only; an anchor/head mismatch is
      detected and reported as an incident; `audit_anchor_ok` is exposed.
- [ ] Retention is dry-run by default; `--apply` requires the maintenance credential; every
      deleted range has a verified archive with a matching SHA; the application role still has
      no `DELETE`; a failed archive aborts the delete.
- [ ] Backup/restore restores a fresh database, replays to the same state hash and verifies the
      audit head and anchor. Managed PITR is documented; if no managed instance exists it is
      recorded `not_run`.
- [ ] DLQ replay, archive restore, projection rebuild and the maintenance-window online swap
      are exercised. The swap records from/to schemas, expected/actual hashes, status and
      rollback; no zero-downtime claim is made.
- [ ] Approval-SLA escalation and expiry are visible in the console and metrics; there is no
      auto-approval; a missed SLA is an alert, not a silent queue.
- [ ] Dashboards and alerts cover ingest, lag, finalization, corrections, approvals/SLA, DLQ,
      audit chain/anchor, retention, projection swap, WMS unknown and notification fallback.
      Every alert expression names a metric that exists.
- [ ] The local runbook drills pass: DLQ replay, archive restore, retention dry-run/apply,
      projection rebuild/swap, backup/restore, audit anchor verify and approval SLA. Docker
      notification/WMS-ack drills and 50×/100× load are `pass` or explicitly `not_run` with the
      owner decision recorded.
- [ ] `make eval` produces the demo evaluation report and `make verify-replay` produces
      identical hashes. The full Phase 7 statistical report remains the signed evidence and is
      not re-scored or reopened.
- [ ] `make verify-phase8` passes as a single target; `immune:phase8` is healthy; CI jobs and
      branch-protection entries are added.
- [ ] The Phase 7 precision failure, count-efficiency failure, shift finding, learning
      exploratory result, performance finding and chaos partial status are published unchanged
      in the demo, pilot package, report and known limitations.
- [ ] No event-contract change, no truth-contract change, no weakened safety invariant and no
      new database role. Any migration `0019` grant change is explicitly signed off.
- [ ] `docs/phases/phase-8-report.md` publishes the evidence, negative results, `not_run`
      items and limitations. The definition of done is satisfied.

The gate is met by evidence in `docs/phases/phase-8-report.md`, not by this plan.

**Gate outcome rule.** The local evidence is mandatory: console, Query contract, turnkey demo,
fake-WMS adapter tests, local OIDC/TLS/secret tests, local retention/backup/restore drills,
runbook drills and `make verify-phase8`. Environment-dependent evidence (real-site WMS shadow
period, managed PostgreSQL PITR, Docker notification/WMS-ack drills, 50×/100× load) is recorded
`pass` or `not_run` with an explicit owner sign-off. `not_run` never becomes a pass and blocks
any claim of real-WMS production readiness or managed-PITR readiness; it does not block the
local demo or the pilot package from being complete with recorded limitations.

## 5. Work breakdown

Work packages are ordered for parallel execution. Each package has a stable prefix for the
progress log and the report.

### 5.1 Query API finalization and contract (API)

**Goal.** Make the Query API a contract the UI can rely on, not a set of handlers that happen
to return JSON.

- **API1 — contract source of truth.** Keep `contracts/openapi/query.v1.yaml` as the published
  contract. Add `scripts/check_openapi.py` that:
  - validates the committed spec with `openapi-spec-validator`;
  - compares the FastAPI app's path/method set with the spec, excluding `/healthz`, `/readyz`,
    `/metrics`, `/v1/events` and framework docs; the gateway and demo-only routes are checked
    against their own specs;
  - asserts the named schemas used by the UI exist and are referenced by the matching
    operations;
  - fails on an undocumented route or a missing operation.
  Add `make test-openapi` and run it in the `contract` and `lint` CI jobs.
- **API2 — cursor pagination.** Audit every collection endpoint:
  `/v1/cases`, `/v1/cases/{id}/evidence`, `/v1/plans`, `/v1/runs/{run_id}/approvals`,
  `/v1/runs/{run_id}/control-commands`, `/v1/runs/{run_id}/alarms`,
  `/v1/runs/{run_id}/corrections`, `/v1/runs/{run_id}/learning/audits` and the learning list
  endpoints. Each must have a stable total order, opaque cursor, `limit` bounds and
  `next_cursor: null` at the end. Bounded configuration lists (detectors, families, status)
  may return a complete list with a documented bound.
  - Fix the alarms `family` filter: apply it before pagination, and derive `next_cursor` from
    the last returned filtered row. Add a property test that paged-with-filter equals
    unpaged-filtered for random data.
  - Reject malformed, stale or cross-run cursors with a 422 problem, not a 500.
- **API3 — RFC 7807 everywhere.** Ensure `application/problem+json` for 400, 401, 403, 404,
  405, 409, 415, 422, 429, 500 and 503. Every problem has `type`, `title`, `status`, `detail`
  and `instance`; no stack trace, SQL, secret or raw payload. Add a table-driven test that
  hits each failure class.
- **API4 — versioning.** Query v1 remains additive. If a breaking change is unavoidable, add
  `query.v2.yaml`, serve `/v2`, and keep `/v1` for N-1 under ADR-0007. Do not change the event
  contract.
- **API5 — UI contract.** Add `tests/integration/contract/test_ui_contract.py` that parses the
  UI's API calls and asserts each path/method is in `query.v1.yaml` or `demo.v1.yaml`, and that
  every field the UI reads is present in the referenced schema. The test fails on an unknown
  path, a missing schema or a removed field.
- **API6 — examples and errors.** Add request/response examples to the spec for the queue,
  case detail, evidence, plan, approval decision, outcome, audit verify, learning report and
  demo scenario controls. Document the error catalogue in `docs/api-errors.md`.

**Acceptance:** `make test-openapi test-contract test-api` pass; the UI contract test fails on
a deliberately unknown path; the alarms filter pagination test passes; every error class
returns `application/problem+json`.

### 5.2 Operator console (UI)

**Goal.** A reviewer can understand a case, its evidence, the plan and the audit trail without
reading Python.

- **UI1 — runtime decision.** Keep the existing dependency-free, server-rendered, API-driven
  UI. Refactor `src/immune/ui/placeholder.py` into `src/immune/ui/app.py` with small render
  functions and a `Handler` that dispatches pages. Do not add Streamlit unless §14 says so.
- **UI2 — queue.** `/` shows the run selector, status/archetype filters, cursor pagination,
  case age, provisional/final badge, severity, priority, action and approval due time. Empty
  state explains how to start the demo; API-unavailable state is explicit.
- **UI3 — case detail.** `/cases/{id}` shows the case key, status, first/last seen, finalization,
  canonical revision, severity, priority, action, execution mode, approval reference/role/due,
  reconciliation banner, action tasks, every evidence card (reason code, detector, π,
  baseline, shrinkage, state revision, aggregate version, state hash, GTIN/location/lot/qty,
  deadline), linked plan and audit entries.
- **UI4 — plan detail.** `/plans/{id}` shows the shift, revision, policy, plan hash, capacity
  math, selected/deferred/suppressed items, reason codes, priority, minutes, expiry and the
  guardrail result. A revision links to the previous plan; old plans are immutable.
- **UI5 — learning panel.** `/learning` shows mode, policy/config hash, fitness (count and
  cost), signature memory, checkpoints, promotions/retirements, censoring, audit coverage and
  IPW recall. It labels the result exploratory and links the sealed-holdout note.
- **UI6 — audit view.** `/audit` shows `audit_chain_ok`, `audit_anchor_ok`, the head hash, the
  latest anchor and a verify action. A failed verification is an incident banner, not a
  success state.
- **UI7 — scenario player.** `/scenarios` lists the demo scenarios, current run, offset,
  speed and status; start/pause/resume/reset call the demo-only control API. The UI proxies
  mutations server-side with a signed CSRF token and the demo admin header; no token or
  approver identity is exposed to the browser. In pilot mode the page is absent and the routes
  return 404.
- **UI8 — safety boundary.** The console is read-only for stock-changing decisions. Approvals
  and outcomes remain explicit API/CLI actions with an approver reference; the browser never
  holds or displays approver identity. This avoids a CSRF/auth bypass and keeps the Phase 5
  safety chain unchanged. A decision form is a post-pilot increment.
- **UI9 — quality.** Semantic HTML, labels, keyboard navigation, visible focus, sufficient
  contrast, no external fonts/CDNs, no JavaScript required. HTML is escaped; no raw payloads,
  tokens or PII. Add snapshot tests for each page and a fixture-API integration test.
- **UI10 — dependency rule.** The UI imports only the standard library and its own modules; it
  never imports `immune.domain`, `immune.application` or `immune.adapters`. Add an
  import-linter contract if the UI is not already covered.

**Acceptance:** all pages render from a seeded fixture; the UI contract test passes; the
accessibility smoke test passes; no external network asset; the dependency rule stays green.

### 5.3 Scenario player and turnkey demo (DEMO)

**Goal.** `docker compose up` gives a reviewer a living warehouse, not an empty database.

- **DEMO1 — scenario player.** Add `src/immune/application/scenario_player.py` with an explicit
  state machine (`idle`, `running`, `paused`, `completed`, `failed`). It reads a scenario
  definition, generates events deterministically through the existing simulator world, and
  appends them through the gateway `POST /v1/events` path with `X-Immune-Demo-Role: ingest`
  and deterministic idempotency keys. Simulated time drives pacing; wall-clock speed is a
  display multiplier only.
- **DEMO2 — persistence and resume.** Persist `scenario_id`, `run_id`, `last_offset`, `status`
  and `updated_at` in a small JSON state file under `IMMUNE_STATE_DIR` (default
  `/tmp/immune`). On restart, resume after `last_offset`; idempotency protects a replay from
  zero. Never delete events or audit rows to reset.
- **DEMO3 — demo scenarios.** Add `configs/scenarios/demo_7day_a.yaml` (all archetypes,
  legitimate patterns, normal putaway, one source outage), `demo_7day_b.yaml` (profile-B
  noise/shift) and `demo_7day_chaos.yaml` (missing scans, duplicates, out-of-order, late
  correction). Use 7 days, one-minute ticks, fixed seeds and the existing frozen event
  contract. Add `configs/scenarios/demo_legitimate.yaml` for the no-alarm control.
- **DEMO4 — seed job.** Add `immune-demo seed --scenario ... --out artifacts/demo` that
  generates and caches the dataset through the Phase 3 dataset code path. Compose runs it
  once after `migrate`; the simulator waits for it. The seed writes a manifest with scenario,
  seed, event count, truth hash and code version.
- **DEMO5 — Compose.** Add a `seed` one-shot service, a `simulator` service that runs the
  player, a `maintenance` service (optional profile), and a shared `immune-demo-data` volume.
  Keep `postgres`, `migrate`, `api`, `worker`, `control-writer` and `ui`. All services have
  health checks; the UI waits for API health; the simulator waits for seed completion.
  `docker compose up --build --wait` is the one command.
- **DEMO6 — demo control API.** Add `contracts/openapi/demo.v1.yaml` and
  `src/immune/adapters/api/demo.py`:
  - `GET /v1/demo/scenarios` — available scenarios and current status;
  - `GET /v1/demo/scenarios/{scenario_id}` — status, offset, speed, run id;
  - `POST /v1/demo/scenarios/{scenario_id}/start` — `{run_id, speed}`;
  - `POST /v1/demo/scenarios/{scenario_id}/pause`;
  - `POST /v1/demo/scenarios/{scenario_id}/resume`;
  - `POST /v1/demo/scenarios/{scenario_id}/reset` — starts a new run, never deletes.
  Require the `admin` role and `IMMUNE_ENV=demo`; do not register the router in pilot mode.
  Every mutation requires `Idempotency-Key` and writes an audit entry.
- **DEMO7 — offline and deterministic.** No network at runtime; no external assets; fixed
  seeds; sorted event order; two runs of the same scenario produce the same action-log/state
  hashes. Add a golden test for the 7-day demo slice or a reduced deterministic subset.
- **DEMO8 — make targets.** `make demo-up` (build + wait + seed + play), `make demo-down`,
  `make demo-reset` (new run id, no deletion), `make demo-status`.

**Acceptance:** clean-checkout Compose brings up a populated UI; start/pause/resume/reset work;
the 7-day slice completes within the demo budget; two runs hash-equal; no manual SQL.

### 5.4 Real-WMS adapters and assisted-mode evidence (WMS)

**Goal.** Replace the stub boundary with an adapter contract that can be connected to a real
WMS without weakening the control safety chain.

- **WMS1 — read adapter.** Add `src/immune/adapters/wms/http_task_context.py` implementing the
  existing `TaskContext` protocol:
  - `GET {base_url}/tasks/{task_ref}` returns `{"expected_gtin": "..."}`;
  - bearer token from `SecretProvider`; connect/read timeouts; bounded retries on 429/5xx with
    jitter; cache with TTL; TLS verification on;
  - 404/401/403/timeout return `None` and set an explicit degraded-mode flag; the substitution
    rule records the degradation, never a silent default;
  - no task reference, GTIN or response body is logged.
  Keep `JsonTaskContext` for offline demo/tests.
- **WMS2 — write adapter.** Add `src/immune/adapters/wms/http_writer.py` implementing
  `WmsWriter`:
  - `POST {base_url}/stock-commands` with `Idempotency-Key: <command.idempotency_key>`,
    `Authorization: Bearer <token>` and the bound action payload;
  - query-before-retry: `GET {base_url}/stock-commands/{idempotency_key}` first; if it exists,
    map the external state instead of posting again;
  - status mapping: 2xx/`applied` → `APPLIED`; 202/`pending` → `PENDING`; 409/duplicate →
    query and map; 5xx/429 → retry within policy then `UNKNOWN`; timeout/connection reset →
    `UNKNOWN`; 401/403 → `FAILED` with `wms_auth_failed`; malformed body → `UNKNOWN`;
  - `get(command_id)` uses the stored external reference when available and otherwise
    returns `None`; the durable idempotency lookup is the restart path;
  - never log the payload, token, target hash or parameters hash; log command id, key prefix
    and state only.
- **WMS3 — port check.** Confirm `WmsWriter.write`/`get` is sufficient. The adapter performs
  query-before-retry internally, so no port change is needed. If a separate `reconcile`
  method is added, update the protocol, the stub, the control service and the tests together.
- **WMS4 — fake WMS.** Add `tests/fixtures/fake_wms.py` with an HTTP server that supports
  create, lookup by idempotency key, duplicate delivery, lost acknowledgement (write succeeds,
  response lost), timeout, 5xx, 409, 401 and malformed response. Use it in unit and integration
  tests; no external network.
- **WMS5 — shadow harness.** Add `scripts/phase8_assisted_shadow.py` that runs the 7-day demo
  in shadow mode with the HTTP adapter against the fake WMS and records:
  - zero unapproved writes and 100% evidence cards;
  - approval SLA (due vs decided);
  - shadow/assisted parity on the fake WMS (same cases, same decisions, same counts);
  - retry/reconciliation counts, no double-write;
  - the exact adapter/config/code hashes.
  Write `artifacts/reports/phase8/assisted_shadow.json` and a Markdown summary.
- **WMS6 — go/no-go.** Add ADR-0037. **GO** for assisted mode against the fake WMS only if
  the shadow harness passes; **NO-GO** for a real WMS until a real-site shadow period supplies
  the same evidence and a superseding ADR is signed. Default control mode remains `shadow`.
  Do not enable real-WMS writes by configuration omission.

**Acceptance:** fake-WMS tests pass for every fault; retry never double-writes; the shadow
harness report is generated; the ADR records GO fake / NO-GO real unless real-site evidence
exists.

### 5.5 Pilot identity, transport and secrets (SEC)

**Goal.** The pilot profile is authenticated, encrypted and secret-managed; the demo remains
explicit and local.

- **SEC1 — OIDC.** Add `src/immune/adapters/api/oidc.py`:
  - verify JWT signature with an algorithm allowlist (RS256/ES256), `iss`, `aud`, `exp`,
    `nbf`, `iat` and a configurable clock skew;
  - fetch JWKS from `IMMUNE_OIDC_JWKS_URL`, cache by `kid`, refresh on an unknown `kid` with
    rate limiting; support a local JWKS file for tests/offline pilot;
  - reject `none`, HS256 and unknown keys; return RFC 7807 401 with `AUTH_REQUIRED` or
    `AUTH_INVALID`, never a stack trace;
  - extract an opaque `sub` and roles from `IMMUNE_OIDC_ROLE_CLAIM` (default `roles`).
- **SEC2 — RBAC mapping.** Add `configs/policy/auth.v1.yaml`:
  ```yaml
  version: auth.v1
  policy_version: policy.auth.v1
  role_claim: roles
  roles:
    viewer: [immune-viewer]
    supervisor: [immune-supervisor]
    controller: [immune-controller]
    qa: [immune-qa]
    manager: [immune-manager]
    admin: [immune-admin]
  default: deny
  ```
  Map claims to the existing role matrix; unknown claims deny. Separation of duties remains in
  policy and the database: requester ≠ approver, admin cannot approve stock writes, L3/L4
  role compatibility. The approver reference is the OIDC `sub`; cases/evidence carry role and
  approval reference only.
- **SEC3 — TLS.** Add `compose.pilot.yaml` with a pinned reverse proxy (Caddy or nginx) that
  terminates TLS, sets HSTS, CSP, `X-Content-Type-Options`, `Referrer-Policy` and a request
  body limit, and proxies only the API and UI. The app binds `127.0.0.1`; the proxy is the only
  published port. Add `scripts/pilot_tls_cert.sh` for a self-signed local certificate (never
  committed). Add `make pilot-up` / `make pilot-down`.
- **SEC4 — secrets.** Add a `SecretProvider` protocol and `EnvSecretProvider` /
  `FileSecretProvider` adapters. Support `IMMUNE_<NAME>_FILE` for Docker/Kubernetes secret
  mounts. Required pilot secrets fail closed at startup; the demo keeps only the explicit
  local password. Redact secret values from logs, problem details, metrics and reports. Add a
  secret scan and a test that a missing required secret refuses startup.
- **SEC5 — audit anchoring.** Add `immune-maintenance audit-anchor --database-url ...
  --run-id ... --sink file|stdout|webhook --out ...` (the audit credential comes from
  `IMMUNE_AUDIT_DATABASE_URL`):
  - compute the audit head hash, append a record with `run_id`, `anchor_seq`, `head_hash`,
    `prev_anchor_hash`, `anchored_at`, `sink`, `external_ref`;
  - write a JSON line to the sink; the file sink is demo evidence; the pilot requires an
    external sink (webhook/managed immutable store) and records the target. A webhook uses a
    bounded timeout and no secret in the URL;
  - `audit-anchor-verify` recomputes the head and compares it with the latest anchor; a
    mismatch is `audit_anchor_ok=false` and an incident, recorded as an `ops.recovery_drill`
    row (`audit_anchor`);
  - expose `immune_audit_anchor_ok` and include it in `/v1/runs/{run_id}/audit/verify`.
- **SEC6 — threat model.** Rewrite `docs/threat-model.md` for the pilot: add OIDC, TLS, secret
  manager, PITR, audit anchor, WMS adapter and scenario-player threats; keep the approver
  identity exception explicit; update residual risks.

**Acceptance:** OIDC negative matrix passes; demo auth is refused in OIDC mode; TLS probe
passes; missing secret fails closed; anchor verify detects a mismatch; threat model reviewed.

### 5.6 Operations, backup and runbook drills (OPS)

**Goal.** An operator can run, recover and audit the system without ad hoc SQL.

- **OPS1 — retention scheduler.** Add a `maintenance` role to `immune.workers.main` (or a
  dedicated `immune-maintenance-scheduler`) that runs archive-before-delete on a configurable
  interval:
  - default dry-run; `--apply` requires `IMMUNE_MAINTENANCE_DATABASE_URL`;
  - archive the eligible range, verify the SHA, then delete only covered offsets;
  - record an `ops.recovery_drill` row (`retention`) with status, reason and hashes;
  - a failed archive aborts the delete and increments an alert metric;
  - heartbeat and health check; no application-role `DELETE`.
- **OPS2 — backup/restore.** Add `scripts/pilot_backup.sh` and `scripts/pilot_restore.sh`:
  - `pg_dump --format=custom`, SHA-256, timestamp, run manifest;
  - restore into a fresh database, run migrations, verify event count, audit chain and anchor,
    replay to the same state hash, and record a `backup_restore` drill;
  - document managed PostgreSQL PITR (WAL archiving, retention, restore-to-timestamp, RPO 15
    minutes, RTO 1 hour, quarterly drill); record `not_run` if no managed instance exists.
- **OPS3 — projection rebuild and online swap.** Extend the Phase 7 headless rebuild:
  - rebuild into a fresh schema and verify the state hash;
  - add `immune-maintenance swap --from ... --to ... --run-id ...` for a maintenance window:
    quiesce the worker, verify expected/actual hashes, swap the schema/view pointer, resume
    the worker, record `projection_swap` in `ops.recovery_drill`, and provide a rollback;
  - add `projection_swap`, `audit_anchor` and `backup_restore` to the recovery-ledger drill
    types in `0019`;
  - document that this is a maintenance-window swap, not zero-downtime.
- **OPS4 — runbook drills.** Add `scripts/runbook_drills.sh` and `make runbook-drills`:
  - DLQ replay (`--reprocess`), archive restore, retention dry-run/apply, projection
    rebuild/swap, backup/restore, audit anchor verify and approval SLA;
  - run in-process/DB where possible; Docker-only drills are conditional and write `not_run`
    without Docker;
  - write `artifacts/reports/phase8/runbook_drills.json` with one status per drill.
- **OPS5 — dashboards and alerts.** Add `ops/observability/prometheus.yml`,
  `ops/observability/alerts.yml` and `ops/observability/grafana-dashboard.json`:
  - alerts for ingest stopped, consumer lag, watermark age, finalization lag, correction
    spike, open gaps, snapshot age, notification fallback, DLQ depth, approval SLA/expiry,
    unapproved-write attempt, evidence gap, audit chain break, audit anchor mismatch,
    retention failure, projection swap failure, WMS unknown and reconciliation open;
  - Grafana panels for the same signals plus case/plan/learning counts;
  - add a `pilot` Compose profile with Prometheus and Grafana; the demo stack stays lean;
  - add a test that every alert expression references a metric defined in
    `src/immune/observability/metrics.py` (or a documented exporter metric).
- **OPS6 — metrics audit.** Add missing gauges/counters: `immune_approvals_due`,
  `immune_approvals_expired_total`, `immune_approval_sla_breaches_total`,
  `immune_dead_letter_depth`, `immune_audit_anchor_ok`, `immune_retention_last_success_timestamp`,
  `immune_projection_swap_status`, `immune_scenario_offset`, `immune_wms_unknown_total` and
  `immune_ui_errors_total`. No operator, employee, user or device labels; no worker-level
  metrics; no free text.

**Acceptance:** retention dry-run/apply is archive-safe; backup/restore verifies hashes;
rebuild/swap/rollback pass; the drill report is written; alert rules validate; metrics have no
forbidden labels.

### 5.7 Documentation and pilot package (DOC)

**Goal.** A newcomer can run the demo, and an operator can deploy, secure, back up and recover
the pilot.

- **DOC1 — architecture.** Remove the Phase 8 placeholders in `docs/architecture.md`; document
  the console, WMS adapters, OIDC/TLS/secrets, retention scheduler, audit anchor, online swap,
  demo player and the updated gates. Add decisions D23 onward to §15.
- **DOC2 — event contract.** Confirm v1 is frozen; add a Phase 8 note that no event type,
  field or schema changed; run `make schemas` and assert no drift.
- **DOC3 — evaluation protocol.** Link the Phase 7 report and `docs/evaluation-at-scale.md`;
  publish the findings; do not re-run or re-score the holdout. Add a Phase 8 section that
  distinguishes demo/pilot metrics from evaluation gates.
- **DOC4 — runbook.** Replace `docs/runbook.md` with the full operational runbook: health,
  ingest, lag, finalization, corrections, approvals/SLA, DLQ, retention/archive/restore,
  projection rebuild/swap, audit chain/anchor, backup/PITR, TLS/OIDC/secrets, WMS, scenario
  player, incident response and drill schedule. Every procedure has a command and a first
  response.
- **DOC5 — demo script.** Add `docs/demo-script.md`: a 10-minute reviewer path with expected
  outputs, including the negative findings and the sealed holdout.
- **DOC6 — known limitations.** Add `docs/known-limitations.md` (or a README section) covering
  the Phase 7 failures, synthetic simulator, single node, lot-expiry diagnostic, learning
  holdout, real-WMS NO-GO, chaos partial, performance finding and demo-auth boundary.
- **DOC7 — pilot package.** Add `docs/pilot/README.md`, `deployment.md`, `security.md`,
  `backup-restore.md`, `assisted-mode.md` and `kubernetes-path.md`:
  - same images; managed PostgreSQL; OIDC; external secrets; TLS; PITR; network segmentation;
  - a documented Kubernetes/Helm path without a chart unless the owner asks;
  - a pilot readiness checklist and a rollback plan.
- **DOC8 — ADRs.** Add ADR-0031 (console/Query contract), ADR-0032 (WMS adapter),
  ADR-0033 (pilot identity/transport/secrets), ADR-0034 (audit anchor/backup/retention),
  ADR-0035 (online projection swap), ADR-0036 (scenario player), ADR-0037 (final assisted-mode
  and lot-expiry decision). Update `docs/adr/README.md`; keep ADR-0022/0028 and add
  supersession notes only where the decision actually changes.
- **DOC9 — README/status/progress.** Update the README quickstart, Phase 8 links, status report
  and `progress.md`; remove "Phase 8" placeholders that are now implemented.

**Acceptance:** docs tests pass; no "placeholder" claim remains for a completed area; every
runbook drill is linked; the pilot package has no secrets.

### 5.8 Final verification and gate (VER)

- **VER1 — `make verify-phase8`.** Add a single target covering lint, format, mypy,
  import-linter, unit, property, contract, golden, API, UI, WMS, pilot, demo, Phase 8, DB
  invariants, security, `migrate-check`, `test-openapi`, `runbook-drills`, `eval` and
  `verify-replay`. It must print a single completion line.
- **VER2 — CI.** Add `ui`, `wms`, `pilot`, `demo` and `phase8` jobs; keep `compose` and
  `security`. Add `phase8` to the branch-protection list once the owner enables it.
- **VER3 — Compose.** Build `immune:phase8`; run the demo profile and the pilot profile; probe
  `/healthz`, `/readyz`, `/metrics`, the UI pages, the audit verify and the scenario controls.
  Record all services healthy and the migration head.
- **VER4 — report.** Write `docs/phases/phase-8-report.md` with the evidence, gate table,
  `not_run` items, negative findings and sign-off. Do not claim a pass for an unrun drill.
- **VER5 — definition of done.** Walk the checklist in §12 and attach the evidence.

**Acceptance:** `make verify-phase8` passes as a single target; CI jobs are defined; Compose is
healthy; the report is signed off.

## 6. Contracts and data formats

### 6.1 Query API v1

- Base path `/v1`; JSON; RFC 7807 `application/problem+json` on errors.
- Cursor pagination: `limit` (1–100), opaque `cursor`, `next_cursor` (null at the end), stable
  total order, no offset drift.
- Authentication: demo header in `IMMUNE_AUTH_MODE=demo`; OIDC bearer in `oidc`. The role
  matrix is unchanged. Approver identity is not returned by any read endpoint.
- No breaking change. Additive fields are allowed; removals require v2 and N-1 support.
- The committed `contracts/openapi/query.v1.yaml` is the published syntax; the app conformance
  test is the enforcement.

### 6.2 Demo control API

- Separate `contracts/openapi/demo.v1.yaml`; only registered when `IMMUNE_ENV=demo`.
- Paths: `/v1/demo/scenarios`, `/v1/demo/scenarios/{scenario_id}`,
  `/v1/demo/scenarios/{scenario_id}/{start|pause|resume|reset}`.
- Auth: `admin` role. Mutations require `Idempotency-Key`; reset starts a new run and never
  deletes. Responses include `scenario_id`, `run_id`, `status`, `offset`, `speed`,
  `started_at`, `updated_at` and `last_error`.
- In pilot mode the router is not mounted; the paths return 404, not 403.

### 6.3 WMS adapter contract

Assumed external contract (documented in `docs/pilot/assisted-mode.md`):

```text
POST {base}/stock-commands
  Idempotency-Key: <command.idempotency_key>
  Authorization: Bearer <token>
  body: {command_id, action, target, parameters}
  -> 200/201 {status: applied|pending|failed|unknown, external_ref}
  -> 202 {status: pending, external_ref}
  -> 409 duplicate -> GET the key
  -> 5xx/429 -> retry with the same key

GET {base}/stock-commands/{idempotency_key}
  -> 200 {status, external_ref}
  -> 404 not found
```

The adapter maps only these statuses. A malformed body, timeout or connection reset is
`UNKNOWN`, never `APPLIED`. A 401/403 is `FAILED` with `wms_auth_failed` and no retry.
The idempotency key is stable across retries and restarts; a second command for one approval
is still rejected by the database.

### 6.4 Auth and RBAC config

`configs/policy/auth.v1.yaml` maps claim values to the six roles. Unknown claims deny. The
role matrix, separation of duties and approval-level rules remain in `configs/policy/control.v1.yaml`,
`docs/triage.md` and the database. OIDC `sub` is the approver reference; no email, name or
group is stored in events, cases or evidence.

### 6.5 Pilot configuration

Required pilot variables (names only; values from secrets):

```text
IMMUNE_ENV=pilot
IMMUNE_AUTH_MODE=oidc
IMMUNE_OIDC_ISSUER
IMMUNE_OIDC_AUDIENCE
IMMUNE_OIDC_JWKS_URL or IMMUNE_OIDC_JWKS_FILE
IMMUNE_OIDC_ROLE_CLAIM
IMMUNE_OIDC_ROLE_MAP
IMMUNE_DATABASE_URL
IMMUNE_MAINTENANCE_DATABASE_URL
IMMUNE_AUDIT_DATABASE_URL
IMMUNE_WMS_BASE_URL
IMMUNE_WMS_TOKEN_FILE
IMMUNE_TLS_CERT_FILE
IMMUNE_TLS_KEY_FILE
IMMUNE_SECRET_BACKEND=file
IMMUNE_SECRET_DIR=/run/secrets
```

The demo profile keeps `IMMUNE_AUTH_MODE=demo`, `IMMUNE_CONTROL_MODE=shadow` and the explicit
localhost password. The pilot profile fails closed when a required secret is missing.

### 6.6 Scenario definition

A scenario YAML has `name`, `version`, `run_id`, `seed`, `start`, `horizon_hours`,
`tick_minutes`, `policy`, `sources` and `items`. The player adds `speed` at runtime, not in the
file. The seed manifest records `scenario`, `seed`, `event_count`, `truth_hash`,
`manifest_hash`, `code_version` and `created_at`. Two runs with the same inputs produce the
same hashes.

### 6.7 Metrics and alerts

New metric names are listed in OPS6. Labels are bounded enums; no `run_id` on high-cardinality
counters unless the existing convention already uses it; no operator/employee/device labels.
Alert rules name only existing metrics; a CI test parses `alerts.yml` and checks the metric
names against `metrics.py` plus the documented exporter allowlist.

### 6.8 Audit anchor record

```json
{
  "run_id": "run-...",
  "anchor_seq": 1,
  "head_hash": "sha256:...",
  "prev_anchor_hash": null,
  "anchored_at": "2026-...Z",
  "sink": "file|stdout|webhook",
  "external_ref": "optional opaque id"
}
```

The ledger row is append-only. `audit-anchor-verify` recomputes the chain head and compares it
with the latest anchor; a mismatch is `AUDIT_ANCHOR_MISMATCH` and an incident.

### 6.9 Event contract

**Unchanged.** No new event type, field, enum or schema version. The frozen v1 contract and
the `sim_truth` isolation remain. `make schemas` must report no drift.

## 7. Migration `0019` and invariants

Migration `0019` is the only planned schema change. It is intentionally small and
safety-relevant; the grant changes require explicit owner sign-off (§14, item 8).

### 7.1 Alembic shape

- `migrations/ops/versions/0019_phase8_pilot.py`, `down_revision = "0018"`.
- Add `projection_swap`, `audit_anchor` and `backup_restore` to the
  `ops.recovery_drill.drill_type` check constraint (drop/recreate the constraint in the
  upgrade; restore the old set in downgrade).
- Create `audit.anchor`.
- Add triggers and grants.
- No new role, no event-log change, no truth change.

### 7.2 Tables

```sql
CREATE TABLE audit.anchor (
    run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
    anchor_seq bigint NOT NULL CHECK (anchor_seq > 0),
    head_hash text NOT NULL,
    prev_anchor_hash text,
    anchored_at timestamptz NOT NULL,
    sink text NOT NULL CHECK (sink IN ('file','stdout','webhook')),
    external_ref text,
    PRIMARY KEY (run_id, anchor_seq)
);
```

Index on `(run_id, anchor_seq DESC)`. No free text; `external_ref` is opaque and bounded.

### 7.3 Triggers and grants

- `audit.reject_anchor_change()` raises `ANCHOR_IMMUTABLE` on UPDATE/DELETE.
- `immune_audit`: SELECT, INSERT on `audit.anchor`. The table is strictly append-only; a
  verification result is recorded as an `ops.recovery_drill` row (`audit_anchor`), not by
  updating the anchor.
- `immune_app`: SELECT only.
- `immune_readonly`, `immune_eval`: SELECT only.
- `ops.recovery_drill`: existing SELECT/INSERT for `immune_app`; the new drill types do not
  add write grants.
- No `DELETE` for the application role; no new role.

If the owner rejects the `audit.anchor` table, the fallback is a file-only anchor with a
`ops.recovery_drill` record (`audit_anchor`). The gate evidence must say which design was used.

### 7.4 Invariant tests

- `test_anchor_is_append_only` — UPDATE/DELETE rejected.
- `test_anchor_grants` — `immune_app` cannot INSERT; `immune_audit` can; readonly/eval can
  SELECT.
- `test_recovery_drill_accepts_phase8_types` — `projection_swap`, `audit_anchor` and
  `backup_restore` insert; an unknown type is rejected.
- `test_audit_anchor_mismatch_detected` — a divergent head fails verification.
- `test_retention_never_deletes_unarchived` — existing Phase 7 test remains; the scheduler path
  uses the same guard.
- `test_engine_cannot_delete_event_log` — unchanged.
- `test_engine_and_read_only_roles_cannot_read_truth` — unchanged.

## 8. Test plan

| Suite | Marker | Command | Scope |
|---|---|---|---|
| Unit | `unit` | `make test-unit` | UI render functions, auth claim mapping, secret provider, WMS mapping, scenario state machine, maintenance scheduler |
| Property | `property` | `make test-property` | Cursor pagination with filters, idempotency, scenario determinism, anchor chain |
| Contract | `contract` | `make test-contract test-openapi` | Query/demo OpenAPI, RFC 7807, UI paths, WMS request/response schema |
| Golden | `golden` | `make test-golden` | Demo action-log/state hashes, two-run equality |
| API | `api` | `make test-api` | Auth modes, RBAC, demo controls, cursor, errors |
| UI | `ui` | `make test-ui` | Page rendering, accessibility smoke, API-unavailable state, no domain imports |
| WMS | `wms` | `make test-wms` | Fake WMS success, timeout, lost ack, duplicate, 5xx, 409, malformed, auth |
| Pilot | `pilot` | `make test-pilot` | OIDC negatives, TLS config, secrets, anchor verify, backup script |
| Demo | `demo` | `make test-demo` | Seed, player start/pause/resume/reset, 7-day slice, offline |
| Phase 8 | `phase8` | `make test-phase8` | End-to-end demo + pilot profile + runbook integration |
| DB | `db` | `make test-db-invariants` | `0019`, anchor grants, drill types, retention, swap, truth isolation |
| Runbook | `runbook` | `make runbook-drills` | DLQ, archive/restore, retention, rebuild/swap, backup/restore, anchor, SLA |
| Security | `security` | `make security` | Secret scan, dependency audit, PII, token redaction, TLS headers |
| Perf | `perf` | `make test-perf` | Live p95 remains <2 s; UI page budget; scenario player throughput |
| Compose | `compose` | `make compose-smoke` | Demo and pilot profiles, health, probes, migration head |

CI jobs:

- `ui`: `make test-ui`.
- `wms`: `make test-wms`.
- `pilot`: `make test-pilot` (no Docker; local JWKS and file secrets).
- `demo`: `make test-demo` + `make test-openapi`.
- `phase8`: `make test-phase8` + `make runbook-drills` (in-process/DB) + `make verify-replay`.
- `compose`: demo profile smoke; the pilot profile is a separate optional/nightly job because
  it needs TLS certs and a proxy.
- `security`: unchanged plus the new token/secret tests.

## 9. Determinism, safety, privacy and performance

### 9.1 Determinism

- The scenario player uses fixed seeds, simulated time, sorted event order and deterministic
  event IDs. Wall-clock speed is display-only and never enters a hashed record.
- Two runs of the same scenario produce the same canonical action-log and state hashes. The
  demo reset starts a new run; it does not mutate the old run.
- The UI is read-only and has no effect on hashes. The audit anchor records a hash, not a
  timestamp, in the chain.
- The WMS adapter's external `external_ref` is not part of the event hash; the control event
  still uses the bound approval and canonical action.

### 9.2 Safety

- Zero unapproved writes remains enforced by the approval binding, `approval_use` and the
  database trigger. Phase 8 does not change the control path's safety logic.
- Real-WMS writes remain disabled by default. `shadow` is the default; assisted mode is opt-in
  and requires both the policy file and the environment variable. A real-WMS GO requires a
  real shadow period and a superseding ADR.
- The console cannot approve or change stock; approvals remain an explicit API/CLI action.
- The demo control API is admin-only and demo-only; it cannot write control events.
- Retention uses a separate maintenance credential; the application role never receives
  `DELETE`. Archive-before-delete is mandatory.
- The projection swap is a maintenance-window operation with a hash check and rollback.

### 9.3 Privacy

- No operator, employee, user or device identifiers in events, cases, evidence, reports,
  metrics or logs. The only personal-data exception remains the approver identity in
  `audit.approval_identity`.
- OIDC `sub` is stored only as the approver reference in the approval audit; no email, name,
  group or token is stored or logged.
- The UI never displays or stores approver identity; it shows role and approval reference.
- Free text remains forbidden; reason codes and structured fields only.
- Secret values, tokens, authorization headers and raw payloads are redacted from logs and
  problem details. The secret scan remains clean.

### 9.4 Performance

- The live-path p95 target remains <2 s. Phase 8 adds no per-event work to the twin; the
  console reads the Query API only.
- Demo startup budget: seed + first scenario page within 120 s on the reference host; the
  7-day slice completes within 15 minutes at demo speed. Record the actual numbers; do not
  compare across hardware silently.
- UI page render budget: <1 s p95 against the local API; no N+1 fetches on the queue page.
- The Phase 7 evaluation performance finding is not re-run or claimed; it remains 4,378.983 s.
- Retention/archive and backup drills record throughput and duration; a failure is an
  operational finding, not a silent pass.

### 9.5 Recovery objectives

- Demo: RPO 0 for acknowledged events (sources retry; idempotency protects), RTO 15 minutes.
- Pilot: RPO 15 minutes with managed PostgreSQL PITR, RTO 1 hour; restore tested quarterly.
- The local backup/restore drill verifies the event count, audit head, anchor and state hash.
- DLQ replay, projection rebuild and swap are runbook procedures, not ad hoc SQL.

## 10. Sequencing and critical path

1. **Decisions and skeletons.** Confirm §14; write ADR-0031..0037 skeletons, the runbook
   outline, the pilot package outline and the Phase 8 report skeleton.
2. **Query API and UI contract.** Finalize pagination/RFC 7807/OpenAPI, add the conformance and
   UI contract tests, then complete the console pages.
3. **Scenario player and demo.** Add the player, demo control API, seed job, 7-day scenarios and
   Compose wiring. This is the reviewer-facing path and the first end-to-end proof.
4. **WMS adapters.** Add the read/write adapters, fake WMS and shadow harness. This can run in
   parallel with step 3 after the contract is fixed.
5. **Pilot security.** OIDC, RBAC, TLS, secrets and audit anchor, plus migration `0019`. This
   depends on the grant sign-off.
6. **Operations.** Retention scheduler, backup/restore, projection swap, dashboards/alerts and
   runbook drills. This depends on `0019` and the security profile.
7. **Assisted-mode evidence.** Run the shadow harness, write ADR-0037 and make the final
   GO/NO-GO decision. This is the one-way door; do not enable real-WMS writes before it.
8. **Documentation and pilot package.** Complete the runbook, threat model, demo script,
   known limitations, pilot package and Kubernetes path.
9. **Verification.** `make verify-phase8`, `make eval`, `make verify-replay`, Compose demo and
   pilot probes, report and sign-off.

**Critical path:** Query/UI contract → scenario player → Compose demo → Phase 8 verification.
WMS, security and operations can run in parallel, but the real-WMS decision must wait for the
shadow evidence. Do not let the pilot security or WMS work delay the reviewer-facing demo.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Scope creep into model/detector work | Phase 8 gate excludes detector changes; Phase 7 findings are published, not fixed by tuning |
| Reopening a holdout or post-hoc scoring | The holdout remains sealed; no protocol/matcher/calibration change; a signed record is required to open it |
| UI rewrite churn or a new runtime dependency | Keep the existing API-driven stdlib UI; Streamlit only by explicit owner decision |
| Query contract drift | Path/method/schema conformance test; UI contract test; OpenAPI validation in CI |
| Cursor/filter pagination bugs | Push filters into the repository; property test paged-with-filter vs unpaged |
| Scenario player nondeterminism or duplicate events | Fixed seeds, sorted order, deterministic IDs, idempotency, two-run hash test |
| Demo reset deletes audit/event data | Reset starts a new run; never delete; retention is the only delete path and is archive-gated |
| Real WMS unavailable | Fake WMS contract tests; real-site shadow recorded `not_run`; real-WMS writes remain NO-GO |
| WMS retry double-writes | External idempotency key; query-before-retry; 409 handling; fake-WMS lost-ack test |
| OIDC misconfiguration or token acceptance bug | Algorithm allowlist, issuer/audience/expiry checks, negative matrix, local JWKS fixture, fail closed |
| TLS/secrets leak or weak defaults | Proxy-only exposure, HSTS/security headers, file/env secrets, missing-secret refusal, secret scan |
| Audit anchor false confidence | Append-only ledger, recompute head, mismatch incident, no claim beyond the sink |
| Retention deletes unarchived data | Dry-run default, archive SHA verification, maintenance credential, abort on archive failure |
| Backup/restore unverified | Restore into a fresh DB, compare event count, audit head, anchor and state hash |
| Online swap causes loss or downtime | Maintenance window, quiesce, hash equality, rollback, ledger; no zero-downtime claim |
| Managed PITR or a real WMS site is unavailable | Record `not_run` explicitly; never convert an absent environment into a pass |
| 50×/100× load and Docker chaos remain deferred | Keep the Phase 7 partial finding; close only if the owner reverses the deferral |
| Dashboards reference missing metrics | CI parses alert rules and checks metric names; no invented metrics |
| Phase 7 findings get buried in the demo | Known-limitations page, demo script, report and pilot package repeat them unchanged |
| Branch protection/CI not enabled | Add jobs; record branch protection as an external setting if `gh` is unavailable |

## 12. Definition of done and handoff

Phase 8 is done when:

- [ ] A reviewer can run `docker compose up --build --wait` from a clean checkout and see a
      populated queue, case detail, evidence, plan, learning and audit view without manual
      steps.
- [ ] The Query API v1 contract is final and enforced; the UI contract test passes; every
      error is RFC 7807.
- [ ] The scenario player is deterministic, pause/resume/reset works, and two runs hash-equal.
- [ ] The real-WMS adapters pass the fake-WMS fault matrix; the shadow harness report exists;
      real-WMS assisted writes are GO only with real-site evidence, otherwise NO-GO.
- [ ] OIDC, RBAC, TLS, secrets and audit anchoring pass their negative tests; the pilot profile
      fails closed.
- [ ] Retention, backup/restore, DLQ, projection rebuild/swap and approval SLA drills pass or
      are explicitly `not_run`.
- [ ] Dashboards and alerts cover the operational signals and reference real metrics.
- [ ] The runbook, threat model, demo script, known limitations, pilot package and
      Kubernetes/Helm path are complete.
- [ ] `make eval`, `make verify-replay` and `make verify-phase8` pass.
- [ ] `immune:phase8` is healthy; CI jobs are defined; branch protection is recorded.
- [ ] The Phase 7 failures and findings are published unchanged in the Phase 8 report and the
      pilot package.
- [ ] `docs/phases/phase-8-report.md` is signed off.

**Handoff.** Pilot rollout is a follow-on operational activity, not a new build phase. The
pilot package names the same images, managed PostgreSQL, OIDC, TLS, external secrets, PITR,
network segmentation and the real-WMS NO-GO/GO decision. A real-WMS GO requires a real-site
shadow period, a superseding ADR and a new sign-off; it is not implied by Phase 8 completion.

## 13. Manual demonstration script

```text
1. Clean checkout, one command.
   -> docker compose up --build --wait seeds the 7-day slices and plays the demo scenarios.
   -> The UI queue shows cases, plans, approvals, alarms and source gaps; no manual SQL.

2. Open a case.
   -> Evidence cards show reason code, detector, pi, baseline, shrinkage, state revision,
      aggregate version, state hash, GTIN/location/lot/qty and deadline.
   -> The provisional/final marker, case key, finalization and canonical revision are visible.

3. Open a plan.
   -> Capacity math, selected/deferred/suppressed items, reason codes, priority, minutes,
      expiry, plan hash and revision history are visible; old plans are immutable.

4. Approve/reject through the explicit API/CLI path.
   -> The role and separation-of-duties checks apply; the approval is single-use and bound.
   -> The control writer records shadow/assisted state; the audit view shows the entry.

5. Play a scenario.
   -> Start/pause/resume/reset from the scenario page; the offset and status update.
   -> Profile A and profile B are shown separately; the shift finding is visible.

6. Open the learning panel.
   -> Fitness, memory, checkpoints, censoring, audit coverage and IPW recall are visible.
   -> The result is labelled exploratory; the learning holdout is sealed.

7. Verify the audit.
   -> /v1/runs/{run_id}/audit/verify returns audit_chain_ok=true and audit_anchor_ok=true.
   -> A tampered anchor/head is reported as an incident, not a pass.

8. Exercise the WMS adapter against the fake WMS.
   -> Success, timeout, lost acknowledgement, duplicate, 5xx, 409 and malformed response.
   -> A retry never double-writes; query-before-retry is shown.

9. Start the pilot profile.
   -> OIDC login, RBAC gates, TLS, secrets from files; the demo header is refused.
   -> The app is not publicly exposed; the proxy is the only published port.

10. Run the runbook drills.
    -> DLQ replay, archive restore, retention dry-run/apply, projection rebuild/swap,
       backup/restore, audit anchor verify and approval SLA.
    -> Docker/managed-only drills are pass or explicitly not_run.

11. Run the final checks.
    -> make eval, make verify-replay, make verify-phase8.
    -> The Phase 7 precision/count-efficiency failures, shift finding, learning exploratory
       result, performance finding and chaos partial status are published unchanged.
```

## 14. Decisions to confirm before implementation

These are implementation defaults, not architecture changes. Decisions that change a phase
gate, a published contract, a safety invariant, a trust boundary or a database grant must be
confirmed before coding. The plan records the recommended default; the owner may choose
otherwise.

1. **UI runtime.** Keep the existing dependency-free, server-rendered, API-driven UI and
   complete it. Do **not** add Streamlit. Rationale: no new runtime dependency, offline demo,
   easy CI rendering tests, API-first architecture. If the owner wants Streamlit, the same
   page inventory applies but adds a dependency and a browser test path. **Recommend: keep.**
2. **Console write scope.** Keep the console read-only for stock-changing decisions; approvals
   and outcomes stay API/CLI actions with an approver reference. Rationale: no approver
   identity in the browser, no CSRF/auth bypass, Phase 5 safety chain unchanged. **Recommend:
   read-only; decision forms post-pilot.**
3. **Real-WMS scope.** Implement the HTTP read/write adapters and verify them against a fake
   WMS. A real-site shadow period is required for GO; if no site exists, record it `not_run`
   and keep real-WMS assisted writes **NO-GO**. **Recommend: adapter + fake WMS; NO-GO real
   without site evidence.**
4. **OIDC provider.** Implement generic OIDC (issuer/audience/JWKS, RS256/ES256) with a local
   JWKS fixture; do not build a vendor-specific client. **Recommend: generic OIDC.**
5. **TLS termination.** Terminate at a pinned reverse proxy in the `pilot` Compose profile;
   keep the app on localhost. Do not terminate TLS inside the app for the demo. **Recommend:
   proxy.**
6. **Secrets.** Implement `SecretProvider` with env and file adapters and document a managed
   secret manager as the production path. Do not build a Vault/KMS client in Phase 8.
   **Recommend: env/file + documentation.**
7. **Backup/PITR.** Require a local `pg_dump`/`pg_restore` drill; document managed PITR and
   record it `not_run` if no managed instance exists. **Recommend: local drill + PITR doc.**
8. **Migration `0019`.** Add `audit.anchor` and the
   `projection_swap`/`audit_anchor`/`backup_restore` recovery drill types. The grant changes
   (`immune_audit` INSERT/SELECT, `immune_app` SELECT only) require explicit sign-off. If
   rejected, use a file-only anchor and a recovery-drill record. **Recommend: approve the small
   ledger.**
9. **Online projection swap.** Use a maintenance-window blue/green schema swap with hash
   equality and rollback; do not claim zero downtime. **Recommend: maintenance window.**
10. **Demo scenario set.** Use three 7-day scenarios: profile A (all archetypes), profile B
    (shift), and chaos (missing scans, duplicates, disorder, late correction), plus a
    legitimate control. Confirm the exact scenario list and the demo speed. **Recommend: three
    plus control.**
11. **Demo control endpoints.** Mount them only when `IMMUNE_ENV=demo`, require the `admin`
    role, and return 404 in pilot. Confirm the path prefix `/v1/demo`. **Recommend: yes.**
12. **Lot-expiry ledger.** Do not build a full physical/observed lot-expiry ledger in Phase 8;
    keep the injection-only truth plus observable corrected-expiry and publish the diagnostic
    limitation. A GO would be a separate truth-contract increment with its own migration and
    gate. **Recommend: defer with a recorded decision.**
13. **Learning worker.** Keep checkpoint execution in the existing worker unless the measured
    load exceeds the ADR-0030 rule. Phase 8 does not add a dedicated learning worker by
    default. **Recommend: keep, re-measure.**
14. **Phase 7 findings.** Treat the precision failure, count-efficiency failure, shift finding,
    learning exploratory result, performance finding and chaos partial status as published
    limitations; do not make their remediation a Phase 8 gate. **Recommend: carry unchanged.**
15. **Load/chaos deferral.** The owner deferred 50×/100× load and Docker notification/WMS-ack
    drills. Phase 8 closes them only if the owner reverses the deferral; otherwise the gate
    records the same partial status. **Recommend: keep the deferral unless the owner changes
    it.**
16. **`make eval` semantics.** In Phase 8, `make eval` remains the demo evaluation report; the
    full Phase 7 statistical report is the signed holdout evidence and is not re-scored. If the
    owner wants `make eval` to mean the full report, add an alias that runs the existing
    campaign against the calibration split, never the sealed holdout. **Recommend: keep the
    demo semantics and document the distinction.**

## 15. Implementation status

| Work package | Status | Planned artifacts |
|---|---|---|
| API — Query finalization | **Implemented** | `scripts/check_openapi.py`, `tests/integration/contract/test_ui_contract.py`, `docs/api-errors.md`, spec examples |
| UI — Operator console | **Implemented** | `src/immune/ui/app.py`, page renderers, UI tests, accessibility smoke |
| DEMO — Scenario player | **Implemented** | `src/immune/application/scenario_player.py`, `src/immune/adapters/api/demo.py`, `configs/scenarios/demo_7day_*.yaml`, `contracts/openapi/demo.v1.yaml`, Compose seed/simulator |
| WMS — Real adapters | **Implemented, fake-WMS evidence** | `src/immune/adapters/wms/http_task_context.py`, `http_writer.py`, `tests/fixtures/fake_wms.py`, `scripts/phase8_assisted_shadow.py`; real site `not_run` |
| SEC — Pilot security | **Implemented, local tests** | `src/immune/adapters/api/oidc.py`, `configs/policy/auth.v1.yaml`, `compose.pilot.yaml`, secret provider, audit anchor CLI |
| OPS — Operations | **Implemented, local drills** | Maintenance worker, retention scheduler, backup/restore scripts, swap CLI, `ops/observability/*`, `scripts/runbook_drills.sh`; backup `not_run` |
| DOC — Documentation | **Implemented** | Full runbook, threat model, demo script, known limitations, pilot package, ADR-0031..0037 |
| DB — Migration `0019` | **Implemented** | `migrations/ops/versions/0019_phase8_pilot.py`, anchor/swap tests; head `0019` |
| VER — Verification | **Implemented, components run** | `make verify-phase8`, CI jobs, `immune:phase8`, `docs/phases/phase-8-report.md`; Docker build `not_run` |

Implementation is complete at the local-evidence level. The report records the commands run,
the `not_run` environment-dependent drills and the pending owner sign-off.

## 16. Verification of this plan

The plan's own documentation checks were:

```bash
uv run pytest tests/integration/contract/test_docs.py -q
git diff --check
```

The implementation evidence, including the database, migration, test, runbook and `not_run`
records, is in [`phase-8-report.md`](phase-8-report.md). The Phase 8 gate is met by that report,
not by this document.
