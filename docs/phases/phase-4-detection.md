# Phase 4 — Detection: Implementation Plan

**Version 1.0** · **2026-12-06**

| Field | Value |
|---|---|
| Status | Implemented — Phase 4 report in `docs/phases/phase-4-report.md` |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1, §6 (Detection), §5.4–5.6 |
| Phase | 4 — Detection |
| Entry state | Phase 3 complete: `docs/phases/phase-3-report.md`; migrations head `0013`; detection holdout sealed |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 4 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 4 is where measurement becomes detection. Phase 3 deliberately measured a mostly
> empty detector: injection-only recall was 0.125 because only phantom receipts had a rule.
> Phase 4 adds the innate rules, the explainable Stage 1 residual baseline, the Stage 2
> tournament, calibration and immutable evidence. It does **not** add triage, approvals,
> control, learning or holdout tuning.

## 1. Objective

Produce calibrated, explainable alarms that earn their place on the calibration split:

- Every architecture §6.1 innate rule is implemented and provisional.
- Stage 1 produces hierarchical empirical-Bayes residuals, a robust score, shrinkage and
  effective sample size, and a readable explanation.
- Stage 2 families are evaluated against the same Phase 3 truth episodes and matcher.
- Calibration reports Brier score, ECE and reliability bins with per-family label attribution.
- Every alarm carries an immutable evidence card with artifact hash, feature window IDs and
  versions, score components, calibrated probability and templated reason.
- The detection holdout remains sealed; Phase 4 reports **no** holdout detection metrics.
- Families that do not earn their place are disabled by default and reported as findings.

Phase 4 does **not** optimize the detector against the holdout, build triage or control, add
learning or memory, or change the frozen v1 event contract.

## 2. Entry conditions and Phase 3 carry-over

Phase 4 starts only when the Phase 3 exit gate is signed in
`docs/phases/phase-3-report.md` and the detection holdout is sealed. The following Phase 3
follow-ups are inputs, not optional context:

| Phase 3 state | Phase 4 treatment |
|---|---|
| SimPy simulator, `sim_truth`, truth episodes | Labels are joined **only in the evaluation harness after scoring**; detectors never import `sim_truth` or receive truth fields |
| Phase 3 matcher and metrics | Tournament scoring uses the same case-level precision/recall/latency and Wilson/bootstrap intervals |
| Calibration split and sealed detection holdout | Phase 4 fits and selects on calibration only; holdout remains sealed and unreported |
| `feature_window` hourly aggregates, finalized-only and versioned | Extend to the Phase 4 feature schema; never score a provisional window |
| `EvidenceCard` immutable factory and case service | Add detector fields without changing existing Phase 2/3 golden hashes; every alarm gets a card |
| Source watermarks, source health and `DATA_GAP` | Innate data-gap alarm is separate from inventory alarms; a dead source suppresses inventory alarms |
| Frozen event contract v1 | No event schema change; task/order context uses an adapter/port and a documented degraded mode |
| PostgreSQL runtime store and grants | Add migration `0014`; engine roles still have no `sim_truth` grant |
| Phase 3 performance finding | Full reference workload projected ~27 min; Phase 4 scoring must be batch/candidate-window based and record its overhead |
| Phase 3 holdout artifact `ds-c879e431951359d8873f` | No Phase 4 metric file may be produced from it |

### 2.1 Calibration data gap

The Phase 3 demo has 8 injected episodes and the calibration scenario is configured for 16;
the pre-registration requires **30 injected episodes per archetype** before a per-archetype
claim. Phase 4 must generate the powered calibration dataset before the tournament:

- `configs/scenarios/eval_calibration.yaml` increased to 30 injections per archetype, with
  multiple seeds and enough days to reach the effective sample size in
  `docs/power-analysis.md`.
- The self split remains injection-free and is used for baseline fitting and negative controls.
- The detection holdout is **not** regenerated for tuning; it stays as sealed in Phase 3.
- If the powered set cannot be generated in the Phase 4 environment, the tournament is
  reported as underpowered and no per-archetype gate is claimed.

## 3. Scope

### 3.1 In scope

- All §6.1 innate rules, provisional alarms and data-gap separation.
- A versioned feature schema and feature pipeline over finalized windows: counts,
  quantities, allocations, dwell time, scan gaps, transitions, zone/graph, missingness,
  confidence and calendar features.
- Hierarchical empirical-Bayes baselines: Gamma–Poisson counts and normal–normal log
  quantities, parent shrinkage, method-of-moments or fixed `τ²`, robust score with variance
  floor, calendar EWMA profiles.
- Additional signals: Poisson/NB residuals, dwell/scan-gap, sequence transitions, zone/graph
  deviation, missingness and confidence.
- A Stage 2 detector zoo: robust residual z, Poisson/NB residual, Isolation Forest, MCD, LOF,
  dwell/sequence models, and an optional V-detector spike.
- Candidate generation and a deterministic alert-rate limit.
- Per-family Platt/logistic calibration, `π_case = max(π_i)`, a logistic meta-model ablation,
  Brier/ECE/reliability reporting and per-family label attribution.
- A tournament harness on the calibration split, pre-registered multiplicity, family
  disablement and negative results.
- Immutable detector artifacts, active pointers and rollback.
- An immutable alarm/evidence record and a Query read model for alarms and detector status.
- Migration `0014`, grants, contracts, tests, reports and runbook updates.

### 3.2 Out of scope

