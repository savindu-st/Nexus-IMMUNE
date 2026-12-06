# Phase 3 — Evaluation Spine: Implementation Plan

**Version 1.0** · **2026-12-06**

| Field | Value |
|---|---|
| Status | Implemented — evidence in `docs/phases/phase-3-report.md` |
| Report | `docs/phases/phase-3-report.md` |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1, §9 |
| Phase | 3 — Evaluation spine |
| Entry state | Phase 2 complete: `docs/phases/phase-2-report.md`; migrations head `0012` |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 3 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 3 builds the measurement system **before** detection is optimized. A detector that
> cannot be measured honestly is not ready for Phase 4. The simulator, truth store and matcher
> are therefore first-class deliverables, not test scaffolding.

## 1. Objective

Build a reproducible evaluation spine that can answer, on a sealed dataset:

- Did IMMUNE find the physical discrepancies that were actually injected?
- How many false cases did it raise?
- How quickly did it find them?
- How does it compare with an ABC cycle-count baseline at the same audit budget?
- Are the results stable across seeds, noise profiles and archetype variants?
- Can every result be reproduced from a manifest and a dataset hash?

Phase 3 does **not** build adaptive detectors, triage plans, learning or control. It produces
the simulator, truth episodes, matcher, metrics, baseline, datasets, reports and the sealed
splits that those later phases consume.

## 2. Entry conditions and Phase 2 carry-over

Phase 3 starts only when the Phase 2 exit gate is signed in
`docs/phases/phase-2-report.md`. The following Phase 2 follow-ups must be closed or explicitly
waived in writing before the detection holdout is generated:

- the literal kill-between-snapshot-and-cursor fault injection on PostgreSQL;
- the `BOUND_EXCEEDED` correction path;
- `make verify-phase2` and `make compose-smoke` evidence, or the documented direct equivalents.

| Phase 2 state | Phase 3 treatment |
|---|---|
| Frozen event contract v1 and `contracts/events/v1-freeze.json` | Consume as immutable input; no event schema change in Phase 3 |
| `twin.v2` normalized canonical state and feature windows | Evaluation reads the same canonical state; feature windows remain finalized-only and versioned |
| `EventTimeEngine` / `EventTimeRunner` | Reuse the in-memory event-time path; never route evaluation through live latency |
| Source watermarks, source health and `DATA_GAP` | Simulator emits heartbeats and outages; evaluation reports data-gap episodes separately |
| Correction and promotion semantics | Matcher scores provisional cases on finalized outcomes; `SUPERSEDED` cases are reported separately |
| PostgreSQL runtime store and grants | Add the sealed `sim_truth` tables in migration `0013`; engine roles receive no truth grant |
| Phase 2 reference scenario | Keep as a regression fixture; Phase 3 datasets are larger and generated separately |
| `run_metrics` and Query API | Evaluation reports are separate from live metrics; no live-latency writes |

## 3. Scope

### 3.1 In scope

- A deterministic SimPy physical-world simulator with stock, locations, lots, temperatures,
  orders, tasks and the observed scan layer.
- Configurable noise profiles for scan misses, scan delays, duplicates, sensor latency,
  source outages and correction arrival.
- The eight failure archetypes from architecture §9.2 and a legitimate-pattern set that must
  not alarm.
- Synthetic demand by default; optional derived M5 data only when licensed.
- A sealed `sim_truth` store: physical balances, physical mutation history, injections and
  truth episodes.
- Dataset generation once per `(scenario, seed, noise_profile)`, stored as Parquet with a
  manifest and hashes.
- Truth-episode computation at ticks with configured tolerances.
- A deterministic case-to-episode matcher with location/zone compatibility and grace windows.
- Case-level precision, recall, detection latency, unresolved-case handling and
  provisional/superseded reporting.
- Injection-only and all-truth metrics, reported side by side.
- Wilson intervals and cluster-bootstrap intervals by episode/run.
- An ABC cycle-count baseline and an equal-budget comparison scaffold.
- A headless evaluation runner using in-memory adapters, plus PostgreSQL/in-memory parity.
- JSON and Markdown reports, a DuckDB query scaffold and a complete run manifest.
- Self/calibration/detection-holdout/learning-holdout split definitions and a holdout access
  procedure.
- Simulator fidelity and noise-profile sensitivity documentation.
- ADRs, `docs/evaluation.md`, a simulator-fidelity note and a Phase 3 report.

### 3.2 Out of scope

- Adaptive detectors, hierarchical empirical-Bayes residuals, calibration, detector
  tournaments and evidence-card factories for detectors (Phase 4).
- Case triage, capacity planning, approvals and the control-writer saga (Phase 5).
- Learning, fitness, signatures, registry checkpoints and random audits (Phase 6).
- Distribution-shift campaigns, full 50–100× stress, archive restore and DLQ replay drills
  (Phase 7).
