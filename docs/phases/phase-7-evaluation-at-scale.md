# Phase 7 — Evaluation at Scale: Implementation Plan

**Version 1.1** · **2026-12-08**

| Field | Value |
|---|---|
| Status | **Evaluated** — protocol, campaign, statistics, holdout guard, recovery and replay are implemented; calibration and the powered holdout were evaluated once. Primary precision **failed** and profile-B shift is a finding; several secondary evidence items and Docker drills remain `not_run`. See `docs/phases/phase-7-report.md` |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1, §9.5–9.8, §10, §11, §13 |
| Phase | 7 — Evaluation at scale |
| Entry state | Phases 0–6 verified and committed at `661ca9e`; migration head `0017`; detection and learning holdouts sealed; Phase 6 report signed off 2026-12-08 |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 7 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 7 is where IMMUNE stops producing promising slices and starts producing defensible
> evidence. It pre-registers the protocol, generates a powered holdout, opens the detection
> holdout once, runs multi-seed campaigns and ablations, attacks the system with stress and
> chaos, exercises archive restore and DLQ replay, and publishes the result with confidence
> intervals — including negative results.
>
> Phase 7 does **not** add product UI, pilot security, real-WMS writes, new detector families
> or a new event contract. It must not tune on the detection holdout, reopen a sealed split
> without a signed record, or turn a missing environment check into a claimed pass.

## 1. Objective

Deliver a reproducible, pre-registered evaluation at scale and prove the system survives
stress:

- Freeze the protocol, primary metric, thresholds, power analysis, minimum episode count,
  design effect, multiplicity policy and distribution-shift limits **before** the detection
  holdout is opened.
- Generate a powered detection holdout with at least **300 eligible episodes pooled** and at
  least **30 episodes per archetype**, seal it, then open it exactly once under a signed
  unseal record that names the dataset, manifest, truth and config hashes.
- Run calibration, self, shift and holdout campaigns across pre-registered seeds, scenarios,
  noise profiles and ablation arms in a process pool, with deterministic ordering and
  per-cell manifests.
- Report pooled case-level precision and recall with Wilson and two-level cluster-bootstrap
  intervals, the observed design effect and effective sample size, per-archetype tables,
  injection-only and all-truth metrics side by side, and every gate with an explicit
  pass/fail/finding status.
- Control overfitting with out-of-fold calibrator fitting, a frozen final arm, pre-registered
  multiplicity, negative controls, held-out archetype variants and a legitimate-pattern set.
- Prove robustness under 40% missing scans, duplicates, out-of-order and late events, source
  outages, quiet nights, delayed sensor batches, 50–100× load, process kills, database
  restarts, lost notifications and a lost WMS acknowledgement.
- Exercise archive-before-delete, archive restore and replay, DLQ replay and projection
  rebuild, and close the Phase 2 recovery follow-ups.
- Produce a run manifest and a replay-verification command; two identical replays must produce
  the same canonical action-log and evidence hashes.
- Bring the full reference workload under the 10-minute target or publish a measured finding
  with a remediation plan and an explicit decision.
- Decide the deferred Phase 6 scale work — a dedicated learning worker and an online audit
  scheduler — on measured evidence, not by assumption.
- Publish negative results unchanged.

## 2. Entry conditions and Phase 6 carry-over

Phase 7 starts only when `docs/phases/phase-6-report.md` is verified and signed off and both
holdouts are still sealed.

| Existing state | Phase 7 treatment |
|---|---|
| Phase 6 verified; migration head `0017`; 81 DB tests and `immune:phase6` probes pass | Input. Phase 7 adds migration `0018` for operations evidence only; no learning schema change |
| `docs/power-analysis.md` fixes the primary metric, ≈0.85 planning value, ±0.05 target half-width, 1.5 design effect and 300 eligible episodes | Consume as the planning baseline; freeze the concrete Phase 7 numbers in a new protocol before unseal |
| `configs/eval/splits.v1.yaml` defines `detection_holdout` days 91–120, seed 2027, sealed | Keep the split definition unchanged; do not edit it after a seal exists |
| Detection holdout `ds-c879e431951359d8873f` is a 2-day, 8-injection slice with `SEAL.json` and `HOLDOUT_ACCESS.log` | Keep sealed and unused. It is **not** powered for the 300-episode target; Phase 7 generates the primary powered holdout under a frozen protocol |
| `src/immune/eval/splits.py` refuses every sealed split; `open_learning_holdout()` is the only gated opener | Add a separate `open_detection_holdout()` with a signed unseal record; keep the default refusal |
| `src/immune/eval/dataset.py` generates one `(scenario, seed, noise, split, code)` dataset and caches it immutably | Reuse; campaign cells override seed/run_id and never regenerate a cached dataset |
| `src/immune/eval/harness.py` runs one dataset in memory or PostgreSQL with canonical order | Reuse per cell; add a campaign layer, not a second engine |
| `src/immune/eval/detection.py` runs scoring, labels, in-run calibration, the tournament and evidence | Split scoring from calibration; fit calibrators out-of-fold across campaign cells; keep the Phase 4 wrapper and golden hashes unchanged |
| `configs/detectors/tournament.v1.yaml` pre-registers arms, Holm–Bonferroni, seeds `[17, 23]` | Extend the campaign to the pre-registered seed matrix; select and freeze one final arm before unseal |
| `src/immune/eval/stats.py` has Wilson and one-level cluster bootstrap | Add two-level run/episode bootstrap, design effect and effective sample size; keep the existing helpers |
| `src/immune/eval/detection_report.py` writes per-run JSON/Markdown/manifest | Add campaign and pooled report writers; per-run reports remain the atomic evidence |
| `src/immune/eval/learning.py` compares learning-on, frozen and strong baseline; learning holdout gated | Run at scale; open the learning holdout only under its own signed protocol, otherwise label the result exploratory |
| `src/immune/eval/triage.py` produces the equal-budget curve | Scale the curve across seeds and report confidence intervals |
| `application/event_time_runner.py` saves a dead-letter fingerprint on a processing error | Add replay, retention and rebuild commands around the existing log; do not hide poison events |
| `ingestion.raw_event_archive` metadata exists, but there is no archive writer or restore path | Implement archive-before-delete and restore/replay; `ops.retention_policy` already exists |
| `ops.dead_letter` exists with `resolved_at`, but no replay command and no `immune_app` grant | Add replay, attempt tracking, resolution codes and least-privilege grants in `0018` |
| `ingestion.state_snapshot` and the PostgreSQL runtime store support restart | Exercise kill/restart and projection rebuild; no online swap |
| Phase 2 records `BOUND_EXCEEDED` but the archive-backed rebuild and literal kill-between-snapshot-and-cursor drill are open | Close both in Phase 7 with tests and runbook evidence |
| Compose stack is healthy at `0017`; no chaos drills, DB restart drill or lost-notification drill | Add `immune:phase7` and a chaos script; record Docker unavailability explicitly |
| CI has lint/type/db/eval/detection/triage/learning/recovery/perf/compose/security jobs | Add `phase7` and `replay`; a Docker-only chaos job is nightly/optional |
| Event contract v1 is frozen; `sim_truth` is sealed by grants | No event change; keep truth isolated in the evaluation harness only |

### 2.1 Phase 6 follow-ups that Phase 7 must not inherit

- The **learning holdout remains sealed**. Opening it requires a separate decision and a
  signed access record. A calibration-only learning result is labelled exploratory.
- The Phase 6 demo report is **not** the learning holdout and does not show learning lift.
  Phase 7 must not present it as scale evidence.
- A dedicated learning worker and production online audit scheduler are **deferred decisions**.
  Phase 7 either implements them or records a measured deferral to Phase 8.
- The demo audit frame is derived from case geography. The eligible-location frame remains
  Phase 8 production work; Phase 7 reports the limitation.
- A full physical/observed lot-expiry ledger is **not** required for Phase 7. The all-truth
  sweep still reconstructs quantity and negative-available differences only; record this as a
  diagnostic limitation, not a silent change to the truth contract.
- Real-WMS writes remain disabled by ADR-0022. Chaos uses the deterministic stub.
- The UI remains minimal. Phase 7 adds no product screen; campaign reports are file artifacts.

## 3. Scope

### 3.1 In scope

- Pre-registration, recall-gate derivation, holdout unseal ADR and access log.
- Powered holdout generation, sealing, power verification and one-time opening.
- Calibration, self, shift and holdout campaign datasets across seeds and noise profiles.
- Campaign orchestration, process-pool execution, resume, caching and per-cell manifests.
- Pooled statistics: Wilson, two-level cluster bootstrap, design effect, effective sample size,
  per-archetype tables, multiplicity and gate evaluation.
- Out-of-fold calibrator fitting and a frozen final detector arm.
- Distribution shift, held-out archetype variants, legitimate-pattern controls and negative
  controls.
