# Phase 5 — Triage and Control: Implementation Plan

**Version 1.0** · **2026-12-07**

| Field | Value |
|---|---|
| Status | Verified — `make verify-phase5`, 75 PostgreSQL DB tests, `immune:phase5` Compose and ADR-0022 go/no-go passed (`docs/phases/phase-5-report.md`) |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1, §4.5 (tick-driven triage), §5.4–5.6, §7, §11 |
| Phase | 5 — Triage and control |
| Entry state | Phase 4 complete and verified: `docs/phases/phase-4-report.md`; migration head `0015`; detection holdout sealed |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 5 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 5 turned alarms into capacity-aware cases and lets humans approve safe stock actions.
> It completes the case lifecycle, the triage planner, approvals, the control-writer saga,
> audit verification and shadow mode. It does **not** add learning, random audits, holdout
> evaluation, pilot deployment or real WMS credentials.

## 1. Objective

Deliver a deterministic, capacity-aware triage and control path:

- Every alarm is attached to one episode case; cases follow the architecture §7.1 lifecycle.
- Severity and expected cost are computed by a versioned, pure, integer-cents policy.
- Each shift produces an immutable triage plan ranked by benefit per minute, with controller,
  supervisor and QA budgets, a reserved audit share, aging/fairness, hard guardrails and
  selected/deferred/suppressed reasons with expiry.
- A human approval is immutable, bound to the exact case/action/target/parameters/policy and
  single-use; there is no auto-approval and no self-approval.
- The control writer validates the approval, reserves it, calls the WMS only in assisted mode,
  consumes it atomically with `control.applied`, and never double-writes.
- Shadow mode records what would have happened without reserving, consuming or writing.
- The audit hash chain is written for every decision and can be verified through the API.
- A pre-registered equal-budget curve compares capacity-constrained triage with the ABC and
  random baselines on the calibration split. The detection holdout remains sealed.
- Every exit criterion is backed by a test, a report or a recorded demo, not by this plan.

## 2. Entry conditions and Phase 4 carry-over

Phase 5 starts only when the Phase 4 gate is signed and the detection holdout is still sealed.
The following existing state is an input, not optional context:

| Existing state | Phase 5 treatment |
|---|---|
| `CaseStatus` already contains all eight statuses (`src/immune/domain/cases.py`) | Add the transition function and persistence; do not invent new statuses |
| Cases are created directly by `Phase2CaseService` / `DetectionAlarmService` with no lifecycle transition service | Route alarm attachment, promotion, supersession and closure through one case service |
| `triage."case"` has `UNIQUE (run_id, case_key)` and no episode columns | Migration `0016`: active-case uniqueness, episode count, close reason, cooldown, plan/action fields |
| Evidence cards and shadow actions are immutable and append-only | Extend evidence with optional Phase 5 cost/decision fields; keep earlier canonical bytes unchanged |
| `triage.approval` and `approval_use` exist with immutable/unique constraints | Build the approval workflow and decision API on top; do not create a second approval model |
| `migrations/platform/versions/0007_roles_grants.py` enforces the control-event guard | Keep the database as the final arbiter; add new saga tables and least-privilege grants |
| `triage.control_command` exists but has no plan, payload, hashes or mode | Extend it; the control writer owns its state transitions |
| The public gateway rejects control events | Keep it; only the control-writer path may append control events with target/parameters hashes |
| `audit.audit_log` has an enforced hash chain but no application writer | Add a canonical audit writer and verify it on every run-metrics read and in tests |
| `src/immune/policy/rbac.py` is pure policy with no triage endpoint enforcement | Add role/approver dependencies to the API; keep the policy pure |
| `contracts/openapi/query.v1.yaml` already declares `/v1/plans` and `PlanItem` but no route exists | Implement the read model and extend the schemas for capacity, cost and revision fields |
| `src/immune/eval/baseline.py` already has ABC/random/equal-budget arms using earliest detection | Add a Phase 5 triage curve; keep the Phase 3 comparison unchanged for comparability |
| Event contract v1 is frozen; `approval`, `rejection`, `outcome` and control events already exist | No new event types or fields; saga state lives in `triage` tables and audit |
| Phase 4 detection cases and evidence persist through `--database-url` | Use them as the input to triage; never re-open diagnostics or tune on the holdout |
| Phase 4 demo/powered/shifted reports are underpowered for the overall interval | Triage evaluation reports its own budget curve and CIs; it makes no new detector claim |
| Migration head `0015` | Phase 5 adds `0016` in `migrations/triage/versions/` |

### 2.1 Phase 4 follow-ups that Phase 5 must not inherit

- No triage, approvals, control writes or audit writer exist yet; the Phase 0/1 control
  writer is a shadow-only stub (`src/immune/adapters/wms/stub.py`).
- `/v1/plans` is a contract placeholder, not a live read model.
- The database control-event trigger checks `control_target_hash` and
  `control_parameters_hash`, but the normal event-store insert path does not set them. Phase 5
  must add a dedicated control-event sink, not weaken the trigger.
- `build_finalized_action_log` currently hashes cases/evidence/shadow actions only. Phase 5
  extends the scope to plans, approvals, action tasks, control commands and outcomes without
  changing any Phase 1–4 golden hash (those scenarios contain no Phase 5 records).

## 3. Scope

### 3.1 In scope

- Case lifecycle, episode identity, cooldown, reopening, linked child cases, long episodes,
  suppression with expiry and append-only evidence/outcomes.
- Versioned severity and cost policy with integer cents, pure decision functions, guardrails
  and deterministic tie-breaks.
- Shift-level capacity-constrained triage with controller/supervisor/QA budgets, approver
  time, alert cap, reserved audit share, aging/fairness and plan revisions.
- Immutable plans with selected/deferred/suppressed items, reasons, expiry and capacity math.
- Approval request/decision workflow, RBAC, separation of duties, TTL, SLA escalation,
  single-use binding, idempotent decisions and approver identity isolation.
- Audit writer for case/plan/approval/control/outcome events with hash-chain verification.
- Control-writer saga for shadow and assisted modes, WMS stub/contract, external idempotency,
  retry/query-before-retry, restart reconciliation and late-correction reconciliation.
- Query/UI read models for plans, approvals, case actions, control commands and audit status.
- Equal-budget curve and triage report on the calibration split, with confidence intervals.
- Migration `0016`, grants, triggers, contracts, tests, observability and documentation.
- `make verify-phase5` and a Phase 5 report with reproducible evidence.

### 3.2 Out of scope

- Learning, fitness, signature memory, cloning, model promotion and random-audit sampling
  (Phase 6). Phase 5 stores outcomes and reserves audit minutes; Phase 6 consumes them.
- Learning holdout, detection holdout unsealing, distribution-shift campaigns, 50–100× stress,
  archive restore and DLQ replay drills (Phase 7).
- Pilot packaging, OIDC, TLS, secret manager, backup/PITR, external audit anchoring, real WMS
  credentials and the polished product UI (Phase 8).
- Auto-approval, auto-reversal of a completed control action, or any engine-issued stock write.
- New event types or event-envelope fields. The v1 contract remains frozen.
- A broker, multi-tenant routing, cross-site transfers or multiple warehouses per run.
- Tuning detectors or triage policy on the detection holdout.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event timestamps; one configured local timezone for shift
  boundaries. Shift boundaries are converted to UTC before comparison.