- Real WMS writes, WMS credentials or pilot packaging (Phase 5/8).
- OIDC, TLS, secret manager, backup/PITR and external audit anchoring (Phase 8).
- Multiple warehouses per run and cross-site transfers.
- Optimizing a detector against the holdout. The holdout is generated and sealed, not tuned.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event timestamps; one configured local timezone for calendar
  features.
- The simulator owns physical truth and writes only `sim_truth`; it emits events through the
  normal gateway/ingestion path and never writes engine schemas.
- The clock module owns ticks. The simulator supplies time and data events only.
- The event contract is frozen. Any schema change requires a version bump and an upcaster.
- Quantities are `Decimal(18,3)`; money is integer cents; no floats in hashed records.
- The evaluation runner uses in-memory adapters by default; PostgreSQL is used for parity,
  truth-store and grant tests.
- Dataset generation and evaluation are deterministic given the scenario, seed, noise profile,
  code version and dependency lock.
- No truth, injection metadata or holdout labels may enter a feature window, detector input or
  case evidence card.
- A single evaluation run must not exceed the architecture’s 10-minute target on the reference
  container; dataset generation is a separate, cached step.

### 3.4 Tooling and dependencies

Add to `pyproject.toml` and `uv.lock` with the normal lock update:

| Dependency | Use |
|---|---|
| `simpy` | Deterministic discrete-event physical simulator |
| `numpy` | Seeded bootstrap and numeric summaries |
| `pyarrow` | Parquet dataset read/write |
| `duckdb` | Report query scaffold over Parquet |

No new runtime service is required. M5 data remains optional and is never downloaded at
evaluation time. The evaluation runner stays in-process with in-memory adapters by default;
PostgreSQL is used for truth-store and parity tests.

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D3.1** | SimPy physical world and observed scan layer | Simulator unit tests; physical/observed divergence fixture |
| **D3.2** | Noise profiles and all eight archetypes | Archetype fixtures; noise parameter-recovery tests |
| **D3.3** | Sealed `sim_truth` store and migration `0013` | DB schema tests; grant-denial tests; truth immutability tests |
| **D3.4** | Truth episodes with configured tolerances | Episode table tests; tolerance boundary tests |
| **D3.5** | Parquet datasets with manifests and hashes | Dataset reproducibility test; manifest schema validation |
| **D3.6** | Case-to-episode matcher | Matcher table tests; zone/grace/unresolved fixtures |
| **D3.7** | Precision, recall, latency, calibration-ready metrics | Metric tests; injection-only/all-truth report fixture |
| **D3.8** | ABC cycle-count baseline and equal-budget comparison | Baseline cost tests; equal-budget report fixture |
| **D3.9** | Headless evaluation runner and report generator | `make eval-demo`; JSON/Markdown report artifacts |
| **D3.10** | Splits, holdout sealing and pre-registered protocol | `configs/eval/splits.v1.yaml`; holdout-access test; `docs/evaluation.md` |
| **D3.11** | Simulator fidelity and sensitivity note | `docs/simulator-fidelity.md`; profile A/B report |
| **D3.12** | ADRs and Phase 3 report | ADR-0015/0016; `docs/phases/phase-3-report.md` |

### Phase 3 exit gate

- [ ] The simulator produces a deterministic physical world and a separate observed event
      stream; missing scans do not change physical truth.
- [ ] All eight architecture §9.2 archetypes are injectable and produce the expected truth
      episode; the legitimate-pattern set produces none.
- [ ] Noise profiles are configurable and the same `(scenario, seed, profile)` produces the
      same dataset hash.
- [ ] Truth episodes are computed at ticks and stored in sealed `sim_truth` tables.
- [ ] Engine roles cannot read `sim_truth`; `immune_eval` can read it; simulator can write it.
- [ ] A case matches an episode only with compatible GTIN, location/zone, archetype family and
      grace window; the matcher is deterministic.
- [ ] Injection-only and all-truth precision, recall, latency and unresolved counts are
      reported side by side.
- [ ] Provisional cases are scored on finalized outcomes; `SUPERSEDED` cases are reported
      separately and are not counted as false positives.
- [ ] The ABC baseline and equal-budget comparison run on the same physical world.
- [ ] The evaluation runner and PostgreSQL parity test produce the same canonical action-log
      hash.
- [ ] `make eval-demo` produces JSON and Markdown reports and a complete run manifest.
- [ ] The self/calibration/detection-holdout/learning-holdout split definitions exist; the
      detection holdout is sealed and has no Phase 3 metric report.