- Triage plans, severity/cost policy, capacity budgets and approvals (Phase 5).
- Control writer, WMS writes, shadow/assisted actions beyond the existing shadow records
  (Phase 5).
- Learning, fitness, signature memory, cloning, promotion by outcome and random audits
  (Phase 6).
- Holdout evaluation, distribution-shift campaigns, full 50–100× stress, archive restore and
  DLQ replay drills (Phase 7).
- The Streamlit product UI, pilot packaging, OIDC, TLS, secret manager, backup/PITR and
  external audit anchoring (Phase 8).
- Online learning or automatic artifact promotion. Phase 4 registers static, calibrated
  artifacts; it does not mutate an active artifact.
- Tuning on the detection holdout or reading `sim_truth` from detector code.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event timestamps; one configured local timezone for calendar
  features.
- The event contract is frozen. No new event fields. Task context is an adapter/port, not an
  event payload.
- Detectors are pure: `score(features, artifact) -> DetectorResult`. They import only
  `immune.domain`; feature aggregates live in the twin, not in detector objects.
- The evaluation harness is the only component that joins detector outputs to truth labels.
  That join happens after scoring and is never available to the online path.
- No truth, injection metadata or holdout labels enter a feature window, detector input or
  evidence card.
- All hashed records avoid floats. Feature windows store integers or decimal strings; scores
  are quantized before thresholds and evidence.
- The evaluation runner remains in-process with in-memory adapters by default; PostgreSQL is
  used for parity, registry and grant tests.
- A Phase 4 evaluation run must fit the architecture's 10-minute target for the reference
  workload, or record a measured finding. Candidate-window scoring and batched processing are
  required.
- The simulation remains a model; Phase 4 reports calibration and sensitivity, not external
  validity.

### 3.4 Tooling and dependencies

Add to `pyproject.toml` and `uv.lock` with the normal lock update:

| Dependency | Use |
|---|---|
| `scikit-learn` | Isolation Forest, MCD, LOF, Platt/logistic calibration and reliability helpers |
| `scipy` | Distribution functions and statistical tests used by baseline/calibration validation |
| `polars` | Batched feature scoring and report aggregation over Parquet datasets |
| existing `numpy`, `duckdb`, `simpy` | Bootstrap, Parquet, simulator and query scaffold |

No new runtime service is required. Artifacts are content-addressed files plus DB metadata;
no executable/pickle artifact is loaded on the default path (see §15).

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D4.1** | All innate rules and data-gap separation | Innate fixtures; per-rule tests; no-inventory-alarm-from-gap test |
| **D4.2** | Versioned feature schema and finalized feature pipeline | Feature schema hash; window tests; leakage test; parity test |
| **D4.3** | Hierarchical empirical-Bayes baseline | Shrinkage/effective-sample fixtures; Gamma–Poisson and normal–normal tests; baseline artifact |
| **D4.4** | Additional signal families | Residual, dwell, transition, graph, missingness and confidence fixtures |
| **D4.5** | Stage 2 detector zoo and candidate-rate limit | Per-family detector tests; candidate budget tests; deterministic scoring |
| **D4.6** | Calibration with per-family attribution | Platt/logistic fixture; Brier/ECE; reliability bins; provenance report |
| **D4.7** | Tournament harness on the calibration split | Tournament JSON/Markdown; disabled-family list; multiplicity record |
| **D4.8** | Immutable alarm and evidence card factory | Schema/golden tests; evidence-completeness test; hash compatibility |
| **D4.9** | Artifact registry and rollback | Registry/grant tests; active pointer; promotion history; rollback test |
| **D4.10** | Migration `0014` and Query/UI read model | DB tests; role-grant tests; `/v1/runs/{id}/alarms`; UI badge |
| **D4.11** | V-detector decision record | ADR or decision note; enabled/disabled and evidence |
| **D4.12** | ADRs, `docs/detection.md`, Phase 4 report | Linked from README/progress; signed Phase 5 handoff |

### Phase 4 exit gate

- [ ] Every §6.1 innate rule has an implementation and a fixture; data gaps never produce an
      inventory case.
- [ ] Feature windows are finalized-only, versioned and truth-free; the feature schema hash is
      recorded in every artifact and alarm.
- [ ] The baseline reports context, shrinkage weight, effective sample size and variance floor;
      Gamma–Poisson and normal–normal use separate formulas.
- [ ] The robust score uses `log1p`, the variance floor and the documented `MAD` factor, with
      no double `0.6745`.
- [ ] Every Stage 2 family is deterministic, pure and evaluated on the calibration split.
- [ ] Candidate generation is rate-limited; the default configuration keeps the explainable
      Stage 1 signal primary.
- [ ] Platt/logistic calibration is per family; `π_case = max(π_i)` is the default; the logistic
      meta-model is an ablation.
- [ ] Brier is no worse than the uncalibrated max baseline; ECE, reliability bins and positive
      counts are reported.
- [ ] Per-family label attribution is tested; a case label is never replicated to every
      contributing family.
- [ ] Every alarm has an immutable evidence card with artifact hash, feature window IDs and
      versions, score components, calibrated probability and a templated reason.
- [ ] The artifact registry has active pointers, promotion history and rollback; an active
      artifact is never mutated.
- [ ] The tournament is recorded on the calibration split; families that do not earn their
      place are disabled and reported.
- [ ] The detection holdout is still sealed and no Phase 4 metric report reads it.
- [ ] `make verify-phase4` passes, with Compose recorded as passed or explicitly not run.

