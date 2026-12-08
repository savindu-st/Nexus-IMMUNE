# Phase 5 — Triage and Control: Implementation Report

**Version 1.3 · 2026-12-07 · Status: Verified — `make verify-phase5`, 75 PostgreSQL DB tests, the `immune:phase5` Compose stack and the assisted-mode go/no-go (ADR-0022) passed**
**Sign-off:** Project owner reviewed and signed off this report, ADR-0019 to ADR-0022 and
[`docs/triage.md`](../triage.md) on **2026-12-08**. Real-WMS assisted writes remain NO-GO until
Phase 8 (ADR-0022).

This report records the Phase 5 implementation evidence. The plan
[`phase-5-triage-and-control.md`](phase-5-triage-and-control.md) remains the work breakdown;
ADR-0019/0020/0021 and [`docs/triage.md`](../triage.md) are normative for lifecycle, policy,
approvals and the control saga. The detection holdout remains sealed.

## 1. What was implemented

| Area | Implementation |
|---|---|
| Case lifecycle | `application/case_lifecycle.py`, `domain/triage.py`; transition matrix, active-case uniqueness, episode ordinal, cooldown suppression, linked reopening, promotion/supersession, explicit expiry |
| Severity/cost | `configs/policy/triage.v1.yaml`, `configs/policy/costs.v1.yaml`; `domain/triage.py` pure formulas with `Decimal.ln`, integer cents, guardrails, near-ties and deterministic tie-breaks |
| Capacity planner | `application/triage.py`; shift barrier, watermark gate, selected/deferred/suppressed items, budgets, audit reserve, aging/fairness, guardrail overrun, immutable plans and revisions |
| Approvals | `application/triage.py`; server-computed target/parameter hashes, immutable approval, L3/L4 RBAC, self/admin rejection, TTL/SLA, idempotent decisions |
| Control saga | `application/control.py`; shadow and assisted modes, reserve-before-WMS, consume-with-applied, unknown/retry/reconciliation, restart path in `workers/main.py` |
| Audit | `application` calls through `AuditRepository`; in-memory and PostgreSQL hash-chain writers, `/v1/runs/{run_id}/audit/verify` |
| Persistence | Migration `0016` (plans/items/links/outcomes/tasks/decisions/sequences/suppressions/reconciliations, case/control/approval extensions, triggers and grants) |
| Query/UI | `/v1/plans`, `/v1/plans/{id}`, `/v1/runs/{run_id}/approvals`, `/v1/approvals/{id}`, `/v1/runs/{run_id}/control-commands`, `/v1/runs/{run_id}/audit/verify`, `/v1/cases/{id}/tasks`, decision/outcome/reconciliation commands; UI plan/approval/task/audit views |
| Evaluation | `eval/triage.py` equal-budget curve and `immune-eval triage-curve`; `make triage-eval`, Phase 5 CI jobs |
| Config/deps | No new runtime service; existing FastAPI/SQLAlchemy/PyYAML/Prometheus stack |

## 2. Contract and safety behaviour

- The event contract is unchanged. Plans, approvals, tasks, commands and outcomes are triage
  records plus the existing decision/control events.
- The control-event trigger remains the final arbiter. The dedicated control sink writes
  `control_target_hash`/`control_parameters_hash`; the public gateway still rejects control
  events.
- Approval `approval_use` is single-use. Self-approval, admin approval, wrong role, expiry,
  hash mismatch and reuse are rejected by the policy and/or database.
- Shadow mode does not reserve/consume an approval or call the WMS. Assisted mode consumes
  the approval atomically with `control.applied`.
- Approver identity is stored only in the audit identity table; Query read models expose role
  and reference only.
- Provisional cases are capped at L2 and cannot trigger control.
- Triage/application/policy code does not import `immune.eval` or `sim_truth`; valuation is a
  config/twin input.

## 3. Migration and persistence

- `alembic heads` reports `0016 (head)`.
- Offline SQL generation for the full chain succeeded (`alembic upgrade head --sql`), and the
  generated SQL contains the Phase 5 tables, triggers and grants.
- PostgreSQL DB tests were added in `tests/integration/db/test_phase5_triage.py` for active-case
  uniqueness, plan immutability, outcome source rejection, control state guards, audit chain,
  relations and grants.
- **Database verification:** migration `0016` applied successfully. The first DB run exposed
  test-fixture issues (`ensure_run()` re-inserted a run; two tests passed a libpq DSN instead
  of a URL) and then a psycopg timezone issue (`Asia/Colombo` `timestamptz` rejected by strict
  UTC validation). The adapter now normalizes with `astimezone(UTC)`. The rerun passed
  **75 DB tests**, including all six Phase 5 tests.