- Ablations: innate only → Stage 1 → Isolation Forest → zoo → meta-calibrator → learning
  on/off → capacity-constrained triage.
- Stress and chaos: missing scans, duplicates, out-of-order/late events, source outage, quiet
  nights, delayed batches, 50–100× load, process kills, database restarts, notification loss
  and WMS acknowledgement loss.
- Archive-before-delete, retention dry-run, archive restore/replay, DLQ replay and projection
  rebuild.
- Performance work toward the <10-minute full reference workload, with measured evidence.
- Run manifest, replay verification and container/dependency provenance.
- Migration `0018` for recovery-drill evidence and dead-letter replay fields.
- ADRs, protocol documentation, Phase 7 report, runbook updates, Make targets and CI jobs.

### 3.2 Out of scope

- A new public API, OpenAPI contract change or UI feature. Campaign reports are file artifacts;
  the Query contract is unchanged.
- New detector families, new archetypes, a new event type or any event-contract change.
- Truth-contract changes beyond the existing strict injection parameter map used for
  held-out variant tags.
- Tuning on the detection holdout after it opens; post-unseal matcher, tolerance or config
  changes.
- Product UI, pilot packaging, OIDC, TLS, secret manager, backup/PITR and external audit
  anchoring (Phase 8).
- Real-WMS reads or writes (Phase 8, ADR-0022).
- Online projection swap, multi-warehouse, broker, cluster deployment or multi-tenant routing.
- Automatic deletion of the event log in the demo. Retention is operator-run and dry-run by
  default; the application role never receives `DELETE`.
- A new database role. Retention uses a separate maintenance credential, not `immune_app`.
- A full physical/observed lot-expiry ledger. It stays a recorded Phase 8 decision.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event timestamps; simulated time only.
- Seeds and campaign cells are pre-registered. The unit of power is the **episode**, not the
  seed, case or event.
- The primary holdout uses one frozen seed (`2027`) with 40 injections per archetype and
  verifies at least 300 eligible pooled episodes before unseal. Two replication seeds
  (`2031`, `2032`) estimate run-to-run variation and are reported separately; they are not
  pooled into the primary gate.
- Calibration uses 10 pre-registered seeds: the Phase 4 seeds `42`, `43` plus `101`–`108`.
- The campaign matrix is the source of truth. A cell is identified by
  `(protocol_hash, scenario_hash, seed, noise_hash, arm, code_version)`.
- Process-pool workers use `spawn`, `PYTHONHASHSEED=0` and single-thread BLAS. Results are
  merged in sorted cell order, never completion order.
- Dataset caches are immutable. A changed dataset requires a new dataset ID and a new
  manifest; a cached dataset is never edited.
- Money is integer cents; probabilities, scores and intervals use `Decimal` or deterministic
  float aggregation where the existing evaluation code already does so. No floats enter a
  hashed domain record.
- `frozen` remains the detection-evaluation mode. No learning checkpoint or promotion runs
  during a frozen holdout evaluation.
- Reports contain no operator, employee, user, device or customer identifiers, no free text
  and no raw truth rows.
- Docker is required for database-restart and Compose chaos. If it is unavailable, the
  in-process deterministic faults run and the Docker-only drills are recorded as **not run**.
- The reference container is the reproducibility boundary. Wall-clock performance is reported
  with host information and is not silently compared across hardware.

### 3.4 Tooling and dependencies

No new runtime service is required for the core campaign:

| Existing tool | Phase 7 use |
|---|---|
| Python `concurrent.futures` (`spawn`) | Process pool across seeds, scenarios, profiles and arms |
| NumPy / SciPy / scikit-learn | Existing scoring, bootstrap and calibration only |
| DuckDB / Parquet | Dataset cache, archive files, campaign result tables |
| SQLAlchemy Core / psycopg | Migration `0018`, archive metadata, DLQ replay, recovery records |
| pytest / Hypothesis | Statistics, campaign determinism, chaos and recovery tests |
| `cProfile` / timing counters | Full-workload performance profile |
| existing `uv`, Ruff, mypy, import-linter | Gate and dependency rule |
| Docker Compose | `immune:phase7`, DB restart, notification-loss and WMS-ack-loss drills |

A dedicated learning worker is **conditional**. The default is to keep checkpoint execution
in the existing worker if the measured day-boundary and audit-scheduler load is acceptable;
otherwise Phase 7 implements a separate worker. Either outcome is recorded as an ADR.

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D7.1** | Pre-registered protocol and detection-holdout unseal ADR | Protocol hash, signed unseal record, access log, default-refusal test |
| **D7.2** | Powered holdout and campaign datasets | ≥300 eligible pooled episodes, ≥30 per archetype, sealed manifests and truth hashes |
| **D7.3** | Campaign runner | Per-cell manifests, process-pool determinism, resume, failed-cell reporting |
| **D7.4** | Pooled statistics and gate report | Wilson and two-level bootstrap CIs, design effect, ESS, multiplicity, per-archetype tables |
| **D7.5** | Out-of-fold calibration and frozen tournament arm | Fold tests, no in-sample calibrator, frozen artifact hashes |
| **D7.6** | Shift, variants, legitimate patterns and negative controls | Profile-B report, variant table, zero-noise legit test, controls |
| **D7.7** | Ablations and learning/triage scale | Ablation report, learning-on/off comparison, equal-budget curve with CIs |
| **D7.8** | Stress and chaos evidence | Missing-scan, duplicate, disorder, outage, load, kill, restart, notification and WMS-ack drills |
| **D7.9** | Archive, retention, DLQ replay and projection rebuild | Restore hash equality, DLQ resolution, rebuild hash equality, runbook |
| **D7.10** | Performance evidence | Full reference workload timing and memory, or a measured finding |
| **D7.11** | Reproducibility manifest and replay verification | Campaign manifest, two-replay hash equality, `make verify-replay` |
| **D7.12** | ADRs, protocol, report and documentation | ADR-0027..0030, `docs/evaluation-at-scale.md`, Phase 7 report |
| **D7.13** | Verification gate and CI | `make verify-phase7`, CI `phase7`/`replay`, `immune:phase7` Compose |

### Phase 7 exit gate

- [ ] The protocol, primary metric, recall gate, multiplicity, shift limits, campaign matrix
      and holdout dataset identity are frozen and hashed **before** the detection holdout is
      opened.
- [ ] The powered holdout has at least 300 eligible pooled episodes and at least 30 episodes
      per archetype; it is sealed, then opened once with a signed unseal record and an access
      log. The old 2-day slice remains sealed and unused.
- [ ] No post-unseal change is made to the config, matcher, truth contract or calibration.
- [ ] The campaign runner produces deterministic per-cell manifests; sequential and
      process-pool executions of the same matrix produce identical hashes.
- [ ] Primary precision is reported pooled across the holdout with a two-level cluster
      bootstrap 95% interval; the point estimate is ≥0.80, or the gate is recorded as failed,
      the negative result is published, and a continue/cut decision is recorded.
- [ ] The recall gate value was fixed before unseal and is met, or the failure is published;
      median detection latency is <24 simulated hours and p90 is reported.
- [ ] Safety at scale: zero unapproved stock writes and 100% evidence cards across the
      campaign; no operator, employee, user or device identifiers in events, reports or logs.
- [ ] Count efficiency is reported with an interval; the 95% lower bound on the value gain is
      >0 for the pre-registered gate, or the negative result is published.
- [ ] Calibration Brier score is no worse than the uncalibrated max-score baseline on the
      holdout; ECE and bin counts are reported.
- [ ] Observed design effect and effective sample size are reported; if the observed design
      effect exceeds the pre-registered 1.5, the run is recorded as underpowered rather than
      overclaimed.
- [ ] Distribution shift is reported separately: profile-B precision drop ≤10 points and
      recall drop ≤15 points, or the excess is a published finding.
- [ ] Held-out archetype variants and the legitimate-pattern set are reported; every negative
      control (random alarms, shuffled labels, detector-free) is reported and none is hidden
      if it beats the real result.
- [ ] Ablations are reported with Holm–Bonferroni-adjusted multiplicity; each increment
      either earns its place or is disabled with a published reason.
- [ ] The learning-on/frozen/strong-baseline scale report is published; the learning holdout
      is opened only under its own signed protocol, otherwise the result is labelled
      exploratory.
- [ ] The equal-budget triage curve is reported at scale with confidence intervals; a negative
      finding is published unchanged.
- [ ] Stress and chaos pass without crash or data loss: 40% missing scans, duplicates,
      out-of-order and late events, source outage, quiet nights, delayed batches, 50–100×
      load, process kill, database restart, lost notification and lost WMS acknowledgement.
      The Docker-only drills are required for a full pass; if Docker is unavailable they are
      recorded `not_run` and the gate is explicitly partial.
- [ ] Archive-before-delete writes a hash-verified archive; restore/replay from the archive
      produces the identical canonical hash; retention is dry-run by default and test
      deletion never removes an unarchived row.