The gate is met by evidence in `docs/phases/phase-4-report.md`, not by this plan.

## 5. Work breakdown

**Suggested ownership**

| Workstream | Lead role | Supporting roles |
|---|---|---|
| Innate rules and evidence | Detection and ML | Contracts/domain; twin |
| Features and baseline | Detection and ML | Platform and twin |
| Detector zoo and candidate rate | Detection and ML | Evaluation and statistics |
| Calibration and tournament | Evaluation and statistics | Detection and ML |
| Registry, migration and Query | Platform and twin | Contracts/domain; security |
| Docs, ADRs and gate evidence | Contracts/domain | All |

### 5.1 Innate rules (INN)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **INN1** | Negative available | Alarm when `on_hand − allocated < 0`; family `negative_available`; provisional and immediate | Allocate/pick fixtures; source-health suppression; no control action |
| **INN2** | Duplicate lot/serial | Alarm on duplicate `(run_id, serial)` or lot receipt; database uniqueness remains the enforcement | Duplicate-serial fixture; unique-serial no alarm; DB constraint test |
| **INN3** | Scanned GTIN ≠ task GTIN | Task-reference port/context adapter; alarm when scanned GTIN differs; degraded mode documented when no task context | Task-context fixture; degraded no-context test; no event schema change |
| **INN4** | Cold-chain threshold and rate | Fix the temperature comparison direction; alarm on threshold breach and abnormal rate; cold chain fires immediately, independent of watermark | Cold/ambient/rate fixtures; boundary tests; no false alarm on normal temperature |
| **INN5** | Impossible sequences | Pick before putaway, move to unknown location, allocation without stock, receipt/pick contradictions | Sequence fixtures; source-gap suppression |
| **INN6** | `DATA_GAP` separation | Data-quality alarm to operations; no inventory case; source excluded from watermarks; inventory alarms from that source suppressed | Gap fixture; case-count test; source-health test |
| **INN7** | Control event without approval | Verify the existing gateway/database rejection path; record a monitor/test rather than an alarm | DB/gateway rejection test; no accepted control event without approval |
| **INN8** | Alarm model and evidence | One `Alarm` model and immutable evidence factory; deterministic alarm IDs; no free text | Alarm fixture; evidence completeness; duplicate alarm suppression |

Innate rules remain provisional. They may open a provisional-basis case, but they never
trigger a control action. A correction after a control action is Phase 5 reconciliation, not
an automatic reversal.

### 5.2 Features (FEAT)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **FEAT1** | Feature schema v2 | `domain/features.py` or `domain/twin_v3.py` feature definitions, names, types, version and hash | Schema fixture; no floats in hashed state; schema hash in artifact/alarm |
| **FEAT2** | Window types | Hourly, shift (8 h), daily, rolling 24 h/7 d; entity keys GTIN-location, GTIN-zone, zone, family-zone, global | Window boundary tests; finalized-only test |
| **FEAT3** | Quantity/count features | `qty_in`, `qty_out`, `allocation_qty`, count by event type, observed/expected events, overdue obligations | Feature fixture; correction rebuild retains old versions |
| **FEAT4** | Dwell and scan-gap features | Receipt→putaway, move→pick, scan gaps, time since last scan, dwell quantiles in decimal units | Dwell fixtures; zero-event handling |
| **FEAT5** | Transition and graph features | Learned event-type transitions, zone transitions, graph degree and co-occurrence | Transition fixture; unknown edge handling |
| **FEAT6** | Missingness and confidence | Observed/expected ratio, overdue obligations, source health, belief confidence components | Missingness fixture; no inventory alarm from data gap |
| **FEAT7** | Calendar features | Shift × day-type EWMA profile, hour covariate; no 168-cell thin grid; versioned daily | Profile version test; weekday/weekend/holiday fixture |
| **FEAT8** | Candidate window generation | Fixed-cadence and candidate-window inputs for Stage 2; deterministic ordering and rate cap | Candidate budget test; no duplicate windows |
| **FEAT9** | Batch scoring interface | Pure feature vector/result path; no DB inside detectors; cache by window identity | Same vector gives same score; feature window IDs preserved |

### 5.3 Stage 1 baseline (BASE)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **BASE1** | Context hierarchy | SKU-location → SKU → family×zone → family → zone → global; parent-before-child fitting | Hierarchy fixture; no hard sample-count switching |
| **BASE2** | Gamma–Poisson counts | Conjugate parent prior; count mean and variance floor inputs | Poisson fixture; zero-count handling; no log/count mixing |
| **BASE3** | Normal–normal log quantities | Fit on `log1p(q)`; parent shrinkage; bias correction only when a log-normal back-transform is used | Log-quantity fixture; back-transform metadata |
| **BASE4** | Shrinkage and `τ²` | Method-of-moments or fixed `τ²`; shrinkage weight and effective sample recorded | Shrinkage fixture; effective sample numeric test |
| **BASE5** | Robust score | `r = log(1+q) − μ̂_log`, `σ_floor` with MAD, delta-method and epsilon; `z = r/σ_floor` | Variance-floor fixture; zero-MAD sparse cell; no infinite score |
| **BASE6** | Calendar EWMA | Shift × day-type profile with ABC-dependent half-life; refit daily at checkpoint; profile version | Half-life fixture; refit versioning; no 168-cell grid |
| **BASE7** | Baseline fitting and artifact | Fit on self split; evaluate on calibration; content-addressed artifact with training manifest | Same seed/manifest -> same artifact hash; no truth in artifact |
| **BASE8** | Model-health signal | Baseline error/age/drift reported as health, not inventory alarm | Health fixture; no case from degradation |

