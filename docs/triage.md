# IMMUNE — Triage and Control Protocol (Phase 5)

**Version 1.0 · 2026-12-07 · Normative for Phase 5 behaviour**

This document is the Phase 5 protocol. `docs/architecture.md` remains normative for
behaviour and `contracts/` for syntax; where this document is more specific, it describes the
implemented interpretation. It covers case identity, severity/cost, capacity plans, approvals,
the control-writer saga, shadow/assisted modes, audit and the truth boundary.

## 1. Boundary

- The engine never writes stock. Only the control writer may append a control event, and only
  with a bound, single-use approval that the database re-checks.
- Triage turns alarms into cases and plans. It does not learn, promote models or sample random
  audits; those are Phase 6.
- The event contract is frozen at v1. Phase 5 uses the existing `approval`, `rejection`,
  `outcome` and control events. Saga state lives in `triage` tables and the audit chain.
- One warehouse per run. Amounts are integer cents. Probabilities, severity, priority and
  effectiveness are `Decimal`, not binary floats.

## 2. Case lifecycle

`case_key = (run_id, gtin, location_key, archetype_family)` is the stable episode identity.
`episode_count` increments only when a cooldown has passed and a distinct episode reopens the
key. The reopened case has a new deterministic `case_id` and `parent_case_id`; the old case is
historical and is never mutated back.

```text
OPEN -> TRIAGED -> AWAITING_APPROVAL -> ACTIONED -> CLOSED_CONFIRMED
  |        |               |               |      -> CLOSED_REJECTED
  |        |               |               -> EXPIRED
  |        |               -> CLOSED_REJECTED / EXPIRED
  |        -> ACTIONED (L1/L2)
  -> SUPERSEDED (provisional basis contradicted)
```

Rules:

- While a case is `OPEN`, `TRIAGED`, `AWAITING_APPROVAL` or `ACTIONED`, compatible alarms
  append evidence and update `last_seen`; they do not open a second case.
- A genuinely different location opens a linked child case. Long/recurring episodes stay one
  case with `first_seen`, `last_seen`, `episode_count` and append-only evidence.
- `provisional_basis` cases are promoted on canonical confirmation or closed `SUPERSEDED` on
  contradiction. Supersession never starts cooldown and never reverses an action.
- `CLOSED_CONFIRMED` / `CLOSED_REJECTED` start cooldown. During cooldown an alarm is stored as
  a `triage.suppression` row with a reason and expiry; it does not become a case. After
  cooldown a distinct episode opens a new case linked to its parent.
- `EXPIRED` means the approval deadline or planning horizon passed. It is not a silent close;
  the reason is recorded and evidence can reopen a linked case.
- An L2 count is an observation. A variance above the configured noise threshold becomes an
  adjustment proposal; the adjustment is a control action and needs a new approval.

## 3. Severity and expected cost

The versioned policy is `configs/policy/costs.v1.yaml`. Coefficients and costs are loaded once
and hashed into the plan/approval.

```text
s         = b0 + b1*c + b2*ln(1+V) + b3*p + b4*k + b5*z
E[C_none] = c * C_miss
E[C_a]    = C_act(a) + (1-c)*C_false(a) + c*(1-r_a)*C_miss
benefit   = E[C_none] - E[C_a]
```

- `c` is `π_case` (the calibrated case probability); `V` is estimated value at risk in cents;
  `p` is perishability; `k` is zone criticality; `z` is the robust detector score.
- `ln` is `Decimal.ln` under a fixed Decimal context; severity is quantized to 6 places.
- Benefits are integer cents with half-even rounding. Ties within one cent are recorded as
  near-ties before the deterministic tie-break.
- Action order: highest positive benefit; then lower action level; then action ID; then case ID.
- Guardrails override cost: cold chain is at least L3, negative available at least L2, and
  provisional cases are capped at L2. Every L3/L4 action requires approval.
- Guardrails may overrun a budget. The overrun is recorded and alerted; a guardrail is never
  silently deferred or suppressed.

`V` comes from `configs/eval/valuation.v1.yaml` and the twin's belief, never from `sim_truth`.
If valuation is missing, the configured family default is used and the degraded input is
recorded.

## 4. Capacity-constrained plans

One immutable plan is emitted per shift after the tick barrier:

```text
barrier = shift_end + allowed_lateness
plan runs only when at >= barrier and global_watermark >= barrier
```

The planner:

1. Loads open cases whose finalized evidence belongs to the shift.
2. Excludes provisional cases from L3/L4 and data-gap cases from inventory plans.
3. Computes the best action/benefit for each case with the cost policy.
4. Separates hard guardrails; they are selected first and may overrun budgets.
5. Ranks the remainder by `benefit / minutes`, then severity, first_seen and case ID.
6. Applies controller, supervisor and QA minute budgets, approver minutes, alert cap and a
   reserved audit share (default 10% of count minutes).
7. Applies capped aging and a fairness reserve for old cases.
8. Records every eligible case as `selected`, `deferred` or `suppressed` with an enumerated
   reason and an expiry. Deferred cases re-enter the next plan.
9. Saves the plan and items once. New evidence/correction or `plan_revision_required` emits
   revision `n+1` with `previous_plan_id`; the old plan is never edited.

Plan items carry the chosen action, alternatives, severity, probability, value at risk,
expected costs, benefit, minutes, priority, near-tie and overrun flags. The UI shows the
capacity math and all three dispositions.

### 4.1 Evaluation portfolio (D1–D5)

`immune.eval.triage` is the evaluation harness, not the production planner. Since D1 it uses
the case's evidence-derived quantity, calibrated probability, action minutes and value at
risk; the old hardcoded `0.8`/`1` path is available only through `legacy_inputs=True`.

