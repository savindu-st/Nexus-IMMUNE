# IMMUNE

IMMUNE is a digital immune system for inventory integrity. It watches a warehouse event
stream, maintains an explicit belief about what is really on the shelf, raises evidence-backed
cases, and routes them to humans. It never changes stock on its own.

This repository has completed **Phase 0 foundation**, the **Phase 1 vertical slice**, the
**Phase 2 event-time twin**, the **Phase 3 evaluation spine** and implemented the **Phase 4
detection spine**: all §6.1 innate rules, the `features.v2` pipeline, a hierarchical
empirical-Bayes baseline, the Stage 2 detector zoo, per-family calibration, a pre-registered
tournament, hash-addressed artifacts, detection case persistence, a task-context adapter,
observable expiry/shrink signals, immutable evidence/registry and Query/UI read models. The
**Phase 5 triage and control** implementation adds the case lifecycle, capacity plans,
approvals, control-writer saga, audit verification and shadow mode. The **Phase 6 learning**
implementation adds outcome-only labels, count/cost fitness with highest-π attribution,
signature memory, day-boundary checkpoints with shadow gates and registry rollback, retirement,
risk-stratified random audits with IPW recall, migration `0017`, learning API/UI read models and
a pre-registered learning report. `make verify-phase6` and **81 PostgreSQL DB tests** pass; the
`immune:phase6` Compose stack is built, healthy at `0017`, and its learning/metrics/audit probes
pass. The detection and learning holdouts remain sealed.
`make verify-phase5`, 75 PostgreSQL DB tests, the `immune:phase5` Compose stack and the
ADR-0022 assisted-mode go/no-go pass (GO stub, NO-GO real WMS).

- Architecture (behaviour, normative): [`docs/architecture.md`](docs/architecture.md)
- Implementation plan: [`docs/implementation-plan.md`](docs/implementation-plan.md)
- Phase 0 execution plan: [`docs/phases/phase-0-foundation.md`](docs/phases/phase-0-foundation.md)
- Event contract guide: [`docs/event-contract.md`](docs/event-contract.md)
- Determinism and hashing: [`docs/determinism.md`](docs/determinism.md)
- Operations runbook (Phase 2/3 placeholder): [`docs/runbook.md`](docs/runbook.md)
- Architecture decision records: [`docs/adr/README.md`](docs/adr/README.md)
- Phase 0 verification report: [`docs/phases/phase-0-report.md`](docs/phases/phase-0-report.md)
- Phase 1 backlog: [`docs/phases/phase-1-backlog.md`](docs/phases/phase-1-backlog.md)
- Phase 1 verification report: [`docs/phases/phase-1-report.md`](docs/phases/phase-1-report.md)
- Phase 2 execution plan: [`docs/phases/phase-2-twin-and-time.md`](docs/phases/phase-2-twin-and-time.md)
- Phase 2 verification report: [`docs/phases/phase-2-report.md`](docs/phases/phase-2-report.md)
- Phase 3 execution plan: [`docs/phases/phase-3-evaluation-spine.md`](docs/phases/phase-3-evaluation-spine.md)
- Phase 4 execution plan: [`docs/phases/phase-4-detection.md`](docs/phases/phase-4-detection.md)
- Phase 5 execution plan: [`docs/phases/phase-5-triage-and-control.md`](docs/phases/phase-5-triage-and-control.md)
- Phase 6 execution plan: [`docs/phases/phase-6-learning.md`](docs/phases/phase-6-learning.md)
- Phase 6 verification report: [`docs/phases/phase-6-report.md`](docs/phases/phase-6-report.md)
- Phase 7 execution plan: [`docs/phases/phase-7-evaluation-at-scale.md`](docs/phases/phase-7-evaluation-at-scale.md)
- Phase 7 verification report and caveats: [`docs/phases/phase-7-report.md`](docs/phases/phase-7-report.md)
- Phase 7 completion plan: [`docs/phases/phase-7-completion-plan.md`](docs/phases/phase-7-completion-plan.md)
- Evaluation-at-scale protocol (normative): [`docs/evaluation-at-scale.md`](docs/evaluation-at-scale.md)
- Learning protocol (normative): [`docs/learning.md`](docs/learning.md)
- Triage and control protocol (normative): [`docs/triage.md`](docs/triage.md)
- Phase 5 verification report: [`docs/phases/phase-5-report.md`](docs/phases/phase-5-report.md)
- Evaluation protocol (normative): [`docs/evaluation.md`](docs/evaluation.md)
- Power analysis and pre-registration: [`docs/power-analysis.md`](docs/power-analysis.md)
- Simulator fidelity and noise sensitivity: [`docs/simulator-fidelity.md`](docs/simulator-fidelity.md)
- Phase 3 verification report: [`docs/phases/phase-3-report.md`](docs/phases/phase-3-report.md)
- Phase 4 verification report: [`docs/phases/phase-4-report.md`](docs/phases/phase-4-report.md)
- Detection protocol (normative): [`docs/detection.md`](docs/detection.md)
- Newcomer status report: [`docs/status-report.md`](docs/status-report.md)
- Living progress log: [`progress.md`](progress.md)
- Agent rules: [`AGENTS.md`](AGENTS.md)

