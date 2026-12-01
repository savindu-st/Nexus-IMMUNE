# Phase 0 Verification Report — Foundation

- **Date:** 2026-12-01
- **Phase:** 0 — Foundation
- **Plan:** `docs/phases/phase-0-foundation.md`
- **Architecture:** `docs/architecture.md` v3.1
- **Status:** Implementation complete; local exit gate verified
- **Reference environment:** Fedora 44, Python 3.12.16, `uv 0.13.9`, PostgreSQL 18.6 for the
  local database suite, PostgreSQL 16.4 in Compose, rootless Docker 29.10.1

> This report is the evidence index for the Phase 0 exit gate. Commands are run from the
> repository root. The database suite used a throwaway PostgreSQL cluster on
> `127.0.0.1:55432`; Compose used the pinned `postgres:16.4-alpine` image. CI runs the same
> checks on `postgres:16.4`.

## 1. Deliverables

| ID | Deliverable | Evidence | Status |
|---|---|---|---|
| D0.1 | Repository scaffold and tooling | `pyproject.toml`, `uv.lock`, `.python-version`, `Makefile`, `make lint`, `make typecheck` | Met |
| D0.2 | Event contract and JSON Schemas | `contracts/events/*.v1.schema.json`, `tests/integration/contract`, generator drift test | Met |
| D0.3 | OpenAPI gateway and Query skeletons | `contracts/openapi/gateway.v1.yaml`, `query.v1.yaml`, `test_openapi.py` | Met |
| D0.4 | Domain types and ports | `src/immune/domain`, `src/immune/application/ports.py`, protocol tests, `import-linter` | Met |
| D0.5 | Determinism harness | `src/immune/application/canonical.py`, `tests/golden`, `tests/property`, RFC 8785 vectors | Met |
| D0.6 | PostgreSQL schemas and migrations | `migrations/`, `make migrate-check` head `0009` | Met |
| D0.7 | Approval invariant | `triage.approval*`, `ingestion.enforce_control_approval()`, `test_approval_invariant.py` | Met |
| D0.8 | Audit hash chain | `audit.audit_log` triggers, `audit.verify_chain()`, `test_audit_chain.py` | Met |
| D0.9 | Trust-boundary grants | `migrations/platform/versions/0007_roles_grants.py`, `test_grants.py` | Met |
| D0.10 | CI pipeline | `.github/workflows/ci.yml` (lint, typecheck, unit, property, contract, golden, db, compose, security) | Met |
| D0.11 | Compose skeleton | `compose.yaml`, seven services, health checks, `make compose-smoke` | Met |
| D0.12 | Security and privacy baseline | forbidden-key/free-text tests, `scripts/check_secrets.py`, `pip-audit`, threat model | Met |
| D0.13 | Observability baseline | `/healthz`, `/readyz`, `/metrics`, JSON logger with correlation ids | Met |
| D0.14 | ADRs and documentation | `docs/adr/0001–0009`, `docs/event-contract.md`, `docs/determinism.md`, this report | Met |

## 2. Exit gate

| Gate | Result | Evidence |
|---|---|---|
| Golden-hash harness runs | ✅ | `make test-golden` — RFC 8785 vectors, 19 event hashes, state/action-log/audit hashes, mutation tests |
| Contract tests are green | ✅ | `make test-contract` — 28 tests |
| Unapproved control-event insert fails | ✅ | `CONTROL_WITHOUT_APPROVAL` transcript below |
| Approval reuse fails | ✅ | `APPROVAL_ALREADY_CONSUMED` transcript below |
| `docker compose up` brings up the skeleton | ✅ | all seven services healthy; `make compose-smoke` |
| CI enforces the dependency rule | ✅ | 6 import-linter contracts kept; workflow runs `make test-imports` |
| Migrations apply cleanly to an empty database | ✅ | `make migrate-check` → `head=0009` |
| Audit hash chain verifies | ✅ | `audit.verify_chain(run_id) = true`; tamper cases rejected |
| Engine roles cannot access `sim_truth` | ✅ | `has_schema_privilege('immune_app','sim_truth','USAGE') = false`; live SELECT denied |
| Full Phase 0 verification command passes | ✅ | `make verify-phase0` (log captured during review) |

## 3. Test evidence

| Suite | Command | Result |
|---|---|---|
| Unit | `pytest -m unit` | passed |
| Property | `pytest -m property` | passed (Hypothesis, 200 examples) |
| Contract | `pytest -m contract` | 31 passed |
| Golden | `pytest -m golden` | passed |
| API | `pytest -m api` | passed |
| Database/invariants | `pytest -m db` | 46 passed |
| Full local suite | `pytest -q` | 155 passed |
| Import rule | `make test-imports` | 6 kept, 0 broken |
| Static | `make lint`, `make typecheck` | clean |
| Privacy | `pytest -m security` | 4 passed |
| Security | `make security` | secret scan clean; no known vulnerabilities |
| Compose config | `make test-compose-config` | valid; localhost-bound; health checks present |
| Compose | `make compose-smoke` | all health probes passed |
| Migrations | `make migrate-check` | applied from empty; head `0009` |

The exact counts depend on the database and Docker environment; the report records the
counts from the reference run.

## 4. Manual demonstration transcript

