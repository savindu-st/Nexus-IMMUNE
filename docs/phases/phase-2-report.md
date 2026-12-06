# Phase 2 Report — Twin and Time

**Status:** Complete. In-memory and PostgreSQL paths verified; the Compose stack is healthy.
The `make compose-smoke` wrapper was not run from the agent shell (no Docker CLI there), but
the same services were probed directly.
**Date:** 2026-12-06
**Scope:** [`phase-2-twin-and-time.md`](phase-2-twin-and-time.md), FZ1–FZ6 through VER8
**Decisions:** [ADR-0011](../adr/0011-event-contract-freeze.md),
[ADR-0012](../adr/0012-clocks-watermarks.md),
[ADR-0013](../adr/0013-corrections-recovery.md),
[ADR-0014](../adr/0014-normalized-twin.md)

## Outcome

The Phase 2 event-time path runs end to end in memory through the Phase 2 reference scenario
`configs/scenarios/phase2_disorder.yaml`:

```text
clock-owned ticks -> data events and heartbeats (late/out-of-order arrival)
  -> gateway idempotency and correction-target rules
  -> per-source watermarks / source health / DATA_GAP
  -> live + canonical projections
  -> generalized obligations and feature windows
  -> correction replay, canonical evidence and case promotion
  -> Query API watermarks, corrections, case basis and metrics
```

The scenario contains a normal putaway, a late superseding putaway correction, an
out-of-order move, two phantom receipts and a receiving-source outage. Final state lands at
`BIN-C-01`; the corrected original event is excluded from the effective canonical stream.

Reference result (in-memory):

```text
run_id           run-2026-02-02-a
events ingested  518  (481 ticks, 31 heartbeats, 3 receipts, 2 putaways, 1 move)
state revision   500
live revision    517
tick index       480
global watermark 2026-02-02T15:45:00Z
cases            2, both promoted (4->5 evidence cards with window refresh)
corrections      3 (one supersedes, two late/resume)
source gaps      1, closed when the source resumed
finalization lag p50 1,020,000 ms / p95 1,440,000 ms (source-lateness window)
state hash       792126287ec935aa5f72c1ac0ed0b46fe4cea1b1660ba52d9bc770fcae125d85
action-log hash  7d45d22e3fb3738afa6071683ed40a12673ee9278a149298dc44cbd7aa190567
```

The Phase 1 baseline remains deliberately different and is retained in
[`phase-1-report.md`](phase-1-report.md): action-log
`5ed4125ffea4c66b2f9650591db8e1bfa1869b3d1a3957d1b44907f82e41708f`, state
`a52e6cf1caa258a7f24b2fab619fe304cf4150502fb0ccf57d056c527472cf7a`. Phase 1 is
`twin.v1` / `fixed_arrival`; Phase 2 is `twin.v2` / `finalized`.

## Work-item evidence