## Prerequisites

- Python 3.12 (managed by `uv`; no system install required)
- [`uv`](https://docs.astral.sh/uv/)
- PostgreSQL 16+ for database tests, or Docker with Compose for the full skeleton
- `make`

## Quickstart

```bash
make setup          # uv sync --frozen, installs the locked environment
make lint           # ruff check + format check
make typecheck      # mypy
make test           # unit, property, contract and golden suites
make test-imports   # import-linter dependency rule
make demo           # Phase 1 phantom-receipt slice (in memory, deterministic)
make demo-phase2    # Phase 2 disorder, correction and source-gap scenario
make eval-demo      # Phase 3 dataset, in-memory evaluation and JSON/Markdown reports
make eval-demo-db   # Phase 3 dataset through PostgreSQL and the sealed truth store
make detect-eval    # Phase 4 calibrated detection tournament and reports
make detect-eval-powered  # 30 injected episodes per archetype
make triage-eval    # Phase 5 equal-budget triage curve
make learning-eval  # Phase 6 learning report (demo split; holdout sealed)
make test-learning  # Phase 6 labels, fitness, memory, checkpoints, audits and API
```

The demos print canonical action-log and state hashes. Two runs of the same scenario must
print the same values; `make test-golden` pins the Phase 1 fixture. With
`IMMUNE_DATABASE_URL` set, `make demo-db` and `make demo-db-phase2` run the same slices through
PostgreSQL and must produce the same hashes.

Start the compose skeleton (PostgreSQL, migrations, API, worker, control writer, simulator, UI):

```bash
# The host PostgreSQL port defaults to 55432 so a local server on 5432 does not conflict.
# Override with POSTGRES_PORT=... if needed.
docker compose up --build --wait
curl -fsS localhost:8000/healthz
curl -fsS localhost:8000/readyz
curl -fsS localhost:8000/metrics | head
open http://localhost:8501
# Seed the Phase 1 scenario into the running PostgreSQL and refresh the UI:
docker compose exec api python -m immune.adapters.demo
docker compose down -v
```

After changing code or migrations, rebuild the image:
`docker compose up --build --wait` (or `docker compose build --no-cache migrate`). A
`Can't locate revision identified by '0015'` error means the persisted database is ahead of
the image's migration set; rebuild first. Do not run `docker compose down -v` unless you
intend to delete the database volume and start from an empty database.

Database-backed checks (approval invariant, audit chain, trust boundaries):

```bash
# Any empty PostgreSQL database works. The Makefile can start a throwaway local cluster.
make db-local-up
make migrate-check
make test-db-invariants
make db-local-down
```

Full Phase 0 verification:

```bash
make verify-phase0
make verify-phase1
make verify-phase2   # includes recovery and perf suites; Compose is recorded separately
make verify-phase3   # includes eval, eval-perf and the demo report; Compose is separate
make verify-phase4   # detection, detection-perf and the detection tournament; Compose is separate
make verify-phase5   # triage, triage-perf, eval and the equal-budget curve
make verify-phase6   # learning, learning-perf, eval, DB invariants and the learning report
```

## Layout

```text
contracts/              committed JSON Schema and OpenAPI contracts
migrations/             Alembic migrations, one branch per module
scripts/                generators, guards and developer utilities
src/immune/
  domain/               pure types: events, quantities, aggregate keys
  application/          use cases, canonical hashing and the seven ports
  policy/               RBAC and approval eligibility (pure)
  adapters/             API, PostgreSQL, in-memory, clock, simulator, WMS stubs
  workers/              worker, control-writer and simulator process stubs
  eval/                 dataset, simulator truth, matcher, metrics and detection tournament
  detectors/            pure innate rules, features, baseline, signals, zoo and calibration
  ui/                   placeholder page; calls the API only
  observability/        structured JSON logging and metrics
tests/                  unit, property, contract, golden, db, api, recovery
```

Dependency direction is enforced by `import-linter`: `domain` imports nothing inside IMMUNE,
`application` orchestrates `domain`/`policy`, adapters implement ports, and the UI calls only
the API.

## Safety invariants in this phase

- Control events are rejected by a PostgreSQL trigger unless a bound, single-use approval is
  reserved and consumed.
- Approvals are immutable; `approval_use` is one row per approval; reuse, deletion and
  mutation are rejected by triggers.
- The audit log is append-only and hash-chained; updates, deletes and broken chains fail.
- Engine roles have no grants on `sim_truth`.
- No operator, employee, user or device identifiers and no free-text fields exist in event
  contracts; contract tests reject them.

## Development workflow

Trunk-based, short-lived branches and required CI checks. Run `make help` for all targets.
`make schemas` regenerates committed JSON Schema from the Pydantic boundary models; CI fails
on drift.

Configuration comes from the environment; copy `.env.example` for local defaults. Never commit
secrets.
