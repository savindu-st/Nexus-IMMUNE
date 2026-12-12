# Evaluation Protocol

**Version 1.0** · **Phase 3** · Normative for evaluation behaviour

`docs/architecture.md` §9 is the architecture. `contracts/` is normative for syntax. This
document is the executable protocol for the simulator, truth store, matcher, metrics,
baseline, datasets, reports and holdout. ADR-0015 and ADR-0016 record the decisions.

## 1. Layers

The evaluation has three layers:

| Layer | Owner | Contents | Engine access |
|---|---|---|---|
| Physical truth | Simulator | Physical balances and append-only mutations | None |
| Observed record | Simulator scan layer | What the WMS/scan stream recorded | Through normal events |
| IMMUNE belief | Twin | Reconstructed balances, obligations and cases | Its own state |

Missing scans, delays, duplicates, wrong scans and source outages change only the observed
record. They never change physical truth. A physical action happens even when its scan is
lost.

The simulator emits producer events through the normal ingestion path. The clock module
emits ticks. The simulator writes only `sim_truth`.

Evaluation replays the immutable dataset in canonical order (`occurred_at, source_id,
source_seq, event_id`). Arrival-order lateness, disorder and recovery remain exercised by the
Phase 2 live path and its tests; the evaluation harness uses `canonical_order=True` so the
canonical result is not perturbed by delivery timing and the 10-minute budget is achievable.

## 2. Failure archetypes

The eight injectable archetypes are:

1. `phantom_receipt` — a receipt scan with no physical stock.
2. `wrong_location_putaway` — product physically in one bin, scanned into another.
3. `sku_substitution` — the wrong GTIN is picked and scanned against a task.
4. `negative_available` — allocation exceeds available stock.
5. `duplicate_serial` — a duplicate receipt record for one physical lot/serial.
6. `cold_chain` — a temperature breach beyond the configured duration.
7. `expiry_drift` — the record has a later expiry than the physical lot.
8. `recurring_shrink` — physical loss over time with no scan.

Every injection has a deterministic ID, a start/end, a severity, an integer value at risk and
a strict parameter map. No free text, operator IDs, employee IDs or device IDs are accepted.
A legitimate-pattern set (slow but valid putaways, bulk moves, planned quarantine,
maintenance freeze, quiet nights) must produce no truth episodes and no cases when noise is
zero.

## 3. Truth episodes

An episode has `episode_id`, `run_id`, `archetype`, `source`, GTIN, `location_key` (a bin or
zone), optional `lot_id`/`serial`, `started_at`, `ended_at`, `severity`,
`value_at_risk_cents`, `injection_id`, `tolerance_version` and a truth hash.

- **Injection episodes** are derived from the injection window. A cold-chain injection becomes
  an episode only after the configured cold-chain duration; a breach shorter than the
  duration produces no episode.
- **Divergence episodes** are contiguous physical-vs-record differences found by sweeping the
  two ledgers at the tick grid. Divergences overlapping an injection episode on the same GTIN
  and lot are folded into it.
- Episodes are append-only in `sim_truth.episode`.
- Tolerances live in `configs/eval/tolerances.v1.yaml`: default quantity bound is
  `max(1 unit, 2% of expected)`, cold-chain duration 15 minutes, exact-or-zone location
  compatibility, pre-grace 2 hours and post-grace 24 hours.

## 4. Dataset contract

A dataset is generated once per `(scenario, seed, noise_profile, split, code_version)` and
cached under `artifacts/datasets/<dataset_id>/`:

```text
manifest.json
config.json
events.parquet
physical_balance.parquet
physical_balance_event.parquet
injections.parquet
episodes.parquet
```

The manifest is canonical JSON with `generated_at` excluded from the manifest hash. It records
the dataset ID, scenario/seed/split, scenario/noise/config/split hashes, code version, lock
hash, event/tick/injection/episode counts, per-file SHA-256 and row counts, truth hash,
source sequences and event/feature schema versions. Changing any sealed truth row changes the
truth hash. Reusing a cached dataset never regenerates it.

Parquet is written and read through DuckDB in this runtime. The dataset contract is the file
layout and hash, not a particular writer library.

## 5. Matcher

A case matches an episode only when all of the following hold:

1. GTIN matches.
2. The case location equals the episode location, or the case is zone-level and the episode
   is in that zone, or the episode is zone-level and contains the case location.
