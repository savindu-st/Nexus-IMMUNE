# ADR-0028 — Archive, retention, dead-letter replay and projection rebuild

**Status:** Accepted · **Date:** 2026-12-08

## Context

`ingestion.raw_event_archive` and `ops.retention_policy` existed as metadata but there was
no archive writer, restore path, DLQ replay or recovery ledger. Phase 2 recorded
`BOUND_EXCEEDED` and a kill-between-snapshot-and-cursor follow-up. Deleting an event without
a verified archive would break the event log as the system of record.

## Decision

1. Archive-before-delete. A raw-event range is written to
   `artifacts/archive/<run_id>/<from>-<to>.parquet` with offsets, canonical event JSON,
   canonical hash, occurrence/ingest times and the late flag. SHA-256 is over the file bytes
   and is stored in `ingestion.raw_event_archive`.
2. Retention is **dry-run by default**. A destructive run requires `--apply` and a separate
   maintenance credential. The application role never receives DELETE on `event_log`,
   `ops.dead_letter` or `ops.recovery_drill`. A range is deleted only when every offset is
   covered by a verified archive with a matching SHA.
3. Restore reads the archive, verifies the SHA and each event hash, and inserts with
   `OVERRIDING SYSTEM VALUE` so offsets are preserved. Replay and hash equality are
   compared against the original run; the original is never mutated.
4. Dead letters are never deleted. Replay is operator-triggered and idempotent; success sets
   `resolved_at` and a resolution code. A repeated deterministic failure increments
   `replay_attempts`, keeps the row open with `resolution_code='poison'` and alerts.
5. `ops.recovery_drill` is an append-only ledger for archive/restore, DLQ replay, projection
   rebuild, replay equality and retention. UPDATE and DELETE are rejected by a trigger.
6. A projection rebuild is headless into a fresh runtime/schema; an online swap is Phase 8.
   The Phase 7 evidence is a rebuild/equality drill plus a maintenance-window runbook.

## Consequences

- Migration `0018` adds the terminal DLQ fields, the recovery ledger, triggers and grants.
- `immune_app` gets SELECT/INSERT on both tables and UPDATE only on the terminal DLQ columns.
- `immune_readonly`, `immune_audit` and `immune_eval` read the ledger; they do not write it.
- Restore cannot run into a database that has no `ingestion.run` row; the CLI creates a
  `replay` run first.
- The Phase 7 Docker-only database-restart and notification-loss drills remain recorded
  `not_run` when Docker is absent; no pass is claimed.

## References

`docs/phases/phase-7-evaluation-at-scale.md` §5.9, §6.6, §7;
`migrations/ops/versions/0018_phase7_recovery.py`;
`src/immune/adapters/db/archive.py`; `src/immune/application/recovery.py`;
`docs/runbook.md`.