- No wall-clock reads in domain decisions. Approval TTL/SLA and plan deadlines are derived
  from the decision clock/event time. Wall-clock timestamps are operational metadata and are
  excluded from canonical hashes.
- Human decisions are inputs, not re-derived outputs. Approvals, rejections and outcomes are
  appended as decision events at their event-time and replayed at the same position.
- Money is integer cents. Probabilities, severities, priorities and effectiveness are
  `Decimal`, quantized before comparison and serialized as strings. No floats in hashed
  records. `Decimal.ln` is used for the severity formula, never `math.log`.
- One writer per aggregate. Case mutations carry `expected_version`; plans are immutable.
- A provisional-basis case may not trigger a control action. It can be planned for L1/L2 or
  deferred until canonical state confirms it.
- The control writer is the only component with WMS write credentials. The API and the general
  event worker never call the WMS; only the control-writer process does.
- The application, policy and control paths cannot read `sim_truth` or import `immune.eval`.
  Valuation and cost inputs come from configuration and the twin, never from truth.
- A single-node demo; PostgreSQL is the durability boundary and in-memory is the reference
  path for tests. Multi-node locking and external audit anchoring are pilot work.
- The demo uses explicit demo auth. The pilot replaces it with OIDC; the approver identity
  rules do not change.

### 3.4 Tooling and dependencies

No new runtime service or mandatory dependency is required:

| Existing tool | Phase 5 use |
|---|---|
| FastAPI / Uvicorn | Query and triage-decision endpoints |
| SQLAlchemy Core / psycopg | Plans, approvals, control commands, audit |
| PyYAML | Versioned triage, cost and control policy |
| Streamlit/placeholder UI | Plan, approval queue, case detail and audit views |
| pytest / Hypothesis | Lifecycle, policy, planner and saga tests |
| existing `uv`, Ruff, mypy, import-linter | Gate and dependency rule |

If a real HTTP WMS adapter is added for the demo, use the existing `httpx` test dependency and
keep it behind the `WmsWriter` port. It is not part of the Phase 5 exit gate.

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D5.1** | Case lifecycle, episode identity, cooldown, reopening and suppression | Transition/property tests; long-episode test; linked-case test |
| **D5.2** | Severity and cost policy | Config hash; table tests; guardrail and tie-break tests |
| **D5.3** | Capacity-constrained triage planner | Deterministic plan fixture; budget/aging/fairness tests; plan hash |
| **D5.4** | Immutable plans and revisions | Plan revision test; `/v1/plans` read model; capacity math in UI |
| **D5.5** | Approval workflow and RBAC | Binding, TTL, escalation, self-approval, admin, reuse and idempotency tests |
| **D5.6** | Audit writer and verification | Chain tests; API verify endpoint; concurrent-append test |
| **D5.7** | Control-writer saga and WMS contract | Shadow/assisted tests; retry/unknown/restart reconciliation tests |
| **D5.8** | Assisted-mode decision record | Go/no-go criteria and measured shadow-period evidence |
| **D5.9** | Migration `0016` and least-privilege grants | DB tests from empty; grant/isolation tests; downgrade check |
| **D5.10** | Query/UI read models | OpenAPI examples validate; UI contract test; approval queue and plan view |
| **D5.11** | Equal-budget curve | JSON/Markdown curve with CIs on the calibration split; reproducible manifest |
| **D5.12** | Observability | Metrics, structured logs and alert definitions for triage/approval/control/audit |
| **D5.13** | ADRs, `docs/triage.md`, Phase 5 report | Linked from README/progress; Phase 6 handoff signed |

### Phase 5 exit gate

- [ ] Every case transition is defined and tested; invalid transitions are rejected; a long
      episode yields exactly one case.
- [ ] Cooldown, reopening, linked child cases, provisional promotion/supersession and
      suppression expiry are tested.
- [ ] Severity and expected cost are computed by a pure function with integer cents, versioned
      config, guardrails, near-tie recording and deterministic tie-breaks.
- [ ] Each shift emits one immutable plan with capacity math, selected/deferred/suppressed
      reasons and expiry; a new evidence/correction creates a revision, not an edit.
- [ ] A plan is only emitted after the tick passes shift end plus allowed lateness and the
      global watermark has finalized the shift.
- [ ] Zero unapproved stock writes at the database: unapproved insert, hash mismatch, expired
      approval, approval reuse, requester self-approval and admin approval all fail.
- [ ] Approval binding, single-use reservation/consumption and idempotent decisions pass.
- [ ] Approver identity exists only in the access-controlled approval audit; case/evidence/
      API read models expose role and reference only.
- [ ] Shadow mode validates the approval and records the would-be action without reserving,
      consuming or calling the WMS.
- [ ] Assisted mode performs the WMS call with external idempotency; timeout, lost
      acknowledgement, restart and retry never double-write.
- [ ] A late correction after a completed control action opens reconciliation and never
      auto-reverses stock.
- [ ] The audit chain is written for every case/plan/approval/control/outcome decision and
      verifies after restart.
- [ ] The equal-budget curve is produced on the calibration split with confidence intervals;
      the detection holdout is still sealed.
- [ ] The assisted-mode go/no-go record is written with the shadow-period evidence.
- [ ] `make verify-phase5` passes; Compose is recorded as passed or explicitly not run.

The gate is met by evidence in `docs/phases/phase-5-report.md`, not by this plan.

## 5. Work breakdown

**Suggested ownership**

| Workstream | Lead role | Supporting roles |
|---|---|---|
| Case lifecycle and policy | Triage/control | Domain, detection |
| Planner and persistence | Platform/twin | Triage/control, DB |
| Approvals and RBAC | Security/privacy | Triage/control, API |
| Control writer and WMS | Triage/control | Platform, security |
| Query/UI | Product/operations | Triage/control |
| Equal-budget curve | Evaluation/statistics | Detection/ML |
| Verification and report | All | — |

### 5.1 Case lifecycle and episode identity (CASE)

Implement the §7.1 lifecycle as one deterministic service, not scattered repository updates.

- **CASE1 — transition function.** Add `domain/triage.py` with an explicit transition table
  from the eight `CaseStatus` values. Reject every transition not in the architecture diagram.
  A transition carries event-time, reason code, expected version and optional plan/approval
  references.
- **CASE2 — episode identity.** Keep `case_key = (run_id, gtin, location_key, family)`. While
  a case is active (`OPEN`, `TRIAGED`, `AWAITING_APPROVAL`, `ACTIONED`), a compatible alarm
  attaches as evidence and updates `last_seen`; it does not open a second case. A different
  location opens a linked child case. Zone-level keys stay compatible with zone episodes and
  set `resolved_location_id` when a precise location is found.
- **CASE3 — long episodes.** Track `first_seen`, `last_seen` and `episode_count`. Evidence is
  append-only. A recurring-shrink episode remains one case with periodic evidence, not a new
  case per day.
- **CASE4 — promotion and supersession.** Reuse `Phase2CaseService.promote()` /
  `supersede()` semantics: canonical confirmation clears `provisional_basis`; a contradiction
  closes `SUPERSEDED` without starting cooldown; evidence is appended, never rewritten.