- [ ] DLQ replay resolves recovered events idempotently; a repeated poison event stays visible
      with an attempt count and a resolution code; no silent deletion.
- [ ] Projection rebuild and end-of-run incremental-versus-replay equality pass; two identical
      replays produce identical canonical action-log and evidence hashes; in-memory and
      PostgreSQL adapters agree on the same dataset.
- [ ] The full reference workload is measured; it is ≤10 minutes on the reference container, or
      a measured finding and remediation decision are recorded.
- [ ] The campaign manifest records protocol/config/seed/artifact/dataset/dependency/container/
      schema hashes; `make verify-replay` passes.
- [ ] No detector, learning, application, worker or policy module imports `immune.eval` or
      `sim_truth`; database grants deny truth to the engine; reports contain no identifiers.
- [ ] `make verify-phase7` passes; CI jobs and branch-protection entries are added; Compose is
      recorded as passed or explicitly not run.
- [ ] `docs/phases/phase-7-report.md` publishes the evidence, negative results and limitations.

The gate is met by evidence in `docs/phases/phase-7-report.md`, not by this plan.

## 5. Work breakdown

### 5.1 Pre-registration and holdout unseal (PRE)

- **PRE1 — protocol.** Add `configs/eval/phase7_protocol.v1.yaml` with the primary metric,
  primary gate, recall-gate rule, latency gate, count-efficiency gate, calibration gate,
  distribution-shift limits, multiplicity policy, negative controls, bootstrap seed and
  resample count, campaign matrix hash and holdout dataset identities. Hash the canonical
  config before unseal.
- **PRE2 — recall gate.** Derive the recall target from the calibration-split point estimate
  minus 10 points, rounded to the nearest 5 points, with a floor of 0.50. Record the resulting
  number in the protocol before the holdout opens. Do not choose it after seeing holdout data.
- **PRE3 — unseal ADR.** Add ADR-0027 (pre-registration and detection-holdout unseal) with
  the dataset IDs, manifest hashes, truth hashes, split config hash, code version, frozen
  config hashes, matcher/tolerance versions and the sign-off roles
  (`evaluation_owner`, `project_owner`).
- **PRE4 — detection unseal guard.** Add `open_detection_holdout(dataset_dir, protocol_hash,
  signoff_role, ...)` analogous to `open_learning_holdout()`. It writes
  `DETECTION_UNSEAL.json` and a `HOLDOUT_ACCESS.log` entry. `assert_evaluable` still refuses
  every sealed split by default; only an explicit campaign holdout path may open it.
- **PRE5 — freeze the arm.** Record the selected tournament arm, baseline/innate/family
  artifact IDs, calibrator artifact IDs, feature schema hash and config hashes. The holdout
  uses only these frozen artifacts. No family, threshold or calibrator is selected after
  unseal.
- **PRE6 — learning-holdout decision.** Decide whether to open the learning holdout under the
  existing pre-registered protocol. If yes, record a separate signed access record and run
  the learning arms. If no, record the blocker and label the learning scale result exploratory.
- **PRE7 — default-refusal tests.** Tests assert that calibration, demo and detection
  evaluation paths cannot open or read the detection holdout; a refused attempt writes an
  access-log record and raises `HoldoutSealedError`.

**Acceptance:** protocol hash committed before access; unseal record signed; holdout refusal
and access tests pass; calibration paths never set `holdout_read=true`.

### 5.2 Powered holdout and campaign datasets (DATA)

- **DATA1 — powered holdout scenario.** Add a pre-registered holdout scenario with 30 days,
  120 SKUs, one-minute ticks, 40 injections per archetype (320 planned), all eight
  archetypes and the full legitimate-pattern set. Use the existing `detection_holdout` split
  and seed `2027`; do not edit `splits.v1.yaml`. Add a profile-A dataset for the primary gate
  and a profile-B dataset for the shifted report.
- **DATA2 — replication holdout.** Generate profile-A and profile-B datasets for seeds
  `2031` and `2032` under the same frozen protocol. Keep them sealed until the same unseal
  record opens them; report run-to-run variation separately. The split's `seeds` list is
  planning metadata; the protocol names the replication seeds and `splits.v1.yaml` stays
  unchanged.
- **DATA3 — power check.** Before unseal, count injection episodes and all-truth divergence
  episodes. Require ≥300 eligible pooled episodes and ≥30 injection episodes per archetype.
  If short, regenerate with a pre-registered higher injection count; do not evaluate the
  short dataset.
- **DATA4 — calibration campaign datasets.** Generate 10 pre-registered calibration seeds
  (`42`, `43`, `101`–`108`) on the powered 30-day, 80-SKU, 30-injection-per-archetype
  scenario with profile A. Each cell overrides `seed` and `run_id`; the base YAML remains the
  template.
- **DATA5 — self and legitimate datasets.** Add a longer injection-free self scenario
  (60 days, 80 SKUs, one-minute ticks, all legitimate patterns, profile A) for baseline
  fitting and negative controls. Keep the existing `eval_legitimate` slice for regression
  comparability.
- **DATA6 — shift datasets.** Generate profile-B calibration datasets for three
  pre-registered seeds and held-out-variant campaign cells. Tune only on profile A. Variant
  tags come from a campaign-level config map, not a new event or truth field.
- **DATA7 — reference workload.** Add a `configs/scenarios/eval_reference_120d.yaml` with
  400 SKUs, 120 days, one-minute ticks and demand scaled to ~720k inventory events plus
  ~173k ticks. Record actual event/tick counts in the manifest; do not infer them from the
  SKU count.
- **DATA8 — manifest integrity.** Every dataset records scenario/noise/split/config hashes,
  code version, lock hash, event/tick/injection/episode counts, per-file SHA-256 and truth
  hash. Reusing a cache verifies the manifest; a mismatch stops the cell.

**Acceptance:** power counts recorded; seals and access logs written; no holdout metric
before unseal; dataset cache is immutable.

### 5.3 Campaign orchestration and process pool (CAMP)

- **CAMP1 — campaign spec.** Add a pure `CampaignSpec` value object for protocol hash,
  scenario paths, seeds, noise profiles, arms, output root, resume mode and worker count. It
  validates the matrix against the protocol and produces a deterministic `campaign_id`.
- **CAMP2 — cell identity.** A cell ID is a UUIDv5 over
  `(campaign_id, scenario_hash, seed, noise_hash, arm, code_version)`. The per-cell report
  directory is deterministic. A completed cell is skipped only when its report manifest hash
  matches.
- **CAMP3 — runner.** Add `immune.eval.campaign` and `immune-eval campaign`. The runner
  generates or loads the dataset, runs the arm, writes the per-cell report, and returns a
  compact result summary. It never writes live metrics or production tables.
- **CAMP4 — process pool.** Use `concurrent.futures.ProcessPoolExecutor` with the `spawn`
  start method; one cell per process; sorted task submission; sorted result merge. Set
  `PYTHONHASHSEED=0`, single-thread BLAS and a per-cell seed. A worker crash is a failed
  cell, not a silent omission.
- **CAMP5 — resume and failure.** Completed cells are reused; failed cells are retried once
  and then recorded with a reason. The campaign report lists attempted, completed, failed,
  skipped and reused cells. `--resume` never rewrites a completed manifest.
- **CAMP6 — CLI.** Add `--protocol`, `--matrix`, `--out`, `--workers`, `--resume`,
  `--calibration-only`, `--shift-only`, `--holdout` and `--dry-run`. `--holdout` requires the
  unseal record and the explicit sign-off flag; there is no implicit holdout mode.
- **CAMP7 — campaign manifest.** Write a `CampaignManifest` with matrix, protocol and config
  hashes, dataset IDs and manifests, seeds, noise profiles, arms, code/lock versions,
  container digest if available, timings and per-cell action-log/state hashes.
- **CAMP8 — no live interference.** The campaign runner uses in-memory adapters by default and
  a dedicated evaluation database only when explicitly configured. It never touches the live
  API or the demo database.

**Acceptance:** sequential and process-pool runs produce identical per-cell and pooled
hashes; resume is idempotent; failed cells are visible; no live writes.

### 5.4 Pooled statistics, design effect and multiplicity (STAT)

- **STAT1 — pooled counts.** Pool TP/FP/FN/unresolved/superseded/data-gap counts across runs
  for the primary precision and recall. Report pooled counts, per-run rates and the
  equal-weight run mean; the pre-registered primary is the pooled count estimate.
- **STAT2 — two-level cluster bootstrap.** Resample runs with replacement, then clusters
  within each selected run. For precision, a cluster is the matched episode or the unmatched
  case; for recall, a cluster is an episode. Use 2,000 resamples and seed `7` unless the
  protocol freezes a different value. Report the 2.5th/97.5th percentiles.
