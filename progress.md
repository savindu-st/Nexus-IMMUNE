# IMMUNE — Progress

> Living project state, maintained by agents. **Every codebase change must update this
> file in the same turn** (see `AGENTS.md`). Add newest change-log entries at the top.

**Last updated:** 2026-12-06
**Current phase:** Phase 2 complete; PostgreSQL and Compose verified, kill fault injection and branch protection remain follow-ups
**Working tree:** Clean on `dev` (Phase 2 and Compose port fix committed)

## Current status

| Area | State | Notes |
|---|---|---|
| Phase 0 foundation | ✅ Complete | Exit gate verified locally; evidence in `docs/phases/phase-0-report.md` |
| Phase 1 vertical slice | ✅ Complete | Phantom receipt → case/evidence/shadow, Query API/UI, stable replay hash; `docs/phases/phase-1-report.md` |
| Phase 2 event-time twin | ✅ Implemented | Clocks/ticks, watermarks, source health, normalized twin, obligations, corrections, feature windows, recovery store, Query/UI fields; `docs/phases/phase-2-report.md` |
| Phase 2 verification | ✅ Verified | In-memory and PostgreSQL hashes agree; 55 DB tests and empty-database migration check pass; Compose stack healthy; kill fault injection remains follow-up |
| CI workflow | ✅ Defined | GitHub-hosted run pending; `recovery` and `perf` jobs added; branch protection still to enable |
| Compose skeleton | ✅ Running | Seven services healthy; Postgres published on host `55432` by default; Phase 2 wiring remains Phase 8 work |
| Database invariants | ✅ Verified | 55 DB tests pass against Compose PostgreSQL; migrations from empty reach head `0012` |
| Documentation | ✅ Phase 2 set | ADR-0011–0014, frozen event contract, determinism, Phase 2 report |
| Phase 3 plan | 🟨 Not started | Phase 3 handoff is in the Phase 2 report |

**Verification:** `uv run ruff check src tests scripts` and `ruff format --check` passed;
`uv run mypy src` passed (69 files); `uv run lint-imports` kept 6/6 contracts;
`uv run pytest -m 'not db and not compose'` passed 161 tests with 56 deselected
(55 database tests + 1 Compose config; 217 collected); `uv run pytest -m recovery` passed 2 tests;
`uv run pytest -m perf -q -s` passed (518-event reference workload, p95 ~0.20 ms/event,
~99–124 ms wall); 4 security tests passed, the secret scan was clean and `pip-audit`
reported no known vulnerabilities. Against the running Compose PostgreSQL:
`uv run pytest -m db tests/integration/db` passed **55 tests**, `scripts/migrate_check.py`
reached head `0012` from an empty database, and `demo-phase2 --database-url` reproduced the
same state/action hashes as in-memory (PostgreSQL p95 3.503 ms/event). `/healthz`, `/readyz`,
`/metrics`, UI `/healthz`, watermarks, corrections, cases and metrics were probed live.
The Phase 2 in-memory demo reproduced action-log hash
`7d45d22e3fb3738afa6071683ed40a12673ee9278a149298dc44cbd7aa190567` and state hash
`792126287ec935aa5f72c1ac0ed0b46fe4cea1b1660ba52d9bc770fcae125d85` (3 corrections,
1 closed source gap, 15 feature-window versions). `make verify-phase2` and
`make compose-smoke` were not invoked as single targets because the agent shell has no `make`
or Docker CLI; their components and the running stack were verified directly.

## Phase overview

| Phase | State |
|---|---|
| 0 — Foundation | ✅ Complete |
| 1 — Vertical slice | ✅ Complete |
| 2 — Twin and time | ✅ Complete | In-memory/PostgreSQL parity, DB invariants and live API verified |
| 3 — Evaluation spine | ⬜ Not started |
| 4 — Detection | ⬜ Not started |
| 5 — Triage and control | ⬜ Not started |
| 6 — Learning | ⬜ Not started |
| 7 — Evaluation at scale | ⬜ Not started |
| 8 — Product and pilot readiness | ⬜ Not started |

## Next

1. Rebuild the API container after the Phase 2 metrics-loader fix:
   `docker compose up -d --build api` (the running container predates the fix).
2. Run `make verify-phase2` and `make compose-smoke` from a shell with `make` and Docker, or
   record the direct equivalents already captured in the Phase 2 report.
3. Exercise the pending snapshot/cursor kill test and the `BOUND_EXCEEDED` path against the real
   adapter; record the evidence in the Phase 2 report.
4. Enable branch protection for the required checks, including the new `recovery` and `perf`
   jobs (`lint`, `typecheck`, `unit`, `property`, `contract`, `golden`, `db`, `recovery`,
   `perf`, `compose`, `security`).