- **CASE5 — cooldown and reopening.** On `CLOSED_CONFIRMED` / `CLOSED_REJECTED`, set
  `cooldown_until`. During cooldown, record a `triage.suppression` row with the alarm reference,
  reason and expiry; do not open a case. After cooldown, a distinct episode opens a new case
  with `parent_case_id` and a `case_link`. A `SUPERSEDED` case does not start cooldown.
- **CASE6 — expiry.** A tick after the approval deadline or planning horizon moves the case to
  `EXPIRED` with an enumerated reason. If evidence persists, the case re-enters triage as a new
  linked case; expiry is not a silent close.
- **CASE7 — outcomes.** Add an immutable `case_outcome` record. Phase 5 accepts `human` and
  `sim_operator`; `sim_truth_eval` is rejected at the API and by a database check. Outcome
  recording closes `ACTIONED` as `CLOSED_CONFIRMED` or `CLOSED_REJECTED`; inconclusive/
  duplicate/superseded are stored for Phase 6 and do not inflate precision.
- **CASE8 — count variance.** An L2 count result is an observation. A variance above the
  configured noise threshold creates an adjustment proposal on the same case; the adjustment
  is a control action and requires a new approval. It never writes stock from the count path.
- **CASE9 — evidence.** Append a decision evidence card when an action is approved, rejected or
  an outcome is recorded. The card carries severity, cost inputs, chosen action, alternatives,
  plan reference, policy version and approval role/reference. Earlier cards stay byte-identical.

**Files:** `src/immune/domain/triage.py`, `src/immune/domain/cases.py` (optional fields only),
`src/immune/application/triage.py`, `src/immune/application/cases_v2.py`,
`src/immune/adapters/in_memory/triage.py`, `src/immune/adapters/db/triage.py`,
`src/immune/application/ports.py`.

**Acceptance:** transition/property tests; long-episode test; cooldown suppression and reopen
test; provisional promotion/supersession test; count-variance-to-adjustment test.

### 5.2 Severity and cost policy (COST)

- **COST1 — policy files.** Add `configs/policy/triage.v1.yaml` and
  `configs/policy/costs.v1.yaml` with a version, content hash, shift calendar, budgets,
  severity coefficients, action costs/effectiveness/minutes, guardrails and quantization.
- **COST2 — pure decision function.** Implement in `policy/triage.py` (domain-only imports):
  action compatibility, severity, expected cost, benefit, guardrails and action choice. The
  function returns a complete decision with alternatives and cost inputs; it does not read
  the clock, database or environment.
- **COST3 — severity.**
  `s = b0 + b1*c + b2*ln(1+V) + b3*p + b4*k + b5*z`, where `c = π_case`, `V` is the estimated
  value at risk in integer cents, `p` is perishability, `k` is zone criticality and `z` is the
  robust score. Use `Decimal.ln`, a fixed Decimal context and quantize to 6 places.
- **COST4 — expected cost and benefit.**
  `E[C_none] = c*C_miss`;
  `E[C_a] = C_act(a) + (1-c)*C_false(a) + c*(1-r_a)*C_miss`;
  `benefit(a) = E[C_none] - E[C_a]`.
  Money is rounded to integer cents with a documented rounding mode. Choose the highest
  positive benefit; ties within one cent are recorded as near-ties before the tie-break.
- **COST5 — tie-break.** Lower action level, then action ID, then case ID. No set iteration or
  dictionary insertion order decides a tie.
- **COST6 — guardrails.** Cold-chain cases have a minimum L3, negative available has a minimum
  L2, provisional-basis cases are capped at L2, and every L3/L4 action requires approval. A
  guardrail can override the cost choice and may overrun a budget; the overrun is recorded and
  alerted, never silently dropped.
- **COST7 — valuation.** `V` comes from a versioned standard-cost/valuation source and the
  twin's current belief, not from `sim_truth`. Add a `ValuationSource` port and a JSON/YAML
  adapter; if valuation is missing, use the configured family default and record the degraded
  input.

**Acceptance:** table tests for every formula term, guardrail, near-tie and tie-break; property
tests for monotonicity (higher `c`/`V` cannot reduce urgency) and no-float canonical output.

### 5.3 Capacity-constrained triage (PLAN)

- **PLAN1 — shift trigger.** A plan runs only when a tick passes `shift_end + allowed_lateness`
  and the global watermark is at or beyond that instant. The trigger is a deterministic hook in
  the event-time runner, not a wall-clock scheduler. Decision and control sources are excluded
  from the inventory watermark so human decisions cannot stall finalization.
- **PLAN2 — eligible cases.** Include open cases whose finalized evidence falls in the shift,
  excluding provisional cases from control actions and data-gap cases from inventory plans.
  Sort by `(case_id)` before computing anything; never rely on database row order.
- **PLAN3 — action choice.** Run the COST function for each compatible action. Store the best
  action, alternatives considered, expected costs and `π_case` on the plan item.
- **PLAN4 — ranking.** `priority = benefit(a) / minutes(a)` (Decimal, quantized). Rank by
  priority descending, then severity, then `first_seen`, then `case_id`.
- **PLAN5 — budgets.** Apply controller, supervisor and QA minute budgets, L3/L4 approver time,
  an alert cap and a reserved audit share (default 10% of count minutes). A selected item's
  minutes include the action and its approval time. No double-counting.
- **PLAN6 — aging and fairness.** Add a capped aging boost to benefit (not to the recorded raw
  benefit) and reserve a configurable share of count minutes for cases older than the fairness
  age. Report both raw and adjusted values so the curve is auditable.
- **PLAN7 — dispositions.** Every eligible case gets `selected`, `deferred` or `suppressed` with
  an enumerated reason and an expiry. Deferred cases re-enter the next plan; suppression never
  becomes an indefinite state. Guardrails select first and record any capacity overrun.
- **PLAN8 — immutable plan and revision.** Insert the plan and items once; no updates. New
  evidence, a correction or `plan_revision_required` emits revision `n+1` with
  `previous_plan_id`; the old plan remains readable. The UI shows both and the capacity math.
- **PLAN9 — plan hash.** Canonical plan records include plan ID, run, shift, revision, previous
  plan, policy version/hash, capacity and sorted items; `created_at` and other wall-clock fields
  are excluded. The same inputs and config produce the same plan hash in memory and PostgreSQL.
- **PLAN10 — action tasks.** Create `action_task` rows for selected L2/L3/L4 actions. L1 observe
  records no task. Tasks carry a role, due time and status, never a person's identity.

**Acceptance:** golden plan fixture; barrier/watermark tests; budget conservation; aging and
fairness tests; guardrail-overrun test; revision immutability; in-memory/PostgreSQL plan-hash
parity; no wall-clock test.

### 5.4 Approvals and RBAC (APPR)

- **APPR1 — decision API.** Add an explicit decision endpoint on the API process:
  `POST /v1/cases/{case_id}/decision` with `decision=approve|reject`, `plan_id`,
  `action_level`, `action_type`, `expected_case_version`, enumerated `reason_code` and
  `Idempotency-Key`. The server computes target/parameters hashes from the selected plan item;
  it never trusts client-supplied hashes.
- **APPR2 — approval creation.** On approve, insert the immutable `triage.approval` bound to
  `(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)` with
  `expires_at`, requester reference and approver role/reference. Insert the approval-reference
  and role on the case/evidence, append the `approval` decision event and create the control
  command in one transaction.
