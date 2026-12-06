# IMMUNE — Progress

> Living project state, maintained by agents. **Every codebase change must update this
> file in the same turn** (see `AGENTS.md`). Add newest change-log entries at the top.

**Last updated:** 2026-12-06
**Current phase:** Phase 3 complete; Phase 4 detection is next
**Working tree:** Clean on `dev` (Phase 3 evaluation spine committed)

## Current status

| Area | State | Notes |
|---|---|---|
| Phase 0 foundation | ✅ Complete | Exit gate verified locally; evidence in `docs/phases/phase-0-report.md` |
| Phase 1 vertical slice | ✅ Complete | Phantom receipt → case/evidence/shadow, Query API/UI, stable replay hash; `docs/phases/phase-1-report.md` |
| Phase 2 event-time twin | ✅ Implemented | Clocks/ticks, watermarks, source health, normalized twin, obligations, corrections, feature windows, recovery store, Query/UI fields; `docs/phases/phase-2-report.md` |
| Phase 2 verification | ✅ Verified | In-memory and PostgreSQL hashes agree; 55 DB tests and empty-database migration check pass; Compose stack healthy; kill fault injection remains follow-up |
| CI workflow | ✅ Defined | GitHub-hosted run pending; `recovery` and `perf` jobs added; branch protection still to enable |
| Compose skeleton | ✅ Running | `immune:phase3` built; seven services healthy; Postgres published on host `55432`; API/UI probes pass; worker/control-writer/simulator remain Phase 0/8 stubs |
| Database invariants | ✅ Verified | 63 DB tests pass against PostgreSQL on port 55432; migrations from empty reach head `0013` |
| Documentation | ✅ Phase 3 set | ADR-0015/0016, evaluation protocol, power analysis, fidelity note, Phase 3 report |
| Phase 3 evaluation spine | ✅ Implemented | SimPy world, sealed `sim_truth`, datasets/manifests, matcher, metrics, ABC baseline, reports, splits and holdout; `docs/phases/phase-3-report.md` |
| Phase 3 verification | ✅ Verified | 205 non-DB tests, 43 eval tests, 63 DB tests, head `0013`, in-memory/PostgreSQL parity, seven-day perf slice; Compose not run |
| Phase 4 detection | ⬜ Next | Depends on Phase 3 calibration datasets and matcher/metrics API |

**Verification:** `uv run ruff check src tests scripts` and `ruff format --check` passed;
`uv run mypy src` passed (89 files); `uv run lint-imports` kept 6/6 contracts;
`uv run pytest -m 'not db and not compose'` passed **205 tests** with 64 deselected
(63 database tests + 1 Compose config); `uv run pytest -m eval` passed **43 tests**;
`uv run pytest -m eval_perf -q -s` passed the seven-day 50-SKU slice (generation 2.65 s,
evaluation 1.47 s, 5,363 events+ticks, 0.275 ms/event); `uv run pytest -m recovery` passed
2 tests; `uv run pytest -m perf` passed 2 tests (Phase 2 workload and the eval slice);
4 security tests passed, the secret scan was clean and `pip-audit` reported no known
vulnerabilities. Against the running PostgreSQL 16 on port 55432:
`uv run pytest -m db tests/integration/db` passed **63 tests**, `scripts/migrate_check.py`
reached head `0013` from an empty database, and the in-memory/PostgreSQL parity run produced
the same action-log hash `9210f89f8577458a2c265ca727824eadc1fd8f1d3e2ee2a36f34ffc21b6439a5`
and state hash `ceabfb19374d3489e8625e08fb9eba0ea85d26ab943c3b0131ba672eff598747`.
The Phase 3 demo produced action-log hash
`3b9d5f92a13036fdd9b203d2c29cfc596f506455fb771c1ffb6f78b105b0b15f`, state hash
`af75a7f33e4d641bd86c103e403d45356848841b1d7c990b3434dfe27d1f8c6b`, dataset manifest hash
`8e2c51ca60637aca3ccad714cb322cd77100fab38c208c9ef465d79879ccf041` and truth hash
`3bde28d6f09819ca173fb7ae26d15b00b89e32aa5c2112dbac8b90b372939a91` (8 injections,
57 episodes, 3 cases). The detection holdout `ds-c879e431951359d8873f` is sealed with
`SEAL.json` and an access log and has no metrics file. `make verify-phase3` and
`make compose-smoke` were not invoked as single targets because the agent shell has no `make`
or Docker CLI. The Compose stack was nevertheless rebuilt with `docker compose up --build --wait`;
all seven services are healthy and the API `/healthz`, `/readyz`, UI `/healthz` and `/metrics`
probes pass.
The 120-day performance result is recorded in the Phase 3 report: 400 SKUs and 172,801 ticks
ran in 534.3 s (8.9 min); the full ~720k-event reference workload is a recorded finding
(~27 min projected).