- **STAT3 — design effect and ESS.** Compute
  `deff = var_cluster / var_srs` with `var_srs = p(1-p)/n` (or the Wilson variance when
  `p` is 0 or 1) and `n_eff = n / deff`. Report the observed design effect, the planning
  value 1.5 and the effective sample size. If `deff > 1.5`, record the run as underpowered
  for the planning target; do not widen the claim silently.
- **STAT4 — Wilson intervals.** Report Wilson intervals per run and on pooled counts beside
  the primary cluster interval. The cluster interval is primary; Wilson is the conservative
  cross-check.
- **STAT5 — multiplicity.** Use Holm–Bonferroni over the pre-registered secondary metrics and
  ablation comparisons, `alpha = 0.05`. The primary gate is a single pre-registered test and
  is not adjusted. The detector tournament keeps its own pre-registered Holm rule; Phase 7
  reports both the tournament-adjusted and campaign-adjusted results.
- **STAT6 — missing data.** Report unresolved cases in the primary denominator,
  precision excluding unresolved, superseded cases separately, data-gap cases separately,
  censored learning cases and failed campaign cells. Never silently drop a cell.
- **STAT7 — gate evaluator.** Add `gates.json` with `pass`, `fail`, `finding` or `not_run` for
  every gate, the point estimate, interval, threshold and a reason code. A missing check is
  `not_run`, never `pass`.
- **STAT8 — report writer.** Add `pooled.json` and `pooled.md`, generated from machine-
  readable per-cell results. The Markdown is never hand-edited.

**Acceptance:** known-population tests for design effect and ESS; bootstrap reproducibility;
Holm adjustment fixture; gates cannot default to pass; per-archetype single-digit counts are
reported but not gated.

### 5.5 Out-of-fold calibration and detector tournament (TOUR)

- **TOUR1 — split scoring from calibration.** Refactor `evaluate_detection` into a scoring
  stage (features, detectors, labels, evidence) and a calibration stage (fit/apply
  calibrators, tournament). Keep the existing function as a wrapper so Phase 4–6 reports and
  golden hashes are unchanged.
- **TOUR2 — out-of-fold folds.** Partition the 10 calibration seeds into 5 folds of 2 seeds.
  For each fold, fit per-family calibrators on the other 8 seeds and calibrate the held-out
  2. Pool out-of-fold calibrated results for tournament metrics. After selection, fit the
  final calibrator on all 10 calibration seeds and freeze it.
- **TOUR3 — baseline fit.** Fit the hierarchical baseline once on the self split and reuse the
  content-addressed artifact for all calibration and holdout cells. Do not refit on
  calibration or holdout data.
- **TOUR4 — tournament at scale.** Run the pre-registered arms across the calibration matrix,
  pool metrics, apply the tournament's Holm rule and select one final arm. Report every arm,
  including disabled families and underpowered results.
- **TOUR5 — freeze.** Record the selected arm, calibrator artifact, baseline/innate/family
  artifacts, feature schema and config hashes in the protocol/unseal record. The holdout
  runner rejects any artifact not in the freeze.
- **TOUR6 — no post-hoc family.** A family added after the freeze is a protocol violation, not
  a campaign cell. The test asserts the holdout arm set equals the frozen set.

**Acceptance:** out-of-fold calibrator test; no in-sample calibration in the primary
tournament; artifact freeze; tournament selection reproducible; Phase 4 wrapper hash
unchanged.

### 5.6 Distribution shift, variants and negative controls (SHIFT)

- **SHIFT1 — profile shift.** Tune on profile A and evaluate on profile B with the same frozen
  arm and calibrator. Report in-distribution and shifted precision/recall with intervals and
  the pre-registered maximum drops (10 points precision, 15 points recall).
- **SHIFT2 — held-out variants.** Add a campaign-level variant map that supplies
  deterministic tags to the existing strict injection parameter map: partial phantom receipt,
  legitimately slow putaway, ambiguous substitution, sensor outage and quiet night. Do not add
  an event field or a truth column; the episode archetype stays the same and the variant is a
  report dimension.
- **SHIFT3 — legitimate patterns.** Run the injection-free legitimate set with zero noise and
  assert no truth episodes and no cases. Run it with profile noise and report any false
  alarms; a legitimate-pattern false alarm is a finding.
- **SHIFT4 — negative controls.** Run random alarms matched to the real alarm count, shuffled
  labels within run and a detector-free arm. Report precision, recall and intervals. A
  control that beats the real result is a finding, not a hidden row.
- **SHIFT5 — sensitivity.** Sweep quantity tolerance, grace windows, cold-chain duration and
  noise-profile parameters on calibration only. Report whether gate conclusions are stable.
  State that the intervals cover simulator sampling variation, not simulator misspecification.

**Acceptance:** zero-noise legit test; variant table; shift drops with intervals; controls
reported; sensitivity table.

### 5.7 Ablations and learning/triage scale (ABL)

- **ABL1 — detector ablations.** Evaluate the pre-registered arms: innate only, Stage 1
  residuals, Stage 1 + Isolation Forest, full zoo, meta-calibrator. The optional V-detector
  and clonal selection remain research spikes, disabled by default, and are included only if
  they earn their place under the same rule; a not-run result is reported.
- **ABL2 — learning arms.** Compare learning-on, frozen and strong baseline at scale with the
  same world, label delay, audit budget and seeds. If the learning holdout is not opened,
  label the result calibration-only exploratory and record the blocker.
- **ABL3 — triage scale.** Run the capacity-constrained triage curve across seeds and budget
  points (`0.00`, `0.05`, `0.10`, `0.20`), with the ABC and random arms paying the same
  minutes. Report value found, counts, cost, false-quarantine cost and intervals. Report the
  control-quality secondary metrics (count yield, action effectiveness, reconciliation rate)
  without turning them into a gate.
- **ABL4 — complexity cost.** Record runtime, alarms per case, evidence completeness and
  false-positive budget per increment. An increment that does not improve the pre-registered
  metric within its interval is disabled or reported as not earning its place.
- **ABL5 — final report.** One ablation table with adjusted multiplicity and a plain
  negative-result statement for every increment that failed.

**Acceptance:** ablation matrix complete; learning holdout status explicit; triage curve with
CIs; no increment added after the freeze.

### 5.8 Stress and chaos (CHAOS)

- **CHAOS1 — stress profiles.** Add a pre-registered chaos noise profile: 40% scan miss,
  10% duplicates, 2% wrong scans, 60-minute sensor latency, 60% source-outage rate with
  180-minute outages, 5% correction rate, quiet nights and delayed sensor batches.
- **CHAOS2 — disorder and late events.** Exercise out-of-order events within and beyond the
  watermark, `supersedes_event_id` corrections, late corrections and source recovery. Compare
  live-arrival final state to canonical replay; they must converge.
- **CHAOS3 — 50–100× load.** Generate a bounded burst at 50× and 100× the reference event
  rate. Measure throughput, p95 processing latency, backpressure (`429`/`503` with retry
  metadata), dead-letter depth and memory. The run must not lose acknowledged events.
- **CHAOS4 — process kill.** Inject a crash before the state/cursor transaction commits (or
  kill the worker at the equivalent boundary), restart from the previous snapshot and cursor,
  and verify no acknowledged event is lost and the state hash equals the reference.
- **CHAOS5 — database restart.** Restart PostgreSQL in Compose, wait for readiness, and verify
  the worker reconnects, resumes from the cursor and does not duplicate events.
- **CHAOS6 — notification loss.** Disable `LISTEN/NOTIFY` or drop notifications in a test
  double; the safety poll must catch up without a stall. Record a notify-fallback metric.
- **CHAOS7 — WMS acknowledgement loss.** Make the stub WMS apply the write and lose the
  acknowledgement. The control writer must record `control.unknown`, query before retry, and
  never create a second command for the same approval. Reconciliation must close the command.
- **CHAOS8 — end-of-run equality.** Incremental state equals full replay state; two identical
  replays produce the same canonical action-log and evidence hashes; in-memory and PostgreSQL
  adapters agree on the same dataset.
- **CHAOS9 — evidence.** A `scripts/phase7_chaos.sh` orchestrates the Docker drills and writes
  a machine-readable result file. In-process deterministic tests cover everything that does
  not need Docker. Docker-only drills are recorded as `not_run` when the daemon is absent.

**Acceptance:** no crash or acknowledged-event loss; cursor/snapshot recovery; notify fallback;
WMS reconciliation; hash equality; evidence file.

### 5.9 Archive, retention, DLQ replay and projection rebuild (REC)

- **REC1 — archive writer.** Add an archive job that selects a closed offset range from
  `ingestion.event_log`, writes a Parquet file with offsets, canonical event JSON, canonical
  hash, occurrence/ingest times and late flag, computes SHA-256, writes under
  `artifacts/archive/<run_id>/<from>-<to>.parquet`, and inserts a verified
  `ingestion.raw_event_archive` row. The job is idempotent on `(run_id, from_offset,
  to_offset)` and verifies the file after writing.