### 5.4 Additional signals (SIG)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **SIG1** | Poisson/NB count residuals | Residual family per event type and context | Known-count fixture; overdispersion fixture |
| **SIG2** | Dwell-time models | Robust dwell distributions and scan-gap scores | Dwell fixture; no alarm on legitimate slow putaway |
| **SIG3** | Sequence-transition models | Learned receipt→putaway→move→pick→count transitions; impossible/rare sequence score | Transition fixture; legitimate bulk move no alarm |
| **SIG4** | Zone/graph deviation | Zone transition and SKU-location graph deviation | Wrong-location fixture; zone-compatible case |
| **SIG5** | Missingness/confidence | Signal from observed/expected, overdue obligations, source health and confidence | Data-gap fixture; no inventory alarm |
| **SIG6** | Signal metadata | Each signal records family, feature names, window IDs and version | Evidence completeness test |

### 5.5 Stage 2 detector zoo (DET)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **DET1** | Detector protocol | `Detector` and `DetectorResult` in `domain/`; pure scoring; detectors import only domain | Import-linter; result schema check |
| **DET2** | Robust residual z | Explainable Stage 1 primary family | Fixture; deterministic score |
| **DET3** | Poisson/NB residual family | Count residual family | Fixture; deterministic score |
| **DET4** | Isolation Forest | Per-event-type residualized features; seeded, bounded trees | Same seed -> same score; candidate cap |
| **DET5** | MCD and LOF | Robust covariance and local outlier; minimum support; seeded | Fixture; small-N behavior; deterministic |
| **DET6** | Dwell/sequence models | Dwell and transition scores as detector families | Fixture; no legitimate-pattern alarm |
| **DET7** | V-detector spike (optional) | Deterministic negative selection, 4–6 dimensions, hard repertoire cap; disabled by default | Decision record; enabled only if tournament earns it |
| **DET8** | Candidate generation/rate limit | Only candidate windows or fixed cadence; per-zone/event-type cap; alert budget | Budget test; no unbounded per-event Stage 2 |
| **DET9** | Threshold policy | Per-family thresholds from calibration; versioned configuration; no holdout tuning | Threshold fixture; frozen config hash |
| **DET10** | Detector validation | Finite score, `π ∈ [0,1]`, feature IDs present, no truth fields | Validation tests; malformed result rejected |
| **DET11** | Detector registry hooks | Active artifact lookup per family/scope; deterministic load | Registry test; missing artifact fails closed |

### 5.6 Calibration (CAL)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **CAL1** | Per-family label attribution | Solo-family cases, audit samples or leave-one-out; label provenance recorded | Attribution fixture; no label replication |
| **CAL2** | Platt/logistic calibration | Per-family calibrator; isotonic only with ≥200 positives | Calibration fixture; positive-count guard |
| **CAL3** | Case probability | `π_case = max(π_i)` default; logistic meta-model ablation; corroboration raises severity only | Max fixture; meta-model comparison; no independence claim |
| **CAL4** | Calibration report | Brier, ECE, reliability bins, bin counts, positives | Report schema; known fixture |
| **CAL5** | Baseline calibration gate | Brier no worse than uncalibrated max; ECE reported, not gated | Gate fixture; underpowered warning |
| **CAL6** | Freeze and provenance | Calibrators fit on calibration only; heldout labels never read; provenance in report | Holdout seal test; manifest hash |
| **CAL7** | Belief-confidence reliability | Measure `belief_confidence` reliability on calibration; document it is not a posterior | Reliability fixture; UI label separation |

### 5.7 Tournament (TOUR)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **TOUR1** | Arms and ablations | Innate only → + Stage 1 → + IF → + MCD/LOF → + V → + meta; deterministic order | Arm manifest; same inputs -> same arm result |
| **TOUR2** | Calibration-split scoring | Phase 3 matcher/metrics on alarms/cases per arm and per archetype group | Known fixture; precision/recall/latency report |
| **TOUR3** | Pre-registered multiplicity | Selection rule, confidence and multiplicity recorded before tournament | Pre-registration hash; no post-hoc family |
| **TOUR4** | Family disablement | Families that do not earn their place are disabled in default config; negative results published | Config diff; report finding |
| **TOUR5** | Shift sensitivity | Profile A tune / profile B evaluate once detectors exist; report separately | A/B report; no holdout read |
| **TOUR6** | Negative controls | Random alarms, shuffled labels and detector ablations | Controls do not beat chance |
| **TOUR7** | Tournament report | JSON + Markdown + manifest with artifact hashes and config | Report schema; reproducible manifest |
| **TOUR8** | V-detector decision | Enabled/disabled, evidence and reasons | Decision note linked from report |

### 5.8 Evidence and explainability (EVID)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **EVID1** | Detector result fields | Family, artifact hash, feature window IDs/versions, feature values/context, score, threshold, calibrated probability, event IDs, state revision/hash, reason code | Schema test; every alarm complete |
| **EVID2** | Evidence card v3 | Add detector fields to the immutable card; templated reason; no free text | Card fixture; no PII/free-text keys |
| **EVID3** | Hash compatibility | Existing Phase 2/3 cards keep their canonical form; new fields appear only when present; golden tests | Phase 2/3 golden hashes unchanged |
| **EVID4** | Alarm table | `triage.alarm` with `evidence_json NOT NULL`, append-only and deterministic IDs | DB test; update/delete rejected |
| **EVID5** | Evidence completeness | No alarm reaches a case without card, artifact ID and feature window IDs | 100% completeness test |
| **EVID6** | Truth leakage | No truth/injection/episode/holdout field in detector input, feature window or card | Leakage scan test |