## Phase overview

| Phase | State |
|---|---|
| 0 — Foundation | ✅ Complete |
| 1 — Vertical slice | ✅ Complete |
| 2 — Twin and time | ✅ Complete | In-memory/PostgreSQL parity, DB invariants and live API verified |
| 3 — Evaluation spine | ✅ Complete — simulator, truth, matcher, metrics, baseline, reports, sealed holdout |
| 4 — Detection | ⬜ Not started |
| 5 — Triage and control | ⬜ Not started |
| 6 — Learning | ⬜ Not started |
| 7 — Evaluation at scale | ⬜ Not started |
| 8 — Product and pilot readiness | ⬜ Not started |

## Next

1. Start Phase 4 detection. Generate a powered calibration set (pre-registered minimum 30
   injected episodes per archetype) before any holdout unseal; the Phase 3 demo is a two-case
   slice, not detector evidence.
2. Add detectors for wrong location, substitution, negative available, duplicate serial,
   cold chain, expiry and recurring shrink; re-run profile A/B once they exist.
3. Extend `sim_truth` episode types if cold-chain/expiry all-truth reconstruction is needed;
   Phase 3 records them as injection-only.
4. Rebuild the API container after the Phase 2 metrics-loader fix and run
   `make verify-phase3` / `make compose-smoke` from a shell with `make` and Docker.
5. Enable branch protection for the required checks, including the new `eval` and `eval-perf`
   jobs (`lint`, `typecheck`, `unit`, `property`, `contract`, `golden`, `db`, `eval`,
   `eval-perf`, `recovery`, `perf`, `compose`, `security`).
6. Keep the detection holdout sealed until the pre-registered Phase 7 unseal record with the
   frozen config hash.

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
- `sim_truth` now holds Phase 3 truth tables and is sealed by grants; the detection holdout
  is generated but intentionally not evaluated in Phase 3.
- Phase 3 cold-chain and expiry truth episodes are injection-only; the all-truth divergence
  sweep reconstructs quantity and negative-available differences, not a temperature or lot-
  expiry ledger.
- Phase 3 detector recall covers only the phantom-receipt obligation path; the other seven
  archetypes are injectable and measured but not detected until Phase 4.
- Parquet is written/read through DuckDB in this runtime because pyarrow wheels segfault with
  the sandbox OpenSSL/`hashlib` build; the dataset contract remains Parquet + manifest +
  SHA-256.
- The 120-day 400-SKU/172,801-tick run completes in 8.9 min; the full ~720k-event reference
  workload projects to ~27 min, so the 10-minute target is met for the tick-heavy reduced
  workload but recorded as a finding for the full event volume.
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

- None. Compose Docker is unavailable in the agent shell; PostgreSQL 16 on port 55432 was
  used for the migration, DB, truth-grant and parity checks.

## Change log

### 2026-12-06 — Compose smoke-equivalent and PostgreSQL parity evidence

- Operator ran `docker compose up --build --wait` with the `immune:phase3` image: all seven
  services reported healthy, `migrate` exited successfully, and
  `docker compose run --rm migrate alembic current` printed `0013 (head)`.
- Live probes passed: API `/healthz` (`env=demo`), `/readyz` (`storage=postgresql`), UI
  `/healthz`, and `/metrics` with `immune_*` counters. `docker compose ps` correctly omits the
  one-shot `migrate` service after it exits.
- Ran the Phase 3 demo against Compose PostgreSQL with a fresh run ID:
  `storage=postgres`, 8 injections, 57 episodes, 3 cases, action-log
  `0f147860dfa333cdc84c80dec5d38b8c2bd2a1d641902ea4892d941204c376b0`, state
  `63e7cb6c84bceeb8cc132bc2b940d5d5845a91d96654b9729b802e1f51057ecd`.
- Replayed the same dataset in memory: identical action-log and state hashes, confirming
  in-memory/PostgreSQL parity on the Compose run.
- The `make compose-smoke` wrapper still was not invoked as a single target because the
  agent shell has no `make`; the operator ran the equivalent build/wait/probe steps. Note
  that the wrapper is destructive (`down -v`) and was not run against this database volume.
- No source, migration, contract or test semantics changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Compose Phase 3 image build and health verification