- [ ] A power-analysis note pre-registers minimum episode counts and effective sample size.
- [ ] `make verify-phase3` passes, with Compose recorded as passed or explicitly not run.
- [ ] The Phase 3 report links every exit criterion to evidence and signs the Phase 4 handoff.

The gate is met by evidence in `docs/phases/phase-3-report.md`, not by this plan.

## 5. Work breakdown

**Suggested ownership**

| Workstream | Lead role | Supporting roles |
|---|---|---|
| Simulator and physical world | Simulator and evaluation | Platform and twin |
| Truth store and episodes | Simulator and evaluation | Contracts/domain; security |
| Matcher, metrics and statistics | Evaluation and statistics | Detection and ML |
| ABC baseline and equal-budget comparison | Evaluation and statistics | Product and operations |
| Harness, datasets and reports | Platform and twin | Evaluation and statistics |
| Splits, fidelity and anti-circularity | Evaluation and statistics | Detection and ML |
| Docs, ADRs and gate evidence | Contracts/domain | All |

### 5.1 Simulator (SIM)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **SIM1** | Build the SimPy physical world | `adapters/simulator/world.py`: stock, locations, lots, temperatures, orders and tasks; seeded event loop | Same seed produces the same physical history; no engine imports |
| **SIM2** | Build the observed scan layer | Scan stream generated from physical actions with configurable misses, delays, duplicates, wrong scans and sensor latency | Physical state changes even when the scan is missing; observed stream can diverge |
| **SIM3** | Implement all eight failure archetypes | Phantom receipt, wrong-location putaway, SKU substitution, negative available, duplicate serial, cold-chain excursion, expiry drift and recurring shrink | Each archetype has a deterministic fixture and a truth episode |
| **SIM4** | Add legitimate-pattern set | Slow but valid putaways, bulk moves, planned quarantine, maintenance freeze, quiet nights | No truth episode and no case from the legitimate set |
| **SIM5** | Add noise profiles | `configs/noise/*.v1.yaml`: scan miss rate, duplicate rate, delay distributions, sensor latency, outage cadence, correction rate | Profiles A/B differ; profile hash recorded in the manifest |
| **SIM6** | Add source outages and heartbeats | Heartbeat cadence, outage windows, resume behavior | Source health transitions are exercised; ticks are still emitted by the clock module |
| **SIM7** | Add synthetic demand and optional M5 loader | Synthetic demand default; licensed M5-derived demand behind a config flag | Offline run works; M5 is never required |
| **SIM8** | Add demo slices | 1–2 day scenarios around injected failures | `make eval-demo` runs without generating the full 120-day dataset |

**Simulator rules**

- Physical actions happen on the physical timeline even when the observed scan is absent.
- The simulator writes truth through a dedicated writer, never through engine schemas.
- Event IDs are UUIDv5 from `(run_id, source_id, source_seq)`; no random IDs.
- The simulator does not emit ticks. It advances simulated time and asks the clock module to
  emit crossed ticks before handing a data event to the gateway.
- Every injected failure has an explicit start/end, archetype and value-at-risk; no free-text
  notes and no operator identifiers.
- Noise is applied to the observed stream only. Truth episodes are computed from physical
  state, not from noisy scans.

### 5.2 Truth store and episodes (TR)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **TR1** | Add migration `0013_evaluation_truth` | `sim_truth.run`, `physical_balance`, `physical_balance_event`, `injection`, `episode`, `dataset_manifest`; indexes and grants | Migration applies from empty; head `0013`; engine roles have no `sim_truth` grant |
| **TR2** | Record physical balances and mutations | Current physical rows plus append-only physical mutation history | Physical state reconstructable at any tick; updates and deletes rejected on history |
| **TR3** | Record injections | Archetype, start/end, parameters, value at risk and deterministic injection ID | Injection fixtures for all archetypes; no PII or free text |
| **TR4** | Compute truth episodes at ticks | Contiguous divergence intervals with start/end, severity, value at risk and tolerance version | Boundary tests for quantity tolerance, duration and wrong-location/zone cases |
| **TR5** | Enforce the truth boundary | Grants: simulator writes; evaluation reads; engine roles denied; no cross-schema join | `SET ROLE` tests for app/engine/read-only/eval/simulator |
| **TR6** | Hash truth and dataset artifacts | SHA-256 for truth files, injection files and episode files | Manifest contains the hashes; changing a truth row changes the dataset hash |

**Truth episode contract**

An episode has `episode_id`, `run_id`, `archetype`, `gtin`, `location_key`, optional
`lot_id`/`serial`, `started_at`, `ended_at`, `severity`, `value_at_risk_cents`,
`injection_id`, `tolerance_version` and `truth_hash`. `location_key` may be a zone for
zone-level episodes. Episodes are append-only.

