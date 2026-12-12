# IMMUNE Detection Protocol

**Phase 4 · Version 1.0 · Normative for detector behaviour; `contracts/` is normative for syntax.**

This document defines how IMMUNE turns finalized event-time state into calibrated,
explainable alarms. It implements architecture §6 and the Phase 4 plan
[`phases/phase-4-detection.md`](phases/phase-4-detection.md). ADR-0017 fixes the
online/offline and artifact boundaries; ADR-0018 fixes the baseline, robust score,
calibration and tournament rules.

## 1. Boundary

- Detectors are pure. `score(features, artifact) -> DetectorResult` imports only
  `immune.domain` and numerical libraries. Detector code never imports `immune.eval`,
  `sim_truth`, adapters, workers or the UI.
- Features are computed from the canonical event stream and twin state over **finalized**
  windows. A window whose end is after the global watermark is never scored.
- Truth labels are joined **only in the evaluation harness after scoring**. No detector,
  feature vector, artifact, alarm or evidence card contains an injection ID, episode label,
  holdout marker or truth hash.
- The evaluation harness rejects the detection holdout before scoring. Phase 4 publishes no
  holdout metric. Phase 7 opens it under the pre-registered unseal record.
- The event contract remains frozen at v1. Task/order context is an adapter, not an event
  field.

## 2. Feature schema `features.v2`

The schema is versioned in `immune.domain.detection.FEATURES_V2`; its SHA-256 is recorded in
every artifact and alarm. Values are integers or decimal strings; floats are rejected.

| Group | Features |
|---|---|
| Counts / quantities | `event_count`, `qty_in`, `qty_out`, `allocation_qty`, `count.<event_type>` |
| Obligations | `open_obligations`, `overdue_obligations` |
| Integrity | `negative_available`, `duplicate_serial`, `data_gap` |
| Dwell / scan gap | `max_gap_minutes`, `time_since_last_scan_minutes`, `dwell_p50_minutes` |
| Temperature / expiry | `temp_max_c`, `temp_breaches`, `expiry_min_days` |
| Graph / zone | `graph_degree`, `zone_degree`, `transition.<from>_<to>` |
| Source / belief | `source_health_penalty`, `confidence`, `coverage`, `staleness`, `integrity` |
| Sequence / location | `putaway_from_bin`, `pick_without_allocation_qty` |
| Calendar | `shift`, `day_type`, `hour`, `day_of_week`, `abc_class` |
| Context | `lot_count`, `serial_count`, `task_count` |
| Rolling | `rolling_24h_event_count`, `rolling_7d_event_count`, `is_last_window` |

Window types are `hourly`, `shift` (eight hours aligned to 00:00/08:00/16:00) and `daily`.
Rolling counts attach to hourly rows. Only closed windows are emitted. A correction rebuild
retains the previous window version; the detector sees the new version only after
finalization.

Feature vectors carry the feature window ID, version, entity key, GTIN/location/zone/lot,
SKU family/ABC class, state revision, state hash and the bounded event IDs used to anchor
evidence.

## 3. Innate rules

Innate rules are explainable and provisional. They never trigger a control action. A data
gap is a data-quality alarm, not an inventory case, and a dead source suppresses inventory
alarms whose evidence falls in the dark period.

| Rule | Detection | Family / reason | Notes |
|---|---|---|---|
| INN0 phantom receipt | overdue open putaway obligation while the source is not dark | `phantom_receipt` | Retains the Phase 1/2 rule |
| INN1 negative available | `on_hand − allocated < 0` in final state or when an allocation exceeds on-hand | `negative_available` | Immediate finding plus state check |
| INN2 duplicate serial | the same `serial` appears on two distinct events | `duplicate_serial` | Database uniqueness remains enforcement |
| INN3 task substitution | scanned GTIN differs from `TaskContext.expected_gtin` | `sku_substitution` | JSON task-context adapter; degraded only when no context file is supplied |
| INN4 cold chain | temperature above 8.00 °C; grouped by lot/location/hour with max and count | `cold_chain` | Independent of watermark; normal temperatures never alarm |
| INN5 impossible sequences | putaway from a non-dock, pick without allocation, allocation beyond stock | `wrong_location`, `sku_substitution`, `negative_available` | Source-gap suppression |
| INN6 data gap | an open `SourceGap` at the run horizon | `data_gap` | Persisted; **never opens a case** |
| INN7 control guard | unapproved control event is rejected by the gateway/database path | none | Monitor/test, not an alarm |
| INN8 evidence | every alarm has an immutable card, deterministic ID and templated reason | all | No free text |
| INN9 expiry drift | a later receipt for the same lot carries a different expiry | `expiry_drift` | Observable expiry correction; the simulator emits one |
| INN10 recurring shrink | a count reveals a shortfall above the count-noise threshold | `recurring_shrink` | Observable count signal; the simulator emits one |

