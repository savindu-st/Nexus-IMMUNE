# IMMUNE — Progress

> Living project state, maintained by agents. **Every codebase change must update this
> file in the same turn** (see `AGENTS.md`). Add newest change-log entries at the top.

**Last updated:** 2026-12-01
**Current phase:** Phase 0 complete; Phase 1 ready to start
**Working tree:** clean-mypy follow-up uncommitted (no commit requested)

## Current status

| Area | State | Notes |
|---|---|---|
| Phase 0 foundation | ✅ Complete | Exit gate verified locally; evidence in `docs/phases/phase-0-report.md` |
| Phase 1 vertical slice | 🟡 Ready to start | Backlog in `docs/phases/phase-1-backlog.md` |
| CI workflow | ✅ Defined | GitHub-hosted run pending; branch protection still to enable |
| Compose skeleton | ✅ Verified | Seven services healthy; `make compose-smoke` passed |
| Database invariants | ✅ Verified | Approval binding, reuse, expiry, audit chain, grants |
| Documentation | ✅ Phase 0 set | ADR-0001–0009, event contract, determinism, threat model |

**Verification:** `make verify-phase0` passed locally (exit 0) with 155 tests across the
unit, property, contract, golden, API, database, security and Compose-config suites.
Docker and the throwaway PostgreSQL cluster used for verification were stopped afterwards.

## Phase overview

| Phase | State |
|---|---|
| 0 — Foundation | ✅ Complete |
| 1 — Vertical slice | ⬜ Not started; backlog ready |
| 2 — Twin and time | ⬜ Not started |
| 3 — Evaluation spine | ⬜ Not started |
| 4 — Detection | ⬜ Not started |
| 5 — Triage and control | ⬜ Not started |
| 6 — Learning | ⬜ Not started |
| 7 — Evaluation at scale | ⬜ Not started |
| 8 — Product and pilot readiness | ⬜ Not started |

## Next

1. Enable branch protection for the CI required checks (`lint`, `typecheck`, `unit`,
   `property`, `contract`, `golden`, `db`, `compose`, `security`).
2. Start Phase 1 from `docs/phases/phase-1-backlog.md`: phantom-receipt scenario, one
   overdue-putaway rule, one case and evidence card, stub shadow control writer.
3. Keep the event contract additive until the Phase 2 freeze; record any change in
   `docs/event-contract.md` and the ADR set.

## Known limitations

- OIDC, TLS, secret manager, backup/PITR and external audit anchoring are pilot work.
- Worker, control writer and simulator are idle Phase 0 stubs; the UI is a placeholder.
- PostgreSQL state/case repositories are skeletons (Phases 2 and 5).
- `sim_truth` is a schema only; truth tables and the matcher arrive in Phase 3.
- Archive/retention deletion and restore drills are Phase 8; policy metadata exists.
- GitHub-hosted CI has not been executed from this environment; the local equivalent passed.

## Blocked

- None.

## Change log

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