3. The case archetype family is compatible with the episode archetype.
4. Case detection time is within `[episode_start − pre_grace, episode_end + post_grace]`.

Candidate pairs are sorted by `(case detection time, episode start, case ID, episode ID)` and
assigned greedily. A case matches at most one episode. The primary metric matches at most one
case per episode; additional cases are false positives. Detection time is the case's opening
time, not the causative event time.

`SUPERSEDED` cases are excluded from matching and reported separately; they are never false
positives. `DATA_GAP` cases are reported separately from inventory precision. Unresolved
cases remain in the primary precision denominator and are reported; precision excluding them
is reported beside it.

## 6. Metrics

For a scope (injection-only or all-truth):

```text
TP = matched cases (one per matched episode)
FP = resolved unmatched cases
FN = episodes with no matching case
U  = unresolved unmatched cases
precision                    = TP / (TP + FP + U)
precision_excluding_unresolved = TP / (TP + FP)
precision_if_unresolved_fp   = TP / (TP + FP + U)          # lower sensitivity bound
precision_if_unresolved_tp   = (TP + U) / (TP + FP + U)    # upper bound, not a claim
unresolved_rate              = U / (TP + FP + U)
recall                       = matched episodes / total episodes
latency                      = first matching case detection time − episode start
```

The lower bound is the primary metric: unresolved cases are already in the denominator. The
upper bound assumes every unresolved case is a true positive; it is reported as a sensitivity
check and is never a result. Closing an unmatched case moves it from `U` to `FP`; it never
creates a `TP`.

Injection-only and all-truth tables are always reported side by side. Per-archetype tables
report episodes, matched episodes, cases, matched cases, precision and recall with Wilson
intervals. Singleton counts are reported but are not gate evidence on their own.

Intervals: Wilson for proportions; cluster bootstrap by episode for recall and by case for
precision. The bootstrap seed and resample count are recorded in `metrics.json` and the report
manifest. Intervals cover simulator sampling variation, not simulator misspecification.

Negative controls are always reported: detector-free, shuffled labels and random alarms. A
control that beats the real result is a finding, not a hidden result.

## 7. Equal-budget baseline

The ABC baseline counts A monthly, B quarterly and C annually with five minutes per count
including travel, a seeded blind-count error and immediate correction. Labour cost is integer
cents per minute. IMMUNE investigations and random audits receive the same audit minutes as
the ABC arm. The comparison reports counts performed, minutes, cost, value found and bootstrap
intervals. It is a cost model, not a routing simulation, and it never reads engine cases
through the engine role.

## 8. Splits and holdout

`configs/eval/splits.v1.yaml` defines:

| Split | Purpose | Phase 3 use |
|---|---|---|
| Self | baseline fitting, negative controls | Allowed; injection-free |
| Calibration | thresholds, calibrators, policy costs | Allowed; demo and reports |
| Detection holdout | frozen-model evaluation | Generated and sealed; no Phase 3 metrics |
| Learning holdout | Phase 6 learning evaluation | Generated only when needed; sealed |

The harness raises `HoldoutSealedError` for sealed or holdout splits. Generating a holdout
writes `SEAL.json` (dataset ID, manifest hash, split config hash) and `HOLDOUT_ACCESS.log`.
Opening it requires the pre-registered unseal record with the frozen config hash. Any
post-unseal change invalidates the result.

The pre-registration before opening the holdout records the primary metric (case-level
precision), secondary metrics, minimum episodes per archetype, design effect, effective
sample size, multiplicity policy and the equal-budget rule. The concrete numbers are in
[`docs/power-analysis.md`](power-analysis.md). The ~196 eligible-case figure in the
architecture is a lower bound, not a target chosen after looking.

## 9. Reports

`artifacts/reports/<run_id>-<dataset_id>/` contains:

```text
manifest.json      ReportManifest (dataset, truth, metrics and code hashes)
metrics.json       machine-readable report contract
matches.parquet    all-truth and injection-only match rows
report.md          generated from metrics.json; never hand-edited
```

`metrics.json` contains dataset/run/split, manifest and truth hashes, injection-only and
all-truth metrics, by-archetype tables, provisional/promoted/superseded counts, the ABC/random
equal-budget comparison, Wilson and cluster intervals, negative controls, fidelity metadata
and the canonical action-log/state hashes. Reports contain no raw payloads, operator IDs or
free text.

### 9.1 Improvement diagnostics