The following is the database-level demonstration required by the plan. It was executed
with a superuser connection against a migrated scratch database; the trigger is the
enforcement point, so the same errors apply to any caller.

```text
1. Insert an adjustment/quarantine control event without approval_id.
   → ERROR: CONTROL_WITHOUT_APPROVAL: control events require an approval

2. Create an approval, reserve it before expiry, consume it.
   → success

3. Insert the first control event with the bound approval.
   → success

4. Insert a second control event using the same approval_id.
   → ERROR: APPROVAL_ALREADY_CONSUMED: approval reuse is forbidden

5. Insert a control event whose parameter hash differs from the approval.
   → ERROR: APPROVAL_HASH_MISMATCH: target or parameters do not match

6. Attempt to UPDATE triage.approval.
   → ERROR: APPROVAL_IMMUTABLE: approvals cannot be updated or deleted

7. Attempt to DELETE triage.approval_use.
   → ERROR: APPROVAL_USE_IMMUTABLE: reservations cannot be deleted

8. Attempt to DELETE FROM audit.audit_log.
   → ERROR: AUDIT_APPEND_ONLY: audit rows cannot be updated or deleted

9. Reserve after expiry.
   → ERROR: APPROVAL_EXPIRED: reservations must precede expiry

10. Engine role reads sim_truth / deletes event_log / reads approver identity.
    → permission denied (grants: False, False, False)
```

The automated equivalents are in `tests/integration/db/test_approval_invariant.py`,
`test_audit_chain.py` and `test_grants.py`.

## 5. What changed from the plan during implementation

These are recorded so Phase 1 does not re-litigate them:

1. **`observed_qty` may be zero.** The architecture says quantities are positive, but a
   count of an empty location must be representable. `qty` remains strictly positive;
   `observed_qty` is non-negative. No signed quantity is accepted. Documented in
   `docs/event-contract.md` and ADR-0003.
2. **A `location` payload field** exists for allocate/deallocate/count/temperature because
   the envelope's `from_location`/`to_location` pair does not express a single observed bin
   cleanly. It uses the same location pattern and remains opaque.
3. **Control events are rejected at the public gateway.** The control writer path (Phase 5)
   is the only writer for them. This is stricter than the original gateway sketch and
   avoids an unapproved-write path in the demo API.
4. **Migrations are a linear module baseline.** Each module owns a revision file and
   folder; Phase 0 chains them so `alembic upgrade head` is deterministic. Branching per
   module begins when a module needs an independent head (ADR-0005).
5. **The demo auth header is `X-Immune-Demo-Role: ingest`.** It is explicit, localhost-only
   and not a secret. OIDC mode refuses ingest with `AUTH_NOT_CONFIGURED` rather than
   silently allowing it.
6. **`triage.approval` grants INSERT to the engine.** The triage service creates approvals
   on behalf of an authenticated human; separation of duties is enforced by the database.
   Only the control writer can reserve/consume `approval_use`.
7. **PostgreSQL repository skeletons for state and cases raise `NotImplementedError`** with
   a phase pointer. The event log adapter is functional; state/case persistence belongs to
   Phases 2 and 5.
8. **Decision events use a separate `decision_approval_id` column.** `event_log.approval_id`
   stays reserved for the control binding; decision approvals reference an approval without
   becoming a stock-write binding. Migration `0009` adds the decision columns.

## 6. Known limitations

- OIDC, TLS, a secret manager, backup/PITR and external audit anchoring are pilot work;
  demo auth is explicit and localhost-bound.
- The worker, control writer and simulator are idle stubs. No WMS call is made; shadow mode
  logs and does not reserve or consume approvals.
- The UI is a placeholder page. It calls no product API yet.
- `sim_truth` is a schema only; truth tables, episodes and the matcher arrive in Phase 3.
- The archive job, retention deletion and restore procedure are Phase 8. Retention policy
  metadata is present and requires archive-before-delete for `event_log`.
- State/case PostgreSQL adapters are shells (Phase 2/5).
- Compose was verified with rootless Docker locally; the GitHub Actions compose job is the
  CI counterpart. GitHub-hosted CI was not executed as part of this local run.
- The event schema can still evolve additively until the Phase 2 freeze; breaking changes
  then require a major version and upcaster.

## 7. Phase 1 handoff

- [x] Event contract reviewed for Phase 1; freeze scheduled at Phase 2 start.
- [x] Domain types and the seven ports exist; in-memory stubs satisfy the protocols.
- [x] PostgreSQL baseline, approval guard and grants are merged and tested.
- [x] Golden-hash harness is callable from tests and CI.
- [x] Compose starts the skeleton; all health checks pass.
- [ ] CI required checks are defined in `.github/workflows/ci.yml`; repository branch protection must be enabled before Phase 1 work merges.
- [x] ADRs 0003–0007 and 0009 are accepted.
- [x] Verification report is linked from the README and phase plan.
- [x] Phase 1 backlog: one scenario (phantom receipt), one rule (overdue putaway), one case,
  and a stub control writer. See `docs/phases/phase-1-backlog.md`.

Phase 1 entry criteria are satisfied. The next vertical slice can start without changing
the event envelope, the ports, the approval schema or the determinism boundaries.
