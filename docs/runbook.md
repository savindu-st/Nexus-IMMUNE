# IMMUNE Runbook

**Audience:** the operator who runs the demo or pilot.
**Scope:** Phase 8. Every procedure names a command and the first response. A drill that was
not run is written `not_run`; it never becomes a pass.

## 0. First five minutes

| Signal | Command | First response |
|---|---|---|
| API not ready | `curl -sS localhost:8000/readyz` | Check PostgreSQL, `docker compose ps`, migration state |
| UI unavailable | `curl -sS localhost:8501/healthz` | Check API health; the UI is API-only |
| Ingest stopped | Prometheus `ImmuneIngestStopped` | Check the simulator/source, then the worker |
| Consumer lag | `ImmuneConsumerLagHigh` | Check worker logs and database latency |
| Audit chain broken | `/v1/runs/{run_id}/audit/verify` | Stop decisions, follow §6 |
| Anchor mismatch | same endpoint | Incident: follow §6 |
| Approvals overdue | console queue, `immune_approvals_due` | Escalate per §5 |
| Dead letters | `immune_dead_letter_depth` | Follow §4 |
| Retention failure | `immune_retention_failures_total` | Follow §7 |

Do not run ad hoc `DELETE`, `UPDATE` or schema changes on the event log, audit log, approvals,
truth or the recovery ledger.

## 1. Demo start, stop and reset

```bash
docker compose up --build --wait       # seeds and plays the 7-day slices
docker compose ps
curl -sS localhost:8000/readyz
curl -sS localhost:8501/healthz
make demo-status
make demo-reset                        # new run id; never deletes
docker compose down --remove-orphans
```

The player state is in the `immune-state` volume under `IMMUNE_STATE_DIR`. A reset starts a
new run; it does not clear the old events, audit rows or reports. If the UI is empty, check the
seed service completed and the simulator has a state file.

## 2. Health, ingest and lag

- API: `/healthz`, `/readyz`, `/metrics`.
- UI: `/healthz`; the pages are read-only.
- Worker heartbeat: `IMMUNE_HEARTBEAT_DIR/<role>.heartbeat` is refreshed every few seconds.
- Ingest: `immune_events_received_total` increasing; the gateway returns 202 for accepted and
  200 with `duplicate: true` for an idempotent replay.
- Watermarks: `GET /v1/runs/{run_id}/watermarks`; a stale global watermark with an open gap
  means provisional cases.
- Lag: `immune_consumer_lag_seconds` and `immune_watermark_age_seconds`.
- Finalization: `immune_finalization_lag_p95_ms` and the run metrics endpoint.
- Corrections: `immune_corrections_total`; a spike is expected around a late correction and an
  incident if sustained.

If ingest is stopped: verify the source clock, the `POST /v1/events` path, and the migration
head. Do not bypass the gateway.

### 2.1 Improvement metrics and DR targets

New operational signals (all on `/metrics`):

- `immune_unresolved_case_age_seconds{run_id}` — age of the oldest unresolved case.
- `immune_evidence_completeness_ratio` — complete evidence cards / alarms.
- `immune_detection_family_alarm_rate{family}` — alarms per 1,000 events by family.
- `immune_source_lag_seconds{source}` — observed source lag.
- `immune_triage_value_per_minute` — last equal-budget value per minute.
- `immune_approval_sla_breaches_total` and `immune_dead_letter_depth` — existing SLA/DLQ signals.
- `immune_dr_rpo_seconds` / `immune_dr_rto_seconds` — documented targets below.

DR targets (targets, not verified external evidence): PostgreSQL RPO **15 minutes**, RTO
**60 minutes**; archive RPO **24 hours**, RTO **4 hours**. The local backup/restore drill
verifies the procedure; managed PITR and a live failover remain `not_run` until the owner
supplies an instance. A missing target is `not_run`, never a pass.

## 3. Cases, plans and corrections

- Queue: `GET /v1/cases?run_id=...`; case detail: `/v1/cases/{id}`; evidence:
  `/v1/cases/{id}/evidence`; plan: `/v1/plans/{id}`.