The substitution rule is fully active only with a task-context adapter. The JSON-backed
`JsonTaskContext` loads `{"tasks": [{"run_id", "task_id", "gtin"}]}` or a nested
`run_id -> task_id -> gtin` mapping and is selected with `immune-eval detect --task-context`.
Without a context file the degraded mode is recorded and the rule does not fire. The
simulator's task IDs are HMAC references without an expected-GTIN map unless a context file
is supplied.

## 4. Stage 1 baseline

Config: [`configs/detectors/baseline.v1.yaml`](../configs/detectors/baseline.v1.yaml).

- Contexts, parent before child: `global → zone → family → family_zone → sku → sku_location`.
- Counts: Gamma–Poisson with a conjugate parent prior. The child record stores `n`, mean,
  variance, prior mean/variance, shrinkage, effective sample and baseline mean/log.
- Quantities and durations: normal–normal on `log1p(q)`; a back-transform stores
  `baseline_mean = expm1(mu_log)`.
- `tau²` uses method-of-moments plus the variance floor. A cell below `minimum_support`
  falls back to its parent; this is not a hard sample-count switch.
- Calendar: shift × day-type profile with ABC half-lives (14/30/90 days), refit daily.
  There is no 168-cell grid.

The robust score is:

```text
r     = log(1 + q) − mu_log
sigma = max(1.4826 * MAD(residuals), delta_method, epsilon)
z     = r / sigma
```

The MAD factor is applied once. The delta-method term keeps zero-MAD sparse cells finite.
Every score is finite and quantized to six decimals. The Poisson residual family uses
`(q − mu) / sqrt(max(mu, 1))` and never mixes the count and log-quantity scales.

Training fits on the injection-free self/legitimate split. The artifact is content-addressed
over canonical metadata plus parameters; the same seed, dataset manifest, feature schema and
code version produce the same artifact ID.

## 5. Stage 2 detector zoo

Config: [`configs/detectors/families.v1.yaml`](../configs/detectors/families.v1.yaml).

| Family | Method | Default |
|---|---|---|
| `residual_z` | primary explainable Stage 1 residual | enabled, threshold 3.5 |
| `poisson_residual` | count residual with Poisson variance | enabled, threshold 3.0 |
| `isolation_forest` | seeded, bounded trees over residualized features | enabled, 100 trees, seed 17 |
| `mcd` | robust covariance (minimum support 30) | enabled |
| `lof` | local outlier factor (minimum support 30) | enabled |
| `dwell_sequence` | dwell/scan-gap/transition score | enabled, threshold 3.0 |
| `v_detector` | deterministic negative selection, 4–6 dimensions, repertoire cap | **disabled** |

Every Stage 2 model is seeded, single-threaded and fitted on the injection-free split.
Scores are quantized before thresholds. Artifacts export deterministic parameters and the
training manifest hash; no executable or pickle artifact is loaded.

Candidate rule: Stage 2 scores only windows whose maximum Stage 1 absolute score is at
least `stage2_min_score`, capped at `per_zone_per_hour` and `per_run_per_hour`. Alarms are
deduplicated by family, archetype, reason, entity, lot and hour. Innate findings are always
evaluated and are not subject to the Stage 2 budget.

## 6. Calibration

Config: [`configs/detectors/calibration.v1.yaml`](../configs/detectors/calibration.v1.yaml).

- Platt scaling per family is the default.
- Isotonic regression is disabled below 200 positives.
- `pi_case = max(pi_i)`; the logistic meta-model is an ablation, not an independence claim.
- Brier must be no worse than the uncalibrated max baseline; ECE and reliability bins are
  reported, not gated. The baseline is the per-family positive-rate prior; if a Platt fit
  worsens Brier on its training rows, it falls back to that prior and the gate records the
  comparison.
- Calibrators fit on the calibration split in the harness after scoring. Labels are never an
  online input. `label_provenance` is recorded as `harness_join_after_scoring`.
- `belief_confidence` reliability is measured and documented as not a posterior.

The report also includes a **case-level** calibration audit using `pi_case = max(pi_i)`:
Brier, ECE, reliability bins and a probability-threshold decision curve, overall and by
detector family and archetype. The decision curve uses the configured value/cost model
(`false_alarm_cents`, count minutes and labour cents per minute). It is diagnostic: the
calibrator, thresholds and policy are not changed by this audit, and no case-level result is a
gate by itself.