Tolerances live in `configs/eval/tolerances.v1.yaml` and are swept in sensitivity analysis.
Default candidates: quantity tolerance ±2% or ±1 unit, cold-chain duration 15 minutes,
wrong-location exact bin or compatible zone, expiry/FEFO violation as configured. These
defaults are policy, not detector thresholds.

### 5.3 Matcher and metrics (MAT)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **MAT1** | Extract case observations | `eval/cases.py`: case key, GTIN, location, archetype, evidence times, status, provisional/superseded | Reads the Phase 2 case/evidence records without live API dependency |
| **MAT2** | Implement location compatibility | Exact location first; zone-level cases match episodes in the zone; resolved location is recorded | Exact, zone and incompatible-location fixtures |
| **MAT3** | Implement grace windows and deterministic matching | Pre-episode 2 h, post-episode 24 h, configurable; stable tie-break by case time, episode start, IDs | Same input produces the same match table |
| **MAT4** | Implement case-level metrics | Precision (matched cases ÷ all cases), recall (episodes with ≥1 match), latency, unresolved cases | Metric fixture with known TP/FP/FN |
| **MAT5** | Handle provisional and superseded cases | Finalized outcome for provisional; `SUPERSEDED` reported separately, not counted as FP | Promotion/supersession fixture |
| **MAT6** | Report injection-only and all-truth | Separate tables and confidence intervals; no hiding the gap | Both tables present in JSON/Markdown |
| **MAT7** | Implement Wilson and cluster bootstrap intervals | Wilson for proportions; bootstrap by episode/run; seed and resample count in manifest | Interval fixture and deterministic bootstrap seed |
| **MAT8** | Add negative controls | Random alarms, shuffled labels and detector-free control | Control results are reported and do not beat the real result by chance |

**Matching rule**

1. A case and episode are compatible only when GTIN matches, the case location equals the
   episode location or the episode is inside the case’s zone, and the archetype family is
   compatible.
2. The case detection time must be within the pre-episode grace window (default 2 h before
   episode start) and the post-episode window (default 24 h after episode end).
3. Matching is deterministic: sort candidate pairs by case detection time, episode start,
   case ID and episode ID; assign at most one episode to a case.
4. Extra cases on an already matched episode count as false positives.
5. Cases still unresolved at the end of the run are unmatched in the primary precision
   denominator; report precision both including and excluding unresolved cases.
6. `SUPERSEDED` cases are reported separately and are not false positives.
7. A case can match at most one episode; an episode can match at most one case for the
   primary metric, while all additional cases are counted as false positives.

### 5.4 Baseline (BASE)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **BASE1** | Implement ABC cycle counting | A monthly, B quarterly, C annual; five minutes per count including travel; seeded blind-count error; immediate correction | Same physical world; counts and value found are deterministic |
| **BASE2** | Model labour and value | Count time, labour cost, value found and cost per count from versioned config | Cost arithmetic is integer cents; no floats |
| **BASE3** | Implement equal-budget comparison | IMMUNE vs ABC vs random at the same audit budget | Same budget is applied to every arm; report includes value found and counts performed |
| **BASE4** | Report baseline uncertainty | Bootstrap intervals over seeds/runs | Baseline result has CIs and a manifest |

The baseline is a cost model, not a routing simulation. It uses the same physical world and
the same truth episodes as IMMUNE. It never reads engine cases or truth through the engine
role.

### 5.5 Harness, datasets and reports (HARN)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **HARN1** | Build the headless evaluation runner | `eval/harness.py`: in-memory adapters, Phase 2 event-time engine, simulator stream | No live API or live latency dependency |
| **HARN2** | Complete the run manifest | `eval/manifest.py`: scenario, seed, noise profile/version, split, config hash, code version, lock hash, dataset/truth hashes, schema/feature versions | Manifest schema validates; same inputs produce the same manifest hash |
| **HARN3** | Generate and cache Parquet datasets | `eval/dataset.py`: events, physical balances, injections, episodes, manifest | Dataset generated once per `(scenario, seed, profile)`; reusing it does not regenerate |
| **HARN4** | Add DuckDB/report query scaffold | `eval/query.py`: load Parquet and query matches/metrics | DuckDB query reproduces report aggregates |
| **HARN5** | Add JSON and Markdown reports | `eval/report.py`: summary, by-archetype, injection-only/all-truth, CIs, baseline, manifest links | Report schema validates; Markdown links the JSON |
| **HARN6** | Add PostgreSQL parity | Run the same dataset through in-memory and PostgreSQL; compare canonical action-log hashes | Parity test passes; no live latency impact |
| **HARN7** | Add artifact layout and retention | `artifacts/datasets/<dataset_id>/`, `artifacts/reports/<run_id>/`; gitignored large files | Paths are stable; reports reference dataset hashes |
| **HARN8** | Add CLI/Make targets | `make eval-dataset`, `make eval-demo`, `make eval`, `make eval-report`, `make test-eval`, `make test-eval-perf`, `make verify-phase3` | `make help` lists targets; `make eval-demo` runs end to end |