- Rebuilt the stack with `docker compose up --build --wait`; `immune:phase3` built
  successfully and all seven services reached healthy state: postgres, migrate, api, worker,
  control-writer, simulator and ui.
- Probed the live stack: API `/healthz` returned `{"status":"ok","service":"immune-api",
  "version":"0.1.0","env":"demo"}`; `/readyz` returned `{"status":"ready",
  "storage":"postgresql"}`; UI `/healthz` returned `{"status":"ok","service":"immune-ui"}`;
  `/metrics` served the Prometheus exposition.
- The `migrate` container exited successfully after applying/confirming revision `0013`.
  The database volume was preserved.
- Ran the Phase 3 demo through the Compose PostgreSQL:
  `immune.eval demo --run-id eval-compose-a --database-url ...` reported `storage=postgres`,
  8 injections, 57 episodes, 3 cases, action-log
  `51304266fe189e070a9ae5077f00c8abf7f5a0ebfc3e4e992db4f1a872cfc5dc` and state
  `5b3dece8162cfca6607b9acb4115288f559468617a891fe56ea00743a70ed45e`, with JSON/Markdown/
  matches/manifest reports under `/tmp/eval-compose/`.
- The `make compose-smoke` wrapper was still not invoked as a single target (no `make` in the
  agent shell); the same build, wait and probe steps were run directly.
- Documentation only after the build; no source, migration, contract or test semantics
  changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Compose image tag for migration 0013

- `docker compose up` reused the cached `immune:phase0` image, so `migrate` could not locate
  revision `0013` even though the persisted Compose database was already at `0013` (the host
  verification run applied it through the published port).
- Changed the Compose image tag to `immune:phase3` so a cached older image is not silently
  reused; added a `--build` note and migration-mismatch troubleshooting to `README.md` and
  `docs/runbook.md`.
- No application, migration, contract or test semantics changed.
- Checks not rerun for source (none changed); the fix is a Compose tag/doc change. Rebuild
  with `docker compose up --build --wait` or `docker compose build --no-cache migrate`; do not
  delete `immune-pgdata` unless a reset is intended.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 3 evaluation spine implementation

- **Domain and config:** added `domain/evaluation.py` (archetypes, injections, episodes,
  physical mutations/balances, scenarios, noise, tolerances, budget and split policies) and
  `configs/eval/{tolerances,budget,splits}.v1.yaml`,
  `configs/noise/{profile-a,profile-b,profile-clean}.v1.yaml`,
  `configs/scenarios/{eval_demo,eval_calibration,eval_legitimate,eval_detection_holdout}.yaml`.
- **Simulator:** added `adapters/simulator/world.py`: deterministic SimPy physical world,
  separate observed scan layer, opening-balance events, missing/delayed/duplicate/wrong scans,
  source outages and heartbeats, all eight archetypes, legitimate-pattern set and zone/bin
  topology. The simulator never emits ticks or writes engine schemas.
- **Truth:** added `eval/truth.py` (injection episodes, tick-grid physical/observed sweep,
  deduplication, truth hash) and migration
  `migrations/sim_truth/versions/0013_evaluation_truth.py` with `run`, `physical_balance`,
  `physical_balance_event`, `injection`, `episode`, `dataset_manifest`, immutability triggers,
  least-privilege grants and no cross-schema FKs. Added
  `adapters/db/truth.py` and `eval/truth_store.py`.
- **Datasets and manifests:** added `eval/dataset.py`, `eval/parquet.py`, `eval/manifest.py`
  additions (`DatasetManifest`, `ReportManifest`, file/truth hashes), cached generation and
  committed `contracts/eval/*.schema.json`. Parquet uses DuckDB in this runtime because
  pyarrow fails with the sandbox OpenSSL/`hashlib` build; the Parquet artifact contract is
  unchanged.
- **Matcher/metrics/baseline:** added `eval/cases.py`, `eval/matcher.py`, `eval/metrics.py`,
  `eval/stats.py` (Wilson and cluster bootstrap), `eval/controls.py`, `eval/baseline.py`
  (ABC A/B/C, blind count, equal budget) and `eval/splits.py` (sealed holdout guard).
- **Harness/reports/CLI:** added `eval/harness.py` (in-memory and PostgreSQL), `eval/report.py`
  (JSON/Markdown/matches/report manifest), `eval/query.py` (DuckDB), `eval/cli.py` and the
  `immune-eval` console script. `EventTimeRunner` gained optional `commit_interval_ticks` and
  `canonical_order`; the harness uses 0 and canonical replay, commits once at the end, and
  checks alarms against canonical state. Dataset load replays at occurrence time so clock
  ticks cannot overtake earlier data events. This fixed a no-case canonical-replay bug and
  brought the seven-day slice to 2.39 s (0.437 ms/event) and the 120-day 400-SKU/172,801-tick
  run to 534.3 s (8.9 min).