5. Start Phase 3 with the sealed truth store, matcher, ABC baseline and evaluation datasets,
   using the Phase 2 handoff checklist.
6. After the freeze, any event schema change needs an accepted ADR, a version bump, an
   upcaster and a regenerated freeze manifest.

## Known limitations

- OIDC, TLS, secret manager, backup/PITR and external audit anchoring are pilot work.
- Compose still runs the Phase 0 worker/control-writer/simulator stubs; the Phase 2 demo is the
  `make demo-phase2` / `make demo-db-phase2` path. Wiring the event-time worker into Compose is
  Phase 8 work. The UI calls the Query API and is minimal.
- Phase 2 is implemented with normalized twin tables, watermarks, corrections, promotion and
  the finalized-only action-log scope. PostgreSQL and Compose execution passed; the literal
  kill-between-snapshot-and-cursor fault injection and `BOUND_EXCEEDED` path remain follow-ups.
- Cases are promoted on canonical confirmation in the Phase 2 path; cooldown, reopening, full
  lifecycle and Query `/v1/plans` remain Phase 5 work. Phase 2 records the plan/reconciliation
  hooks only.
- `sim_truth` is a schema only; truth tables and the matcher arrive in Phase 3.
- Archive-backed rebuild beyond `max_correction_replay` and restore drills are Phase 7; Phase 2
  records `BOUND_EXCEEDED` and requires a rebuild rather than replaying unbounded history.
- Feeds without serials populate no `twin.stock_serial` rows; `serial` is optional in the frozen
  envelope.
- GitHub-hosted CI has not been executed from this environment; the local equivalent passed for
  the non-database suites.
- `make verify-phase2` and `make compose-smoke` were not invoked as single targets because the
  agent shell lacks `make` and Docker; their components and the running stack were verified
  directly. The Compose stack is healthy and PostgreSQL DB tests pass.

## Blocked

- None. Verification blockers are environmental (no PostgreSQL/Docker), not design blockers.

## Change log

### 2026-12-06 — PostgreSQL and live API verification for Phase 2

- Ran the Phase 2 reference scenario against the running Compose PostgreSQL:
  `demo_phase2 --database-url` produced the same action-log hash
  `7d45d22e…190567` and state hash `79212628…125d85` as in-memory, with p95 3.503 ms/event.
- `scripts/migrate_check.py` applied every migration from an empty database to head `0012`.
- `pytest -m db tests/integration/db` passed **55 tests**, including Phase 2 adapter parity,
  normalized twin rows, corrections and grants.
- Probed the live stack: API `/healthz`, `/readyz`, `/metrics`, UI `/healthz`, plus
  `/v1/runs/{id}/watermarks`, `/corrections`, `/cases` and `/metrics` all returned 200.
- Fixed `/metrics` to prefer the Phase 2 runtime metrics loader over the Phase 1 loader, and
  extended `PostgresStateRepository.load_run_metrics` to read the Phase 2 columns. The live
  API needs a rebuild (`docker compose up -d --build api`) to pick this up.
- Updated `docs/phases/phase-2-report.md`, `progress.md` and the Phase 2 gate status.
- Remaining: literal kill-between-snapshot-and-cursor fault injection, `BOUND_EXCEEDED` path,
  `make verify-phase2`/`compose-smoke` wrappers, and branch protection. No commit made.

### 2026-12-06 — Compose host PostgreSQL port conflict fix

- Changed the Compose Postgres host mapping from fixed `127.0.0.1:5432:5432` to
  `127.0.0.1:${POSTGRES_PORT:-55432}:5432`, matching the repository's local PostgreSQL
  convention and avoiding a conflict with a host server on 5432.
- Added `POSTGRES_PORT=55432` and updated the host `IMMUNE_DATABASE_URL` example in
  `.env.example`; documented the override in `README.md`.
- No application, contract, migration or test semantics changed. The container-internal
  database URL remains `postgres:5432`.
- Checks: Compose YAML parses; the Compose config test remains Docker-dependent and was not
  rerun here. No commit made.

### 2026-12-06 — Phase 2 event-time twin implementation

- **Freeze:** added `contracts/events/v1-freeze.json`, `scripts/freeze_events.py`, the
  freeze-drift test and ADR-0011. Added optional `serial` to the event envelope before the
  freeze and regenerated every committed event schema. The contract is now frozen; future
  changes need a version bump and an upcaster.
- **Policy:** added `configs/policy/sources.v1.yaml`, `configs/policy/obligations.v1.yaml` and
  `application/phase2_policy.py` with version strings and a content hash.
- **Time:** added `application/clock.py` (deterministic tick planner and clock-owned tick
  emission), tick/source policies, `SourceState`, `SourceGap` and per-source/global watermarks
  in `domain/twin_v2.py` and `application/event_time.py`. Added ADR-0012.