### 5.9 Registry and artifacts (REG)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **REG1** | Artifact metadata | Content hash; family, version, params, preprocessing, calibration, feature schema, training manifest, code version | Artifact manifest schema; deterministic hash |
| **REG2** | Active pointers | One active artifact per `(family, scope)`; append-only promotion history | Registry test; rollback |
| **REG3** | Immutable artifacts | Active artifact never mutated; candidate may be shadow-scored but not active | Mutation rejected; load test |
| **REG4** | Artifact loading | Content-addressed, allow-listed format; fail closed on hash mismatch or missing artifact | Hash-mismatch test; no executable/pickle default |
| **REG5** | Query read model | Detector families, active versions and calibration summaries readable without truth | Query API test; grants |

### 5.10 API, persistence and observability (OBS)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **OBS1** | Alarm persistence and case hook | Persist alarm/evidence, then open or attach a case through the stable case service | Case link test; duplicate alarm suppression |
| **OBS2** | Query API | `/v1/runs/{run_id}/alarms`, `/v1/runs/{run_id}/detectors`; OpenAPI update | Contract test; pagination; no truth |
| **OBS3** | Metrics | Alarms per family, candidate rate, detector latency, active artifact age, calibration drift, evidence gaps | Metrics fixture; alert names documented |
| **OBS4** | UI | Queue evidence badge for detector family, calibrated probability and baseline context | UI smoke test; no free text |
| **OBS5** | Logs | Structured context; no payload or PII | Privacy test |

### 5.11 Documentation and decisions (DOC)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **DOC1** | ADR-0017 | Online/offline boundary, detector artifacts, registry and evidence contract | Accepted before migration `0014` |
| **DOC2** | ADR-0018 | Baseline, robust score, calibration, tournament and threshold freeze | Accepted before tournament |
| **DOC3** | `docs/detection.md` | Normative detector protocol, feature schema, calibration and tournament rules | Linked from architecture/README |
| **DOC4** | Tournament pre-registration | Arms, multiplicity, primary/secondary metrics, minimum positives | Signed before tournament run |
| **DOC5** | Phase 4 report | Exit evidence, hashes, Brier/ECE, per-family results, V decision, handoff | Linked from progress |

### 5.12 Verification (VER)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **VER1** | `make test-detection` | Innate, feature, baseline, signal, detector, calibration and tournament tests | Passes |
| **VER2** | `make test-detection-perf` | Feature/scoring slice with candidate rate and latency | Recorded budget |
| **VER3** | `make detect-eval` | Detect-enabled evaluation over a calibration dataset and report | JSON/Markdown/manifest |
| **VER4** | `make verify-phase4` | Lint, typecheck, imports, tests, DB, detection, eval, security, Compose | Passes or environment recorded |
| **VER5** | DB invariants | `0014` tables, grants, immutability, registry and alarm tests | `make test-db-invariants` |
| **VER6** | CI | `detection`, `detection-perf` and DB jobs; required checks documented | CI green or limitation recorded |
| **VER7** | Phase 4 report and handoff | Every exit criterion linked to evidence | Reviewed |

## 6. Contracts and data formats

### 6.1 Detector configuration

`configs/detectors/baseline.v1.yaml`:

```yaml
version: baseline.v1
contexts: [sku_location, sku, family_zone, family, zone, global]
count_model: gamma_poisson
quantity_model: normal_normal
tau_method: method_of_moments
variance_floor_epsilon: "0.000001"
calendar:
  strata: [shift, day_type]
  half_life_days: {A: 14, B: 30, C: 90}
  refit: daily
minimum_support: 5
```

`configs/detectors/families.v1.yaml`:

```yaml
version: families.v1
feature_schema: features.v2
families:
  residual_z: {enabled: true, threshold: "3.5"}
  poisson_residual: {enabled: true, threshold: "3.0"}
  isolation_forest: {enabled: true, max_trees: 100, seed: 17}
  mcd: {enabled: true, min_support: 30}
  lof: {enabled: true, min_support: 30}
  dwell_sequence: {enabled: true}
  v_detector: {enabled: false, repertoire_cap: 1000}
candidate_rate:
  per_zone_per_hour: 25
  per_run_per_hour: 250
```

`configs/detectors/calibration.v1.yaml`:

```yaml
version: calibration.v1
method: platt
isotonic_min_positives: 200
case_probability: max
meta_model: ablation
bins: [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
```

`configs/detectors/tournament.v1.yaml` records arms, archetype groups, seeds, selection
rule, multiplicity and minimum success criteria. It is hashed before the run.

### 6.2 Detector result

```text
DetectorResult
  family
  archetype_family
  artifact_id (content hash)
  gtin, location_key, lot_id, zone_key
  feature_schema_version
  feature_window_ids, feature_versions
  feature_values (normalized JSON; no truth fields)
  context_level, shrinkage, effective_sample, baseline_value, variance_floor
  score, threshold, score_components
  calibrated_probability
  event_ids, evidence_window_start/end
  state_revision, state_hash
  reason_code (enumerated, templated)
  policy_version
```

