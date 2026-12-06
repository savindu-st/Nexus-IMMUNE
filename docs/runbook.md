# IMMUNE Runbook (Phase 2–4 placeholder)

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

## Phase 3 evaluation operations

| Task | Command | First response |
|---|---|---|
| Generate/reuse demo dataset | `make eval-dataset` | Check `artifacts/datasets/<id>/manifest.json`; do not edit a cached dataset. |
| Run demo evaluation and report | `make eval-demo` | Inspect `artifacts/reports/<run>-<dataset>/metrics.json` and `report.md`. |
| Run through PostgreSQL | `make eval-demo-db` with `IMMUNE_DATABASE_URL` | Verify `sim_truth` grants; engine roles must remain denied. |
| Seven-day timing slice | `make eval-perf` | Record generation/evaluation seconds and ms/event; do not compare across hardware silently. |
| Detection holdout | `python -m immune.eval dataset --scenario configs/scenarios/eval_detection_holdout.yaml --noise configs/noise/profile-b.v1.yaml` | The dataset is sealed; `immune.eval run` must refuse it. Never publish a Phase 3 metric from it. |

If a dataset hash mismatch appears, stop: the cache was modified. Regenerate with a new
output directory and compare manifests. If `sim_truth` rejects a write with
`SIM_TRUTH_IMMUTABLE`, do not disable the trigger; correct the process that attempted the
mutation. If the engine role can read truth, treat it as a safety incident and verify migration
`0013` grants.

## Phase 4 detection operations

| Task | Command | First response |
|---|---|---|
| Run the demo tournament | `make detect-eval` | Inspect `artifacts/reports/detection/<run_id>/metrics.json`, `tournament.json` and `report.md`; the holdout must not appear. |
| Run the powered calibration set | `make detect-eval-powered` | Requires 30 injected episodes per archetype; record the run, manifest and disabled families. |
| Run the profile-B shifted seed | `make detect-eval-shifted` | Report separately from profile A; do not merge the two. |
| Check detector artifacts | `GET /v1/runs/{run_id}/detectors` | Verify the active pointer and artifact hash; a missing active artifact must fail closed. |
| Check alarms | `GET /v1/runs/{run_id}/alarms` | Every alarm has `evidence`, feature window IDs and a calibrated probability. |
| Registry rollback | `ArtifactRegistry.rollback(family=..., scope="run")` | Rollback changes the active pointer only; it never rewrites an artifact. |
| Candidate flood | `family_counts` in the report | Lower `per_zone_per_hour`/`per_run_per_hour`; do not raise thresholds without a tournament record. |
| Baseline drift | `model_health` in the baseline artifact/report | Re-fit on a new self split; do not mutate the active artifact. |
| Detector alarms | `immune_detection_alarms_total{family,archetype_family,disposition}` | A jump in `data_quality` is a source incident; a jump in `case` needs triage review. |
| Candidate rate | `immune_detection_candidates_total{stage}` | Compare with the configured per-zone/per-run caps; do not raise thresholds without a tournament record. |
| Detection latency | `immune_detection_scoring_seconds` | A rising p95 means the window/candidate batch is too large; batch or lower the cap. |
| Calibration drift | `immune_detection_calibration_ece{family}` | Re-fit and re-calibrate; never tune on the holdout. |
| Evidence gaps | `immune_detection_evidence_gaps_total` | Any increase is a defect: an alarm must carry artifact, feature windows and probability. |

A detection holdout dataset has `SEAL.json` and `HOLDOUT_ACCESS.log`. Any attempt to run
`immune.eval detect` on that split must fail before scoring and append an
`evaluation_refused` access record. Do not remove the seal or publish a Phase 4 metric from it.

If an alarm or artifact update/delete fails with `ALARM_IMMUTABLE` or
`DETECTION_IMMUTABLE`, the control is working. Never disable the trigger; record a new alarm
or promote a new artifact instead. If an engine role reads `sim_truth`, treat it as a safety
incident and verify migration `0013`/`0014`/`0015` grants.

## Compose migration mismatch

If `migrate` exits with `Can't locate revision identified by '0015'`, the persisted database
has a migration revision the running image does not contain. The database is usually ahead,
not corrupt:

1. Confirm the code contains the migration: `ls migrations/twin/versions/0015_*.py`.
2. Rebuild the image: `docker compose up --build --wait` or
   `docker compose build --no-cache migrate`.
3. Re-run `docker compose up --wait`. The migrate job should be a no-op or apply the missing
   revision.
4. Do not delete the `immune-pgdata` volume unless a reset is intended. `docker compose down -v`
   destroys the database.