- **Full gate:** `make verify-phase5` completed successfully with the final line
  `Phase 5 verification complete (Compose is verified separately).`
- **Compose verification:** the `immune:phase5` stack built and all six long-running services
  are healthy. The migrate one-shot exits successfully and `docker compose run --rm migrate
  alembic current` reports `0016 (head)`. API `/healthz`, `/readyz`, UI `/healthz`,
  `/v1/plans`, `/v1/runs/{run_id}/approvals` and `/v1/runs/{run_id}/audit/verify` all pass.

## 4. Verification evidence (combined agent/user environment)

| Check | Result |
|---|---|
| Ruff check + format | clean |
| mypy | clean, **112 files** |
| import-linter | **6/6** contracts kept |
| Non-DB suite | **287 passed**, 76 deselected |
| Contract suite | **34 passed**, 329 deselected |
| Eval suite | **44 passed**, 319 deselected |
| Triage suite | **30 passed** |
| Triage performance | 5,000-case plan passed in **0.92 s** (recorded slice, not event-path latency) |
| Security | 4 passed; secret scan clean |
| `alembic heads` | `0016 (head)` |
| PostgreSQL DB suite | **75 passed** at head `0016` |
| `make verify-phase5` | **passed** |
| Compose | **`immune:phase5` built; six services healthy; `0016 (head)`; probes pass** |
| Assisted go/no-go | **ADR-0022 signed: GO for the stub, NO-GO for a real WMS** |
| Offline migration SQL | generated successfully |

Phase 5 is verified, including the assisted-mode decision. The go/no-go record
[ADR-0022](../adr/0022-assisted-mode-go-no-go.md) permits assisted mode only against the
deterministic stub; real-WMS writes remain blocked until Phase 8 provides the adapter,
credentials, external idempotency/query-before-retry contract and a measured shadow period.

## 5. Equal-budget curve

Command: `uv run python -m immune.eval triage-curve --out artifacts`.

Report: `artifacts/reports/triage/eval-demo-a-ds-9a860262e8aa52c3a4b5/curve.{json,md}`.

At the 1.0 budget point (the demo's 10 cases):

| Arm | Minutes | Value found (cents) |
|---|---:|---:|
| triage | 45 | 46,000 |
| detection-only | 45 | 46,000 |
| ABC | 50 | 72,500 |
| random | 50 | 20,500 |

**Finding:** on the underpowered demo the triage arm equals detection-only and does not beat
ABC. The ranking is benefit/minutes, but the demo's cases and valuation do not create a
meaningful ordering or enough cases to fill the budget. This is reported as a negative
finding; the curve is not evidence that triage beats ABC. The calibration-split run with the
powered detection cases is the meaningful comparison and is a Phase 7/8 follow-up.

## 6. Known limitations

- The first Compose build exposed a missing `configs/` copy in the runtime image; the
  Dockerfile now copies it. A later control-writer healthcheck failure was fixed by making the
  poll loop heartbeat every cycle and log poll failures. The final stack is healthy.
- The control-writer WMS is the deterministic stub; no real WMS credentials or HTTP adapter
  are shipped. ADR-0022 records GO for stub-assisted testing and NO-GO for real-WMS writes.
- Demo auth uses explicit headers and a pseudonymous approver reference. OIDC maps to the same
  reference in Phase 8.
- The UI is minimal and API-driven; it shows the plan/approval/task/audit views but has no
  interactive approval form yet.
- The triage curve is a demo result and is not powered for a per-archetype claim.
- `CaseLifecycleService` is integrated into `DetectionAlarmService` as an optional lifecycle;
  the Phase 4 detection evaluation path still constructs the service without it. Wiring the
  full detection/eval path to lifecycle is a follow-up.
- A correction after a completed action creates a reconciliation record through the service
  API; a live end-to-end correction scenario is a Phase 7 chaos item.

## 7. Phase 6 handoff

- Case outcomes are persisted with `human`/`sim_operator` sources; `sim_truth_eval` is
  rejected.
- Plans, approvals, tasks, commands and outcomes are immutable and included in the finalized
  action log when a triage repository is supplied.
- The control writer has shadow/assisted paths and restart reconciliation; the audit chain is
  queryable.
- The equal-budget curve and its negative finding are recorded; the detection holdout is
  sealed.
- Assisted-mode go/no-go is recorded in ADR-0022: the stub is approved for demo/testing; a real
  WMS requires a Phase 8 adapter, credentials, idempotency contract and measured shadow period.