No free text. The reason is generated from an enumerated template plus structured values.

### 6.3 Alarm and evidence

`triage.alarm` stores the deterministic alarm ID, run, family, archetype family, GTIN,
location/zone, score, calibrated probability, artifact ID, feature window IDs, state revision,
evidence JSON and raised time. `alarm.evidence_json` is `NOT NULL`; alarms are append-only.

The evidence card adds:

- detector family and artifact hash;
- feature window IDs, types and versions;
- baseline context, shrinkage and effective sample;
- score components and calibrated probability;
- state before/after, state revision and hash;
- templated reason code;
- policy version.

Existing Phase 2/3 evidence cards remain valid; the new keys are present only when the fields
are populated. Golden hashes must not change for old scenarios.

### 6.4 Artifact manifest

```text
artifact_id (sha256 of canonical metadata + model parameters)
family, version, scope
params, preprocessing
calibration: method, coefficients, positive count
feature_schema_version
training_manifest_hash
training_split
code_version
dependency_lock_hash
created_at (excluded from artifact_id)
```

Artifacts are immutable and content-addressed. No active artifact is mutated; promotion is a
registry pointer change.

### 6.5 Reports

`artifacts/reports/detection/<run_id>/`:

```text
manifest.json
calibration.json
tournament.json
metrics.json
report.md
alarms.parquet
```

Reports contain no raw payloads, truth fields, operator IDs or free text. `calibration.json`
contains Brier, ECE, reliability bins, positive counts and label provenance. `tournament.json`
contains arms, enabled/disabled families, per-archetype metrics, intervals, multiplicity and
negative controls.

## 7. Test plan

### 7.1 Innate

| ID | Test | Expected |
|---|---|---|
| **I-01** | Negative available boundary | Alarm below zero; no alarm at zero |
| **I-02** | Duplicate serial | Alarm for duplicate `(run_id, serial)`; unique serial no alarm |
| **I-03** | Task substitution | Scanned GTIN differs from task GTIN; alarm; no task context -> documented degraded mode |
| **I-04** | Cold-chain threshold/rate | Breach and abnormal rate alarm; normal temperature no alarm |
| **I-05** | Impossible sequences | Pick before putaway and unknown location alarm |
| **I-06** | Data gap | `DATA_GAP` alarm; no inventory case; source suppressed |
| **I-07** | Control guard | Unapproved control event rejected before ingestion |
| **I-08** | Evidence completeness | Every innate alarm has immutable evidence and no free text |

### 7.2 Features and baseline

| ID | Test | Expected |
|---|---|---|
| **F-01** | Window boundaries | Hour/shift/day/rolling windows exactly partition time |
| **F-02** | Finalized-only | Provisional windows are never scored |
| **F-03** | Correction rebuild | New feature version; old version retained |
| **F-04** | No truth leakage | No injection/episode/truth/holdout key in features |
| **F-05** | Determinism | Same event stream -> same feature bytes and hash |
| **F-06** | Hierarchy | Parent-before-child context and shrinkage weight |
| **F-07** | Gamma–Poisson | Zero counts and overdispersion handled; no log mixing |
| **F-08** | Normal–normal | Log quantities and back-transform metadata |
| **B-01** | Variance floor | Zero-MAD sparse cell does not produce infinite score |
| **B-02** | Calendar | Shift/day-type profile version and ABC half-life |
| **B-03** | Baseline artifact | Same seed/manifest -> same content hash |

### 7.3 Detectors and calibration

| ID | Test | Expected |
|---|---|---|
| **D-01** | Residual z | Known fixture within expected bounds |
| **D-02** | Poisson/NB | Count fixture; no false alarm on expected variation |
| **D-03** | Isolation Forest | Same seed/features -> same score |
| **D-04** | MCD/LOF | Small-N and outlier fixtures; deterministic |
| **D-05** | Dwell/sequence | Legitimate slow putaway and bulk move no alarm |
| **D-06** | V-detector | Disabled by default; decision record; deterministic if enabled |
| **D-07** | Candidate rate | Alerts stay under per-zone and per-run caps |
| **D-08** | Malformed result | Missing feature ID/truth field/NaN rejected |
| **C-01** | Platt fixture | Known coefficients and probability |
| **C-02** | Isotonic guard | Disabled below 200 positives |
| **C-03** | Max probability | `π_case = max(π_i)`; corroboration does not inflate probability |
| **C-04** | Brier gate | Calibrated Brier no worse than uncalibrated max |
| **C-05** | ECE/reliability | Bins, counts and empty-bin handling reported |
| **C-06** | Label attribution | Solo-family/leave-one-out provenance; no replication |
| **C-07** | Holdout seal | Calibration/tournament cannot read the detection holdout |

### 7.4 Tournament, evidence and registry

