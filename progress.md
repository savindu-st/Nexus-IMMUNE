# IMMUNE — Progress

> Living project state, maintained by agents. **Every codebase change must update this
> file in the same turn** (see `AGENTS.md`). Add newest change-log entries at the top.

**Last updated:** 2026-12-01
**Current phase:** Phase 1 complete; Phase 2 ready to start
**Working tree:** Phase 1 implementation uncommitted (no commit requested)

## Current status

| Area | State | Notes |
|---|---|---|
| Phase 0 foundation | ✅ Complete | Exit gate verified locally; evidence in `docs/phases/phase-0-report.md` |
| Phase 1 vertical slice | ✅ Complete | Phantom receipt → case/evidence/shadow, Query API/UI, stable replay hash; `docs/phases/phase-1-report.md` |
| CI workflow | ✅ Defined | GitHub-hosted run pending; branch protection still to enable |
| Compose skeleton | ✅ Verified | Seven services healthy in Phase 0; Phase 1 does not change the services |
| Database invariants | ✅ Verified | Approval binding, reuse, expiry, audit chain, grants, immutable evidence |
| Documentation | ✅ Phase 1 set | ADR-0001–0010, event contract, determinism, threat model, Phase 1 report |

**Verification:** Phase 0 local suites remain green (Compose smoke was not rerun). Phase 1:
`make verify-phase1` passed end to end. It covers `make lint`, `make typecheck`,
`make test-imports`, 130 non-database tests, 52 database tests, `make migrate-check`
(head `0010`), 4 security tests, secret scan and `pip-audit`. Separately, the
Compose-config test passed. `make demo` and the PostgreSQL demo both produced action-log hash
`5ed4125ffea4c66b2f9650591db8e1bfa1869b3d1a3957d1b44907f82e41708f`. Docker Compose smoke
was not run because the Docker daemon is unavailable in this environment.

## Phase overview

| Phase | State |
|---|---|
| 0 — Foundation | ✅ Complete |
| 1 — Vertical slice | ✅ Complete |
| 2 — Twin and time | ⬜ Not started; next |
| 3 — Evaluation spine | ⬜ Not started |
| 4 — Detection | ⬜ Not started |
| 5 — Triage and control | ⬜ Not started |
| 6 — Learning | ⬜ Not started |
| 7 — Evaluation at scale | ⬜ Not started |
| 8 — Product and pilot readiness | ⬜ Not started |

## Next

1. Enable branch protection for the CI required checks (`lint`, `typecheck`, `unit`,
   `property`, `contract`, `golden`, `db`, `compose`, `security`).
2. Start Phase 2: freeze the event schema at the start of the phase, then implement the
   two clocks, per-source watermarks and source health, normalized twin tables, full
   obligation matching, corrections and snapshot/cursor recovery.
3. Keep the event contract additive until the Phase 2 freeze; record any change in
   `docs/event-contract.md` and the ADR set.
4. Phase 1 stores the twin as a snapshot-backed cache. Phase 2 must preserve the canonical
   state fields (or version the state hash) when it normalizes twin storage.

## Known limitations

- OIDC, TLS, secret manager, backup/PITR and external audit anchoring are pilot work.
- Compose still runs the Phase 0 worker/control-writer/simulator stubs; the Phase 1 demo is
  the `make demo` / `make demo-db` path. The UI calls the Query API and is minimal.
- The twin is a snapshot-backed cache; normalized twin tables, watermarks, corrections and
  the finalized-only action-log scope are Phase 2.
- Cases stay `OPEN` and provisional; promotion/supersession on canonical confirmation is
  Phase 2. Query `/v1/plans` is not implemented before Phase 5.
- `sim_truth` is a schema only; truth tables and the matcher arrive in Phase 3.
- Archive/retention deletion and restore drills are Phase 8; policy metadata exists.
- GitHub-hosted CI has not been executed from this environment; the local equivalent passed.
- Docker Compose smoke was not run for Phase 1 because the Docker daemon is unavailable;
  the Compose config test passed.

## Blocked

- None.

## Change log

### 2026-12-01 — Phase 1 vertical slice

- Added the deterministic phantom-receipt scenario (`configs/scenarios/phantom_receipt.yaml`)
  with separate physical and observed layers, UUIDv5 identifiers, a simulator-backed clock
  and ingestion through `EventIngestionService`.
- Added the minimal twin projection (`domain/twin.py`): receipt/putaway balances,
  `available = on_hand − allocated`, putaway obligations with deadline/tolerance/partial
  close, source health and overdue classification.