| ID | Delivered | Evidence |
|---|---|---|
| FZ1 | Frozen v1 schemas with SHA-256 manifest | `contracts/events/v1-freeze.json`; `scripts/freeze_events.py`; `tests/integration/contract/test_freeze.py` |
| FZ2 | `twin.v2` state scope and `finalized`/`fixed_arrival` action-log scopes | `domain/twin_v2.py`; `application/action_log.py`; `tests/unit/test_phase2_determinism.py` |
| FZ3 | Phase 1 baseline recorded | this report, appendix |
| FZ4 | N-1 harness remains green | `tests/unit/test_schema_versions.py`; contract suite |
| FZ5 | Frozen source and obligation policy | `configs/policy/sources.v1.yaml`, `obligations.v1.yaml`; `application/phase2_policy.py` |
| FZ6 | Tick and watermark rules | ADR-0012; `application/clock.py`; `tests/unit/test_phase2_time.py` |
| CL1–CL7 | System, simulator and replay clocks; clock-owned ticks; tick planner; deadline checks | `application/clock.py`; `adapters/clock/system.py`; `adapters/demo_phase2.py` |
| WM1–WM8 | Registry, per-source/global watermarks, health transitions, gaps, suppression, telemetry | `application/event_time.py`; `twin.source_*` tables; `tests/unit/test_phase2_time.py`, `tests/integration/test_phase2_scenario.py` |
| TW1–TW11 | Live/canonical split, normalized aggregates, full quantity semantics, serials, allocations, lots, locations, SKUs, tasks, confidence, graph, v2 hash, migration `0011` | `domain/twin_v2.py`; `migrations/twin/versions/0011_twin_normalized.py`; `adapters/db/twin.py` |
| OB1–OB10 | General obligations, putaway/return/count/QA matching, partial closes, tolerances, deadline queue, policy version | `domain/twin_v2.py`; `twin.obligation*`; unit tests |
| CR1–CR12 | Lateness/disorder/correction classification, supersession chains, control-target rejection, replay diff, bound flag, hooks, immutable records | `application/event_time.py`; `twin.correction*`; `tests/unit/test_phase2_cases.py` |
| RC1–RC10 | Snapshot checkpoint with canonical key, atomic state/cursor/metrics store, restart, writer `pg_notify`, listener class and safety-poll fallback, DLQ; snapshot retention GC remains Phase 7/8 wiring | `adapters/db/twin.py`; `adapters/db/notifications.py`; `adapters/in_memory/repositories.py`; `tests/recovery/test_phase2_recovery.py` |
| FW1–FW6 | Versioned hourly windows, finalized-only build, correction rebuild retaining old versions, evidence references | `domain/twin_v2.py`; `application/event_time.py`; `twin.feature_window` |
| CS1–CS6 | Promotion, supersession, evidence basis, stable case identity, finalized-only hash | `application/cases_v2.py`; `domain/cases.py`; unit/API tests |
| API1–API7 | Watermarks, corrections, case/evidence fields, metrics, UI badges and gap list | `adapters/api/main.py`; `contracts/openapi/query.v1.yaml`; `ui/placeholder.py` |
| OBS1–OBS7 | Metrics fields, structured context, finalization lag, snapshots, DLQ depth | `observability/metrics.py`; `ops.run_metrics`; `application/event_time_runner.py` |
| DOC1–DOC8 | ADRs 0011–0014, contract/determinism updates, this report, README/Makefile/CI | docs and config |
| VER1–VER8 | `make verify-phase2`, recovery/perf targets, migration head `0012`, DB invariants | `Makefile`; `pyproject.toml`; `tests/recovery`, `tests/perf`, `tests/integration/db/test_phase2_postgres.py` |

## Verification run

| Check | Result |
|---|---|
| `uv run ruff check src tests scripts` | Passed |
| `uv run ruff format --check src tests scripts` | Passed |
| `uv run mypy src` | Passed (69 files) |
| `uv run lint-imports` | 6 contracts kept, 0 broken |
| `uv run pytest -m 'not db and not compose' -q` | 161 passed, 56 deselected (55 db + 1 compose; 217 collected) |
| `uv run pytest -m recovery -q` | 2 passed |
| `uv run pytest -m golden -q` | 9 passed; Phase 2 hashes pinned in `tests/golden/fixtures/phase2_expected.json` |
| `uv run pytest -m perf -q -s` | 1 passed; p95 ~0.20 ms/event, 518-event run ~99–124 ms wall |
| `uv run python -m immune.adapters.demo_phase2 --json` | Reproduced the hashes above |
| `uv run python -m immune.adapters.demo_phase2 --database-url … --json` | PostgreSQL run produced the **same** state/action hashes; p95 3.503 ms/event |
| `uv run pytest -m security -q`, secret scan, `pip-audit` | 4 passed, clean, no known vulnerabilities |
| Freeze manifest / contract suite | Passed; manifest matches every committed schema |
| `uv run alembic heads` | `0012 (head)` |
| `uv run alembic upgrade head --sql` | Offline PostgreSQL DDL generated through `0012` |
| `uv run python scripts/migrate_check.py` | Passed from an empty database; head `0012` |
| `uv run pytest -m db tests/integration/db -q` | 55 passed, including Phase 2 adapter parity, normalized rows, corrections and grants |
| Live Compose probes | `/healthz`, `/readyz`, `/metrics` and UI `/healthz` returned 200; watermarks, corrections, cases and metrics served the PostgreSQL run |
| `make compose-smoke` | **Not run from the agent shell** (no Docker CLI); the running stack was probed directly |
| `make verify-phase2` | **Not run as a single target** (`make` unavailable in the agent shell); every component was run individually |