| ID | Test | Expected |
|---|---|---|
| **T-01** | Arms | Same arms and order in the manifest |
| **T-02** | Calibration metrics | Phase 3 matcher/metrics reproduce known fixture |
| **T-03** | Multiplicity | Pre-registered selection rule and adjusted decision recorded |
| **T-04** | Disabled family | Family that fails the rule is off by default and reported |
| **T-05** | Negative controls | Random/shuffled/ablation do not beat chance |
| **T-06** | Profile shift | In-distribution and shifted reports separate |
| **E-01** | Evidence factory | Every alarm has card, artifact, feature window IDs and template reason |
| **E-02** | Immutable evidence | Update/delete rejected in memory and PostgreSQL |
| **E-03** | Hash compatibility | Phase 2/3 golden hashes unchanged |
| **R-01** | Registry pointer | Active artifact and promotion history |
| **R-02** | Rollback | Pointer restores previous artifact; active artifact unchanged |
| **R-03** | Artifact hash mismatch | Load fails closed |
| **DB-01** | `0014` schema | Tables, constraints, indexes exist |
| **DB-02** | Grants | App/read-only/eval roles as specified; no `sim_truth` grant added |
| **DB-03** | Alarm immutability | Update/delete rejected |
| **DB-04** | Cross-schema | No new engine-to-truth access |
| **O-01** | API/UI | Alarm and detector read models; no truth fields |
| **P-01** | Detection slice | Candidate scoring and latency recorded |
| **P-02** | Full calibration run | Within budget or recorded finding |
| **SEC-01** | Secret scan | Clean |
| **SEC-02** | Privacy scan | No forbidden keys/free text/operator IDs |
| **SEC-03** | Truth isolation | Engine role cannot read `sim_truth`; detectors do not import it |

## 8. Migration `0014_detection`

Expected head after Phase 4: `0014`.

| Table | Purpose | Notes |
|---|---|---|
| `twin.baseline_profile` | Versioned baseline context/profile parameters | Immutable per version; training manifest and feature schema hash |
| `twin.detector_artifact` | Content-addressed artifact metadata | Immutable; `artifact_id` is content hash; no truth |
| `twin.detector_registry` | Active pointer per `(family, scope)` | Mutable pointer only; version and updated_at |
| `twin.detector_promotion` | Append-only promotion/rollback history | Old and new artifact IDs, reason code, actor role |
| `twin.calibration` | Calibrator parameters and Brier/ECE summary | Immutable; family, artifact, split, positive count, bins |
| `triage.alarm` | Immutable alarm with `evidence_json NOT NULL` | Deterministic alarm ID; run_id index; no free text |

Grants:

- `immune_app`: SELECT/INSERT on `twin.baseline_profile`, `twin.detector_artifact`,
  `twin.calibration`, `twin.detector_promotion`; SELECT/INSERT/UPDATE on
  `twin.detector_registry`; SELECT/INSERT on `triage.alarm`; no DELETE.
- `immune_readonly`: SELECT on `twin.detector_registry`, `twin.calibration`,
  `twin.detector_artifact` and `triage.alarm`.
- `immune_eval`: SELECT on the detector/calibration/alarm tables plus existing evaluation
  grants; no `sim_truth` widening.
- `immune_simulator`, `immune_control_writer`, `immune_audit`: no default access to detector
  internals beyond existing roles.
- No cross-schema FK from `triage.alarm` into `twin`; artifact ID is an opaque content hash.
- Immutability triggers on artifact, baseline, calibration, promotion and alarm; registry
  update is limited to the active pointer and version.

## 9. Statistical and anti-circularity protocol

Pre-register before the tournament:

- **Primary metric:** case-level precision on injected calibration episodes, using the Phase 3
  matcher and grace/tolerance contract.
- **Secondary:** recall, detection latency p50/p95, unresolved/superseded counts, Brier, ECE,
  alarms per case, candidate rate, evidence completeness, baseline health.
- **Intervals:** Wilson for proportions; cluster bootstrap by episode and run; 95%; seed and
  resamples recorded.
- **Selection multiplicity:** arms and families are pre-registered; selection uses the
  pre-registered rule, not the best-looking post-hoc family. Negative results are published.
- **Calibration labels:** labels are joined only in the evaluation harness after scoring, from
  the calibration split. No detector feature, artifact or online path reads truth. Label
  provenance is recorded.
- **Holdout:** no Phase 4 report reads the detection holdout. Phase 7 opens it under the
  pre-registered unseal record.
- **Negative controls:** random alarms, shuffled labels and detector ablations must not beat
  the real result.
- **Anti-circularity:** profile A tune / profile B shifted; legitimate-pattern set; held-out
  variants; report in-distribution and shifted separately.

The calibration dataset must meet the `docs/power-analysis.md` minimums before a
per-archetype claim. If it does not, the report labels per-archetype results exploratory.

## 10. Performance and determinism

- Stage 1 scores finalized windows, not every event. Stage 2 runs only on candidate windows or
  a fixed cadence, under the candidate rate limit.
- Feature scoring is vectorized over Parquet/Arrow batches; no per-score DB transaction.
  Artifacts and feature vectors are cached by content hash.
- The evaluation harness records candidate counts, scored windows, detector latency, alarm
  count and wall time. The 10-minute target applies to the full reference run or a measured
  finding is published.
- Python, NumPy/sklearn and simulator seeds are controlled; `PYTHONHASHSEED=0`; single-thread
  BLAS. Scores are quantized before thresholds and evidence; no floats in hashed records.
- Same dataset + artifact + config + code version must produce the same calibration, alarm
  and action-log hashes. Wall-clock fields are excluded.
- The active artifact is immutable. Candidate artifacts can be shadow-scored only on the
  calibration split; no online learning in Phase 4.

## 11. Sequencing and critical path