## 7. Tournament

Config: [`configs/detectors/tournament.v1.yaml`](../configs/detectors/tournament.v1.yaml).
The file is hashed before the run; the hash is in the report manifest.

Arms: `innate_only`, `stage1`, `stage1_if`, `stage1_zoo`, `meta_ablation`.

Primary metric: case-level precision on injected calibration episodes, using the Phase 3
matcher and tolerance/grace contract. Secondary: recall, latency p50/p95, Brier, ECE, alarms
per case, candidate rate, evidence completeness and baseline health.

A family is enabled only when:

1. its alarm-only injection-precision Wilson lower bound is at least 0.30;
2. it contributes at least one injected episode not already matched by the innate arm;
3. its false-positive count does not exceed its true-positive count.

Families that fail are disabled in the default configuration and published as negative
results. Multiplicity is Holm–Bonferroni with `alpha=0.05`. Negative controls are random
alarms, shuffled labels and detector ablation. Profile A tunes, profile B is evaluated
separately; neither reads the detection holdout. Per-archetype claims are exploratory below
30 injected episodes per archetype.

### 7.1 Case identity and duplicate-family suppression (B1)

`configs/policy/case_identity.v1.yaml` is a versioned policy, disabled by default. When
enabled, an alarm whose family can describe the same physical episode as an existing open
case (`missing_scan`/`quantity_mismatch`, `expiry_drift`/`expiry_fefo`, or the same family)
within `merge_window_minutes` is attached to the primary case as evidence. A `DUPLICATE`
suppression record keeps the secondary case key and alarm ID for audit. No case, alarm or
evidence is deleted. The primary is chosen by severity (when set), earliest creation and
stable case ID. The demo calibration cell has no duplicate-family cases, so B4 publishes a
zero delta rather than claiming an improvement.

### 7.2 Source-outage recall (B2)

A putaway obligation whose deadline falls inside a source `DATA_GAP` is not alarmed during
the gap. The deadline entry is re-queued and fires exactly once after recovery; a closed
obligation is skipped. The real `Phase2CaseService` test shows zero cases during the gap and
one case with one evidence card after recovery. The powered 10/30 phantom-recall figure
cannot be reproduced without the campaign artifacts.

### 7.3 Task-context fidelity (B3)

`JsonTaskContext` and `HttpTaskContext` are tested for parity: the same `(run_id, task_id)`
returns the same expected GTIN, and a missing/failed task degrades explicitly. On the demo
cell the full task context lowers substitution recall (the added alarms do not match the
injected episode), so the adapter parity is a pass and the detection-quality result is a
negative finding. Real-site shadow evidence remains `not_run`.

### 7.4 B4 calibration result

The B4 iteration compares baseline, duplicate suppression, full task context and both on the
demo calibration cell. Duplicate suppression has no effect (no duplicate-family cases); full
task context lowers precision to 0.636364 and recall to 0.875. The decision is
`publish_negative_or_finding`, not a B5 go-ahead. B5 remains blocked on a new pre-registered
holdout and the signed access record.

## 8. Alarm and evidence contract

`DetectorResult` fields are the evidence contract (see ADR-0017). The alarm adds a
deterministic alarm ID, run, raised time, provisional flag and `opens_case`. Data-gap alarms
have `opens_case=false`.

Evidence cards include:

- detector family and artifact hash;
- feature window IDs, schema version and per-window versions;
- baseline context, shrinkage and effective sample;
- score components and calibrated probability;
- state revision/hash and evidence window;
- templated reason code and policy version.

Existing Phase 1–3 cards keep their canonical bytes because detector keys appear only when
present. `triage.alarm.evidence_json` is `NOT NULL`; alarms are append-only and trigger
protected.

## 9. Registry and persistence

- `twin.detector_artifact` is immutable and content-addressed. The fitted baseline is also
  written under `artifacts/detector-artifacts/<sha256-prefix>/<sha256>`; the file digest
  equals the registered artifact ID, and a mismatch fails closed. The static innate rule set
  is content-addressed by its rule/threshold manifest and registered as family `innate`.
- `twin.detector_registry` holds one active pointer per `(family, scope)`; only the pointer
  and version may change.
- `twin.detector_promotion` is append-only promotion/rollback history.
- `twin.baseline_profile` and `twin.calibration` are immutable records.
- `triage.alarm` is immutable and has no cross-schema foreign key into `twin` or `sim_truth`.
- Migration `0015` widens the Phase 1 evidence/shadow reason-code constraints to the Phase 4
  reasons (`recurring_shrink`, `expiry_drift`, `quantity_mismatch`); triggers and grants are
  unchanged.