- **D2 equal budget.** Every arm is debited in minutes and reports `spent_minutes` and
  `unspent_minutes`; no arm may exceed the budget. `abc` and `abc_only` are the same
  control. D5 reports a paired bootstrap over per-seed relative gains.
- **D3 oracles.** `oracle_probability`, `oracle_value` and `oracle_duration` use matched truth
  only inside the harness. The portfolio is a deterministic greedy by benefit/minute; travel
  data is unavailable, so configured count minutes document the cost proxy.
- **D4 hybrid.** `abc_hybrid` selects high-confidence anomaly cases first, fills the
  remaining minutes with ABC items, reports `value_from_abc_cents` and de-duplicates
  episodes. It is never used to claim pure triage beats ABC.
- **D5 result.** On seeds 42/43/101 the faithful triage arm is **−74.11%** versus ABC
  (95% −80.49% to −66.67%). The gate fails; the production policy is unchanged and the
  negative result is published. The demo cell is underpowered and not a production estimate.

## 5. Approvals and RBAC

An approval is immutable and bound to:

```text
(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)
```

- Target/parameters hashes are computed server-side from the selected plan item and action
  payload; the client cannot choose them. Canonical JSON + SHA-256 is used.
- L3 requires controller/QA/manager; L4 requires manager; the requester cannot approve; admin
  cannot approve stock writes. The database re-checks the same rules.
- `approval_ttl` defaults to 24 h. `approval_sla` is shorter; a tick past the SLA records an
  escalation, never an auto-approval. A tick past the deadline moves the case to `EXPIRED`.
- Approval decisions require `Idempotency-Key` and `expected_case_version`. A retry returns the
  original result; a different request under the same key is rejected.
- Approver identity is stored only in `audit.approval_identity`, which the application cannot
  read. Cases, evidence and API read models carry the approval reference and role only.
- Outcomes accept `human` and `sim_operator`. `sim_truth_eval` is rejected at the API and by a
  database check.

## 6. Control-writer saga

The command row in `triage.control_command` is the durable saga state; audit entries record
the transitions. No new event type is introduced.

```text
pending -> applied      (WMS acknowledged; approval consumed; control event appended)
   |----> shadowed      (shadow mode; no reservation, no consumption, no WMS)
   |----> failed        (retries exhausted; reconciliation opened)
   |----> unknown       (sent but not acknowledged; reconcile before retry)
unknown -> applied | failed
```

Assisted mode:

1. Transaction A inserts/keeps `pending`, reserves `approval_use`, audits pending and commits.
2. The WMS is called with the stable idempotency key.
3. Transaction B sets `approval_use.consumed_at`, appends the control event with target/
   parameters hashes, sets `applied`, audits applied and commits.
4. On timeout after send, record `unknown`, audit and query the WMS before retry. If the WMS
   cannot be queried, open reconciliation; never guess.
5. On restart, reconcile every `pending`/`unknown` command before processing new work. A
   reserved approval cannot be used for another action.
6. A later correction opens `reconciliation_required`; it never auto-reverses stock.

Shadow mode validates the approval and records `control.shadowed` with what would have
happened. It does not reserve/consume the approval, does not call the WMS and does not change
stock. Assisted mode is opt-in by configuration and governed by
[ADR-0022](adr/0022-assisted-mode-go-no-go.md): GO for the deterministic stub, NO-GO for a real
WMS until Phase 8 supplies the adapter, credentials, idempotency contract and a measured shadow
period.

## 7. Audit

Every case transition, plan, approval, control command, reconciliation and outcome appends a
canonical audit entry. The chain is:

```text
entry_hash = SHA-256(prev_hash || canonical_payload)
```

The payload is enumerated and contains no identity, free text, raw event body or worker metric.
A per-run advisory lock serializes append in PostgreSQL. `/v1/runs/{run_id}/audit/verify`
returns `audit_chain_ok` and the head hash; a break is an alert.

## 8. Determinism and hash scope

- The finalized action log includes cases, evidence, shadow actions, plans/items, approvals,
  action tasks, control commands and outcomes. It excludes provisional records and wall-clock
  fields (`created_at`, `updated_at`, `reserved_at`, `consumed_at`, `external_ref`).
- Human decisions are inputs: approval/rejection/outcome events are replayed at their canonical
  position. Deadlines are derived from event time, not a re-read wall clock.
- Probabilities/severities/priorities are quantized to 6 places; money is integer cents; no
  floats in a hashed record.
- Phase 1–4 scenarios contain no Phase 5 records and keep their golden hashes unchanged.
- The same plan inputs and policy produce the same plan hash in memory and PostgreSQL.

## 9. API and persistence

- `GET /v1/plans`, `/v1/plans/{id}`, `/v1/runs/{run_id}/approvals`,
  `/v1/approvals/{id}`, `/v1/runs/{run_id}/control-commands`,
  `/v1/runs/{run_id}/audit/verify`, `/v1/cases/{id}/tasks`.
- `POST /v1/cases/{id}/decision`, `POST /v1/cases/{id}/outcome`,
  `POST /v1/reconciliations/{id}/resolve`.
- Migration `0016` adds/changes the case, plan, item, link, outcome, task, decision, sequence,
  suppression, reconciliation and control-command tables, with immutability/state triggers and
  least-privilege grants.
- The UI calls the API only. It shows the queue, plan/capacity math, approval queue, case
  action/evidence, tasks and audit status.

## 10. Operational checks

```bash
make test-triage
make test-triage-perf
make triage-eval
make improvement-b4
make improvement-d5
make verify-phase5
```

- 5,000-case planning is a recorded performance slice, not an event-path latency claim.
- PostgreSQL and Compose must be recorded separately when the environment cannot run them.
- A negative triage-curve result is reported as a finding; the detection holdout stays sealed.