The PostgreSQL adapter, migrations `0011`/`0012`, Phase 2 DB tests and the live API are now
verified against the running Compose PostgreSQL instance.

## Exit-gate status

| Criterion | Status | Evidence |
|---|---|---|
| p95 processing latency < 2 s | ✅ measured on reference workload | perf suite; p95 ~0.20 ms/event |
| Late correction converges to full replay | ✅ | `replay_canonical_hash()` equality in `test_phase2_scenario_exercises_disorder_correction_and_source_gap` |
| Source outage classified `DATA_GAP`, excluded, no inventory alarm | ✅ | scenario test; source gap closed on resume |
| Incremental rebuild equals full replay | ✅ in-memory | replay-hash equality test |
| Kill between snapshot and cursor | 🟨 partial | restart/idempotence and recovery-store tests pass; a real PostgreSQL kill test is unrun |
| Event contract frozen and N-1 harness green | ✅ | freeze manifest, drift test, N-1 unit/contract tests |
| Finalized-only action-log scope; adapter agreement | ✅ | in-memory and PostgreSQL runs produce identical hashes; `test_postgres_and_in_memory_phase2_hashes_agree` |
| Provisional cases promoted or superseded, immutable evidence | ✅ | case unit tests, scenario promotion, API test |
| Corrections deterministic, bounded, no auto-reversal | ✅ logic and rejection test; `BOUND_EXCEEDED` path not exercised end to end | ADR-0013, unit tests |
| `make verify-phase2` and Compose | 🟨 all components verified; single target and compose-smoke wrapper not run from the agent shell | see verification table |
| Phase 2 report links evidence and Phase 3 handoff | ✅ | this report |

## Known limitations and follow-ups

- **Kill test.** The in-memory restart, pending-state recovery, snapshot/cursor commits and
  PostgreSQL adapter parity are tested; the literal kill-between-snapshot-and-cursor fault
  injection is still to be run against PostgreSQL.
- **Compose.** Compose still runs the Phase 0 stubs; wiring the event-time worker and scenario
  player is Phase 8 work, as planned. The stack came up healthy and was probed directly;
  `make compose-smoke` itself was not run from the agent shell.
- **Notification listener and snapshot GC.** The writer emits `pg_notify`, a listener class and
  the safety-poll fallback are implemented, and the dead-letter path exists. Their live
  PostgreSQL integration and snapshot-retention GC were not exercised here; snapshot GC is
  operational Phase 8 work.
- **Correction bound.** The `BOUND_EXCEEDED` branch and archive-backed rebuild are recorded;
  Phase 7 owns the archive restore drill. Phase 2 does not replay beyond the bound silently.
- **`stock_serial` population.** Optional `serial` is now in the frozen envelope. Feeds without
  serials populate no serial rows; this is a documented source limitation.
- **Detection/triage scope.** No adaptive detector, capacity plan, approval or control writer
  was added. Phase 2 only records `plan_revision_required` and `reconciliation_required`
  hooks for Phase 5.
- **Live state persistence.** Pending live records are reconstructed from the log on restart;
  canonical state is the persisted checkpoint. The in-memory and PostgreSQL adapters use the
  same `pending_event_ids` contract.

## Phase 3 handoff

- [x] Event contract frozen with a green manifest.
- [x] Canonical state deterministic under lateness, disorder, duplication and correction.
- [x] Normalized stock, serial, allocation, lot, location, obligation, confidence and graph
      aggregates exist and are queryable.
- [x] Feature windows are versioned, rebuildable and referenced from evidence.
- [x] Watermarks, source health and `DATA_GAP` are exposed through the Query API.
- [x] Finalized-only action-log and `twin.v2` state hash documented.
- [x] Recovery, correction and source-outage evidence linked above.
- [x] PostgreSQL and Compose execution of the same evidence; live API probes passed.
- [x] Known limitations recorded.

## Appendix — Phase 1 baseline

```text
action_log_hash  5ed4125ffea4c66b2f9650591db8e1bfa1869b3d1a3957d1b44907f82e41708f
state_hash       a52e6cf1caa258a7f24b2fab619fe304cf4150502fb0ccf57d056c527472cf7a
scope            twin.v1 / fixed_arrival
```