- `immune_app` has SELECT/INSERT on detector metadata and alarms, SELECT/INSERT/UPDATE on
  the registry, and no DELETE; read-only/eval roles receive SELECT; simulator/control/audit
  roles receive no new access.

Loading an active artifact verifies its content hash and fails closed on a mismatch or a
missing artifact.

## 10. Observability

Prometheus names:

- `immune_detection_alarms_total{family,archetype_family,disposition}`
- `immune_detection_candidates_total{stage}`
- `immune_detection_scoring_seconds`
- `immune_detection_calibration_ece{family}`
- `immune_detection_evidence_gaps_total`
- `immune_detection_active_artifact_age_seconds{family,scope}`

Alarms, candidate rate, latency, calibration drift and evidence gaps are operational signals.
They never carry truth, payloads or operator identities.

## 11. Commands

```bash
make test-detection          # innate, features, baseline, detectors, calibration, registry
make test-detection-perf     # candidate/latency slice
make detect-eval             # demo calibration tournament + reports
make detect-eval-powered     # 30 injections per archetype
make detect-eval-shifted     # profile-B shifted seed
make verify-phase4           # full gate; Compose is verified separately

# with a WMS task-context file:
uv run python -m immune.eval detect --task-context configs/task-context.json
```

A detection run with `--database-url` persists the selected arm's alarms, cases and evidence
through `DetectionAlarmService`; `/v1/cases?run_id=...` and `/v1/cases/{id}/evidence` then show
the detection cases. Without `--database-url`, cases remain in the in-memory harness.

Reports land in `artifacts/reports/detection/<run_id>/`:
`manifest.json`, `metrics.json`, `calibration.json`, `tournament.json`, `alarms.parquet`,
`report.md`.

## 12. Test mapping

| Phase 4 test | Where |
|---|---|
| I-01…I-08 innate | `tests/unit/test_detection_innate.py` |
| F-01…F-05 features | `tests/unit/test_detection_features.py` |
| F-06…B-03 baseline | `tests/unit/test_detection_baseline.py` |
| D-01…D-08 detectors/rate | `tests/unit/test_detection_zoo.py` |
| C-01…C-07 calibration | `tests/unit/test_detection_calibration.py` |
| E-01…E-03, R-01…R-03 evidence/registry | `tests/unit/test_detection_registry.py` |
| DB-01…DB-04 | `tests/integration/db/test_phase4_detection.py` |
| O-01 API/UI | `tests/integration/api/test_detection_api.py` |
| T-01…T-06 tournament/holdout | `tests/integration/test_detection_evaluation.py` |
| A-04 case-level calibration/decision curve | `tests/unit/test_case_calibration.py` |
| A-01/A-02/A-05 unmatched/duplicate/FN diagnostics | `tests/unit/test_eval_diagnostics.py` |
| A-03 metric invariants | `tests/unit/test_eval_invariants.py` |
| B-01 duplicate-family suppression | `tests/unit/test_case_identity.py` |
| B-02 source-gap recall | `tests/unit/test_event_time_deadlines.py` |
| B-03 task-context parity | `tests/unit/test_wms_adapters.py` |
| P-01/P-02 performance | `tests/perf/test_phase4_detection_perf.py` |
| P-03 14-day budget | `tests/perf/test_improvement_perf_budget.py` |

## 13. Known limitations

- The simulator's expiry-drift injection now emits a corrected-expiry receipt/putaway pair
  and the recurring-shrink injection emits a count event. Both are observable event signals;
  the physical/observed truth remains in `sim_truth.injection.parameters` and
  `physical_balance_event`. The simulator does not add new event types.
- The substitution rule is degraded only when no `--task-context` file is supplied. The
  adapter is shipped; a production WMS source should populate it.
- Stage 2 families and the Stage 1 residual family do not earn their place on the demo or
  powered calibration slices; the tournament selects the innate arm and disables them. This
  is a published negative result, not a hidden failure.
- The demo is underpowered for per-archetype claims (one injection per archetype). The
  powered 30-per-archetype configuration has 240 injected episodes: it meets the
  per-archetype minimum but remains below the 300-episode overall interval target, so the
  primary precision interval is labelled exploratory.
- Feature vectors are referenced by content ID and persisted in reports; a dedicated
  `twin.feature_vector` table is not part of migrations `0014`/`0015`.
- Detection scores in Phase 4 are batch/evaluation scores over finalized windows; a
  production online scheduler must preserve the same window and candidate contract.