- **APPR3 — rejection.** On reject, append the `rejection` decision event, close the case
  `CLOSED_REJECTED`, start cooldown and audit. No approval row is created.
- **APPR4 — RBAC and separation of duties.** Enforce the architecture §11.2 matrix: L3 requires
  controller/QA/manager; L4 requires manager; the requester cannot approve; admin cannot
  approve a stock write. Re-check the rules in the application even though the database is the
  final arbiter.
- **APPR5 — TTL and escalation.** `approval_ttl` defaults to 24 h. `approval_sla` is shorter
  (proposed: L3 4 h, L4 2 h). A tick past the SLA escalates to the next role and audits; it
  never auto-approves. A tick past the TTL moves the case to `EXPIRED`.
- **APPR6 — idempotency.** A retried decision with the same `Idempotency-Key` returns the
  original result; a different request hash under the same key is rejected. A second approval
  for the same case/action cannot consume the first.
- **APPR7 — approver identity.** Store the identity reference only in
  `audit.approval_identity`; case, evidence, plan and Query responses carry only the approval
  reference and role. Demo auth uses a pseudonymous header; pilot OIDC maps the subject to the
  same reference. No names, emails or free text.
- **APPR8 — outcome API.** Add `POST /v1/cases/{case_id}/outcome` with enumerated
  `outcome`, `reason_code`, `source` and `Idempotency-Key`. It appends the `outcome` event and
  closes the case; `sim_truth_eval` is rejected at the API and by the database.
- **APPR9 — decision event sequencing.** Assign `source_id='triage'` to approval/rejection/
  outcome events and allocate `source_seq` from a per-run `triage.event_sequence` row in the
  same transaction as the decision; the control writer uses `source_id='control-writer'`.
  Decision and control sources are excluded from the inventory watermark, so a human decision
  cannot stall finalization. Concurrent decisions and replay tests cover the allocator.

**Acceptance:** unapproved insert, hash mismatch, expired approval, reuse, self-approval,
admin approval, wrong role, stale plan, concurrent double-approval and idempotent retry tests.

### 5.5 Audit writer and verification (AUD)

- **AUD1 — canonical writer.** Add `application/audit.py` with enumerated event types and a
  canonical payload: run, case, plan, approval, command, action, reason code, hashes, policy
  version, actor role. No identity, no free text, no raw payloads.
- **AUD2 — chain append.** Compute `entry_hash = SHA-256(prev_hash || canonical_payload)` and
  append with the next per-run sequence. Serialize appends with a per-run transaction-scoped
  advisory lock (PostgreSQL) or a lock (in-memory) so concurrent writers cannot fork the chain.
- **AUD3 — same transaction.** Write the case/approval/control change and its audit entry in
  one transaction where the external side effect permits. The control writer appends the
  pending and terminal audit entries in the same transactions as the command state changes.
- **AUD4 — verification.** Verify the chain on `/v1/runs/{run_id}/metrics` and through
  `GET /v1/runs/{run_id}/audit/verify`; expose `audit_chain_ok` and the head hash. A break is
  an alert and a failed readiness check for audit-dependent operations, not a silent warning.
- **AUD5 — retention.** Audit rows are append-only and retained longer than raw events; no
  update/delete grants. External anchoring remains Phase 8.

**Acceptance:** chain append/verify tests, concurrent append test, tamper/reorder failure test,
restart verification, and a database grant test that application roles cannot update/delete.

### 5.6 Control-writer saga (CTRL)

- **CTRL1 — command queue.** Extend `triage.control_command` with case, plan, mode, action
  level/type, target/parameters hashes, canonical payload, attempts, external reference,
  timestamps and a guarded status. The command is the durable saga record; no new event type.
- **CTRL2 — shadow path.** Validate the approval binding and command, record
  `control.shadowed` with what would have happened, audit, and finish. Do not insert
  `approval_use`, do not consume and do not call the WMS. The case records `execution_mode=shadow`.
- **CTRL3 — assisted reserve.** In transaction A, insert the pending command, reserve the
  approval (`approval_use`), record the pending audit and commit. No external call is inside a
  transaction.
- **CTRL4 — WMS call.** Call the WMS adapter with the command ID and idempotency key. The
  adapter must honour idempotency or support query-before-retry.
- **CTRL5 — applied.** In transaction B, set `approval_use.consumed_at`, append the control
  event with target/parameters hashes, set the command `applied`, append the applied audit and
  commit. The database trigger re-checks binding, role, expiry and single use.
- **CTRL6 — timeout/unknown.** On timeout after send, record `control.unknown` and audit; query
  the WMS before any retry. If the WMS cannot be queried, open reconciliation and do not guess.
- **CTRL7 — retry and failure.** Retry the same command with backoff; never create a second
  command for one approval. After exhaustion record `control.failed`, open reconciliation and
  require a new approval for any new command.
- **CTRL8 — restart.** On startup, reconcile every `pending` or `unknown` command before
  processing new work; a reserved approval stays reserved and cannot be used for another action.
  Health is not "ready" until reconciliation completes.
- **CTRL9 — late correction.** A correction after a completed control action opens a
  `reconciliation_required` record; it never auto-reverses the stock action. The case remains
  historical and the reconciliation is visible in Query/UI.
- **CTRL10 — control event sink.** Add a dedicated sink that writes `control_target_hash` and
  `control_parameters_hash`; the public gateway and normal event store must not be able to set
  them. Tests prove the trigger still rejects unapproved inserts.

**Acceptance:** shadow no-reserve/no-consume/no-WMS test; assisted apply/consume test; duplicate
retry returns the same result; timeout→unknown→reconcile; restart reconciliation; failure opens
reconciliation; late correction no-reverse; control event hash mismatch rejected.

### 5.7 Modes and WMS adapter contract (MODE)

- **MODE1 — defaults.** Demo default is `shadow`. Assisted mode is opt-in by configuration and
  is not enabled by a code path alone.
- **MODE2 — WMS adapter.** Keep `WmsWriter` as the only port. The stub gains deterministic test
  faults (timeout, lost ack, duplicate ack, query states); production credentials remain absent.
  Idempotency keys are stable across retries and restart.
- **MODE3 — mode audit.** Every command records `mode`; every case/UI shows `shadow` or
  `assisted`. A shadow record can never be mistaken for an applied stock write.
- **MODE4 — assisted go/no-go.** Write `docs/triage.md` or the Phase 5 report with the criteria:
  zero invariant violations, zero unapproved writes, approval SLA met, no unresolved digest
  mismatch, and shadow/assisted precision parity on the demo run. The decision is a record, not
  a code constant.
- **MODE5 — cut order.** If scope shrinks, assisted mode is cut before shadow mode; the
  zero-unapproved-write invariant and shadow evidence are never cut.

**Acceptance:** mode matrix tests; go/no-go record with measured shadow evidence; a test that
assisted mode cannot start without the record/config.

### 5.8 Persistence and migration `0016` (DB)

Add `migrations/triage/versions/0016_phase5_triage.py` (revision `0016`, down revision `0015`):

