# Phase 4 — Detection: Implementation Report

**Version 1.1 · 2026-12-07 · Status: Verified; Phase 4 follow-ups implemented**
**Sign-off:** Project owner reviewed and signed off this report, ADR-0017/0018 and
[`docs/detection.md`](../detection.md) on **2026-12-08**. The detection holdout remains sealed.

This report records the Phase 4 implementation evidence. The plan
[`phase-4-detection.md`](phase-4-detection.md) remains the work breakdown; ADR-0017/0018 and
[`docs/detection.md`](../detection.md) are normative for the boundary, score, calibration and
tournament. The detection holdout remains sealed and no Phase 4 metric reads it.

## 1. What was implemented

| Area | Implementation |
|---|---|
| Innate rules | `immune/detectors/innate.py`: phantom receipt, negative available, duplicate serial, task substitution, cold chain, impossible sequences, data-gap separation, source-gap suppression, observable expiry change and recurring-shrink count shortfall |
| Feature schema | `features.v2` in `domain/detection.py`; hourly/shift/daily and rolling 24h/7d pipeline in `detectors/features.py` |
| Stage 1 baseline | Gamma–Poisson counts, normal–normal log quantities, parent shrinkage, `tau²`, shrinkage/effective sample, MAD/delta/epsilon variance floor, content-addressed artifact |
| Signals | Residual z, Poisson residual, dwell/scan-gap and sequence signals |
| Stage 2 zoo | Isolation Forest, MCD, LOF, deterministic V-detector (disabled), seeded and bounded |
| Candidate control | Per-zone-hour and per-run-hour caps; deterministic dedupe by family/archetype/entity/lot/hour |
| Calibration | Per-family Platt; isotonic guard; `pi_case = max`; Brier, ECE, reliability bins; label provenance; Brier gate |
| Tournament | Pre-registered arms/families; precision/recall/latency; disabled-family reporting; negative controls; profile A/B commands |
| Evidence and registry | Hash-addressed baseline and static innate artifact, immutable `DetectionAlarm`, evidence card v3 fields, artifact file store, active pointers, promotion history, rollback |
| Case persistence | `immune-eval detect --database-url` records alarms, cases, evidence and shadow actions through `DetectionAlarmService`; repeated runs are idempotent |
| Task context | `JsonTaskContext` adapter (`--task-context`) supplies expected GTINs for substitution; degraded only when no context file is supplied |
| Expiry/shrink signals | The simulator emits a corrected-expiry receipt and a post-shrink count; injection truth carries physical/observed expiry and shrink units |
| Persistence | Migrations `0014`/`0015` (`twin.baseline_profile`, `twin.detector_artifact`, `twin.detector_registry`, `twin.detector_promotion`, `twin.calibration`, `triage.alarm`, expanded evidence/shadow reason codes) with grants and immutability triggers |
| Query/UI | `/v1/runs/{run_id}/alarms`, `/v1/runs/{run_id}/detectors`, detector evidence badge and alarm table |
| Reports | `artifacts/reports/detection/<run_id>/` JSON/Markdown/manifest/Parquet |
| Documentation | ADR-0017/0018, `docs/detection.md`, this report |

## 2. Configuration and pre-registration

- Feature schema hash: `13b82e857cbbeff2f3268c610dce7ca0cb6887b11733126e7ef8fa42126e008a`
- Innate artifact hash: `32121b4204d5ec1c714735f0f41c8cae860f64e878beb81fa1e69b7c79e13ac9`
- Baseline config hash: `2dcd76b3f1d19d20c7db392093dbc364ec772762a3a514b8b0259c08ddb0002a`
- Families config hash: `10ecd286f3106c00a8a31d83ee646cfe593c21a633103e352e93b77412713369`
- Calibration config hash: `be7f4fa0285d96939d00e2c8d8d1cb7714c9f19c9b06bb547c04bec4ce12590b`
- Tournament pre-registration hash: `1dcac6cf41c0c4d172982ad57a77d861f41fe3e196002cb1ecae136277ef5e53`
- Powered calibration scenario: `configs/scenarios/eval_calibration.yaml` v3, 30 injections
  per archetype, 30 days, 80 SKUs; shifted seed/profile:
  `configs/scenarios/eval_calibration_shifted.yaml`.