- **Make/CI/ignore:** added `eval-dataset`, `eval-demo`, `eval-demo-db`, `eval`,
  `eval-report`, `eval-perf`, `test-eval`, `test-eval-perf` and `verify-phase3`; added CI
  `eval` and `eval-perf` jobs; ignored `artifacts/`.
- **Docs:** added ADR-0015/0016, `docs/evaluation.md`, `docs/power-analysis.md`,
  `docs/simulator-fidelity.md`, this report and links from README/implementation plan/
  determinism/ADR index. Updated `docs/phases/phase-3-evaluation-spine.md` status.
- **Tests:** simulator determinism/missing-scan/archetypes/legitimate set/outage/noise
  recovery; truth tolerance/negative-available/injection contract/truth hash; matcher
  exact/zone/grace/FPs/unresolved/superseded/provisional/determinism/intervals; baseline
  schedule/equality; dataset reproducibility/cache/manifest/holdout/query; report
  JSON/Markdown/matches/manifest/truth-leakage; DB truth schema/grants/immutability/no-FK/
  roundtrip/parity; seven-day perf slice.
- **Verification:** Ruff clean; mypy 89 files; import-linter 6/6; 205 non-DB tests passed
  (64 deselected: 63 DB + 1 Compose); 43 eval tests passed; 63 DB tests passed against
  PostgreSQL 16 on port 55432; seven-day eval 2.39 s (0.437 ms/event including ticks); a 120-day 400-SKU/172,801-tick run took 534.3 s (8.9 min), inside the 10-minute target; the full ~720k-event reference workload projects to ~27 min and is the recorded finding;
  migration from empty reached head `0013`; in-memory/PostgreSQL parity produced action-log
  `9210f89f8577458a2c265ca727824eadc1fd8f1d3e2ee2a36f34ffc21b6439a5` and state
  `ceabfb19374d3489e8625e08fb9eba0ea85d26ab943c3b0131ba672eff598747` for both; demo report
  action-log `3b9d5f92a13036fdd9b203d2c29cfc596f506455fb771c1ffb6f78b105b0b15f` and state
  `af75a7f33e4d641bd86c103e403d45356848841b1d7c990b3434dfe27d1f8c6b`; detection holdout
  `ds-c879e431951359d8873f` sealed with `SEAL.json` and access log and no metrics; 4 security
  tests passed, secret scan clean, `pip-audit` no known vulnerabilities.
- **Not run:** `make verify-phase3` and `make compose-smoke` as single targets (no `make` or
  Docker in the agent shell). The direct equivalents are recorded in the Phase 3 report.
  Compose is explicitly not claimed.
- **Findings:** Phase 3 detection recall is 0.125 because only the phantom-receipt path opens
  cases; Phase 4 detectors are required. The demo does not meet the pre-registered 30
  episodes/archetype power target. Cold-chain and expiry truth are injection-only. The
  120-day 400-SKU/172,801-tick run took 534.3 s (8.9 min); the full ~720k-event reference
  workload is a recorded finding (~27 min projected).
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 3 evaluation-spine implementation plan

- Added `docs/phases/phase-3-evaluation-spine.md`: a complete Phase 3 execution plan covering
  the SimPy physical/observed simulator, all eight failure archetypes, noise profiles, sealed
  `sim_truth` tables and migration `0013`, truth episodes, Parquet datasets and manifests, the
  deterministic case-to-episode matcher, precision/recall/latency/uncertainty metrics, the ABC
  baseline and equal-budget comparison, splits and holdout sealing, simulator fidelity,
  reports, CLI/Make targets, tests, sequencing, risks and the Phase 4 handoff.
- Linked the plan from `docs/implementation-plan.md` and `README.md`.
- Documentation only: no source, schema, migration, fixture or configuration change. No
  Phase 3 code was started and migration head remains `0012`.
- Checks: relative-link validation over the changed docs passed; the existing documentation
  contract test passed. No source, contract, schema or migration changed, so the code suites
  were not rerun.
- Follow-up: review/sign the plan, then start Wave 0 (ADR-0015/0016 and split definitions).
  Close the Phase 2 kill/BOUND follow-ups or record a waiver before generating the detection
  holdout.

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