| Object | Purpose |
|---|---|
| `triage."case"` columns | `lot_id`, `zone_id`, `window_start/end`, `episode_count`, `closed_at`, `close_reason`, `cooldown_until`, `severity`, `priority`, `last_plan_id`, `action_level/type`, `execution_mode`, `suppression_reason/expires_at`, `approval_due_at` |
| Case uniqueness | Drop `UNIQUE (run_id, case_key)`; add a partial unique index over active statuses so closed history can coexist with a reopened episode |
| `triage.plan` | Immutable plan header: shift, revision, previous plan, policy version/hash, capacity snapshot, event-time created_at |
| `triage.plan_item` | Immutable item: disposition, rank, priority, benefit cents, minutes, action, reason, expiry, severity/cost inputs, near-tie/overrun flags |
| `triage.case_link` | Parent/child/reopen/contradiction links with enumerated relation and reason |
| `triage.case_outcome` | Immutable outcome with source check (`human`, `sim_operator`; no truth source) |
| `triage.action_task` | Role-based action task with status transitions, due time and version; no operator identity |
| `triage.case_decision` | Decision idempotency: unique `(run_id, idempotency_key)`, request hash, result references |
| `triage.event_sequence` | Per-run monotonic `source_seq` allocator for `triage` and `control-writer` decision/control events |
| `triage.suppression` | Cooldown/plan suppression with reason, start/expiry and released_at |
| `triage.reconciliation` | Open/resolved reconciliation for failed, unknown, restart or late-correction cases |
| `triage.control_command` columns | Case/plan/mode, action, target/parameters hashes, payload, attempts, external ref, error code, timestamps |
| `triage.approval.plan_id` | Provenance to the plan item; binding hashes remain authoritative |

**Triggers and constraints**

- Plans and plan items are immutable (no update/delete).
- `case_outcome` is immutable and rejects `sim_truth_eval`.
- Case status transitions follow the architecture matrix; a closed case cannot be silently
  reopened (a new linked case is required).
- `control_command` transitions: `pending → applied | failed | unknown | shadowed`;
  `unknown → applied | failed`; terminal states cannot re-enter pending.
- `action_task` transitions: `open → claimed | done | cancelled | expired`; `claimed → done |
  cancelled | expired`; no update of the case or action binding.
- `reconciliation` transitions: `open → resolved`; resolution code is enumerated.
- Case, plan, approval and control rows keep `run_id`-leading indexes.
- No cross-schema joins; foreign keys stay inside `triage` (and to `ingestion.run` where the
  existing schema already does so).

**Grants (least privilege; sign-off required)**

- `immune_app`: select/insert plans/items/links/outcomes/tasks/decisions/suppressions/
  reconciliations; update only case, action task, reconciliation and control command; insert
  approvals; select approval_use; append audit/evidence/shadow; never select approval identity.
- `immune_control_writer`: select case/plan/approval; select/insert/update control command and
  reconciliation; insert approval_use and update only `consumed_at`; append control events and
  audit; no case/plan/approval mutation.
- `immune_audit`: append/read audit and approval identity only.
- `immune_readonly`: select cases, plans, items, links, outcomes, tasks, approvals, commands and
  reconciliations; never approval identity or truth.
- `immune_eval`: select cases, plans, approvals, outcomes, tasks and commands; no writes, no
  approval identity, no new truth access.
- No application/control/read-only role gains `sim_truth`.

**Downgrade:** drop triggers/functions/new tables/columns, restore the case unique constraint,
and leave prior data readable. `scripts/migrate_check.py` must reach `0016` from empty and the
downgrade smoke must return to `0015`.

### 5.9 Query API and UI (API)

Extend `contracts/openapi/query.v1.yaml` and implement the routes:

| Endpoint | Method | Purpose |
|---|---|---|
| `/v1/plans` | GET | List plans by run, shift and revision |
| `/v1/plans/{plan_id}` | GET | Plan detail with capacity math and items |
| `/v1/runs/{run_id}/approvals` | GET | Pending approval queue (role/reference only) |
| `/v1/approvals/{approval_id}` | GET | Approval detail (no identity) |
| `/v1/cases/{case_id}/decision` | POST | Approve or reject the selected plan action |
| `/v1/cases/{case_id}/outcome` | POST | Record a human/sim-operator outcome |
| `/v1/runs/{run_id}/control-commands` | GET | Saga status, retries and reconciliation |
| `/v1/runs/{run_id}/audit/verify` | GET | Chain status and head hash |

- **API1 — schemas.** Extend `PlanItem` with `benefit_cents`, `minutes`, `severity`, `expiry`,
  `near_tie`, `capacity_overrun`, cost inputs and enumerated disposition/reason. Use decimal
  strings for `priority`/`severity` in canonical-facing fields; no float in a hashed path.
- **API2 — case detail.** Add severity, priority, plan/action, execution mode, suppression,
  approval deadline and reconciliation fields. Keep `approval_ref` and `approver_role`; never
  add approver identity.
- **API3 — errors.** RFC 7807 for invalid transition, stale version, expired approval, role
  denial, duplicate decision, no selected plan, plan not current and capacity conflict.
- **API4 — auth.** Demo role header plus a pseudonymous approver reference; OIDC is Phase 8.
  The approval endpoints require a triage role and enforce SoD.
- **API5 — UI.** Extend the existing minimal UI: plan queue with capacity math, selected/
  deferred/suppressed reasons, approval queue, case evidence/cost detail, control/reconciliation
  status and audit verification. The UI calls the API only.
- **API6 — contract tests.** Validate every new schema example and operation ID; assert the UI
  never reads the database and never renders an approver identity.

**Acceptance:** API tests for pagination, RFC 7807, auth roles, approval/outcome commands,
idempotency, read models and audit verification; UI contract test.

### 5.10 Equal-budget curve (EVAL)

- **EVAL1 — valuation.** Add `configs/eval/valuation.v1.yaml` (standard cost per GTIN/family).
  `V` is estimated from the twin/valuation, not truth. Truth is joined only after ranking to
  measure value found.
- **EVAL2 — triage arm.** Add `eval/triage.py` that reuses the Phase 5 pure planner on case
  observations from a detection run. It never imports `sim_truth` into the planner and never
  reads the detection holdout.
- **EVAL3 — arms.** Compare `triage`, `detection_only` (earliest detection, the Phase 3
  `run_immune` behavior), `abc` and `random` at budget fractions 0.25, 0.5, 0.75, 1.0 and 1.25.
  Report value found, episodes found, counts/minutes, cost, value per minute and delta versus
  ABC with cluster-bootstrap CIs.
- **EVAL4 — report.** Write `artifacts/reports/triage/<run_id>/curve.json`, `curve.md` and a
  manifest with dataset/truth/config/plan hashes. Keep the Phase 3 `equal_budget` output
  unchanged for comparability.
- **EVAL5 — claims.** The curve is a calibration-split result. The detection holdout remains
  sealed; no Phase 5 report contains holdout metrics.
- **EVAL6 — leakage.** Add a test that `immune.application`, `immune.policy` and
  `immune.detectors` do not import `immune.eval` or truth modules.

**Acceptance:** reproducible curve with CIs; same planner in live and eval paths; leakage test;
no holdout access.

### 5.11 Observability (OBS)

- **OBS1 — metrics.** Add counters/gauges/histograms for plans emitted/revised, dispositions by
  reason, plan duration, open cases by status, approval pending/age/expired/escalated, control
  commands by status, unknown/retry/reconciliation depth, audit chain status and unapproved-write
  attempts.