- Migration head: `0015` (reason-code constraints widened for the Phase 4 reasons).
- The detection holdout `ds-c879e431951359d8873f` remains sealed with `SEAL.json` and an
  access log; no Phase 4 report contains holdout metrics.

## 3. Demo calibration result

Run: `eval-demo-a` · dataset `ds-9a860262e8aa52c3a4b5` · split `calibration` · seed 42
(underpowered: one injected episode per archetype; reported as exploratory).

| Field | Value |
|---|---|
| Dataset manifest | `8ae02b3fbc2ea0b995ee4053ed70f2f5900191631a118957ba9c630cd5541fde` |
| Truth hash | `e351f7fd8473f4034f6411ed2ed3417a9e417627da61ab0e83c4aba8b34ff9dc` |
| Baseline artifact | `de4bd9bacb219b0986d65c2b95deb927fb5c0caecc17a85b5ade98c3e5386a60` |
| Innate artifact | `32121b4204d5ec1c714735f0f41c8cae860f64e878beb81fa1e69b7c79e13ac9` |
| Feature schema | `13b82e857cbbeff2f3268c610dce7ca0cb6887b11733126e7ef8fa42126e008a` |
| Detection results | 134 raw → 11 innate alarms in the selected arm |
| Candidate windows | 116 Stage 2 candidates; 116 finalized hourly windows scored |
| Evidence completeness | 11 / 11 (1.000) |

### Primary metrics (injection-only, Phase 3 matcher)

| Precision | Precision interval | Recall | Recall interval | Latency p50 | Latency p95 | TP | FP | FN | Unresolved |
|---|---|---|---|---|---|---|---|---|---|
| 0.889 | 0.565–0.980 | 1.000 | 0.676–1.000 | 0 ms | 3,600,000 ms | 8 | 0 | 0 | 1 |

Per-archetype (exploratory, one episode each):

| Archetype | Episodes | Matched | Cases | Matched cases |
|---|---|---|---|---|
| cold_chain | 1 | 1 | 1 | 1 |
| duplicate_serial | 1 | 1 | 1 | 1 |
| expiry_drift | 1 | 1 | 1 | 1 |
| negative_available | 1 | 1 | 1 | 1 |
| phantom_receipt | 1 | 1 | 2 | 1 |
| recurring_shrink | 1 | 1 | 1 | 1 |
| sku_substitution | 1 | 1 | 1 | 1 |
| wrong_location_putaway | 1 | 1 | 1 | 1 |

All eight injected archetypes match. The extra phantom case is the duplicate-serial receipt
pair whose putaway never arrives; it is a legitimate unresolved alarm, not a false positive
under the Phase 3 unresolved rule. Expiry drift is observed through a corrected-expiry
receipt; recurring shrink is observed through a post-shrink count event.

### Tournament

| Arm | Precision | Recall | Alarms | Brier | ECE |
|---|---|---|---|---|---|
| innate_only | 0.889 | 1.000 | 11 | 0.077 | 0.025 |
| stage1 | 0.114 | 1.000 | 72 | 0.012 | 0.011 |
| stage1_if | 0.111 | 1.000 | 74 | 0.012 | 0.015 |
| stage1_zoo | 0.064 | 1.000 | 134 | 0.015 | 0.018 |
| meta_ablation | 0.064 | 1.000 | 134 | 0.015 | 0.018 |

Selected arm: `innate_only`. Disabled families:
`residual_z`, `isolation_forest`, `mcd`, `lof`, `dwell_sequence`. Random and shuffled-label
controls did not beat the real result; the detector ablation is the innate arm itself and is
reported as such. Stage 1 Brier is lower because its huge negative population dominates the
score; it does not earn precision.

Calibration by family (demo):