| Wave | Work | Outcome |
|---|---|---|
| **Wave 0** | DOC1–DOC2, tournament pre-registration, powered calibration dataset, entry check | Detector boundary, artifact and calibration rules accepted |
| **Wave 1** | INN1–INN8, FEAT1–FEAT3, migration `0014`, alarm/evidence schema | Innate rules, features and persistence |
| **Wave 2** | BASE1–BASE8, SIG1–SIG6, FEAT4–FEAT9 | Stage 1 baseline and additional signals |
| **Wave 3** | DET1–DET11, CAL1–CAL7 | Detector zoo, candidate rate and calibration |
| **Wave 4** | TOUR1–TOUR8, REG1–REG5, OBS1–OBS5 | Tournament, registry, Query/UI |
| **Wave 5** | DOC3–DOC5, VER1–VER7 | Detection doc, report and gate |

**Critical path:** powered dataset → FEAT1/FEAT2 → BASE1–BASE5 → DET1–DET2 → CAL1–CAL4 →
TOUR1–TOUR4 → Phase 4 report.

Parallel tracks:

- Innate rules and alarm/evidence schema can proceed alongside feature work.
- Artifact registry and Query read models can proceed after the artifact contract is fixed.
- V-detector and clonal spikes start only after core gates; they are optional.

## 12. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Calibration set is underpowered | Per-archetype claims invalid | Pre-registered 30 episodes/archetype; label exploratory if not met |
| Truth leaks into features or artifacts | Invalid evaluation | Harness-only label join; no truth imports; leakage tests; sealed `sim_truth` |
| Baseline overfits sparse SKU cells | False alarms | Hierarchy/shrinkage; variance floor; minimum support; self-split fit |
| Detector zoo distracts from Stage 1 | Complexity without gain | Stage 1 primary; tournament disables families; V spike optional |
| Candidate generation floods alerts | Operational overload | Per-zone/per-run rate limit; fixed cadence; alert budget |
| Calibration overfits small positives | Misleading probabilities | Platt default; isotonic only ≥200; Brier gate; reliability bins |
| Holdout is tuned accidentally | Invalid final evaluation | Sealed split; no holdout metrics; frozen config hash |
| Task context missing in frozen v1 | Substitution rule degraded | Task-reference port; documented degraded mode; no event schema change |
| Artifact nondeterminism | Non-reproducible alarms | Content hash; JSON/npz default; no pickle; same-seed tests |
| Detection scoring misses 10-minute budget | Evaluation too slow | Batch/candidate windows; record scoring overhead; performance finding |
| Cold-chain/expiry truth is injection-only | Limited all-truth measurement | Add truth reconstruction or keep injection-only and state it |
| V-detector/ clonal scope creep | Schedule risk | Spike only after core gates; first cut |

## 13. Phase 5 handoff

Phase 5 may start when:

- [ ] `docs/detection.md` and detector/calibration contracts are normative.
- [ ] Calibration datasets with manifests and truth episodes are generated at the pre-registered
      power target.
- [ ] The detection holdout exists, is sealed and has no Phase 4 metric report.
- [ ] Calibrated alarms have immutable evidence cards and active artifact pointers.
- [ ] Per-family precision/recall/latency and Brier/ECE are reported on the calibration split;
      disabled families and negative results are documented.
- [ ] The V-detector decision is recorded.
- [ ] The engine role still has no truth access; detectors import no truth.
- [ ] `make verify-phase4` passes and `docs/phases/phase-4-report.md` links the evidence.
- [ ] No open blocker remains; known limitations are recorded.

## 14. Manual demonstration script

```text
1. Generate the powered calibration dataset (30 episodes/archetype).
   -> dataset manifest, truth hash, favorable/negative counts.

2. Fit the self-split baseline and freeze its artifact.
   -> artifact hash, context/shrinkage/effective-sample fields.

3. Run the tournament on calibration.
   -> arms, per-family precision/recall/latency, Brier/ECE,
      reliability bins, disabled families and negative controls.

4. Inspect one alarm.
   -> family, artifact hash, feature window IDs/versions, baseline context,
      score components, calibrated probability and evidence card.

5. Run profile A and profile B.
   -> in-distribution and shifted results reported separately.

6. Attempt to read sim_truth as the engine role.
   -> permission denied; eval role can read.

7. Inspect the detection holdout.
   -> SEAL.json and access log present; no Phase 4 metrics file.
```

## 15. Decisions to confirm before implementation

These are implementation defaults, not architecture changes:

1. **Model artifact format:** JSON/NumPy `.npz` parameter artifacts only; no executable or
   pickle artifacts on the default path. Scikit-learn families export deterministic
   parameters or are disabled as spikes if they cannot.
2. **Task context:** a `TaskContext` port/adapter supplies expected GTINs for the substitution
   rule; the frozen v1 event contract stays unchanged. Without context, the rule is degraded
   and documented.
3. **Label source:** calibration/tournament labels are truth-derived only inside the evaluation
   harness, joined after scoring; detectors and feature windows never see them. This is
   recorded as label provenance.
4. **Artifact registry location:** metadata and active pointers live in `twin` tables (migration
   `0014`); binaries/parameter files are content-addressed under the artifact store. No new
   service.
5. **Cold-chain/expiry all-truth:** add temperature/expiry ledgers only if they fit Phase 4
   scope; otherwise keep those archetypes injection-only and state the limitation.
6. **Detection performance:** target the 10-minute reference run; publish the measured finding
   if candidate-window scoring cannot reach it.

Any change to the truth boundary, calibration metric, holdout policy or grants needs an
accepted ADR and should be recorded in `progress.md` under `Blocked` until decided.