- **OBS2 — logs.** Structured logs with `run_id`, `case_id`, `plan_id`, `approval_id`,
  `command_id` and enumerated reason; no approver identity, free text or payloads.
- **OBS3 — alerts.** Approval SLA breach, expiry spike, plan capacity overrun, audit chain
  break, control unknown, reconciliation open, repeated WMS failure and any unapproved-write
  attempt.
- **OBS4 — health.** `/readyz` reports storage plus control-writer reconciliation state for the
  control-writer process; the API reports audit chain status for the run metrics.

**Acceptance:** metrics endpoint test, log privacy test, alert threshold fixtures.

### 5.12 Documentation and decisions (DOC)

- **DOC1 — ADRs.** Add ADR-0019 (case lifecycle/episode identity), ADR-0020 (triage policy,
  capacity plans and hash scope), ADR-0021 (approval workflow and control-writer saga). Link
  from `docs/adr/README.md`.
- **DOC2 — normative protocol.** Add `docs/triage.md` covering lifecycle, policy formulas,
  planner algorithm, approval binding, saga states, shadow/assisted modes, reconciliation and
  the no-truth boundary.
- **DOC3 — runbook.** Add approval-SLA, expiry/escalation, shadow/assisted switch, control
  unknown/restart reconciliation and audit-break procedures.
- **DOC4 — README/progress.** Link the Phase 5 plan, then the report; keep `progress.md`
  factual and update it in the same turn as each change.
- **DOC5 — event contract.** Add a short note that Phase 5 uses the existing approval/rejection/
  outcome/control events and adds no event fields; `contracts/events` stays frozen.

### 5.13 Verification and gate (VER)

- **VER1 — fast loop.** `make lint`, `make typecheck`, `make test-imports`.
- **VER2 — unit/property.** `make test`, plus `make test-triage` for lifecycle, cost, planner,
  approvals, audit and control.
- **VER3 — contracts/API.** `make test-contract`, `make test-api`, OpenAPI examples and UI
  contract tests.
- **VER4 — database.** `make migrate-check`, `make test-db-invariants` from empty to `0016`;
  grant/isolation/immutability/transition tests.
- **VER5 — recovery/performance.** `make test-recovery`, `make test-perf`, `make test-triage-perf`
  and a control-writer restart drill.
- **VER6 — evaluation.** `make triage-eval` produces the equal-budget curve on the calibration
  split; no holdout read.
- **VER7 — security.** `make security`; secret scan, dependency audit, privacy/forbidden-key
  tests; approver identity isolation.
- **VER8 — Compose.** Build `immune:phase5`, start all services, probe API/UI/metrics, verify
  `/v1/plans`, approval queue, control-writer shadow status and audit verification. Record
  Compose as passed or explicitly not run.
- **VER9 — gate.** Add `make verify-phase5` combining the checks; add CI jobs `triage` and
  `triage-perf` and include them in branch protection.

## 6. Contracts and data formats

### 6.1 Policy configuration

Proposed `configs/policy/triage.v1.yaml` (values are starting defaults for sign-off, not
architecture changes):

```yaml
version: triage.v1
policy_version: policy.triage.v1
timezone: Asia/Colombo
allowed_lateness_minutes: 15
shifts:
  - id: day
    start: "06:00"
    end: "14:00"
  - id: evening
    start: "14:00"
    end: "22:00"
budgets:
  controller_minutes: 180
  supervisor_minutes: 90
  qa_minutes: 60
  alert_cap: 50
  audit_reserve_share: "0.10"
  approval_minutes_l3: 10
  approval_minutes_l4: 15
aging:
  rate_cents_per_hour: 50
  cap_hours: 24
  fairness_share: "0.10"
  fairness_age_hours: 12
cooldown:
  confirmed_minutes: 1440
  rejected_minutes: 720
approval:
  ttl_minutes: 1440
  sla_minutes_l3: 240
  sla_minutes_l4: 120
  escalation_role: manager
plan:
  expiry_minutes: 720
```

Proposed `configs/policy/costs.v1.yaml`:

```yaml
version: costs.v1
policy_version: policy.costs.v1
severity:
  beta0: "0.0"
  beta_c: "4.0"
  beta_value: "0.8"
  beta_perishability: "1.2"
  beta_criticality: "0.6"
  beta_score: "0.5"
costs:
  miss_default_cents: 25000
  false_alarm_cents: 4000
actions:
  L1_observe:
    minutes: 0
    act_cents: 0
    false_cents: 0
    effectiveness: "0.0"
    stock_write: false
    approval: none
  L2_count:
    minutes: 8
    act_cents: 1200
    false_cents: 0
    effectiveness: "0.60"
    stock_write: false
    approval: none
  L3_quarantine:
    minutes: 15
    act_cents: 2500
    false_cents: 6000
    effectiveness: "0.90"
    stock_write: true
    approval: L3
  L4_freeze:
    minutes: 25
    act_cents: 5000
    false_cents: 15000
    effectiveness: "0.95"
    stock_write: true
    approval: L4
guardrails:
  cold_chain_min_level: L3
  negative_available_min_level: L2
  provisional_max_level: L2
quantization:
  probability_places: 6
  benefit_places: 6
  near_tie_cents: 1
```

Both files are loaded and validated at startup; every plan, approval, command and evidence card
records `policy_version` and the content hash.

### 6.2 Canonical plan record

```json
{
  "record_type": "triage_plan",
  "plan_id": "0192f4c1-0000-7000-8000-0000000000f1",
  "run_id": "run-2026-01-05-a",
  "shift_key": "2026-01-05|day",
  "revision": 1,
  "previous_plan_id": null,
  "policy_version": "policy.triage.v1",
  "policy_hash": "<64 lowercase hex>",
  "capacity": {
    "controller_minutes": 180,
    "supervisor_minutes": 90,
    "qa_minutes": 60,
    "alert_cap": 50,
    "audit_reserve_minutes": 18
  },
  "items": [
    {
      "case_id": "0192f4c1-0000-7000-8000-0000000000c1",
      "disposition": "selected",
      "rank": 1,
      "priority": "42.500000",
      "benefit_cents": 8500,
      "minutes": 200,
      "action_level": "L3",
      "action_type": "quarantine",
      "reason_code": "guardrail",
      "severity": "7.250000",
      "expires_at": "2026-01-05T22:15:00Z",
      "near_tie": false,
      "capacity_overrun": false
    }
  ]
}
```

The plan hash is the SHA-256 of the RFC 8785 canonical JSON over this record with `items`
sorted by `case_id`. `created_at` is excluded by `ACTION_LOG_EXCLUDED_FIELDS`.

### 6.3 Approval binding and control hashes

The approval binding tuple remains exactly the architecture §7.5 tuple:

```text
(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)
```

Canonicalization is per action type and is shared by the approval factory, the control command
and the database trigger:

| Action | Target hash inputs | Parameters hash inputs |
|---|---|---|
| `quarantine` | `run_id, gtin, lot_id, location` | `policy_version, action_level, action_type` |
| `release` | `run_id, gtin, lot_id, location` | `policy_version, action_level, action_type` |
| `freeze` | `run_id, location` | `policy_version, action_level, action_type` |
| `unfreeze` | `run_id, location` | `policy_version, action_level, action_type` |
| `adjustment` | `run_id, gtin, lot_id, location` | `policy_version, qty, uom, direction` |