- **REC2 — retention.** Read `ops.retention_policy`; default `raw_event` retention is 90 days.
  The command is **dry-run by default**. Before deleting a batch, assert an archive covers
  every offset and the SHA verifies. Delete only archived rows, in batches, with a maintenance
  credential. `immune_app` never receives `DELETE`. Write one recovery-drill record per batch.
- **REC3 — restore and replay.** Read the archive, verify the SHA, reconstruct the event
  stream and replay it. For a database restore, insert into a fresh database with
  `OVERRIDING SYSTEM VALUE` to preserve offsets, then replay and compare the canonical
  action-log and state hashes. The original run is never mutated.
- **REC4 — DLQ replay.** Resolve a dead-letter offset from `event_log`, or from the archive if
  retention removed it. Re-process the event idempotently. On success, set `resolved_at` and
  `resolution_code='replayed'`; on a repeat deterministic failure, increment
  `replay_attempts`, set `resolution_code='poison'`, keep the row open and alert. Record a
  recovery-drill row. Never delete a dead letter.
- **REC5 — projection rebuild.** Rebuild normalized twin rows and feature windows from offset
  zero into a fresh runtime or schema, compare the state hash to the reference, and record the
  drill. An online swap is Phase 8; the Phase 7 evidence is a headless rebuild plus a runbook
  maintenance-window procedure.
- **REC6 — `BOUND_EXCEEDED`.** Exercise the Phase 2 bound: a correction beyond
  `max_correction_replay` records `BOUND_EXCEEDED`, and an archive-backed rebuild produces the
  expected state. Do not extend the bound casually.
- **REC7 — kill-between-snapshot-and-cursor.** Add the literal fault injection that Phase 2
  recorded as a follow-up. Crash before the state/cursor transaction commits, restart from the
  previous snapshot and cursor, replay, and assert equality.
- **REC8 — operations CLI.** Add `immune-maintenance` with `archive`, `restore`, `retention`,
  `dlq-replay` and `rebuild` subcommands. Every command writes a recovery-drill record and an
  audit entry; no command logs a raw payload or an identifier.

**Acceptance:** archive/restore/replay hash equality; retention dry-run and safe deletion;
DLQ resolve/poison behavior; rebuild equality; `BOUND_EXCEEDED` and kill tests.

### 5.10 Performance and memory (PERF)

- **PERF1 — profile.** Profile the full reference workload by phase: dataset load, tick
  processing, feature windows, scoring, case extraction, metrics, Parquet and hashing.
- **PERF2 — semantics-preserving optimizations.** Batch no-op ticks and feature-window
  rebuilds, reduce per-tick object churn, vectorize scoring, cache the baseline, avoid repeated
  full-state canonical serialization and stream datasets instead of materializing every event.
  Every optimization must keep the golden and replay hashes unchanged.
- **PERF3 — process pool.** Measure campaign throughput and memory per worker; cap workers to
  avoid memory pressure; record wall-clock and CPU time.
- **PERF4 — reference workload.** Measure the 400-SKU, 120-day, one-minute-tick, ~720k-event
  workload on the reference container. Target ≤600 seconds; record actual counts and memory.
- **PERF5 — fallback.** If the target is missed, publish the measured finding, the bottleneck,
  the remediation plan and an explicit decision. Do not claim the target without a run.

**Acceptance:** measured full workload; no semantic hash drift; memory recorded; a miss is a
finding, not a hidden pass.

### 5.11 Reproducibility and run manifest (REPRO)

- **REPRO1 — campaign manifest.** Record protocol/config/scenario/noise/tolerance/split/
  budget/learning/triage hashes, the noise-profile calibration version, seeds, arms, dataset IDs
  and manifests, truth hashes, artifact IDs, code version, dependency lock hash,
  Python/NumPy/SimPy/SQLAlchemy/psycopg versions, feature/event schema versions, feature-window
  versions, source sequences and action-log/state hashes.
- **REPRO2 — container provenance.** Capture the `immune:phase7` image ID/digest when Docker is
  available; record `not_captured` with the reason otherwise.
- **REPRO3 — replay verification.** Add `make verify-replay` to run the same small campaign
  twice in different output directories and compare canonical action-log, evidence and state
  hashes plus the campaign manifest hash excluding wall-clock fields.
- **REPRO4 — environment.** Record CPU count, memory, OS and BLAS thread settings; never
  compare timings across hardware silently.
- **REPRO5 — privacy.** The manifest contains no operator/device identifiers, free text or raw
  payloads.

**Acceptance:** manifest generated; two-replay equality; `make verify-replay` passes; privacy
test.

### 5.12 Observability, API and operations (OBS)

- **OBS1 — campaign metrics.** Add counters/gauges/histograms for cells attempted/completed/
  failed/skipped, dataset generation time, run time, gate status, holdout reads and replay
  hash mismatches. Metrics are operational; reports are the evidence.
- **OBS2 — recovery metrics.** Archive lag, retention rows deleted, DLQ depth/attempts,
  rebuild duration and archive/restore failures. Alerts for DLQ growth, archive verification
  failure, retention without archive, replay hash mismatch and a holdout access refusal.
- **OBS3 — logs.** Structured logs with `run_id`, `campaign_id`, `cell_id`, `dataset_id`,
  `drill_id` and enumerated reasons. No identity, raw payload, truth row or free text.
- **OBS4 — no public API change.** Campaign reports are file artifacts. The Query OpenAPI and
  UI contract are unchanged. If a future read model is needed, it is Phase 8 work.
- **OBS5 — runbook.** Extend `docs/runbook.md` with archive, retention, restore, DLQ replay,
  rebuild, holdout access and chaos-drill procedures.

**Acceptance:** metrics endpoint test; log privacy test; alert fixtures; runbook links;
OpenAPI unchanged.

### 5.13 Persistence and migration `0018` (DB)

- **DB1 — dead-letter fields.** Add `replay_attempts`, `last_replay_at` and `resolution_code`
  to `ops.dead_letter`; keep `resolved_at`. `resolution_code` is enumerated
  (`replayed`, `already_applied`, `poison`, `manual`).
- **DB2 — recovery ledger.** Add append-only `ops.recovery_drill` for drill type, offsets,
  archive ID, expected/actual hash, status, reason code and timings. Drill types:
  `archive_restore`, `dlq_replay`, `projection_rebuild`, `replay_equality`, `retention`.
- **DB3 — triggers.** `ops.recovery_drill` rejects UPDATE/DELETE. `ops.dead_letter` allows
  updates only to `resolved_at`, `replay_attempts`, `last_replay_at` and `resolution_code`;
  frame fields and payload hashes are immutable.
- **DB4 — grants.** Grant `immune_app` SELECT/INSERT on `ops.dead_letter` and UPDATE on the
  terminal columns, plus SELECT/INSERT on `ops.recovery_drill` and the identity sequences.
  Grant `immune_readonly`, `immune_audit` and `immune_eval` SELECT on `ops.recovery_drill`.
  Do **not** grant DELETE on `event_log` or `ops.dead_letter` to the application role. The
  retention delete uses a separate maintenance credential, not a new database role.
- **DB5 — repositories.** Add `RecoveryRepository` ports with in-memory and PostgreSQL
  adapters; reuse the audit writer for drill audit entries.
- **DB6 — migration tests.** Apply `0018` from empty, assert `0018 (head)`, test the grant
  matrix, dead-letter terminal updates, recovery-ledger append-only behavior and downgrade.

**Acceptance:** migration check at `0018`; DB suite passes; grant matrix; immutability;
downgrade drops only Phase 7 objects; `sim_truth` remains denied to the engine.

### 5.14 Documentation, ADRs and report (DOC)

- **DOC1 — ADRs.** Add ADR-0027 (pre-registration and detection-holdout unseal), ADR-0028
  (archive, retention, DLQ replay and projection rebuild), ADR-0029 (scale statistics,
  design effect and multiplicity) and ADR-0030 (learning scale-worker decision). Update the
  ADR index.
- **DOC2 — protocol.** Add `docs/evaluation-at-scale.md` as the normative Phase 7 protocol.
  Update `docs/evaluation.md` with the campaign/pooled extension and add a Phase 7 section to
  `docs/power-analysis.md` without changing the Phase 3 numbers that govern the existing
  pre-registration.
- **DOC3 — determinism and runbook.** Update `docs/determinism.md` with campaign/archive/replay
  hash scopes and `docs/runbook.md` with the operations drills.
- **DOC4 — report.** Write `docs/phases/phase-7-report.md` with commands, counts, intervals,
  hashes, negative results, `not_run` items and limitations. Link it from README,
  `docs/implementation-plan.md` and `progress.md`.
- **DOC5 — scope record.** Record the final continue/cut decision: V-detector and clonal
  evolution remain optional spikes; a negative learning or triage result is published, not
  cut.