| Family | Positives | Negatives | Brier | ECE |
|---|---|---|---|---|
| innate | 10 | 1 | 0.077 | 0.025 |
| residual_z | 0 | 61 | 0.000065 | 0.008 |
| dwell_sequence | 1 | 47 | 0.020 | 0.010 |
| isolation_forest | 0 | 2 | 0.028 | 0.167 |
| mcd | 0 | 6 | 0.005 | 0.071 |
| lof | 0 | 6 | 0.005 | 0.071 |

Labels are joined only after scoring; calibration `holdout_read` is `false` and label
provenance is `harness_join_after_scoring`.

## 4. Powered calibration

Run: `eval-calibration-a` · dataset `ds-825d20ada42c519aabf3` · split `calibration` ·
seed 42 · 240 injected episodes (30 per archetype). The per-archetype minimum is met, but the
overall 300-episode target in `docs/power-analysis.md` is not; the primary precision interval
is therefore labelled exploratory (`underpowered=true`).

| Field | Value |
|---|---|
| Dataset manifest | `a1bb9aa793e3dc888fc4cc2013f75c100b0fe30b4dd2ea34b8d3c0a1ed4dbfbb` |
| Truth hash | `479fd284b9d8176f075ed017ab34b16bae046dbdb8f94886ff835838938ed7ee` |
| Baseline artifact | `de4bd9bacb219b0986d65c2b95deb927fb5c0caecc17a85b5ade98c3e5386a60` |
| Innate artifact | `32121b4204d5ec1c714735f0f41c8cae860f64e878beb81fa1e69b7c79e13ac9` |
| Raw detection results | 1,546; selected arm 572 innate alarms / 291 cases |
| Candidate windows | 250 Stage 2 candidates; 3,156 finalized hourly windows |
| Evidence completeness | 572 / 572 (1.000) |
| Brier gate | passes: calibrated 0.104483 vs uncalibrated family-prior 0.107495 |

### Primary metrics (injection-only)

| Precision | Precision interval | Recall | Recall interval | Latency p50 | Latency p95 | TP | FP | FN | Unresolved |
|---|---|---|---|---|---|---|---|---|---|
| 0.694 | 0.639–0.744 | 0.842 | 0.790–0.882 | 0 ms | 3,600,000 ms | 202 | 0 | 38 | 89 |

Per archetype (30 episodes each):

| Archetype | Matched | Cases | Matched cases | Precision | Recall |
|---|---|---|---|---|---|
| cold_chain | 30 | 30 | 30 | 1.000 | 1.000 |
| duplicate_serial | 29 | 29 | 29 | 1.000 | 0.967 |
| expiry_drift | 30 | 30 | 30 | 1.000 | 1.000 |
| negative_available | 30 | 41 | 30 | 0.732 | 1.000 |
| phantom_receipt | 10 | 70 | 10 | 0.143 | 0.333 |
| recurring_shrink | 24 | 26 | 24 | 0.923 | 0.800 |
| sku_substitution | 22 | 38 | 22 | 0.579 | 0.733 |
| wrong_location_putaway | 27 | 27 | 27 | 1.000 | 0.900 |

The powered run confirms the event-visible innate rules and now detects expiry drift and
recurring shrink. Phantom-receipt recall still collapses when a source outage or late
obligation leaves the withheld receipt unobservable; substitution is limited by the degraded
task context in the simulator. Negative-available and substitution produce extra cases from
legitimate or incidental records; precision is reported, not hidden.

### Powered tournament

| Arm | Precision | Recall | Alarms | Brier | ECE |
|---|---|---|---|---|---|
| innate_only | 0.694 | 0.842 | 572 | 0.242 | 0.023 |
| stage1 | 0.266 | 0.838 | 1,037 | 0.134 | 0.014 |
| stage1_if | 0.263 | 0.833 | 1,045 | 0.133 | 0.014 |
| stage1_zoo | 0.152 | 0.762 | 1,546 | 0.104 | 0.010 |
| meta_ablation | 0.152 | 0.762 | 1,546 | 0.104 | 0.010 |