**Dataset layout**

```text
artifacts/
  datasets/<dataset_id>/
    manifest.json
    events.parquet
    physical_balance.parquet
    physical_balance_event.parquet
    injections.parquet
    episodes.parquet
  reports/<run_id>/
    manifest.json
    metrics.json
    matches.parquet
    report.md
```

`dataset_id` is deterministic from `(scenario, seed, noise_profile, split, code_version)`.
Large artifacts are not committed; small golden fixtures are.

### 5.6 Splits, fidelity and anti-circularity (SPLIT)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **SPLIT1** | Define the four splits | `configs/eval/splits.v1.yaml`: self 1–60, calibration 61–90, detection holdout 91–120, learning holdout separate seeds/days | Split config is hashed and recorded in every manifest |
| **SPLIT2** | Seal the detection holdout | Holdout dataset is generated but not reported by Phase 3; access is logged; no Phase 3 metric reads it | Holdout seal test; report contains no holdout metrics |
| **SPLIT3** | Pre-register the statistical protocol | Power analysis, minimum episodes per archetype, effective sample size, primary/secondary metrics, selection multiplicity | `docs/evaluation.md` and signed pre-registration record before holdout use |
| **SPLIT4** | Add noise-profile shift and held-out variants | Profile A tune / profile B evaluate; partial phantoms, slow valid putaways, ambiguous substitutions, sensor outages, quiet nights | Separate in-distribution and shifted results |
| **SPLIT5** | Add the legitimate-pattern set | No-alarm fixture set | Zero truth episodes; any alarm is reported as a false positive |

**Split rules**

- Self is injection-free natural drift; use it for baseline fitting and negative controls.
- Calibration carries injected episodes for thresholds, calibrators and policy costs.
- Detection holdout is frozen-model evaluation only. Phase 3 may generate it but must not
  compute or publish detection metrics on it.
- Learning holdout is separate seeds/days and belongs to Phase 6.
- The minimum number of episodes per archetype is pre-registered before opening the holdout.
  The architecture’s ~196 eligible cases is a lower bound, not a target chosen after looking.
- Report CIs cover sampling variation inside the simulator, not simulator misspecification.

### 5.7 Documentation and decisions (DOC)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **DOC1** | ADR-0015 | Simulator truth boundary, physical vs observed layers, noise profiles and dataset contract | Accepted before migration `0013` |
| **DOC2** | ADR-0016 | Truth-episode contract, matcher rules, metric definitions, split/holdout policy | Accepted before the matcher lands |
| **DOC3** | Write `docs/evaluation.md` | Normative evaluation protocol, metrics, report schema, holdout procedure | Linked from architecture and README |
| **DOC4** | Write `docs/simulator-fidelity.md` | Calibration source, noise profiles, sensitivity plan and known limitations | Reviewed with the Phase 3 report |
| **DOC5** | Write the Phase 3 report | Evidence tables, hashes, metrics, fidelity and gate results | Linked from `progress.md` |

### 5.8 Verification (VER)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **VER1** | Add `make verify-phase3` | Lint, typecheck, imports, tests, eval-demo, DB, security and perf | Passes end to end |
| **VER2** | Add the eval test suite | `make test-eval`; deterministic simulator, truth, matcher, metrics and baseline tests | Passes |
| **VER3** | Add the eval perf suite | `make test-eval-perf`; 7-day and 120-day workloads | 10-minute budget evidence recorded |
| **VER4** | Extend DB invariants | `sim_truth` tables, grants, immutability and role denial tests | `make test-db-invariants` passes |
| **VER5** | Extend CI | `eval`, `eval-perf` and DB truth jobs; required checks documented | CI green or environment limitation recorded |
| **VER6** | Run Compose smoke | Full stack still healthy; no Phase 3 service required in Compose | Passed or explicitly not run |
| **VER7** | Produce the Phase 3 report | Every exit criterion linked to evidence | Reviewed |
| **VER8** | Sign the Phase 4 handoff | Calibration dataset, matcher/metrics, sealed holdout and baseline ready | No open blocker |

## 6. Contracts and data formats

### 6.1 Scenario config

`configs/scenarios/eval_*.yaml`:

```yaml
name: eval_warehouse
version: 1
run_id: eval-run-...
seed: 42
start: "2026-03-01T00:00:00Z"
days: 120
tick_minutes: 1
split: calibration
noise_profile: profile-a
demand:
  mode: synthetic
  sku_count: 4000
archetypes:
  - phantom_receipt
  - wrong_location_putaway
  - sku_substitution
  - negative_available
  - duplicate_serial
  - cold_chain
  - expiry_drift
  - recurring_shrink
```