**Acceptance:** links resolve; ADRs accepted; protocol hash recorded; report reproducible;
negative results present.

### 5.15 Verification and gate (VER)

- **VER1 — fast loop.** `make lint`, `make typecheck`, `make test-imports`.
- **VER2 — unit/property.** `make test`, plus `make test-phase7` for campaign, statistics,
  archive, DLQ, rebuild and holdout guards.
- **VER3 — contracts/API.** `make test-contract` and `make test-api`; assert no OpenAPI or
  event-contract drift.
- **VER4 — database.** `make migrate-check`, `make test-db-invariants` from empty to `0018`;
  grant, immutability and recovery-ledger tests.
- **VER5 — calibration campaign.** `make eval-scale` runs the calibration/self/shift matrix
  and writes the pooled report without opening the holdout.
- **VER6 — holdout.** `make eval-holdout` requires the signed unseal record and runs the
  holdout once. It is not part of the default CI matrix.
- **VER7 — chaos/recovery.** `make test-phase7-chaos` and `make verify-replay`; Docker-only
  drills are recorded separately.
- **VER8 — security.** `make security`; secret scan, dependency audit, privacy tests and
  truth-grant tests.
- **VER9 — Compose.** Build `immune:phase7`, start all services, probe API/UI/metrics, verify
  the schema head, audit chain and recovery commands. Record Compose as passed or explicitly
  not run.
- **VER10 — gate and CI.** Add `make verify-phase7`, CI jobs `phase7` and `replay`, and
  branch-protection entries. The default CI matrix does not open the detection holdout.

**Acceptance:** `make verify-phase7` passes; holdout is a separate explicit command; CI
includes the non-holdout campaign and replay checks.

## 6. Contracts and data formats

### 6.1 Phase 7 protocol

`configs/eval/phase7_protocol.v1.yaml` is frozen before unseal. Shape:

```yaml
version: phase7-protocol.v1
status: frozen
primary_metric: case_precision_injection_only
primary_gate:
  point_estimate_min: "0.80"
  interval: two_level_cluster_bootstrap
  resamples: 2000
  seed: 7
  design_effect_planning: "1.5"
  target_eligible_episodes: 300
  min_injection_episodes_per_archetype: 30
recall_gate:
  rule: calibration_point_minus_0.10_rounded_0.05
  floor: "0.50"
  frozen_value: "<filled before unseal>"
latency_gate:
  median_hours_max: 24
count_efficiency_gate:
  relative_value_gain_min: "0.10"
  ci_lower_bound_min: "0"
calibration_gate:
  brier_no_worse_than: uncalibrated_max_score
distribution_shift:
  max_precision_drop: "0.10"
  max_recall_drop: "0.15"
multiplicity:
  method: holm_bonferroni
  alpha: "0.05"
  scope: secondary_and_ablation
negative_controls: [random_alarms, shuffled_labels, detector_free]
holdout:
  split: detection_holdout
  primary_seed: 2027
  replication_seeds: [2031, 2032]
  noise_profiles: [profile-a.v1, profile-b.v1]
  dataset_ids: []
  manifest_hashes: []
  truth_hashes: []
  split_config_hash: "<frozen>"
  code_version: "<frozen>"
  signoff_roles: [evaluation_owner, project_owner]
campaign:
  calibration_seeds: [42, 43, 101, 102, 103, 104, 105, 106, 107, 108]
  reference_workload: configs/scenarios/eval_reference_120d.yaml
```

The protocol hash is part of the unseal record, the campaign manifest and the final report.
Changing a frozen value after unseal requires a new ADR and a new split; it is not a Phase 7
tweak.

### 6.2 Campaign matrix

`configs/eval/phase7_campaign.v1.yaml` names the cells:

```yaml
version: phase7-campaign.v1
protocol: configs/eval/phase7_protocol.v1.yaml
calibration:
  scenario: configs/scenarios/eval_calibration.yaml
  seeds: [42, 43, 101, 102, 103, 104, 105, 106, 107, 108]
  noise_profiles: [profile-a.v1]
self:
  scenario: configs/scenarios/eval_self_powered.yaml
  seeds: [42, 43, 101, 102, 103, 104, 105, 106, 107, 108]
  noise_profiles: [profile-a.v1]
shift:
  scenario: configs/scenarios/eval_calibration_shifted.yaml
  seeds: [101, 102, 103]
  noise_profiles: [profile-b.v1]
ablation:
  seeds: [101, 102, 103]
  arms: [innate_only, stage1, stage1_if, stage1_zoo, meta_ablation]
learning:
  arms: [learning_on, frozen, strong_baseline]
triage:
  budget_points: ["0.00", "0.05", "0.10", "0.20"]
holdout:
  scenario: configs/scenarios/eval_detection_holdout_powered.yaml
  primary_seed: 2027
  replication_seeds: [2031, 2032]
  noise_profiles: [profile-a.v1, profile-b.v1]
```

The matrix is data, not code. Adding or removing a cell after the protocol freeze is a
protocol change and must be recorded.

### 6.3 Campaign manifest

The manifest is canonical JSON with wall-clock fields excluded from its hash. It records:

- `campaign_id`, protocol hash, matrix hash and code version;
- scenario/noise/tolerance/split/budget/learning/triage config hashes;
- seeds, profiles, arms and holdout status;
- dataset IDs, manifest hashes and truth hashes;
- baseline/innate/family/calibrator artifact IDs;
- per-cell action-log/state hash and timing;
- dependency lock hash, package versions, image digest and host summary;
- `holdout_read` and the unseal record hash when applicable;
- failed/skipped/not-run cells and reasons.

### 6.4 Pooled metrics

`pooled.json` contains, for injection-only and all-truth scopes:

- pooled TP/FP/FN/unresolved/superseded/data-gap counts;
- precision, precision excluding unresolved and recall;
- Wilson and two-level cluster intervals;
- observed design effect, effective sample size and planning design effect;
- per-run and equal-weight means;
- per-archetype and per-variant tables;
- negative-control results;
- gate status and reason codes.

All rates are rounded only at write time; gates use unrounded values. Reports contain no raw
payloads, identities or free text.

### 6.5 Holdout unseal record

`DETECTION_UNSEAL.json` in each holdout dataset directory records the split, protocol hash,
dataset ID, manifest hash, truth hash, split config hash, code version, frozen artifact hashes,
sign-off role and open time. The access log records `evaluation_refused`,
`detection_holdout_opened` and `detection_holdout_read`. A missing or mismatched record is a
refusal, not a warning.

### 6.6 Archive and recovery records

- Archive file: Parquet with `event_offset`, `event_json`, `canonical_hash`, `occurred_at`,
  `ingested_at` and `late`; SHA-256 over the file bytes.
- `ingestion.raw_event_archive`: `run_id`, `from_offset`, `to_offset`, `event_count`, `uri`,
  `sha256`, `archived_at`, `verified_at`.
- `ops.recovery_drill`: `drill_id`, `run_id`, `drill_type`, offsets, `archive_id`,
  expected/actual hash, status, reason code, `started_at`, `completed_at`.
- `ops.dead_letter`: existing fields plus `replay_attempts`, `last_replay_at`,
  `resolution_code`.

### 6.7 Event contract

No new event type, envelope field or payload field is introduced. Held-out variants use the
existing strict injection parameter map in `sim_truth`, not the event payload. The v1 event
contract remains frozen. The OpenAPI contract is unchanged.

### 6.8 Commands (planned)

| Command | Purpose | Notes |
|---|---|---|
| `immune-eval holdout-prepare` | Generate and seal the powered holdout; write power evidence | Never evaluates the holdout |
| `immune-eval holdout-bind` | Bind dataset IDs/manifest/truth hashes into the protocol | Refused after unseal |
| `immune-eval holdout-unseal` | Sign and open the holdout once | Requires both sign-off roles and frozen artifacts |
| `make test-phase7` | Campaign, statistics, archive, DLQ, rebuild and holdout-guard tests | Never opens a holdout |
| `make test-phase7-chaos` | In-process chaos and load tests | Docker drills are a separate script |
| `make eval-scale` | Calibration/self/shift campaign and pooled report | Detection holdout stays sealed |
| `make eval-scale-smoke` | Small campaign on the same code path for CI | Reduced matrix, not gate evidence |
| `make eval-holdout` | One-time powered holdout run | Requires the signed unseal record |
| `make verify-replay` | Two-replay hash equality | Compares action-log/evidence/state hashes |
| `make verify-phase7` | Full non-holdout gate plus the campaign smoke | Holdout remains a separate explicit command |

## 7. Migration `0018` and invariants

### 7.1 Alembic shape

`migrations/ops/versions/0018_phase7_recovery.py`, revision `0018`, down revision `0017`.
The `ops` schema already exists. The migration adds the dead-letter columns, the recovery-drill
table, triggers, grants and indexes; its downgrade drops only those objects.

### 7.2 Tables