- Added the innate rule `phantom_receipt → overdue_putaway` (`domain/innate.py`) and case,
  evidence and shadow-control use cases (`domain/cases.py`, `application/cases.py`).
  Evidence and shadow records are immutable; shadow records explicitly reserve/consume no
  approval and call no WMS.
- Added `application/scenario.py` with snapshot/cursor recovery, action-log hashing and a
  replay summary; `adapters/demo.py` and `make demo` / `make demo-db`.
- Extended the Query API with `/v1/cases`, `/v1/cases/{id}`, `/v1/cases/{id}/evidence` and
  `/v1/runs/{run_id}/metrics`, and upgraded the UI to a Query-API-only queue/detail page.
- Added gateway rejection records (body hash + enumerated reason, no payload), injectable
  case/state repositories, and pipeline metrics.
- Added migration `0010_phase1` (twin aggregate state, immutable evidence, shadow actions,
  run metrics, case evidence columns) with least-privilege grants and immutability triggers.
- Extended in-memory and PostgreSQL repositories, including cursor/run metrics and
  idempotent evidence per obligation.
- Added ADR-0010, the Phase 1 report, determinism notes, README/Makefile targets and tests.
- Checks: `make lint`, `make typecheck` (clean cache), `make test-imports`, 130 non-database
  tests, 52 database tests, `make migrate-check` (head `0010`), 4 security tests, secret scan,
  `pip-audit`, Compose config test. In-memory and PostgreSQL demos both produced action-log
  hash `5ed4125ffea4c66b2f9650591db8e1bfa1869b3d1a3957d1b44907f82e41708f`.
- Docker Compose smoke was not run: the Docker daemon is unavailable in this environment.
- No commit made (no explicit commit request).

### 2026-12-01 — Typecheck CI follow-up: remove stale-cache-dependent ignore

- Removed `# type: ignore[arg-type]` from the `EventAdapter` construction. With
  `TypeForm(EventDiscriminated)` and a clean mypy cache, the adapter type-checks without
  suppression; the ignore was an artifact of a stale local cache.
- Verified from a clean cache: `rm -rf .mypy_cache && make typecheck` → success.
- Checks: Ruff clean; contract suite passed (31 tests).
- No commit made (no explicit commit request).

### 2026-12-01 — Typecheck fix for the discriminated event adapter

- Wrapped the event-union `Annotated[...]` in a named `TypeAlias` and `TypeForm(...)` in
  `src/immune/domain/events.py`, satisfying mypy's `TypeForm` recognition while keeping
  Pydantic's runtime discriminator behaviour.
- No contract or runtime schema change: the generated `events.v1.schema.json` is unchanged.
- Checks: `make typecheck` passed; Ruff clean; non-database suite passed (104 tests).
- Commit: `fix(domain): make event union adapter type-check under mypy`.

### 2026-12-01 — Agent workflow and progress tracking

- Added `AGENTS.md`: mandatory progress updates, no-commit-unless-asked rule, verification
  and safety expectations for coding agents.
- Added this `progress.md` as the living project state and change log.
- Linked the agent workflow and progress log from `README.md` and `CONTRIBUTING.md`.
- No production code changed. No commit made (explicit no-commit rule).
- Checks: `make lint` passed; documentation links/files verified; full gate not re-run
  (documentation-only change).

### 2026-12-01 — Phase 0 foundation (commit `ecb6e60`)

- Repository scaffold: Python 3.12, `uv` lock, Ruff, mypy, pytest/Hypothesis, pre-commit,
  Makefile, import-linter rules.
- Strict event contract for 19 types, generated JSON Schema with drift checks, fixtures,
  idempotency/correction rules and N-1 harness.
- Gateway and Query OpenAPI skeletons with cursor pagination and RFC 7807 errors.
- Domain primitives, aggregate keys, the seven ports, in-memory adapters, clock/WMS/simulator
  stubs and PostgreSQL adapter skeletons.
- RFC 8785 canonical JSON, SHA-256 hashing, seed control, golden fixtures, mutation tests and
  a run-manifest skeleton.
- PostgreSQL baseline: per-module Alembic chain, normalized event log, decision columns,
  snapshots/archive/retention metadata, approval and approval-use invariants, control-event
  guard, append-only audit hash chain, approver identity isolation, roles and grants.
- Runtime: `/v1/events` with idempotency, `/healthz`, `/readyz`, `/metrics`, structured logs,
  explicit demo auth, worker/control-writer/simulator stubs and UI placeholder.
- CI workflow, multi-stage non-root image, seven-service Compose skeleton and smoke script.
- ADR-0001–0009, event-contract guide, determinism note, threat model and Phase 0 report.
- Verification: `make verify-phase0` passed; 155 tests; migrations head `0009`; Compose smoke
  and all health probes passed; secret scan and dependency audit clean.