Hashes are SHA-256 over canonical JSON, lowercase hex in domain/API and 32-byte values in the
database. The API computes them from the plan item and action parameters; a client cannot
choose them.

### 6.4 Control command and saga states

```text
pending ──▶ applied        (WMS acknowledged; approval consumed; control event appended)
   │
   ├──────▶ shadowed       (shadow mode; no reservation, no WMS, no stock write)
   ├──────▶ failed         (retries exhausted; reconciliation opened; new approval required)
   └──────▶ unknown        (sent but not acknowledged; reconcile before retry)
unknown ──▶ applied | failed
```

The command record is the durable saga state. `control.pending`, `control.shadowed`,
`control.applied`, `control.failed`, `control.unknown` and reconciliation events are audit
entries, not new event-contract types. The control event itself is the existing
`adjustment`/`quarantine`/`release`/`freeze`/`unfreeze` event with the bound `approval_id`.

### 6.5 API additions

The Query contract remains version 1; add fields and operations without breaking existing
consumers. All new operations have `operationId`, demo/OIDC security, RFC 7807 errors and
cursor pagination where a list can grow. Decision and outcome commands require an
`Idempotency-Key` header and an explicit `expected_case_version`.

### 6.6 Audit payload

Enumerated payloads include `case.opened`, `case.transitioned`, `case.outcome_recorded`,
`plan.emitted`, `plan.revised`, `approval.created`, `approval.rejected`, `approval.expired`,
`approval.escalated`, `control.pending`, `control.shadowed`, `control.applied`,
`control.failed`, `control.unknown`, `reconciliation.opened` and `reconciliation.resolved`.
No payload contains approver identity, free text, raw event bodies or worker metrics.

### 6.7 Event contract

No change. Phase 5 uses the existing `approval`, `rejection`, `outcome` and control events. The
approval event carries the approval/case/action/policy fields already in v1; the binding hashes
live in `triage.approval` and the control-event columns. If implementation discovers a missing
field, stop and record a v2/upcaster decision rather than editing v1.

## 7. Migration `0016` and invariants

### 7.1 Alembic shape

- Revision `0016`, down revision `0015`, in `migrations/triage/versions/0016_phase5_triage.py`.
- Expand/contract: add nullable columns and tables first, backfill derived values, then add
  constraints and the active-case partial unique index. No destructive rewrite of historical
  cases/evidence.
- The case unique constraint is replaced by:
  `UNIQUE (run_id, case_key) WHERE status IN ('OPEN','TRIAGED','AWAITING_APPROVAL','ACTIONED')`.
- Add run-id-leading indexes for plans, items, approvals, tasks, commands, outcomes and
  suppressions.
- Add triggers and grants in the same revision; run the grant tests against distinct roles.
- `scripts/migrate_check.py` and the downgrade smoke must pass.

### 7.2 Invariant tests

- Existing approval/control/audit invariants still pass unchanged.
- Plan and plan item rows cannot be updated or deleted.
- A closed case cannot be updated back to an active status; reopening creates a new case.
- A case cannot have two active rows for the same `case_key`.
- A control command cannot skip from `applied` back to `pending`.
- `case_outcome.source = 'sim_truth_eval'` is rejected.
- The application role cannot update/delete audit or approval rows.
- The control writer cannot mutate cases, plans or approvals; it can only reserve/consume
  approvals and write commands/audit/control events.
- Read-only/eval roles cannot read `audit.approval_identity` or `sim_truth`.
- The control-event trigger still rejects an unapproved insert, hash mismatch, expired approval,
  self-approval, admin approval and reuse.

## 8. Test plan

| Area | Required tests |
|---|---|
| Case lifecycle | All valid transitions; invalid transition matrix; long episode one case; cooldown suppression; reopen with parent link; supersession no cooldown; expiry re-entry; count variance to adjustment |
| Severity/cost | Formula terms; `Decimal.ln`; rounding; guardrails; near-tie; tie-break; no floats; monotonicity; missing valuation degraded mode |
| Planner | Shift barrier and watermark gate; provisional max L2; budget conservation; audit reserve; alert cap; aging/fairness; selected/deferred/suppressed reasons/expiry; guardrail overrun; revision; plan hash parity |
| Approvals | Binding; TTL; SLA escalation; self-approval; admin; wrong role; L3/L4 compatibility; expired; reuse; concurrent double-approve; idempotent retry; stale plan; hash mismatch |
| Audit | Append/verify; concurrent append; tamper/reorder; restart; API verify; no identity/free text |
| Control writer | Shadow no reserve/consume/WMS; assisted apply/consume; duplicate retry; timeout→unknown; query-before-retry; restart reconciliation; failure; late correction no-reverse; control hashes; unapproved insert |
| API/UI | Plans, approvals, decision, outcome, audit verify; pagination; RFC 7807; auth roles; no identity exposure; UI uses API only |
| DB | Empty migration to `0016`; downgrade; grants; immutability; active-case uniqueness; status guards; outcome source; control guard |
| Evaluation | Curve reproducibility; arms; CIs; manifest; no holdout read; planner/eval parity; no truth imports |
| Security/privacy | Forbidden keys; free text; operator/device identifiers; approver identity isolation; secret scan; dependency audit |
| Performance | 5,000-case plan; 100-command control writer; audit verify; no event-path regression |
| Determinism | Two runs same plan hash; in-memory/PostgreSQL parity; human decisions replayed as events; Phase 1–4 golden hashes unchanged |

Proposed test IDs: `T5-CASE-01..09`, `T5-COST-01..07`, `T5-PLAN-01..10`, `T5-APPR-01..10`,
`T5-AUD-01..05`, `T5-CTRL-01..10`, `T5-API-01..08`, `T5-DB-01..10`, `T5-EVAL-01..06`,
`T5-SEC-01..04`, `T5-PERF-01..03`, `T5-DET-01..03`.

## 9. Determinism, performance and safety

- **Hash scope.** Extend `build_finalized_action_log` to include finalized cases, plans/items,
  approvals, action tasks, control commands, outcomes and evidence. Exclude wall-clock fields
  (`created_at`, `updated_at`, `reserved_at`, `consumed_at`, `expires_at` where derived from wall
  clock, `external_ref`). Phase 1–4 scenarios have no Phase 5 records, so their golden hashes do
  not change; add a regression test for that.
- **Human decisions.** Approval/rejection/outcome events are inputs; replay injects them at the
  recorded canonical position. The plan and action log are never re-derived from wall-clock.
- **Quantization.** Probabilities/severities/priorities to 6 places; benefits to integer cents;
  money in integer cents. No `float` in a hashed record; use `Decimal.ln`, not `math.log`.
- **Deterministic ordering.** Sort cases, actions, plan items, budgets and audit payload keys.
  Tie-break lower action level, action ID, then case ID.
- **Performance targets.** Plan generation for 5,000 open cases under 5 s in the reference
  container; 100 control commands with the stub under 10 s; audit verification under 2 s for
  100,000 entries; the Phase 2 event-path p95 < 2 s is unchanged. Record measured numbers; do
  not turn a measurement into a claim without the report.
- **Safety.** The database trigger remains the final enforcement point. There is no code path
  that appends a control event without a bound, consumed, single-use approval. Shadow mode
  cannot reserve/consume or call the WMS. A late correction never auto-reverses stock.