| Object | Purpose | Mutability |
|---|---|---|
| `ops.dead_letter.replay_attempts` | Retry count for replay | Mutable terminal field |
| `ops.dead_letter.last_replay_at` | Last replay attempt | Mutable terminal field |
| `ops.dead_letter.resolution_code` | `replayed`/`already_applied`/`poison`/`manual` | Mutable terminal field |
| `ops.recovery_drill` | Archive/restore/DLQ/rebuild/replay/retention evidence | Append-only |

Indexes lead with `run_id`; `ops.recovery_drill` indexes `(run_id, drill_type, started_at)`.

### 7.3 Triggers and grants

- `ops.recovery_drill` rejects UPDATE and DELETE.
- `ops.dead_letter` rejects changes to `event_offset`, `reason_code`, `payload_sha256` and
  `created_at`; only terminal replay fields and `resolved_at` may change.
- `immune_app`: SELECT/INSERT on `ops.dead_letter`, UPDATE on terminal columns; SELECT/INSERT
  on `ops.recovery_drill`; sequence usage.
- `immune_readonly`, `immune_audit`, `immune_eval`: SELECT on `ops.recovery_drill`.
- No DELETE on `event_log`, `ops.dead_letter` or `ops.recovery_drill` for the application
  role. Retention deletion uses a separate maintenance credential.
- `sim_truth` remains denied to `immune_app`.

### 7.4 Invariant tests

Add DB tests for head `0018`, column presence, append-only recovery records, dead-letter
terminal-only updates, grant matrix, sequence usage, `sim_truth` denial and downgrade. Extend
`tests/integration/db/test_schema.py` and `tests/integration/db/test_grants.py`; add
`tests/integration/db/test_phase7_recovery.py`.

## 8. Test plan

| Area | Tests |
|---|---|
| Protocol | Protocol hash frozen; unseal refuses without sign-off; access log; no holdout read before unseal |
| Holdout | ≥300 eligible pooled episodes; ≥30 per archetype; seal/manifest/truth hash; old slice remains sealed |
| Campaign | Cell ID determinism; cache reuse; sequential vs process pool; resume; failed-cell reporting; sorted merge |
| Statistics | Wilson; two-level bootstrap; design effect/ESS known population; Holm; pooled vs equal-weight; gate `not_run` |
| Calibration | Out-of-fold folds; no in-sample calibrator; final calibrator frozen; Phase 4 wrapper hash unchanged |
| Tournament | Pre-registered arms; baseline on self; selection reproducible; no family after freeze |
| Shift | Profile-B report; variant tags; zero-noise legitimate set; negative controls; sensitivity |
| Ablations | Detector arms; learning on/off; triage curve; complexity cost; negative results |
| Chaos | 40% missing; duplicates; disorder; late corrections; outage; quiet night; delayed batch; 50–100× load |
| Recovery | Process kill; DB restart; lost notification; WMS ack loss; incremental vs replay |
| Archive | Writer/SHA; retention dry-run; archive-before-delete; restore/replay hash equality |
| DLQ | Resolve; repeat poison; attempt count; no deletion; audit |
| Rebuild | Fresh projection rebuild; `BOUND_EXCEEDED`; kill-between-snapshot-and-cursor |
| Reproducibility | Campaign manifest; two-replay hashes; container/dependency provenance |
| DB | `0018` from empty; grants; append-only; terminal updates; downgrade |
| Security | Secret scan; dependency audit; privacy keys; no truth read; no identifiers |
| Performance | Full workload; memory; process-pool throughput; no semantic hash drift |
| Docs | Links resolve; ADRs accepted; protocol/report hashes; negative results present |

## 9. Determinism, safety, privacy and performance

- **Hash scope.** Campaign outputs, gate reports and pooled tables are excluded from the
  canonical action log. The action log remains the finalized cases/evidence/shadow/plan/
  approval/control/outcome scope from Phases 1–6. The active artifact IDs and policy hashes
  are recorded in the campaign manifest, not retroactively inserted into past logs.
- **Frozen mode.** Detection evaluation forces frozen mode. No learning checkpoint,
  promotion, memory uplift or audit-driven adaptation runs during a holdout cell. Learning
  arms are explicit, separate cells.
- **Process-pool determinism.** The same matrix yields the same cell IDs, per-cell hashes and
  pooled values whether run sequentially or in a pool. Merge order is sorted, not completion
  order. Random seeds are per cell, never shared through a parent RNG.
- **Holdout isolation.** Only the explicit holdout command can open a sealed detection
  dataset. Calibration, demo, detection-tournament and learning paths refuse it. The unseal
  record and access log are tested.
- **Truth isolation.** `immune.application`, `immune.policy`, `immune.memory`,
  `immune.detectors` and `immune.workers` must not import `immune.eval` or `sim_truth`.
  Truth is joined only in the evaluation harness after scoring and learning decisions.
- **Privacy.** Campaign manifests, reports, logs and metrics contain no operator, employee,
  user, device or customer identifiers and no free text. The approver-identity exception
  remains the only deliberate personal-data path and is not used by evaluation.
- **Archive safety.** Archive-before-delete is verified by SHA; retention is dry-run by
  default; the application role never deletes the event log. A failed archive verification
  blocks deletion.
- **DLQ safety.** Poison events are never silently dropped. A repeated failure stays visible
  with an attempt count and a `poison` reason; a human decides the next step.
- **Performance targets.** Full reference workload ≤600 s on the reference container; p95
  live processing latency <2 s under the 50–100× load drill; campaign worker memory recorded;
  replay verification under the configured CI budget. A miss is a published finding.

## 10. Sequencing and critical path

1. ADR-0027/0028/0029/0030 skeleton, `docs/evaluation-at-scale.md` and the protocol/campaign
   configs.
2. Campaign spec, cell identity, process-pool runner and per-cell manifests.
3. Out-of-fold calibration split, pooled statistics, design effect/ESS, multiplicity and gate
   evaluator.
4. Calibration/self/shift campaign; tournament selection; freeze the final arm and artifacts.
5. Powered holdout datasets, power check, seal, protocol freeze, sign-off and one-time unseal.
6. Holdout campaign and pooled report; publish gates and negative results.
7. Archive writer, retention, restore, DLQ replay, projection rebuild and the Phase 2 recovery
   follow-ups.
8. Chaos and load drills; end-of-run and two-replay equality.
9. Performance profile and optimization.
10. Run manifest, `make verify-replay`, docs, report, CI, branch protection and Compose.

**Critical path:** protocol → campaign runner → out-of-fold tournament → freeze → powered
holdout → unseal → holdout report. Archive/recovery and performance work can run in parallel
after the protocol exists, but they must not delay the freeze. The unseal is a one-way door:
do not open it until the protocol, matrix, artifacts and report code are ready.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Holdout leakage or post-hoc tuning | Freeze protocol/config/artifacts; signed unseal; access log; default refusal; no config change after unseal |
| Underpowered holdout | Power check before unseal; ≥300 eligible pooled and ≥30 per archetype; regenerate before opening if short |
| In-sample calibration inflates results | Out-of-fold calibration across seeds; final calibrator fit only after selection; frozen holdout artifacts |
| Multiple-comparison mining | Pre-registered primary metric; Holm–Bonferroni over secondary/ablation; negative results published |
| Simulator misspecification | Profile A/B shift, held-out variants, legitimate-pattern set, sensitivity sweep; state CIs cover sampling variation only |
| Process-pool nondeterminism | `spawn`, `PYTHONHASHSEED=0`, per-cell seeds, sorted merge, sequential-vs-pool hash test |
| Archive or retention data loss | SHA-verified archive before delete; dry-run default; maintenance credential; no app DELETE; restore test |
| DLQ replay loops or hides poison | Attempt count, resolution code, keep open, alert, audit; no deletion |
| Chaos tests are flaky | Deterministic seeds; in-process tests for logic; Docker drills recorded separately; no silent retries |
| Performance target missed | Profile first; semantics-preserving batching/streaming; publish measured finding and remediation |
| Holdout/report code not ready at unseal | Report code and gate evaluator tested on calibration before the one-way unseal |
| Learning holdout conflated with detection holdout | Separate protocol, opener and access record; calibration-only result labelled exploratory |
| Scope creep into Phase 8 product work | File reports only; no API/UI changes; pilot work explicitly out of scope |
| Docker unavailable | Run in-process deterministic faults; record Docker-only drills as `not_run`; never claim a pass |
| Grant regression | `0018` grant matrix test; `immune_app` has no DELETE; `sim_truth` denial test |
| Campaign runtime and memory | Worker cap; streaming datasets; per-cell cache; measured throughput; resume |
| Contract drift | No event/OpenAPI change; contract tests assert no drift |

## 12. Phase 8 handoff

Phase 8 may start when:

- [ ] Phase 7 protocol, holdout unseal and report are complete; `docs/phases/phase-7-report.md`
      links the evidence.