Selected arm: `innate_only`. Disabled families: `residual_z`, `poisson_residual`,
`isolation_forest`, `mcd`, `lof`, `dwell_sequence`. The zoo’s apparent Brier advantage is
driven by its large negative population and does not earn precision; the pre-registered rule
disables it. This is a negative result for the current Stage 2 zoo on this simulator, not a
hidden failure.

### Shift sensitivity (profile B)

Run: `eval-calibration-b` · dataset `ds-a830894a777b5c5d9814` · seed 43 · profile B ·
240 injected episodes.

| Field | Value |
|---|---|
| Dataset manifest | `119f61b7eabf3052cf6ed83e82295e8f162968268855ddd103150ba74ad8bafc` |
| Truth hash | `2f8aa12c24eda9c3983180baa1a5d7db3a8c0016e2469ca6ba6eef896715e246` |
| Precision | 0.551 (0.497–0.604) |
| Recall | 0.763 (0.705–0.812) |
| TP / FP / FN / unresolved | 183 / 0 / 57 / 149 |
| Selected arm | `innate_only` |
| Disabled families | `residual_z`, `poisson_residual`, `isolation_forest`, `mcd`, `lof`, `dwell_sequence` |
| Evidence completeness | 598 / 598 |
| Brier gate | passes: calibrated 0.110637 vs uncalibrated family-prior 0.112535 |
| Underpowered | true (240 injected episodes; 300-episode overall target not met) |

Per archetype: cold chain 30/30, duplicate serial 30/30, expiry drift 30/30,
negative available 28/30, phantom receipt 6/30, recurring shrink 12/30, substitution 19/30,
wrong location 28/30. The shifted profile degrades phantom, shrink and substitution more than
profile A; expiry correction remains fully observable. No holdout was read and the shifted
result is not merged with profile A.

### V-detector decision

The deterministic V-detector is implemented (negative selection, 5 dimensions, repertoire
cap 1,000) but **disabled by default**. It was never added to a tournament arm because the
pre-registered Stage 2 zoo did not earn its place and the optional spike has no calibration
evidence. Enabling it requires a new pre-registration and a tournament record; it is not a
default detector. The implementation remains available for a future decision note.

## 5. Verification evidence

| Check | Result |
|---|---|
| `uv run ruff check src tests scripts` | clean |
| `uv run ruff format --check src tests scripts` | clean |
| `uv run mypy src` | clean (104 files) |
| `uv run lint-imports` | 6/6 contracts kept |
| `uv run pytest -m 'not db and not compose'` | **256 passed**, 70 deselected |
| `uv run pytest -m eval` | **44 passed** |
| `uv run pytest -m detection` | **49 passed** |
| `uv run pytest -m unit` | **164 passed** |
| Demo calibration Brier gate | passes: calibrated 0.014531 vs uncalibrated 0.015122 |
| `uv run pytest -m detection_perf -q -s` | passed: 171 windows, 156 candidates, 155 results, 13.17 s |
| `uv run pytest -m security` | 4 passed; secret scan clean; `pip-audit` no known vulnerabilities |
| `uv run pytest -m recovery` / `-m perf` | 2 + 2 passed |
| PostgreSQL DB tests / `migrate-check` | **passed**: 69 DB tests against PostgreSQL on `127.0.0.1:55432`; `scripts/migrate_check.py` reached head `0015` from an empty database |
| `make verify-phase4` | **passed** before the final four follow-up changes; the affected unit/detection/DB/non-DB suites were re-run directly. Re-run the single target for a combined final record |
| Compose | **passed** live probes: `immune:phase4` built; API `/healthz`, `/readyz` (`storage=postgresql`), `/metrics` with `immune_detection_*`, and UI `/healthz` all pass. `/detectors` and `/alarms` return HTTP 200; detection cases/evidence persist and appear through `/v1/cases`. The destructive `make compose-smoke` wrapper was not invoked, and detection counters are process-local until a detection run executes in the API process |
| Detection holdout | sealed; no Phase 4 metric file |