Scenario fields are typed and validated. Unknown fields are rejected. No free text, operator
IDs or device IDs are accepted.

### 6.2 Noise profile

`configs/noise/*.v1.yaml` records `version`, `scan_miss_rate`, `scan_delay_minutes`,
`duplicate_rate`, `sensor_latency_minutes`, `wrong_scan_rate`, `outage_rate`,
`outage_duration_minutes`, `correction_rate` and the calibration source/version. Profile A is
the tuning profile; profile B is the shifted evaluation profile.

### 6.3 Dataset manifest

The manifest extends `RunManifest` with:

- `dataset_id`, `split`, `scenario_hash`, `noise_profile_hash`, `config_hash`;
- `event_count`, `tick_count`, `injection_count`, `episode_count`;
- `files` with path, row count, SHA-256 and schema version;
- `truth_hash`, `code_version`, `dependency_lock_hash`, `container_digests`;
- `feature_schema_versions` and `feature_window_versions`.

The manifest is canonical JSON with wall-clock generation fields excluded from the hash.

### 6.4 Report contract

`metrics.json` contains:

```text
dataset_id, run_id, split, manifest_hash, truth_hash
injection_only: precision, recall, latency_p50_ms, latency_p95_ms,
                unresolved_cases, false_positives, false_negatives
all_truth:      the same fields
by_archetype:   counts and CIs
provisional:    finalized, promoted, superseded
baseline:       ABC and random, counts, value found, cost, equal-budget delta
intervals:      Wilson and cluster-bootstrap method, seed, resamples
fidelity:       noise profile and calibration version
```

`report.md` is generated from the same JSON, never hand-edited. Reports contain no raw
payloads, no operator IDs and no free text.

## 7. Test plan

### 7.1 Simulator

| ID | Test | Expected |
|---|---|---|
| **S-01** | Same scenario/seed/profile twice | Same physical history and dataset hash |
| **S-02** | Missing scan with physical movement | Physical truth changes; observed record does not |
| **S-03** | Each archetype injection | Expected truth episode; no other archetype |
| **S-04** | Legitimate-pattern set | Zero truth episodes |
| **S-05** | Noise parameter recovery | Configured miss/duplicate/delay rates recovered within documented tolerance |
| **S-06** | Source outage and heartbeat | `DATA_GAP`; no inventory episode from the gap |
| **S-07** | Simulator tick ownership | No `tick` event in the simulator stream; clock module emits ticks |
| **S-08** | Optional M5 disabled | Offline synthetic run works; no network |

### 7.2 Truth and datasets

| ID | Test | Expected |
|---|---|---|
| **T-01** | Episode quantity tolerance boundary | Episode starts/ends at the configured boundary |
| **T-02** | Cold-chain duration boundary | Episode only after the configured duration |
| **T-03** | Truth grants | App/engine/read-only denied; simulator writes; eval reads |
| **T-04** | Truth immutability | Injection/episode update/delete rejected |
| **T-05** | Dataset reproducibility | Same inputs produce the same manifest and file hashes |
| **T-06** | Dataset cache | Second evaluation reuses the dataset; no regeneration |
| **T-07** | Truth leakage | No truth/injection fields in feature windows or evidence cards |

### 7.3 Matcher and metrics

| ID | Test | Expected |
|---|---|---|
| **M-01** | Exact location match | One matched case |
| **M-02** | Zone-compatible match | Zone case matches episode in its zone |
| **M-03** | Incompatible location | No match |
| **M-04** | Pre/post grace boundary | Match at boundary; no match outside |
| **M-05** | Extra cases on one episode | One match, extras count as FP |
| **M-06** | Unresolved case | Counted unmatched in primary precision; reported separately |
| **M-07** | Provisional case | Scored on finalized outcome |
| **M-08** | Superseded case | Reported separately; not FP |
| **M-09** | Injection-only vs all-truth | Both tables present; gap visible |
| **M-10** | Deterministic matcher | Same input, same match table |
| **M-11** | Wilson/bootstrap interval | Known fixture within expected bounds |
| **M-12** | Negative controls | Random/shuffled controls do not beat chance |

### 7.4 Baseline and harness

| ID | Test | Expected |
|---|---|---|
| **B-01** | ABC schedule | A monthly, B quarterly, C annual |
| **B-02** | Blind-count error and immediate correction | Deterministic seeded result |
| **B-03** | Equal budget | Same count minutes and cost across arms |
| **B-04** | Baseline on same physical world | Truth episodes align with simulator |
| **H-01** | In-memory harness | Demo dataset runs end to end |
| **H-02** | PostgreSQL parity | Same canonical action-log hash |
| **H-03** | Manifest schema | Valid and complete |
| **H-04** | JSON/Markdown report | Same aggregates; no raw payloads |
| **H-05** | DuckDB query | Report aggregates reproduced |
| **H-06** | Holdout seal | No Phase 3 metric reads the detection holdout |
| **H-07** | CLI/Make targets | `make eval-demo` works from a clean checkout |