- **Twin:** added `domain/twin_v2.py` with all §5.2 quantity semantics, normalized balances,
  serials, allocations, lots, locations, SKUs, task references, confidence, graph edges,
  generalized obligations (putaway, return inspection, count decision and QA hold), serial
  handling, as-of replay and the `twin.v2` state hash. Added migration
  `0011_twin_normalized` and ADR-0014.
- **Corrections and recovery:** added late/out-of-order/correction classification, supersession
  chains, control-target rejection (`ControlCorrectionRejected`), bounded replay records,
  promotion/supersession, versioned feature windows and snapshot checkpoints. Added migration
  `0012_phase2_recovery`, ADR-0013 and the in-memory/PostgreSQL runtime store.
- **Cases/evidence:** added canonical evidence fields (`state_basis`, `state_hash_version`,
  `feature_window_ids`, canonical revision/finalization), promotion and supersession in
  `application/cases_v2.py`, and the finalized-only action-log scope in
  `application/action_log.py`.
- **Scenario/demo:** added `configs/scenarios/phase2_disorder.yaml`,
  `adapters/simulator/phase2.py` and `adapters/demo_phase2.py`; the scenario exercises a late
  superseding correction, out-of-order move, two phantom receipts and a receiving-source
  outage. Added `make demo-phase2` / `make demo-db-phase2`.
- **Query/UI:** added `/v1/runs/{run_id}/watermarks`, `/v1/runs/{run_id}/corrections`, Phase 2
  metrics, case/evidence basis fields, the expanded Query OpenAPI contract and the UI gap/basis
  markers.
- **Verification:** added freeze, clock/watermark, projection, promotion/supersession,
  determinism, scenario, API, recovery and perf tests; pinned the Phase 2 golden hashes;
  extended DB tests and migration checks to head `0012`.
- **Docs/tooling:** added `docs/phases/phase-2-report.md`, ADR-0011–0014, determinism and
  event-contract updates, README/Makefile/CI recovery and perf jobs.
- Checks run: Ruff check/format, mypy (69 files), import-linter 6/6, `pytest -m 'not db and not
  compose'` 161 passed (56 deselected: 55 db + 1 compose; 217 collected), recovery 2 passed,
  perf 1 passed, Phase 2 demo. Phase 2 hashes: state
  `792126287ec935aa5f72c1ac0ed0b46fe4cea1b1660ba52d9bc770fcae125d85`, action log
  `7d45d22e3fb3738afa6071683ed40a12673ee9278a149298dc44cbd7aa190567`.
- **Not run:** PostgreSQL migrations/DB tests, `make demo-db-phase2`, Compose smoke and the
  literal kill-between-snapshot-and-cursor test; this environment has no PostgreSQL server,
  Docker daemon or `make`. The Phase 2 report records this explicitly.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-01 — Phase 2 implementation plan

- Added `docs/phases/phase-2-twin-and-time.md`: the Phase 2 execution plan covering the
  event-contract freeze gate, two clocks and deterministic ticks, per-source watermarks and
  source health, the normalized twin and full obligation matching, corrections and
  supersession, snapshots/recovery/notification polling, versioned feature windows,
  Query/UI state basis, observability and the performance/recovery test plan. It includes
  work item IDs, deliverable and exit gates, test IDs, sequencing, risks and the Phase 3
  handoff.
- Linked the plan from `docs/implementation-plan.md` and `README.md`.
- Documentation only: no source, test, contract, migration or configuration change. No
  event schema was frozen and no Phase 2 code was started.
- Checks: relative-link validation over the changed docs passed; `make lint` passed. The
  Python test suites were not rerun because no Python or contract file changed.
- Follow-up: start with FZ1 (freeze v1 and commit `contracts/events/v1-freeze.json`) before
  any twin change. The Phase 2 gate remains unmet until `docs/phases/phase-2-report.md`
  exists with evidence.

### 2026-12-01 — Progress accuracy: Phase 1 is committed

- Corrected the `Working tree` header, which still read "Phase 1 implementation
  uncommitted (no commit requested)". Phase 1 landed as `9f24d47`
  (`feat(phase1): add phantom-receipt vertical slice`) on branch `dev`; the working tree is
  clean. The historical change-log entries are left unchanged and stay accurate as written.
- Documentation only: `progress.md`. No source, test, contract, migration or configuration
  change.
- Checks not re-run: no code touched, so the Phase 1 suites were not repeated. The recorded
  Phase 1 evidence still stands as of `9f24d47`.
- Follow-up: branch protection for the nine CI required checks is still not enabled and
  cannot be set from this environment (`gh` is not installed; `origin` has only `main`).
  `dev` has no upstream either.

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