`immune-eval diagnostics` writes `artifacts/reports/improvements/diagnostics/`:

```text
diagnostics.json   buckets, reconciliation, precision bounds, duplicates, FN coverage, families
cases.parquet      one row per case with its bucket and compatibility flags
manifest.json      counts and diagnostics hash
report.md          generated human-readable summary
```

Every case is classified into exactly one bucket: `matched`,
`duplicate_on_matched_episode`, `no_episode`, `family_mismatch`, `location_mismatch`,
`time_mismatch`, `superseded_candidate`, `data_gap` or `unknown`. The reconciliation requires
`matched + classified_unmatched = total_cases` and `matched = TP`, `unresolved = U`.
Duplicate measurement also reports the precision ceiling under perfect duplicate removal
without changing the metric. FN coverage records observable events, nearby alarms, case
creation and the matcher outcome per unmatched episode. Nothing is auto-closed and no truth
is imported into the engine.

## 10. Commands

```bash
make eval-dataset          # generate or reuse the two-day demo dataset
make eval-demo             # dataset + in-memory evaluation + JSON/Markdown reports
make eval-demo-db          # same dataset through PostgreSQL (truth store and parity)
make eval                  # alias for eval-demo
make eval-perf             # seven-day slice with timings
make eval-perf-14d         # 14-day/100-SKU slice with timings
make eval-perf-120         # 120-day, 400-SKU, one-minute-tick slice
make eval-profile          # 7/14-day profile with top cumulative functions
make eval-diagnostics      # unmatched, duplicate and FN diagnostics
make test-eval             # matcher, truth, simulator, dataset and report tests
make test-eval-diagnostics # diagnostics and case-level calibration tests
make test-eval-invariants  # unresolved-denominator and disposition invariants
make test-eval-perf        # seven-day slice test
make test-perf-budget      # 14-day median-of-three budget
make verify-phase3         # full Phase 3 gate
```

Direct CLI equivalents:

```bash
uv run python -m immune.eval dataset --out artifacts
uv run python -m immune.eval demo --out artifacts
uv run python -m immune.eval run --dataset artifacts/datasets/<dataset_id>
uv run python -m immune.eval diagnostics --scenario configs/scenarios/eval_demo.yaml --out artifacts
uv run python -m immune.eval perf --days 7 --sku-count 100
uv run python -m immune.eval query --dataset artifacts/datasets/<dataset_id> \
  --sql "SELECT archetype, count(*) FROM episodes GROUP BY archetype"
```

## 11. Reproducibility and limits

- The dataset ID is deterministic from the scenario/seed/noise/split/code tuple.
- The manifest hash excludes wall-clock `generated_at`.
- The same dataset produces the same action-log hash in memory and on PostgreSQL.
- Python, NumPy and SimPy seeds are controlled; `PYTHONHASHSEED=0` is set by the Makefile.
- The evaluation runner uses in-memory adapters by default and never writes live metrics.
- The simulator is a model. Fidelity is unproven until calibrated against WMS/pilot data; the
  fidelity note records the calibration source, profile A/B sensitivity and known limits.

## 12. Phase 7 campaign and pooled extension

Phase 7 keeps this document's matcher, truth and metrics contracts and adds a campaign layer:

- One scoring cell per `(section, seed, noise profile)`; arms share the raw detector scores.
- Per-cell `scores.json`, `cell.json` and manifests; a completed cell is reused only when its
  manifest matches.
- Out-of-fold calibrators across the pre-registered calibration seeds; the final calibrator
  is fitted after arm selection and frozen.
- `pooled.json`/`pooled.md` with Wilson and two-level cluster intervals, design effect,
  effective sample size, per-run and per-archetype tables, variants and negative controls.
- Explicit `pass`/`fail`/`finding`/`not_run` gates. The detection holdout is opened only by
  the signed `make eval-holdout` command.

The normative Phase 7 protocol is [`evaluation-at-scale.md`](evaluation-at-scale.md). Phase 3–6
golden hashes and report shapes are unchanged.

## 13. Phase 8 note

Phase 8 does not re-run, re-score or reopen the Phase 7 detection or learning holdouts. The
Phase 7 statistical report remains the signed evidence. The demo evaluation report
(`make eval`) is demo evidence; it is not a new holdout result and cannot be used to revise the
Phase 7 precision, count-efficiency, shift, learning or performance findings. The pilot
dashboards and alerts are operational signals, not evaluation gates.