- A provisional marker means the case is not final; wait for the watermark or inspect the
  source gap.
- A `plan_revision_required` case triggers a new plan revision; old plans are immutable.
- A correction sets `reconciliation_required` on an actioned case. Open the case and follow
  the reconciliation path; do not edit the plan.

## 4. Dead letters

```bash
uv run immune-maintenance status --database-url "$IMMUNE_DATABASE_URL" --run-id "$IMMUNE_RUN_ID"
uv run immune-maintenance dlq-replay --database-url "$IMMUNE_DATABASE_URL" \
  --run-id "$IMMUNE_RUN_ID" --dead-letter-id <id> --reprocess
```

`--reprocess` verifies the stored payload hash and replays the event; a changed payload stays
`poison`. `--outcome manual` records an operator resolution without replay. Never delete a dead
letter; the ledger is append-only.

## 5. Approvals and SLA

- Queue: `GET /v1/runs/{run_id}/approvals`; decision: `POST /v1/cases/{case_id}/decision` with
  `Idempotency-Key` and an approver reference (OIDC `sub` in pilot).
- Separation of duties: requester ≠ approver; admin cannot approve a stock write; L3 is
  controller/QA/manager, L4 is manager.
- Due and expiry: `approval_due_at`, `expires_at`, `immune_approvals_due`,
  `immune_approvals_expired_total`, `immune_approval_sla_breaches_total`.
- Escalate an overdue L3 to the supervisor and an overdue L4 to the manager. A missed SLA is
  an alert and an escalation, never auto-approval.
- A rejected or expired approval is terminal; create a new plan/approval if work remains.

## 6. Audit chain and anchor

```bash
curl -sS -H 'X-Immune-Demo-Role: viewer' localhost:8000/v1/runs/$IMMUNE_RUN_ID/audit/verify
uv run immune-maintenance audit-anchor --audit-database-url "$IMMUNE_AUDIT_DATABASE_URL" \
  --run-id "$IMMUNE_RUN_ID" --sink file --out artifacts/audit/anchors.jsonl
uv run immune-maintenance audit-anchor-verify --audit-database-url "$IMMUNE_AUDIT_DATABASE_URL" \
  --run-id "$IMMUNE_RUN_ID"
```

- `audit_chain_ok=false` or `audit_anchor_ok=false` is an incident. Stop decisions, preserve
  the ledger and the sink, and investigate the database and the anchor file.
- The anchor is append-only; a verification result is an `ops.recovery_drill` row, never an
  anchor update.
- A mismatch is recorded as `AUDIT_ANCHOR_MISMATCH`. Do not "fix" the chain by deleting rows.

## 7. Retention, archive and restore

```bash
# Dry run (default)
uv run immune-maintenance retention --database-url "$IMMUNE_DATABASE_URL" \
  --run-id "$IMMUNE_RUN_ID" --retain-days 90
# Apply with a separate DELETE credential
IMMUNE_MAINTENANCE_DATABASE_URL=... uv run immune-maintenance retention \
  --database-url "$IMMUNE_DATABASE_URL" --maintenance-url "$IMMUNE_MAINTENANCE_DATABASE_URL" \
  --run-id "$IMMUNE_RUN_ID" --retain-days 90 --apply
uv run immune-maintenance restore --database-url "$IMMUNE_DATABASE_URL" \
  --archive artifacts/archive/$IMMUNE_RUN_ID/<from>-<to>.parquet --run-id "$IMMUNE_RUN_ID"
```

- Dry-run is the default. `--apply` refuses without a separate maintenance URL and a verified
  archive. A failed archive aborts the delete.
- The application role has no `DELETE`; do not grant it.
- Restore is idempotent and verifies the archive SHA.

## 8. Projection rebuild and maintenance-window swap

```bash
uv run immune-maintenance rebuild --database-url "$IMMUNE_DATABASE_URL" --run-id "$IMMUNE_RUN_ID"
uv run immune-maintenance swap --database-url "$IMMUNE_DATABASE_URL" --run-id "$IMMUNE_RUN_ID" \
  --from blue --to green --quiesce-seconds 30
# Roll back the pointer if the post-swap probes fail
uv run immune-maintenance swap --database-url "$IMMUNE_DATABASE_URL" --run-id "$IMMUNE_RUN_ID" \
  --from blue --to green --rollback
```