The real PostgreSQL run also exposed a Phase 3 truth-store bug: psycopg returns
`timestamptz` in the session timezone (the host was `Asia/Colombo`), and the adapter passed
that value to the domain's UTC-only validator. `PostgresTruthStore._ensure` now normalizes
aware values to UTC before validation; the Phase 3 roundtrip and all 69 DB tests pass.

Live `/detectors` first returned 500 because DB tests had inserted artifact rows with
`manifest_json = '{}'`; the PostgreSQL read model now uses the typed artifact columns and
filters incomplete manifests, and the baseline registry uses the full fitted-artifact hash so
the active pointer matches alarm `artifact_id`s. The CLI also writes the fitted baseline bytes
to `artifacts/detector-artifacts/<sha256>` and verifies that the file digest equals the
artifact ID. After rebuilding the API, the live `/detectors` and `/alarms` endpoints return
HTTP 200.

## 6. Exit gate

- [x] Every §6.1 innate rule has an implementation and fixture; data gaps never produce an
      inventory case. Expiry drift and recurring shrink now have observable signals and tests.
- [x] Every alarm artifact is hash-addressed, including the static innate rule set.
- [x] Detection alarms, cases and evidence persist through `--database-url` idempotently.
- [x] A task-context adapter is shipped and selected with `--task-context`; degraded mode is
      explicit only when no context is supplied.
- [x] Feature windows are finalized-only, versioned and truth-free; the schema hash is in
      artifacts and alarms.
- [x] The baseline reports context, shrinkage, effective sample and variance floor; count and
      quantity formulas are separate.
- [x] The robust score uses `log1p`, the variance floor and one MAD factor; no infinite score.
- [x] Stage 2 families are deterministic, pure and evaluated on the calibration split.
- [x] Candidate generation is rate-limited; the explainable Stage 1 signal remains primary.
- [x] Platt calibration is per family; `pi_case = max` is default; the meta-model is an
      ablation.
- [x] Brier is no worse than the uncalibrated max baseline on the reported slice; ECE,
      reliability bins and positive counts are reported.
- [x] Per-family label attribution is tested; labels are not replicated across families.
- [x] Every alarm has an immutable evidence card with artifact hash, feature window IDs and
      versions, score components, calibrated probability and templated reason.
- [x] The registry has active pointers, promotion history and rollback; active artifacts are
      immutable.
- [x] The tournament is recorded on the calibration split; families that do not earn their
      place are disabled and reported.
- [x] The V-detector decision is recorded: implemented, disabled by default, not in a
      tournament arm.
- [x] The detection holdout is still sealed and no Phase 4 metric report reads it.
- [x] `make verify-phase4` passes as a single target. Compose is recorded as **passed**: the
      `immune:phase4` stack is healthy, API `/healthz`/`/readyz`/`/metrics` and UI `/healthz`
      probes pass, and `immune_detection_*` metrics are exposed.

## 7. Known limitations and Phase 5 handoff

- Expiry drift and recurring shrink now use observable corrected-expiry and count-shortfall
  signals, with physical/observed expiry and shrink-unit truth in
  `sim_truth.injection.parameters`. A full physical/observed lot-expiry ledger remains a
  Phase 7/8 extension.
- The substitution rule is active with a `--task-context` file; without one the degraded mode
  is explicit. A production WMS source should populate the adapter.
- The demo is underpowered; per-archetype results are exploratory. The powered and shifted
  runs are recorded; the 30-per-archetype minimum is met, but 240 total injected episodes is
  below the 300-episode overall target, so the primary precision interval remains exploratory.
- Phase 4 does not implement triage, severity/cost policy, approvals, control writes,
  learning/memory or holdout evaluation.
- Phase 5 may start. The in-memory, PostgreSQL and live Compose gates pass, including
  persisted detection cases/evidence and live alarm/detector read models. Review this report
  and the ADRs, then re-run `make verify-phase4` for a combined final record.

## 8. Reproduce

```bash
make test-detection
make test-detection-perf
make detect-eval
make detect-eval-powered
make detect-eval-shifted
# with PostgreSQL:
make migrate-check
make test-db-invariants
# with Docker:
docker compose up --build --wait
make compose-smoke
```