### 7.5 Performance, security and gate

| ID | Test | Expected |
|---|---|---|
| **P-01** | 7-day demo evaluation | Completes within the recorded slice budget |
| **P-02** | 120-day calibration evaluation | Within the 10-minute target on the reference container, or a recorded finding |
| **P-03** | Dataset generation throughput | Reported; not gated |
| **SEC-01** | Secret scan | Clean |
| **SEC-02** | Privacy scan | No forbidden keys, free text, operator/device IDs |
| **SEC-03** | Truth role denial | Engine role cannot read `sim_truth` |
| **O-01** | Lint, typecheck, imports | Pass |
| **O-02** | `make verify-phase3` | Pass |
| **O-03** | Compose smoke | Pass or explicitly not run |

## 8. Migration `0013_evaluation_truth`

Expected head after Phase 3: `0013`.

| Table | Purpose | Notes |
|---|---|---|
| `sim_truth.run` | Evaluation run identity and manifest pointer | No FK to live `ingestion.run`; evaluation isolation |
| `sim_truth.physical_balance` | Current physical balance per key | Simulator-owned; no engine grant |
| `sim_truth.physical_balance_event` | Append-only physical mutation history | Reconstruct physical state at any tick; immutable |
| `sim_truth.injection` | Injected failure start/end, archetype, parameters and value at risk | Append-only; no free text/PII |
| `sim_truth.episode` | Truth episodes with tolerance version and truth hash | Append-only; indexed by `(run_id, started_at)` |
| `sim_truth.dataset_manifest` | Dataset manifest JSONB and hash | Generated once; no engine grant |

Grants:

- `immune_simulator`: USAGE/CREATE on `sim_truth`, SELECT/INSERT/UPDATE on current physical
  balance, SELECT/INSERT on append-only truth tables.
- `immune_eval`: SELECT on all `sim_truth` tables; no writes to engine schemas.
- `immune_app`, `immune_readonly`, `immune_control_writer`, `immune_audit`: no `sim_truth`
  access. No existing grant is widened.
- No cross-schema joins from `sim_truth` into `ingestion`, `twin`, `triage` or `audit`.

## 9. Statistical protocol

Pre-register before opening the detection holdout:

- **Primary metric:** case-level precision on injected episodes.
- **Secondary:** recall, detection latency, calibration (when detectors arrive), count
  efficiency, learning gain (later) and control quality (later).
- **Intervals:** Wilson for proportions; cluster bootstrap by episode and run; 95% intervals;
  bootstrap seed and resamples recorded.
- **Power:** the ~196 eligible-case figure is a lower bound. Pre-register minimum episodes per
  archetype, design effect and effective sample size; seeds are not the unit of power.
- **Multiple comparisons:** pre-register detector-tournament selection multiplicity in Phase 4;
  Phase 3 reports exploratory secondary metrics as exploratory.
- **Negative controls:** random alarms, shuffled labels and detector-free controls must not
  beat chance.
- **Equal budget:** IMMUNE, ABC and random pay the same audit minutes and cost.
- **Holdout:** generated but not reported in Phase 3. Opening it requires a signed unseal
  record with the frozen config hash; any post-unseal change invalidates the result.
- **Fidelity:** CIs cover simulator sampling variation, not simulator misspecification. The
  report includes the fidelity/sensitivity section.

## 10. Performance and reproducibility

- Reference workload: 120 simulated days, 6,000 events/day, ~720,000 events plus ~173,000
  ticks; 4,000 SKU-location states.
- Dataset generation is cached; evaluation reuses immutable Parquet files.
- Run-level parallelism for seeds/scenarios; no shared mutable state between runs.
- The 10-minute target is for one evaluation run including ticks, not dataset generation.
- Evaluation uses in-memory adapters by default; PostgreSQL is used for parity and truth
  store tests only.
- Same dataset + manifest + code version must produce the same report metrics and action-log
  hash. Wall-clock fields are excluded from hashes.
- The report records code version, lock hash, container digests, schema/feature versions and
  source sequences.

## 11. Sequencing and critical path