The rebuild must report `equal: true`; the swap refuses a hash mismatch. This is a
maintenance-window operation, not zero downtime. Quiesce the worker, run the swap, resume the
worker, then probe `/readyz` and the queue.

## 9. Backup and restore (local drill; PITR is documented)

```bash
bash scripts/pilot_backup.sh artifacts/backups
IMMUNE_RESTORE_DATABASE_URL=... IMMUNE_EXPECTED_EVENTS=... IMMUNE_EXPECTED_STATE_HASH=... \
  bash scripts/pilot_restore.sh artifacts/backups/<stamp>
```

Restore into a fresh database, migrate, verify event count, audit chain, anchor and rebuilt
state hash. Prefer `pg_dump`/`pg_restore` clients matching the server major version; a newer
client's `transaction_timeout` header error is the only restore error the script tolerates, and
all verification checks must still pass. Managed PITR: enable WAL archiving, retain at least
the RPO window, test restore-to-timestamp quarterly (RPO 15 minutes, RTO 1 hour). If no managed
instance exists, the drill is `not_run`.

## 10. TLS, OIDC and secrets

```bash
bash scripts/pilot_tls_cert.sh
docker compose -f compose.yaml -f compose.pilot.yaml --profile pilot --profile ops up -d --build --wait
curl -kfsS https://localhost:8443/healthz
```

- The proxy is the only published port; the app is localhost-only.
- OIDC requires issuer, audience, JWKS (URL or file) and the role claim. The demo header is
  refused in OIDC mode.
- Required secrets come from environment or mounted files. A missing secret fails closed; do
  not start the pilot with a fallback password.
- Rotate a secret by updating the source and restarting the affected service. Do not log the
  value.

## 11. WMS

- `shadow` is the default. Assisted mode is opt-in only.
- A write timeout or lost acknowledgement becomes `UNKNOWN`; reconcile before retrying. The
  adapter queries the stable idempotency key before any retry.
- 401/403 is `FAILED` with no retry; fix credentials. 409 queries and maps.
- Real-WMS assisted writes remain **NO-GO** until a real-site shadow period and a superseding
  ADR. Do not enable them by setting a URL alone.

## 12. Scenario player

- `/scenarios` lists the seeded scenarios and status; start/pause/resume/reset are admin-only
  demo actions.
- Start/pause/resume/reset are idempotent and audited. Reset starts a new run; it never
  deletes events or audit rows.
- If the player fails, the status shows `failed` and `last_error`; fix the gateway or seed and
  reset. Do not delete the state file to "clean up" a production run.

## 13. Incident response

1. Preserve evidence: do not delete events, audit rows, dead letters or anchors.
2. Stop new decisions if the audit chain, approval binding or truth boundary is in doubt.
3. Record the incident with the run id, trace id, time, signal and action.
4. Use the runbook procedure; escalate safety and privacy incidents to the owner.
5. After recovery, run `make verify-replay`, the relevant drill and a fresh audit verify.

## 14. Drill schedule

| Drill | Cadence | Evidence |
|---|---|---|
| DLQ replay | Monthly / after a poison event | `artifacts/reports/phase8/runbook_drills.json` |
| Archive restore | Monthly | same |
| Retention dry-run | Weekly | same |
| Retention apply | Quarterly, with the maintenance credential | same |
| Projection rebuild/swap | Before a pilot release | same |
| Backup/restore (local) | Weekly in pilot | `backup_restore` drill |
| Managed PITR restore | Quarterly | managed console record; `pass` or `not_run` |
| Audit anchor verify | Daily | `ops.recovery_drill` `audit_anchor` |
| Approval SLA review | Weekly | queue and metrics |
| OIDC/TLS/secret review | Before a pilot release | security checklist |
| Real-site WMS shadow | Before any real-WMS GO | superseding ADR; otherwise `not_run` |

`make runbook-drills` writes one status per drill. Docker-only and managed-service drills are
`not_run` without their environment and never become a pass.