- [ ] All gates are `pass`, `fail`, `finding` or `not_run`; no gate is silently omitted.
      Negative results are published.
- [ ] The powered holdout was opened once, the access log is complete, and no post-unseal
      change invalidated it.
- [ ] The selected detector arm and artifacts are frozen; the campaign manifest reproduces
      the action-log/state hashes.
- [ ] Archive restore, DLQ replay, projection rebuild and the Phase 2 recovery follow-ups are
      exercised.
- [ ] The full reference workload is measured; the <10-minute outcome and any remediation are
      recorded.
- [ ] The learning scale-worker decision is recorded; if deferred, the Phase 8 work is named.
- [ ] Known limitations (simulator misspecification, lot-expiry ledger, demo audit frame,
      single node, real-WMS disabled) are recorded.
- [ ] `make verify-phase7` passes or every unrun item is explicitly listed.

## 13. Manual demonstration script

```text
1. Freeze the protocol and show the hash.
   -> protocol, campaign matrix, frozen arm and artifact hashes are recorded; the detection
      holdout is still sealed and a calibration run refuses it.

2. Generate and seal the powered holdout.
   -> ≥300 eligible pooled episodes and ≥30 per archetype; SEAL.json and access log present;
      no metrics file.

3. Sign the unseal record and open the holdout once.
   -> DETECTION_UNSEAL.json records the dataset/manifest/truth/split/code hashes; the access
      log records the open; a second open without a new record is refused.

4. Run the calibration campaign in a process pool.
   -> per-cell manifests, pooled precision/recall with Wilson and two-level bootstrap CIs,
      design effect/ESS, per-archetype and per-variant tables.

5. Show the frozen arm and out-of-fold calibration.
   -> every calibration cell was calibrated out-of-fold; the final calibrator was fit only
      after selection; no holdout tuning.

6. Run the holdout report.
   -> gates with pass/fail/finding/not_run, profile-B shift, negative controls, ablations,
      learning-on/off and the equal-budget triage curve.

7. Run the chaos drill.
   -> 40% missing scans, duplicates, disorder, outage, 50–100× load, worker kill, database
      restart, lost notification and WMS ack loss; no crash or acknowledged-event loss.

8. Archive, delete a test range, restore and replay.
   -> SHA-verified archive, archive-before-delete, identical canonical hash after restore;
      DLQ replay resolves a recovered event and keeps a poison event visible.

9. Rebuild the projection and verify replay.
   -> incremental state equals full replay; two identical replays produce identical
      action-log/evidence/state hashes.

10. Show the run manifest and the performance result.
    -> protocol/config/seed/artifact/dataset/dependency/container/schema hashes; full
       reference workload timing and memory, or the published finding.
```

## 14. Decisions to confirm before implementation

These are implementation defaults, not architecture changes. Decisions that change a phase
gate, a published contract, a safety invariant, a trust boundary or a database grant must be
confirmed before coding.

1. **Powered holdout identity.** Use a new 30-day, 120-SKU, 40-injection-per-archetype holdout
   under the existing `detection_holdout` split and seed `2027`, not the 2-day Phase 3 slice.
   The old slice stays sealed and unused. Confirm the scenario size and the two replication
   seeds.
2. **Campaign budget.** Ten calibration seeds, three shift seeds and three holdout seeds
   (primary + two replication). Confirm the matrix and whether the per-archetype count should
   be 40 or higher after the power check.
3. **Recall gate.** Calibration point estimate minus 10 points, rounded to the nearest 5,
   floor 0.50, frozen before unseal. Confirm the rule and the sign-off role.
4. **Primary interval.** Two-level cluster bootstrap (run then episode/case), 2,000
   resamples, seed 7; observed design effect and ESS reported against the planning 1.5.
   Confirm the cluster definition for unmatched cases.
5. **Multiplicity.** Holm–Bonferroni over secondary and ablation comparisons; the primary
   gate is unadjusted. Confirm whether tournament and campaign multiplicity are reported
   separately or combined.
6. **Unseal authority.** The unseal record requires `evaluation_owner` and `project_owner`
   sign-off. Confirm the roles and the record format.
7. **Learning holdout.** Decide whether to open it under the existing protocol. If not
   opened, the learning scale result is calibration-only and exploratory. Confirm.
8. **Learning worker.** Keep checkpoint execution in the existing worker unless measured load
   misses the day-boundary/audit target; otherwise add a dedicated worker. Confirm the
   decision rule and the Phase 8 fallback.
9. **Archive storage.** Local Parquet under `artifacts/archive` for the demo; a URI/object
   store abstraction is pilot work. Retention is dry-run by default and uses a separate
   maintenance credential; no new database role. Confirm.
10. **DLQ replay semantics.** Operator-triggered, idempotent, attempt-counted; a repeated
    poison event stays open with `resolution_code='poison'`; no deletion. Confirm.
11. **Projection rebuild.** Headless rebuild into a fresh runtime/schema with hash equality;
    an online swap is Phase 8. Confirm.
12. **Migration `0018`.** Add dead-letter replay fields and an append-only recovery ledger;
    no campaign tables. The `ops.dead_letter` grant change is a safety-relevant grant and
    needs explicit sign-off. Confirm.
13. **Lot-expiry ledger.** Do not add a full physical/observed lot-expiry ledger in Phase 7;
    keep the all-truth diagnostic limitation explicit. Confirm it is Phase 8 or later.
14. **Performance target.** Full reference workload ≤600 s; if missed, publish a measured
    finding and a remediation decision. Confirm the acceptance wording.
15. **Docker-only drills.** Database restart, Compose chaos and notification-loss drills
    require Docker. If unavailable, record them `not_run`, rely on in-process deterministic
    fault tests, and record the phase gate as explicitly partial; do not claim a full pass.
    Confirm this is acceptable for the Phase 7 gate.

Any change to the holdout policy, primary metric, truth contract, archive/retention safety
boundary or database grant needs an accepted ADR and a `progress.md` `Blocked` entry until
decided.

## 15. Implementation status

This section records how the plan landed. The gate in §4 is still met by evidence in
`docs/phases/phase-7-report.md`, not by this section.

| Workstream | Landed | Evidence |
|---|---|---|
| PRE | Protocol, recall derivation, holdout guard, default-refusal tests | `configs/eval/phase7_protocol.v1.yaml`, `immune/eval/splits.py`, ADR-0027 |
| DATA | Powered scenario configs, power check, identity binding, chaos profile | `configs/scenarios/*powered*`, `eval_reference_120d.yaml`, `profile-chaos.v1.yaml` |
| CAMP | `CampaignSpec`, cell identity, spawn pool, resume, per-cell manifests | `immune/eval/campaign.py`, `immune-eval campaign` |
| STAT | Two-level bootstrap, design effect/ESS, Wilson, Holm, gates, pooled report | `immune/eval/stats.py`, `immune/eval/pooled.py` |
| TOUR | Scoring/calibration split, five OOF folds, frozen final calibrator | `immune/eval/detection.py`, `immune/eval/oof.py` |
| SHIFT | Profile-B shape, variant hook, legitimate set, controls | `immune/eval/campaign.py`, `immune/eval/pooled.py` |
| ABL | Ablation sections and descriptive report; significance table still `not_run` | `phase7_campaign.v1.yaml`, report |
| CHAOS | In-process chaos drill and Docker script | `tests/unit/test_phase7_chaos.py`, `scripts/phase7_chaos.sh` |
| REC | Migration `0018`, archive/restore, retention, DLQ replay ledger | `migrations/ops/versions/0018_phase7_recovery.py`, `immune/adapters/db/archive.py`, `immune/application/recovery.py`, `immune-maintenance` |
| PERF | Scenario and profile hooks; full workload not measured | `eval_reference_120d.yaml`, report |
| REPRO | Campaign manifest, manifest hash, two-replay script | `scripts/verify_replay.py`, `make verify-replay` |
| OBS | Campaign/recovery fields and runbook; no new public API | `docs/runbook.md` |
| DB | Migration and tests written; not applied in this environment | `tests/integration/db/test_phase7_recovery.py` |
| DOC | ADR-0027..0030, protocol, report | `docs/adr/`, `docs/evaluation-at-scale.md`, `docs/phases/phase-7-report.md` |
| VER | `test-phase7`, `test-phase7-chaos`, `eval-scale-smoke`, `verify-replay`, `verify-phase7` | Makefile, CI |

Executed: full calibration/self/shift campaign, powered holdout generation/bind/unseal and
one-time evaluation, PostgreSQL migration `0018`, 84 DB tests, non-DB gate, replay
verification and the Docker database-restart drill. Still `not_run`: calibration Brier gate,
count efficiency, ablations, learning/triage scale, notification/WMS-ack drills, projection
rebuild, PostgreSQL archive/retention, Compose probes beyond the running stack and the
reference-workload timing. The report marks each `not_run`.
