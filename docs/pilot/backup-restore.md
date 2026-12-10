# Pilot Backup and Restore

## Objectives

| Environment | RPO | RTO | Evidence |
|---|---|---|---|
| Demo | 0 for acknowledged events (sources retry; idempotency protects) | 15 minutes | local backup/restore drill |
| Pilot | 15 minutes with managed PostgreSQL PITR | 1 hour | managed PITR drill, quarterly |

## Local drill (required)

```bash
export IMMUNE_DATABASE_URL=postgresql+psycopg://...
bash scripts/pilot_backup.sh artifacts/backups
# The script writes immune.dump, a SHA-256 and a manifest without the database URL.
export IMMUNE_RESTORE_DATABASE_URL=postgresql+psycopg://...fresh...
export IMMUNE_EXPECTED_EVENTS=...
export IMMUNE_EXPECTED_STATE_HASH=...
bash scripts/pilot_restore.sh artifacts/backups/<stamp>
```

The restore script:

1. verifies the backup SHA against the manifest;
2. restores into a fresh database with `pg_restore`;
3. applies migrations to the current head;
4. runs `scripts/pilot_verify.py` to verify the event count, audit chain, anchor status, and
   rebuilt expected/actual state hash;
5. records a `backup_restore` recovery drill when a maintenance URL is configured.

If `pg_dump`/`pg_restore` are absent, the drill is written `not_run` with the reason. It never
becomes a pass.

PostgreSQL only supports loading a dump into a server of the same or newer major version than
the one that produced it. Prefer clients matching the database: the `postgres:16.4-alpine`
Compose image contains them. A PostgreSQL 17+ `pg_dump` writes `SET transaction_timeout = 0;`,
which a 16.x server rejects; `pilot_restore.sh` ignores exactly that header error, fails on any
other `pg_restore` error, and still requires every verification check to pass.

## Managed PostgreSQL PITR

Document and configure with the managed provider:

- Continuous WAL archiving (or the provider equivalent) with at least the RPO window retained.
- A restore-to-timestamp procedure into a separate instance.
- Network access limited to the pilot host; TLS required.
- Quarterly drill: restore a point 30 minutes before a known change, verify the event count,
  audit head, anchor and state hash, then destroy the restored instance.
- Record the drill as `pass` with the provider console reference or `not_run` if no managed
  instance exists.

## Restore verification

`scripts/pilot_verify.py` checks:

- `events` count (and an expected count when supplied);
- `audit_chain_ok` via `audit.verify_chain`;
- `anchor_status` / `audit_anchor_ok` via the anchor service;
- `expected_state_hash` vs `actual_state_hash` from a headless rebuild (`equal`).

A restore is not complete until all four pass. A mismatch is an incident: preserve the backup,
do not overwrite the restored database, and follow the audit/runbook path.

## Rollback

If the restore is for a rollback, stop the pilot services first, restore into a fresh database,
verify, repoint `IMMUNE_DATABASE_URL`, start the services, and probe `/readyz`, the queue and
audit verify. Do not hand-edit the event log, audit log or `alembic_version`.