| Wave | Work | Outcome |
|---|---|---|
| **Wave 0** | DOC1–DOC2, SPLIT1, entry-condition check | Truth/dataset and matcher decisions accepted |
| **Wave 1** | SIM1–SIM3, TR1–TR3 | Physical world, observed stream, archetypes and truth tables |
| **Wave 2** | SIM4–SIM8, TR4–TR6 | Noise, legitimate patterns, episodes and dataset generation |
| **Wave 3** | MAT1–MAT8, BASE1–BASE4 | Matcher, metrics, CIs and baseline |
| **Wave 4** | HARN1–HARN8, SPLIT2–SPLIT5 | Harness, reports, PG parity, holdout seal |
| **Wave 5** | DOC3–DOC5, VER1–VER8 | Evaluation doc, fidelity note, Phase 3 report and gate |

**Critical path:** DOC1/DOC2 → SIM1/SIM2 → TR1/TR4 → SIM5/SIM6 → HARN3 → MAT3/MAT4 → HARN5 →
HARN6 → VER7.

Parallel tracks:

- Truth-store schema and grants can proceed alongside the simulator once the episode contract
  is agreed.
- Baseline can start when physical state and truth episodes are available.
- Report/CLI scaffolding can start after the manifest schema is fixed.
- Fidelity analysis starts after profile A/B datasets exist.

## 12. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Simulator fidelity is unproven | Results do not generalize | Document calibration source; sensitivity analysis; profile A/B shift; no overclaiming |
| Truth leaks into features | Invalid evaluation | Sealed grants; no truth imports in features; leakage test; separate holdout storage |
| Holdout is opened or tuned | Invalid final evaluation | Pre-registration, access log, frozen config hash, one-shot unseal procedure |
| Matcher ambiguity inflates or deflates precision | Wrong conclusions | Deterministic rule, zone/grace fixtures, report unresolved and superseded separately |
| Dataset generation is non-deterministic | Non-reproducible reports | UUIDv5, seeded RNG, canonical manifests, hash checks |
| Dataset size exceeds local resources | Slow or failed evaluation | Parquet cache, run-level parallelism, 7-day demo path, dataset pruning policy |
| ABC baseline is unfair | Misleading comparison | Same physical world, same budget, configurable count time/error, CIs |
| Truth store grants regress | Safety/privacy breach | Migration tests, role-denial tests, no widened grants |
| Evaluation harness touches live latency | Production impact | In-memory adapters, separate process, no live API writes, perf test |
| M5 licensing blocks use | Schedule risk | Synthetic demand is default; M5 is optional and never required |
| Statistical overclaiming | False confidence | Wilson/bootstrap CIs, power analysis, negative controls, exploratory labels |

## 13. Phase 4 handoff

Phase 4 may start when:

- [ ] `docs/evaluation.md` is normative and the matcher/metric definitions are accepted.
- [ ] Calibration datasets with manifests and truth episodes are generated.
- [ ] The detection holdout exists, is sealed and has no Phase 3 metric report.
- [ ] The matcher and metric APIs are available to detection code without truth access.
- [ ] The ABC baseline and equal-budget comparison report exist.
- [ ] The simulator fidelity and sensitivity note is published.
- [ ] `make verify-phase3` passes and `docs/phases/phase-3-report.md` links the evidence.
- [ ] No open blocker remains; known limitations are recorded.

## 14. Manual demonstration script

The Phase 3 review should show:

```text
1. Generate a 2-day demo dataset with profile A.
   -> dataset manifest, Parquet files, injection and episode counts.

2. Run the evaluation harness in memory.
   -> injection-only and all-truth precision/recall/latency;
      provisional/superseded counts; match table.

3. Run the same dataset through PostgreSQL.
   -> same canonical action-log hash and same metrics.

4. Run the ABC baseline and equal-budget comparison.
   -> value found, counts, cost and interval.

5. Attempt to read sim_truth as the engine role.
   -> permission denied; eval role can read.

6. Inspect the detection holdout seal.
   -> no Phase 3 metric file; access log and frozen config hash present.
```

## 15. Decisions to confirm before implementation

These are implementation defaults, not architecture changes:

1. **Truth storage:** PostgreSQL `sim_truth` is authoritative for demo/DB parity; Parquet is
   the immutable dataset cache used by the headless runner.
2. **Noise profiles:** profile A is the tuning profile; profile B is the shifted evaluation
   profile. Calibration against real WMS data is optional and must be documented if absent.
3. **Episode tolerances:** start with ±2% or ±1 unit quantity tolerance, 15-minute cold-chain
   duration and exact/zone location compatibility; sweep in sensitivity analysis.
4. **Holdout policy:** Phase 3 generates but does not evaluate the detection holdout; Phase 4
   uses calibration only; Phase 7 opens the holdout after pre-registration.
5. **Evaluation performance:** target 10 minutes for the 120-day calibration run on the
   reference container; record a finding if the first implementation misses it.

Any change to the holdout policy, primary metric, truth contract or grants needs an accepted
ADR and should be recorded in `progress.md` under `Blocked` until decided.
