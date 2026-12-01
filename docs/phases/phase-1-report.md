# Phase 1 Report — Vertical Slice

**Status:** Complete
**Date:** 2026-12-01
**Scope:** [`phase-1-backlog.md`](phase-1-backlog.md) P1.1–P1.12
**Decision record:** [ADR-0010](../adr/0010-phase1-vertical-slice.md)

## Outcome

One seeded seven-day scenario runs end to end in process:

```text
simulator (physical + observed scan)
  -> gateway validation/idempotency
  -> twin stock projection
  -> putaway obligation
  -> overdue innate rule (healthy source only)
  -> one provisional case
  -> one immutable evidence card
  -> one shadow-control record (no approval, no WMS)
  -> Query API / minimal UI
```

The phantom receipt is observed at `DOCK-1` but never physically arrives. The normal
receipt in the same slice is put away and closes its obligation, so the run proves both the
alarm and the non-alarm path. The scenario defaults to 168 simulated hours at one-minute
ticks: 10,420 events, one case, one evidence card and one shadow action.

Replay hashes:

```text
action_log_hash  5ed4125ffea4c66b2f9650591db8e1bfa1869b3d1a3957d1b44907f82e41708f
state_hash       a52e6cf1caa258a7f24b2fab619fe304cf4150502fb0ccf57d056c527472cf7a
```

The in-memory and PostgreSQL adapters produce the same hashes (see verification below).

## Work-item evidence

| ID | Delivered | Evidence |
|---|---|---|
| P1.1 | Deterministic simulator with separate physical and observed layers; UUIDv5 IDs; simulator-backed clock; ingestion through `EventIngestionService` | `adapters/simulator/scenario.py`, `adapters/clock/system.py`, `configs/scenarios/phantom_receipt.yaml`, `tests/integration/test_scenario_slice.py` |
| P1.2 | Strict validation, idempotency, append, run creation and a rejection path that stores only a body hash and reason code | `adapters/api/main.py`, `adapters/in_memory/event_log.py`, `adapters/db/event_store.py`, `tests/integration/api/test_query_api.py` |
| P1.3 | Receipt/putaway stock projection; `available = on_hand − allocated`; dock quantity | `domain/twin.py`, `tests/unit/test_twin_projection.py` |
| P1.4 | Putaway obligation opened by receipt, deadline policy, partial close, tolerance, overdue classification | `domain/twin.py`, `tests/unit/test_twin_projection.py` |
| P1.5 | `phantom_receipt → overdue_putaway` innate rule; healthy-source check; provisional flag | `domain/innate.py`, `tests/unit/test_twin_projection.py` |
| P1.6 | One case per stable case key; immutable evidence with state revision, aggregate version and state hash | `application/cases.py`, `domain/cases.py`, `migrations/twin/versions/0010_phase1.py`, `tests/unit/test_cases.py` |
| P1.7 | Shadow control record with explicit `approval_reserved=false`, `approval_consumed=false`, `wms_called=false` | `domain/cases.py`, `application/cases.py`, PostgreSQL trigger |
| P1.8 | Case list/detail/evidence and run metrics from the Query contract; API-only UI | `adapters/api/main.py`, `tests/integration/api/test_query_api.py` |
| P1.9 | Minimal queue, case detail, evidence and provisional/final marker | `ui/placeholder.py`, `tests/unit/test_ui.py` |
| P1.10 | Snapshot and cursor per batch; restart restores; snapshot-ahead-of-cursor is safe | `application/scenario.py`, `adapters/in_memory/repositories.py`, `adapters/db/repositories.py`, `tests/integration/test_scenario_slice.py` |
| P1.11 | Ingest/append metrics plus pipeline processed/latency/case/shadow metrics | `observability/metrics.py`, `adapters/demo.py`, `/metrics` |
| P1.12 | Two runs produce the same canonical action-log hash; pinned in a golden fixture | `tests/golden/test_phase1_scenario.py`, `tests/golden/fixtures/phase1_expected.json` |

## Verification

| Check | Result |
|---|---|
| `make verify-phase1` | Passed end to end (lint, typecheck, imports, tests, migrations, DB, security) |
| `make lint` | Passed (Ruff check and format check) |
| `make typecheck` | Passed from a clean mypy cache (58 source files) |
| `make test-imports` | 6 contracts kept, 0 broken |
| `make test` | 130 non-database tests passed (unit, property, contract, golden, API) |
| `make test-db-invariants` | 52 database tests passed (approval, audit, grants, Phase 1 persistence) |
| `make migrate-check` | Migrations applied from empty; head `0010` |
| `make test-security` | 4 privacy/security tests passed; secret scan clean |
| `pip-audit --skip-editable` | No known vulnerabilities |
| `pytest -m compose` | Compose file parses and keeps the seven-service binding contract |
| `make demo` | 10,420 events; hash `5ed4…708f` |
| PG demo | Same action-log and state hash as in-memory |
| Total collection | 187 tests |
| `make compose-smoke` | **Not run**: Docker daemon unavailable in this environment. The Phase 0 Compose skeleton is unchanged; Phase 1 is verified in-process and against PostgreSQL. |

## Design notes

- **Arrival offsets do not enter state hashes.** In-memory offsets are per run and PostgreSQL
  offsets are global; including them made adapter hashes disagree. Offsets are transport
  metadata and remain in snapshot metadata for recovery (ADR-0010).
- **State and cursor commit per batch.** `StateRepository.commit_batch` writes the state
  checkpoint and cursor in one PostgreSQL transaction (one lock in memory). The snapshot is
  authoritative for recovery; the cursor is monotonic and records the same offset. A crash
  between the two cannot occur in PostgreSQL and is recoverable in memory.
- **Replay is idempotent at the case boundary.** The projection records raised alarm IDs in
  state, and the case service also checks for an existing evidence card by
  `(case_id, obligation_id, reason_code)` so a snapshot rewind cannot mint a second card.
- **Evidence and shadow actions are database-immutable.** Triggers reject update and delete;
  the engine role has only `SELECT, INSERT`.
- **The Phase 1 action-log scope includes provisional records** because the slice has one
  writer and a fixed arrival order. Phase 2 moves to the finalized-only default scope with
  watermarks.

## Known limitations / follow-ups

- The twin is a snapshot-backed cache; normalized twin tables, watermarks, corrections and
  the finalized-only hash scope are Phase 2.
- The case stays `OPEN` and provisional; promotion/supersession on canonical confirmation is
  Phase 2.
- Compose still runs the Phase 0 worker/simulator stubs. The Phase 1 demo is the
  `make demo` / `make demo-db` path; wiring the scenario player into Compose is Phase 8.
- Query `/v1/plans` is not implemented; there are no plans before Phase 5.
- The UI is the minimal Phase 1 queue/detail/evidence page; the full Streamlit UI is Phase 8.
- `processing_latency_p95_ms` is measured per runner invocation; the evaluation/reporting
  path in Phase 3 will accumulate run metrics properly.
