# ADR-0034 — Audit anchor, backup and retention (Phase 8)

- **Status:** Accepted
- **Date:** 2026-12-09
- **Scope:** Phase 8 migration `0019`, retention scheduling, backup/restore and PITR
- **References:** architecture §11.1; ADR-0028; `docs/pilot/backup-restore.md`;
  `docs/runbook.md`

## Context

Phase 7 added an archive-before-delete retention path and a restore drill, but no scheduler,
no external audit head anchor and no managed-PITR guidance. The application role must never
receive `DELETE`, and a retention delete must be covered by a verified archive.

## Decision

1. **Migration `0019`.** Add `audit.anchor`, the `projection_swap`/`audit_anchor`/
   `backup_restore` recovery drill types and `twin.projection_pointer`. No new role, no event
   or truth change. `immune_audit` may append and read anchors; `immune_app`, `readonly` and
   `eval` may read; the application role may not insert.
2. **Retention scheduler.** The maintenance role runs archive-before-delete on a configurable
   interval. It is dry-run by default; `--apply`/`IMMUNE_RETENTION_APPLY=1` requires a separate
   maintenance credential. It archives the eligible range, verifies the SHA, deletes only
   covered offsets, records an `ops.recovery_drill` row and increments a failure metric when
   the archive is missing or fails.
3. **Backup/restore.** `scripts/pilot_backup.sh` writes a custom-format dump, its SHA-256 and
   a manifest without the database URL. `scripts/pilot_restore.sh` restores into a fresh
   database, migrates, verifies the event count, audit chain, anchor and rebuilt state hash,
   and records the `backup_restore` drill. Managed PostgreSQL PITR (WAL archiving, retention,
   restore-to-timestamp, RPO 15 minutes, RTO 1 hour, quarterly drill) is documented; without a
   managed instance it is recorded `not_run`.
4. **Anchor verification.** A mismatch is an incident and an `audit_anchor` drill row, never a
   silent pass. The ledger is append-only at the database.

## Consequences

- The migration grant change is small and safety-relevant; it is signed off by the owner.
- A failed archive aborts the delete; the application role still has no `DELETE`.
- The local drill is mandatory; the managed PITR drill is environment-dependent and never
  becomes a pass without evidence.