- **Privacy.** No operator/device identifiers, free text or worker-level metrics. Approver
  identity is the documented exception and lives only in `audit.approval_identity`; the Query
  API exposes role/reference only.
- **Truth boundary.** Triage, policy, control and the planner never read `sim_truth` or import
  `immune.eval`. The evaluation curve joins truth only after ranking.

## 10. Sequencing and critical path

| Wave | Work | Depends on | Demo/gate |
|---|---|---|---|
| 0 | Sign off decisions; ADR-0019/0020/0021; policy YAML; contract sketches; migration design | Phase 4 gate | Decisions recorded |
| 1 | Case lifecycle + severity/cost pure functions + tests | Wave 0 | Long-episode and cost table demo |
| 2 | Migration `0016`; plan/approval/task/outcome persistence; in-memory adapters | Wave 1 | DB invariant tests |
| 3 | Planner, shift barrier, plan revisions, `/v1/plans` read model | Wave 2 | Deterministic plan demo |
| 4 | Approval workflow, RBAC, decision/outcome APIs, audit writer | Wave 2 | Zero-unapproved-write tests |
| 5 | Control writer saga, shadow/assisted modes, WMS fault tests, reconciliation | Wave 4 | Shadow/assisted demo |
| 6 | UI, equal-budget curve, observability, Phase 5 report, full gate | Waves 3–5 | `verify-phase5`, Compose |

**Critical path:** decisions → lifecycle/cost → migration/persistence → planner → approvals/
audit → control writer → verification. The equal-budget curve can start once the planner and
Phase 4 detection cases exist; it does not block the control writer.

## 11. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Case-key uniqueness blocks reopening | Lost episodes or duplicate keys | Partial unique index over active statuses; closed history + linked new case; DB test |
| Provisional case triggers control | Unsafe stock write | Cap provisional at L2; require canonical basis for L3/L4; guardrail test |
| Approval TTL uses wall clock | Non-deterministic replay | Derive deadlines from event time; exclude wall-clock fields from hash; replay test |
| Control hashes differ between app and DB | Valid actions rejected or unsafe bypass | One canonicalization module; app/DB hash fixture; trigger test |
| Audit chain forks under concurrency | Audit integrity failure | Per-run advisory lock; serialized append; concurrent test |
| WMS timeout causes double write | Stock corruption | External idempotency + query-before-retry + `control.unknown`; fault tests |
| Restart loses a pending command | Unreserved retry or lost action | Reconcile all pending/unknown before ready; reservation remains; drill |
| Shadow mode mistaken for applied | False assurance | Explicit `mode`, shadow evidence fields, UI badge, no approval consumption |
| Capacity starvation | Old/low-severity cases never selected | Aging/fairness plus deferred reasons; equal-budget curve; plan report |
| Policy coefficients unvalidated | Wrong ranking | Versioned YAML; table tests; calibration-split curve; sign-off before assisted |
| Triage reads truth for `V` | Invalid evaluation | Valuation config + twin only; import/leakage test; sealed holdout |
| Query contract drift | UI breakage | OpenAPI examples/validation; UI contract test; versioned additions |
| Scope creep into learning/UI polish | Phase 5 slips | Explicit out-of-scope; Phase 6 handoff; cut order |

## 12. Phase 6 handoff

Phase 6 may start when:

- [ ] Case outcomes are persisted with `human`/`sim_operator` sources and no truth source.
- [ ] Plans, approvals, action tasks, control commands and outcomes are immutable and replayable.
- [ ] The action-log hash includes Phase 5 decisions and is identical across replays and adapters.
- [ ] The equal-budget curve and shadow/assisted evidence are reported.
- [ ] Audit verification passes after restart.
- [ ] The detection holdout remains sealed and no Phase 5 metric reads it.
- [ ] `make verify-phase5` passes and `docs/phases/phase-5-report.md` links the evidence.
- [ ] Assisted-mode go/no-go is recorded; no unresolved blocker remains.
- [ ] Known limitations (simulator, WMS stub, demo auth, single node) are recorded.

## 13. Manual demonstration script

```text
1. Run Phase 4 detection on the demo dataset.
   -> alarms, cases, evidence cards and artifact pointers.

2. Advance ticks past a shift end plus allowed lateness.
   -> one immutable plan; capacity math; selected/deferred/suppressed reasons.

3. Inspect a guardrail case.
   -> cold chain selected at L3 regardless of rank; overrun recorded if any.

4. Approve the L3 action as QA; attempt self-approval and admin approval.
   -> approval bound, case ACTIONED/AWAITING, forbidden attempts rejected.

5. Run the control writer in shadow mode.
   -> control.shadowed; no approval_use row; no WMS call; case shows shadow.

6. Switch to assisted mode with the stub WMS.
   -> control.pending -> applied; approval consumed; control event has bound approval.

7. Simulate a timeout/lost acknowledgement and restart the control writer.
   -> control.unknown; reconcile before retry; no double write.

8. Record an outcome and verify the audit chain.
   -> case closed; chain verified; Query shows plan/approval/action/outcome.

9. Attempt an unapproved control insert and an approval reuse.
   -> both rejected by the database trigger.

10. Run the equal-budget curve.
   -> triage vs detection-only vs ABC vs random at five budgets, with CIs;
      detection holdout still sealed.
```

## 14. Decisions taken during implementation

These were the sign-off items before code. The user instruction to implement the plan was
treated as authorisation; each decision is recorded in ADR-0019/0020/0021 and the Phase 5
report. Revisit any of them with a new ADR rather than editing history.

1. **Case uniqueness/reopening.** Replace `UNIQUE (run_id, case_key)` with a partial unique
   index over active statuses so a closed case can coexist with a linked reopened case. This
   preserves the architecture's stable `case_key` but changes the database constraint.
2. **Saga representation.** Use `triage.control_command` + audit for pending/shadowed/applied/
   failed/unknown rather than adding new event types. This keeps event contract v1 frozen.
3. **Decision surface.** Put approve/reject/outcome commands on the existing API process
   (Query contract v1 additions) rather than a separate Triage API, so the UI still calls one
   API. This extends the published OpenAPI contract.
4. **Approver identity grant.** Allow `immune_app` an insert-only grant on
   `audit.approval_identity` (no select/update/delete) and keep `immune_audit` as the reader, or
   use a separate audit connection. This changes a role grant and must be signed off.
5. **Plan hash scope.** Include immutable plans and plan items in the finalized action log.
   This extends the Phase 2 hash scope; Phase 1–4 golden hashes must remain unchanged.
6. **Guardrail overrun.** Let hard guardrails overrun a budget and record/alert the overrun,
   rather than deferring them. This is a safety-vs-capacity trade-off.
7. **Assisted go/no-go.** Default the demo to shadow; require a written record and config to
   enable assisted mode. Confirm the exact thresholds (zero violations, SLA, precision parity).
8. **Valuation source.** Use a versioned standard-cost config plus twin belief for `V`; truth is
   used only after ranking. Confirm the valuation table owner and degraded default.
9. **Suppression semantics.** Store suppression as a plan disposition and a `triage.suppression`
   record with reason/expiry; do not add a `SUPPRESSED` case status. This avoids changing the
   case status contract.

Any change to the truth boundary, approval binding, control guard, role grants or audit chain
needs an accepted ADR and should be recorded in `progress.md` under `Blocked` until decided.
