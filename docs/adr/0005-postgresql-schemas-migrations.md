# ADR-0005 — PostgreSQL schemas, migrations and database roles

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §5.4, §10, §11.2; migration files under `migrations/`

## Context

The demo and pilot are one PostgreSQL instance with per-module schemas. Cross-schema joins
hide ownership and make the trust boundary unverifiable. Migration tooling must be able to
build a fresh database in CI and remain expand/contract as modules evolve.

## Decision

- **Schemas:** `gateway`, `ingestion`, `triage`, `audit`, `ops`, `sim_truth`, `twin`,
  `learning`, `query`. One schema per module; no cross-schema joins in application SQL.
  Foreign keys are allowed only where a safety invariant needs them.
- **Migrations:** Alembic, one revision file per module under `migrations/<module>/versions/`.
  Phase 0 chains the module baselines into one linear history so `alembic upgrade head`
  builds an empty database deterministically. Module folders keep ownership clear; later
  phases may branch from a module head.
- **Roles:** `immune_app`, `immune_control_writer`, `immune_simulator`, `immune_eval`,
  `immune_audit`, `immune_readonly`. Table and column grants are the least privilege from
  architecture §11.2. Roles are `NOLOGIN`; deployment grants them to login users.
- **Indexes:** every applicable index leads with `run_id`. Partial indexes cover open cases
  and open dead letters.
- **Storage:** normalized payload columns in `event_log`; raw events are archived separately;
  `state_snapshot.state_bytes` is canonical `BYTEA`, not JSONB.
- **Constraints:** unique `(run_id, source_id, source_seq)`, positive quantities, UTC-aware
  timestamps, fixed-scope approval hashes, immutable approvals and append-only audit.
- **Expand/contract:** additive migrations first, backfill, then removal in a later release.
  Destructive operations require the archive path to be verified.

## Consequences

- CI proves migrations from an empty database (`make migrate-check`).
- A new module means a new schema, a migration folder and a grant line.
- Application SQL that joins schemas is a review defect even when it is convenient.
