# IMMUNE Runbook (Phase 2 placeholder)

The full operational runbook is Phase 8 work. This page records the Phase 2 alert mappings so
dashboards and CI checks have a stable reference. It contains no operational secrets.

## Health and readiness

| Endpoint | Meaning |
|---|---|
| `/healthz` | Process is alive. |
| `/readyz` | Database (when configured) and dependencies are ready. |
| `/metrics` | Prometheus text exposition. |

## Phase 2 signals

| Metric | Alert | First response |
|---|---|---|
| `immune_pipeline_processing_latency_p95_ms` | > 2,000 ms for two evaluation batches | Inspect batch size, PostgreSQL latency and correction replay length. |
| `immune_pipeline_events_processed_total` | Stops while the event log head advances | Check worker cursor, `LISTEN/NOTIFY` fallback and dead-letter depth. |
| Watermark age (`watermark_age_seconds`) | Grows without a source outage | Identify the holding source; check its `max_idle` and heartbeats. |
| Open source gaps (`open_gaps`) | > 0 beyond the expected outage window | Treat as a data-quality incident, not missing stock. No inventory alarm is raised from a `DATA_GAP` source. |
| Correction rate / replay length | Sudden increase | Inspect `twin.correction` for `bound_exceeded` and downstream hooks. |
| Snapshot age | Older than the configured cadence while events advance | Check the worker batch commit and snapshot permissions. |
| Notify fallbacks | Increasing on every poll | Inspect the notification listener; the safety poll is keeping the worker alive. |
| Dead-letter depth | > 0 open rows | Inspect `ops.dead_letter` reason codes and the event fingerprint; do not log raw payloads. |

## Correction and control safety

- A correction targeting a control event is rejected with `CONTROL_CORRECTION_REJECTED`.
  Open reconciliation; never reverse stock automatically.
- A `BOUND_EXCEEDED` correction requires an archive-backed rebuild (Phase 7). Do not extend
  `max_correction_replay` casually.
- A `SUPERSEDED` provisional case does not start a cooldown. A correction after a control
  action sets `reconciliation_required`.

## Recovery

1. Load the latest `phase2_twin` snapshot and the committed cursor.
2. Replay the event log from the snapshot offset to the cursor, then to the watermark.
3. Rebuild feature windows for affected entities; keep old versions.
4. Compare the state hash to the reference replay before resuming live processing.
5. If a poison event cannot be processed, record a dead-letter fingerprint, advance the
   cursor, and investigate offline. The raw payload is not stored in the dead letter.

Compose wiring, managed PostgreSQL, backups/PITR, TLS, OIDC and external audit anchoring are
Phase 8/pilot work.
