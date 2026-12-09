# IMMUNE Runbook (Phase 2–5 placeholder)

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

## Phase 5 triage and control operations

| Task | Command/endpoint | First response |
|---|---|---|
| Build a shift plan | `TriageService.plan_shift(run_id, at, watermark)` after a tick | A plan is emitted only after `shift_end + allowed_lateness`; inspect `selected`, `deferred`, `suppressed` and capacity. |
| Inspect plans | `GET /v1/plans?run_id=...`, `GET /v1/plans/{plan_id}` | Verify the plan hash, capacity math and reason/expiry on every item. A revision creates a new plan ID; old plans do not change. |
| Pending approvals | `GET /v1/runs/{run_id}/approvals` | L3/L4 only. The queue must never expose approver identity. |
| Approve/reject | `POST /v1/cases/{case_id}/decision` with `Idempotency-Key` and `X-Immune-Demo-Approver-Ref` | 403 = role/SoD; 409 = stale version; 422 = expired/mismatched plan. Do not bypass with SQL. |
| Record outcome | `POST /v1/cases/{case_id}/outcome` | `human`/`sim_operator` only; `sim_truth_eval` must be rejected. |
| Control mode | `IMMUNE_CONTROL_MODE=shadow` (default) / `assisted` | Shadow records no reservation/consumption and calls no WMS. Assisted requires the go/no-go record. |
| Saga status | `GET /v1/runs/{run_id}/control-commands` | `pending`/`unknown` are reconciled on control-writer restart; `failed` needs a human reconciliation. |
| Reconciliation | `POST /v1/reconciliations/{id}/resolve` | A late correction after a completed action opens reconciliation; never auto-reverse stock. |
| Audit | `GET /v1/runs/{run_id}/audit/verify` | `audit_chain_ok=false` is an incident; do not rewrite/repair rows. Restore from a verified backup and investigate. |
| Plan capacity | `immune_triage_plan_items_total` / plan JSON | A guardrail overrun is recorded and alerted; never silently suppress a guardrail. |
| Approval SLA | `immune_approvals_total`, `approval_due_at` | A tick escalates at SLA and expires at TTL; there is no auto-approval. |
| Control failures | `immune_control_commands_total{status}`, `immune_reconciliation_open` | Unknown/failed commands stay reserved; query the WMS before retrying and never create a second command for one approval. |
| Equal-budget curve | `make triage-eval` | Reports a negative finding if triage does not beat ABC; do not tune on the detection holdout. |

If an approval update/delete fails with `APPROVAL_IMMUTABLE`, a reservation reuse fails with
`APPROVAL_ALREADY_CONSUMED`, or a control insert fails with `CONTROL_WITHOUT_APPROVAL`,
`APPROVAL_HASH_MISMATCH` or `APPROVAL_EXPIRED`, the database safety chain is working. Never
disable the trigger; create a new approval for a new action.

## Phase 6 learning operations

| Task | Command/endpoint | Notes |
|---|---|---|
| Mode | `configs/policy/learning.v1.yaml`; `IMMUNE_LEARNING_MODE` test override | Frozen is the default. Frozen does not read memory, run checkpoints or promote. |
| Fitness | `GET /v1/runs/{run_id}/learning/fitness` | Count and cost fitness side by side; excluded outcomes are separate. |
| Memory | `GET /v1/runs/{run_id}/learning/memory` | Operational keys only; no identity or free text. |
| Checkpoints | `GET /v1/runs/{run_id}/learning/checkpoints` | Day boundary and watermark are required; a replay returns the same checkpoint. |
| Rollback | `POST .../checkpoints/{id}/rollback` (manager, `Idempotency-Key`) | Pointer change only; the previous artifact is restored. |
| Reinstate | `POST .../families/{family}/reinstate` (manager, `Idempotency-Key`) | Explicit reason; audit entry required. |
| Audits | `GET /v1/runs/{run_id}/learning/audits`; `POST .../audits/{id}/label` (controller) | Recorded selection probability; audit labels never enter case precision. |
| Report | `GET /v1/runs/{run_id}/learning/report`; `make learning-eval` | Publishes negative results unchanged. |
| Truth rejection | `immune_learning_truth_labels_rejected_total` | Must stay zero. A non-zero value is an incident. |
| Checkpoint failure | `immune_learning_checkpoints_total{status="failed"}` | Retry idempotently; never force a promotion. |

If a learning write fails with `LEARNING_IMMUTABLE` or `LEARNING_VERSION`, a learning safety
guard is working. Do not delete rows or disable triggers; create a new aggregate version through
the service.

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

## Phase 7 evaluation-at-scale operations

The normative protocol is `docs/evaluation-at-scale.md`. The holdout is a one-way door.

### Freeze and campaign

1. Confirm `configs/eval/phase7_protocol.v1.yaml` is frozen and record its hash.
2. Run `make eval-scale-smoke` in CI; it never opens the holdout.
3. Run the full calibration/self/shift matrix with `make eval-scale` on the reference host and
   keep `artifacts/campaigns/<campaign_id>/campaign_manifest.json`.
4. Select the arm only from the out-of-fold calibration report; freeze the calibrator
   artifact and record both hashes in the protocol/unseal record.

### Powered holdout

1. `uv run python -m immune.eval holdout-prepare --out artifacts` generates and seals the
   powered holdout and writes `artifacts/holdout_power.json`. A short power check stops the
   command; do not evaluate the short dataset.
2. `uv run python -m immune.eval holdout-bind --protocol configs/eval/phase7_protocol.v1.yaml
   --power artifacts/holdout_power.json` writes the dataset identities. It is refused after
   an unseal record exists.
3. Get `evaluation_owner` and `project_owner` sign-off, then
   `uv run python -m immune.eval holdout-unseal --protocol ... --dataset <dataset_dir>
   --signoff-role evaluation_owner --signoff-role project_owner --artifact baseline=<sha>`.
4. Run `make eval-holdout` once. A second open without a new record is refused.
5. `make verify-replay` before publishing; the holdout is excluded from default CI.

### Archive, retention and DLQ

- `immune-maintenance archive --database-url ... --run-id ... --from-offset ... --to-offset ...`
  writes a SHA-verified Parquet archive and a recovery drill.
- `immune-maintenance restore --database-url ... --archive <file>` verifies the SHA and event
  hashes and preserves offsets. Use a fresh/replay database; never mutate the original run.
- `immune-maintenance retention --database-url ... --run-id ...` is a dry run. `--apply`
  requires `--maintenance-url`; the application role has no DELETE.
- `immune-maintenance dlq-replay --database-url ... --run-id ... --dead-letter-id ...
  --reprocess` loads the event at the dead-letter offset, verifies its canonical hash,
  replays the log through a fresh event-time engine and records the replay state hash in the
  drill. A resolved row returns `already_applied` on a repeat; a changed payload resolves as
  `poison` and stays open. `--outcome replayed|already_applied|poison|manual` records an
  operator-confirmed attempt instead. Never delete a dead letter.
- `immune-maintenance status --run-id ...` lists drills and dead letters.
- Projection rebuild is headless. An online swap is Phase 8; follow the maintenance-window
  procedure in ADR-0028.

### Chaos

`make phase7-chaos` runs the Docker-only drills. Without Docker it writes
`artifacts/reports/phase7/chaos.json` with `status: not_run`; the Phase 7 gate is then
explicitly partial. The in-process chaos test (`make test-phase7-chaos`) always runs in CI.
