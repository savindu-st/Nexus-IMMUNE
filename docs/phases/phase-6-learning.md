# Phase 6 — Learning: Implementation Plan

**Version 1.1** · **2026-12-07** (status updated after implementation)

| Field | Value |
|---|---|
| Status | Verified — `make verify-phase6`, 81 DB tests and `immune:phase6` probes; see `docs/phases/phase-6-report.md` |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1, §5.5, §7.2, §8, §9.5, §11, §13 |
| Phase | 6 — Learning |
| Entry state | Phase 5 verified and committed; migration head `0016`; both holdouts sealed |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 6 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 6 turns case outcomes and random audits into measurable, reversible improvements to
> detection and response. It does **not** unseal the detection holdout, run Phase 7 scale or
> chaos campaigns, change the event contract, write stock or promote anything without a
> checkpoint and an audit record.

## 1. Objective

Deliver a deterministic, truth-isolated learning loop:

- Case outcomes are the only case labels. `human` and `sim_operator` are accepted;
  `sim_truth_eval` is rejected at the API, application, and database boundary.
- Fitness updates immediately on outcome, with count and cost-weighted fitness, and credit
  attributed to the highest-probability contributor (others reported).
- Signature memory records recurrence by archetype, family, zone, shift and detector family;
  recurrence raises severity and prefills a response but never auto-executes.
- Learning checkpoints at simulated day boundaries create deterministic candidates, shadow
  evaluate them, promote or reject them, and record retirement and rollback.
- Active artifacts are immutable. Promotion is a registry pointer change with audit and
  rollback; rollback restores the previous pointer.
- Risk-stratified random audits sample locations independently of alarms, record selection
  probabilities, and produce an inverse-probability-weighted (IPW) recall estimate with
  confidence intervals. Open cases are censored, never labelled negative.
- Frozen mode remains the default and is provably unchanged. Learning mode is enabled
  explicitly for the demo and learning evaluation.
- A pre-registered learning-holdout report compares learning-on, frozen and a strong baseline,
  publishes negative results, and includes audit coverage, censoring and a shuffled-label
  negative control.
- The detection holdout stays sealed. No learning path reads `sim_truth`.

## 2. Entry conditions and Phase 5 carry-over

Phase 6 starts only when `docs/phases/phase-5-report.md` is verified, the assisted-mode
go/no-go is signed (ADR-0022), and the detection and learning holdouts are sealed.

| Existing state | Phase 6 treatment |
|---|---|
| `OutcomeKind` has `confirmed`, `rejected`, `inconclusive`, `duplicate`, `superseded` (`src/immune/domain/events.py`) | Reuse; do not add a second label taxonomy |
| `OutcomeSource` has only `human` and `sim_operator` (`src/immune/domain/triage.py`) | Reuse; add defence-in-depth rejection and grant tests |
| `triage.case_outcome` is unique per case, append-only in practice, and stores `recorded_at` | Consume as the case label ledger; add learning credit rows linked to `outcome_id` |
| `triage.alarm` and evidence cards carry `family`, `artifact_id`, `calibrated_probability`, `detector_score` | Source for highest-π attribution and per-family reporting |
| `twin.detector_artifact`, `twin.detector_registry`, `twin.detector_promotion` and `ArtifactRegistry` exist | Reuse promotion/rollback; extend the reason enum and add learning decision records |
| `ArtifactRegistry.promote()` / `rollback()` already write a pointer and a promotion record | Reuse; never mutate an active artifact |
| `triage.action_task`, plans and control commands are immutable | Learning never changes them; only outcomes feed learning |
| `configs/policy/triage.v1.yaml` reserves `audit_reserve_share` (default 10% of count minutes) | Reuse the reserve; learning adds the stratified sampler, not a second reserve |
| `learning` schema exists and is empty (migration `0006`) | Create Phase 6 tables in `migrations/learning/versions/0017_phase6_learning.py` |
| `src/immune/memory/` exists but is empty | Populate pure fitness, signature and clonal modules |
| `eval/splits.py` refuses the detection and learning holdouts for Phase 3/4 | Add a separate, protocol-gated learning-holdout path; detection holdout stays refused |
| `eval/detection.py` and `make eval`/`detect-eval` are frozen-mode evaluation | Add a regression test that they never construct the learning service or promote |
| `immune_readonly`/`immune_eval` grants do not include learning tables | Add least-privilege grants in `0017` |
| The placeholder UI shows plans, approvals, tasks and audit | Add minimal read-only learning views and a guarded rollback action |

### 2.1 Phase 5 follow-ups that Phase 6 must not inherit

- Real WMS writes remain Phase 8; learning never calls the control writer or the WMS.
- The assisted-mode decision remains stub-only (ADR-0022). Learning does not change it.
- The demo UI remains minimal; a polished product queue is Phase 8.
- The Phase 5 equal-budget curve is not rerun as a learning result; Phase 6 reports learning
  lift separately and reuses the Phase 5 audit reserve.
- Approval/rejection decisions are not labels. Only a recorded `case_outcome` is a label.

## 3. Scope

### 3.1 In scope

- Label validation, idempotent ingestion, late labels and open-case censoring.
- Immediate fitness, cost-weighted fitness, credit attribution and calibration counters.
- Signature memory with deterministic recurrence uplift and response prefill.
- Learning checkpoints, candidate generation, shadow evaluation, promotion, retirement,
  rollback and family state.
- Risk-stratified random audits, IPW recall, weighted calibration, coverage and censoring.
- Learning evaluation harness, pre-registration, learning-holdout gating and report.
- Migration `0017`, in-memory and PostgreSQL repositories, API/UI read models, metrics and
  alerts.
- ADRs, protocol documentation, Phase 6 report and verification targets.

### 3.2 Out of scope

- Opening, scoring or reporting the detection holdout (Phase 7).
- Seeds, power analysis, distribution shift, ablations, stress, chaos, archive restore,
  DLQ replay and 50–100× load (Phase 7).
- Online training of new model families, neural networks, meta-model promotion or
  hyperparameter searches. Phase 4's logistic meta-model remains an ablation.
- V-detector and full clonal-repertoire evolution beyond the bounded scalar-threshold spike.
- Auto-approval, auto-quarantine, automatic stock writes or auto-reversal.
- A broker, multiple warehouses, cross-site transfers or multi-tenant routing.
- Event-contract changes. Labels use existing outcome events and learning tables; audit labels
  are learning records, not new event types.
- Pilot packaging, OIDC, TLS, secret manager, backup/PITR or external audit anchoring.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event time; simulated day boundaries come from the decision
  clock/tick, never the wall clock.
- Money is integer cents. Fitness, probabilities and weights are `Decimal`; no binary floats
  in hashed or policy records.
- Case outcomes are immutable. Late outcomes are applied in `(recorded_at, outcome_id)` order
  for order-dependent memory; counters are commutative.
- `frozen` is the default mode. `learning` is explicit and versioned. Detection evaluation
  always forces frozen, regardless of the configured demo mode.
- Candidate artifacts are JSON parameter artifacts only; no executable or pickle artifacts.
- Truth is used only by the evaluation harness after learning decisions, never as a label,
  candidate input, memory key or promotion signal.
- The learning schema contains no operator, employee, device or customer identifiers. Zone and
  archetype keys are operational metadata, not personal data.
- One writer per aggregate. Fitness, calibration and memory aggregates carry `expected_version`
  and reject stale writes; append-only records reject update/delete.

### 3.4 Tooling and dependencies

No new runtime service is required:

| Existing tool | Phase 6 use |
|---|---|
| FastAPI / Uvicorn | Fitness, memory, checkpoint, audit and rollback read/write endpoints |
| SQLAlchemy Core / psycopg | `learning` tables, advisory locks, grants and invariant tests |
| PyYAML | Versioned learning, audit-sampling and checkpoint policy |
| Streamlit/placeholder UI | Fitness panel, signature memory, checkpoint timeline and audit coverage |
| pytest / Hypothesis | Fitness, memory, checkpoint, IPW and late-label tests |
| existing `uv`, Ruff, mypy, import-linter | Gate and dependency rule |
| existing `numpy`/`scikit-learn` | Bootstrap resampling and existing calibration code only |

Checkpoint execution runs inside the existing `worker` process in Phase 6. A dedicated
learning worker is a Phase 7/8 scale decision, not a Phase 6 requirement.

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D6.1** | Label validation, late labels and censoring | Source-rejection tests; out-of-order label test; censoring report |
| **D6.2** | Fitness, cost-weighted fitness and attribution | Formula table tests; highest-π tie-break; per-family report |
| **D6.3** | Signature memory and learning-mode response | Memory key/upsert tests; recurrence uplift; no-auto-execute test; frozen-hash test |
| **D6.4** | Checkpoints, candidates, promotion, retirement and rollback | Deterministic candidate test; support/margin/FP budget; pointer rollback; retirement test |
| **D6.5** | Random audits and IPW | Known-population estimator test; sampling-probability audit; bootstrap CI; coverage/censoring |
| **D6.6** | Learning-on/off report | Pre-registered protocol hash; JSON/Markdown report; negative control; no holdout leak |
| **D6.7** | Migration `0017` and least-privilege grants | Empty-database migration; grant/isolation/immutability tests; downgrade |
| **D6.8** | API/UI read models | OpenAPI examples validate; RBAC; UI contract test; rollback action |
| **D6.9** | Observability | Learning metrics, structured logs and alert fixtures |
| **D6.10** | ADRs, `docs/learning.md`, Phase 6 report | Linked from README/progress; Phase 7 handoff signed |
| **D6.11** | Verification gate | `make verify-phase6`; CI `learning`/`learning-perf`; Compose evidence |

### Phase 6 exit gate

- [ ] Every case label comes from a `human` or `sim_operator` outcome; a `sim_truth_eval`
      label is rejected by the API, application and database grant.
- [ ] Fitness updates immediately on outcome; count and cost-weighted fitness are reported;
      credit goes to the highest-π contributor with a deterministic tie-break, and other
      contributors are reported separately.
- [ ] `inconclusive`, `duplicate` and `superseded` outcomes are excluded from TP/FP and
      reported by category.
- [ ] Signature memory uses the documented key, records hits and last outcome, raises severity
      and prefills a response within configured caps, and never auto-executes.
- [ ] Frozen mode does not consult memory, generate candidates or promote; its Phase 5
      action-log hashes are unchanged.
- [ ] Checkpoints run only at simulated day boundaries after the watermark; candidates use
      deterministic seeds; minimum support, fitness margin, false-positive budget and compute
      cap are enforced.
- [ ] Promotion is a registry pointer change with an audit entry; the active artifact is never
      mutated; rollback restores the previous pointer and is itself audited.
- [ ] Retirement follows sustained low precision after the configured minimum evaluations;
      reinstatement is explicit and audited.
- [ ] Random audits are risk-stratified and sampled independently of alarms; selection
      probabilities are recorded; IPW recall and confidence intervals are reported; open cases
      are censored, not negative; audit labels never inflate case-level precision.
- [ ] The learning protocol is pre-registered before the learning holdout is opened; the
      detection holdout remains sealed.
- [ ] The learning-on/off report is published, including a negative result if that is what the
      data shows; a shuffled-label negative control is reported.
- [ ] No learning module imports `immune.eval` or `sim_truth`; database grants deny truth reads.
- [ ] `make verify-phase6` passes; Compose is recorded as passed or explicitly not run.

The gate is met by evidence in `docs/phases/phase-6-report.md`, not by this plan.

## 5. Work breakdown

### 5.1 Labels and censoring (LBL)

- **LBL1 — label ingestion.** Consume the existing `CaseOutcomeRecord` / `OutcomeEvent` as the
  case label. Validate `source in {human, sim_operator}` and reject `sim_truth_eval` before any
  learning state is touched. Persist one `learning.credit` set per outcome; retries are
  idempotent by `outcome_id`.
- **LBL2 — label timing.** Store event-time `recorded_at` and processing time separately.
  Production applies labels as received; evaluation injects a configured delay (default
  range 15 minutes to 24 hours) and a missing-label rate. Late labels are accepted but never
  rewrite a newer signature-memory outcome.
- **LBL3 — censoring.** At a report or checkpoint window end, a case without an outcome is
  `censored`, not negative. Report censored cases, their age and at-risk time; exclude them
  from TP/FP and from recall denominators where the protocol says so.
- **LBL4 — audit labels.** Audit outcomes are stored in `learning.audit_label`, linked to an
  audit sample, not to a case. They are never counted as case TP/FP and never inflate case
  precision.
- **LBL5 — label provenance.** Every credit and report row records `source`, `outcome`,
  `outcome_id`, `recorded_at` and the attribution rule. Reports show label provenance and the
  count of rejected truth labels (must be zero).

**Acceptance:** source rejection at three layers; duplicate outcome idempotence; late and
out-of-order label tests; censoring counts; audit labels cannot enter case fitness.

### 5.2 Fitness and calibration (FIT)

- **FIT1 — count fitness.** Implement
  `F_d = (TP_d + 1) / (TP_d + FP_d + 2)` per family and active artifact version. Positive and
  negative priors are configurable and hashed. `inconclusive`, `duplicate` and `superseded`
  are excluded and counted separately.
- **FIT2 — attribution.** For a labeled case, rank its contributing evidence cards by
  `calibrated_probability` descending, then `detector_family`, then `alarm_id`. The highest-π
  family receives the TP/FP credit; every other contributor is recorded as `contributor` with
  its probability and outcome but receives no fitness credit. Ties are deterministic across
  in-memory and PostgreSQL.
- **FIT3 — cost-weighted fitness.** Record confirmed value-at-risk cents and false-positive
  cost cents per family, then report
  `F_cost = (value_tp + prior) / (value_tp + value_fp + prior)`.
  The prior and valuation source are versioned in the learning policy. The count and cost
  fitness are reported side by side; neither is silently substituted for the other.
- **FIT4 — calibration statistics.** Update per-family bins of score versus outcome on every
  label. Refit a candidate calibrator only inside a checkpoint, never in place. Calibration
  artifacts are content-addressed and follow the same promotion/rollback rules as detectors.
- **FIT5 — aggregate integrity.** Fitness and calibration rows are keyed by
  `(run_id, family, artifact_id)`, carry an optimistic `version`, and never mix labels from a
  different active artifact. Reports show support and the label window.

**Acceptance:** formula table tests including priors and exclusions; attribution tie-break
test; cost-fitness units test; calibration counter test; in-memory/PostgreSQL parity.

### 5.3 Signature memory (MEM)

- **MEM1 — key.** Store memory under
  `(run_id, archetype_family, sku_family, zone_key, shift_type, detector_family)`.
  `sku_family` comes from the twin aggregate metadata when available; otherwise it is the
  explicit `"unknown"` value. The key contains no GTIN-level or personal identity.
- **MEM2 — upsert.** Increment `hit_count`, store `last_outcome`, `last_outcome_at`,
  `last_case_id` and the response prefill. Late labels only replace `last_outcome_at` when
  `(recorded_at, outcome_id)` is newer; otherwise they increment counts and leave the last
  outcome unchanged.
- **MEM3 — response use.** On a new case, a memory hit at or above
  `recurrence_hits` applies a capped `severity_uplift` and pre-fills the configured action and
  reason in the plan item. The uplift is recorded on the plan item and plan hash. It never
  creates an approval, task, control command or stock write.
- **MEM4 — mode boundary.** Memory is read and written only in `learning` mode. `frozen` mode
  does not consult it and does not apply uplift or prefill. A regression test compares frozen
  Phase 5 golden hashes byte-for-byte.
- **MEM5 — privacy.** Memory rows contain operational keys and outcome categories only. No
  approver reference, operator ID, device ID, free text or raw event body is stored.

**Acceptance:** key and upsert tests; late-label ordering; uplift cap; no-auto-execute test;
frozen-hash regression; privacy test.

### 5.4 Checkpoints, registry, rollback and retirement (REG)

- **REG1 — cadence.** A checkpoint is considered only when a tick crosses a simulated UTC day
  boundary (configurable, default 00:00) and the global watermark is at or beyond the boundary
  plus allowed lateness. The checkpoint ID is deterministic:
  `uuid5(LEARNING_NAMESPACE, f"checkpoint:{run_id}:{day}")`. A PostgreSQL advisory lock per run
  prevents concurrent checkpoint execution.
- **REG2 — candidates.** Generate candidates only for configured families with an active
  artifact and sufficient support. The default mutation is a deterministic jitter of scalar
  thresholds (for example residual/poisson/dwell) seeded from
  `(run_id, day, family, base_artifact_id, policy_version)`. Respect
  `max_candidates_per_checkpoint` and `compute_cap_seconds`. Never mutate an active artifact;
  write a new content-addressed artifact.
- **REG3 — shadow evaluation.** Evaluate each candidate on the checkpoint window using labels
  available by the boundary, not the learning holdout. Require `support >= min_support`,
  `fitness >= active_fitness + fitness_margin`, `false_positive_rate <= fp_budget` and
  `compute <= cap`. Record the metrics and an enumerated rejection reason for every candidate.
- **REG4 — promotion.** Promote the best passing candidate per family through
  `ArtifactRegistry.promote()` with an explicit `learning_checkpoint` reason and system actor.
  The promotion is a pointer change plus an append-only promotion record and audit entry; the
  previous artifact remains readable. If no candidate passes, record `skipped`; do not promote
  a worse artifact.
- **REG5 — rollback.** Expose a guarded rollback that calls the existing registry rollback,
  writes a `rollback` promotion record and an audit entry, and is idempotent. Rollback is a
  pointer change, not a deploy. It must restore the exact previous artifact for that family.
- **REG6 — retirement and reinstatement.** If the active artifact's precision stays below the
  configured floor for `sustained_days` with at least `min_evaluations`, set the family state
  to `retired`; detection skips that family. Reinstatement is an explicit manager action with
  a reason and audit entry. Retirement never deletes artifacts or histories.
- **REG7 — idempotence.** Re-running the same checkpoint produces the same candidate IDs,
  metrics and decisions. A retry after a crash either replays the completed checkpoint or
  leaves it `failed` with a reason; it never double-promotes.

**Acceptance:** day-boundary/watermark test; candidate determinism; support/margin/FP/compute
gates; pointer immutability; rollback test; retirement/reinstatement test; crash/retry test;
in-memory/PostgreSQL promotion-history parity.

### 5.5 Random audits and IPW (AUD)

- **AUD1 — sampling frame.** Build the frame from all eligible SKU-locations, independent of
  alarms. Strata: value bucket × zone risk × confidence bucket × archetype family; an
  unflagged location uses the explicit `"unflagged"` archetype stratum. The frame and strata
  are deterministic for a shift.
- **AUD2 — budget.** Reuse `triage.audit_reserve_share` and the configured
  `minutes_per_count`; do not create a second reserve. Default 10% of controller count
  minutes, swept at 0/5/10/20% in the report. Every sample has a due time and an owner role,
  never a person.
- **AUD3 — selection.** Allocate samples proportionally across strata with a configured
  minimum per stratum. Use a deterministic PRNG seeded by `(run_id, shift_key, policy_version)`
  and record `selection_probability = n_selected / n_frame` per stratum. Selection is
  independent of alarm state.
- **AUD4 — audit labels.** A controller records the audit result through a guarded learning
  endpoint (or the eval sim-operator path): `confirmed`, `rejected` or `inconclusive`, with
  source `human`/`sim_operator`. Audit labels are linked to the sample, not to a case.
- **AUD5 — IPW estimator.** With `p_i` the recorded selection probability and `y_i` the audit
  label indicator, estimate population true positives as
  `TP_hat = sum(y_i / p_i)` and recall as `detected_true_positives / TP_hat`. Compute a
  cluster bootstrap by run/stratum (default 2,000 resamples, fixed seed) for a 95% interval.
  Report the estimator, assumptions, effective sample size and any stratum with zero or
  near-zero selections. Weighted calibration uses the same weights over audited locations.
- **AUD6 — coverage and censoring.** Report planned vs completed audits, labelled vs censored
  samples, coverage by stratum and the labour minutes consumed. Unlabelled samples at the
  window end are censored, not negative.
- **AUD7 — separation from case precision.** Audit labels for unflagged locations are never
  joined into case TP/FP. A test constructs an audit true positive on an unflagged location
  and asserts case precision is unchanged.

**Acceptance:** known-population IPW test with a synthetic sample; probability/stratum audit;
bootstrap CI reproducibility; budget sweep; coverage/censoring report; separation test.

### 5.6 Learning evaluation (EVAL)

- **EVAL1 — pre-registration.** Add `configs/eval/learning_protocol.v1.yaml` for the existing
  `learning_holdout` split (days 121–180, seed 2028; the detection holdout at days 91–120 and
  seed 2027 stays sealed) with the primary metric, success margin, label-delay and
  missing-rate distributions, audit budget sweep, bootstrap seed and CI method, censoring rule
  and negative control. Hash and commit it before opening the learning holdout. The detection
  holdout is not referenced.
- **EVAL2 — access gate.** Split the holdout guard: `assert_evaluable` continues to refuse the
  detection holdout for Phase 6; a separate `open_learning_holdout(protocol_hash)` requires the
  committed protocol and a signed pre-registration record, logs access, and is tested. It is
  never called by the detection evaluation path.
- **EVAL3 — labels in evaluation.** A `SimOperatorLabelPolicy` generates outcome records for
  flagged cases and audit samples with the configured delay, false-confirm/false-reject noise
  and missing rate. The learning service sees only those records. The evaluation harness joins
  truth after the fact for scoring. The learning module never receives a truth field.
- **EVAL4 — arms.** Compare:
  1. `learning_on`: immediate fitness/memory, checkpoints and promotions enabled;
  2. `frozen`: no memory use, no candidate generation, no promotions (fitness counters may
     still be recorded for reporting);
  3. `strong_baseline`: the frozen Phase 4 tournament-selected detector set plus the ABC count
     policy for count-efficiency comparison.
  All arms use the same simulated world, label delays, audit budget and seeds.
- **EVAL5 — metrics.** Report precision and recall over time, calibration (Brier/ECE), fitness
  calibration (predicted fitness vs observed), promotions and retirements, detection-latency
  trend, learning regret versus frozen, audit coverage and censoring. Use the Phase 3
  interval helpers and cluster bootstrap; report effective sample size.
- **EVAL6 — negative control and leakage.** Run a shuffled-label arm; it must perform at
  chance and is reported. Add an import test that learning/application/memory modules do not
  import `immune.eval` or truth modules, and a test that a truth-reading monkeypatch is never
  called by the learning path.
- **EVAL7 — report.** Write
  `artifacts/reports/learning/<run_id>/learning.{json,md}` plus a manifest with protocol hash,
  config hashes, seeds, artifact IDs, dataset ID and access-log summary. Publish a negative
  result unchanged. The detection holdout remains sealed.

**Acceptance:** protocol hash committed before access; holdout access test; three-arm report;
IPW recall and CI; censoring and coverage; shuffled-label result; truth-leak tests; no
detection-holdout read.

### 5.7 Persistence and migration `0017` (DB)

- **DB1 — tables.** Add `learning.fitness`, `learning.credit`, `learning.signature_memory`,
  `learning.calibration_stats`, `learning.audit_sample`, `learning.audit_label`,
  `learning.checkpoint`, `learning.candidate`, `learning.family_state` and
  `learning.retirement` as specified in §7.
- **DB2 — triggers.** Append-only tables reject update/delete. Mutable aggregates require a
  `version` increment and reject deletes. Checkpoint rows allow only terminal status/metrics
  updates. Candidate decisions are insert-once. `learning.audit_label` is unique per sample.
- **DB3 — grants.** `immune_app` gets SELECT/INSERT on learning tables and UPDATE only on
  mutable aggregates and audit-sample status; `immune_readonly` and `immune_eval` get SELECT
  on read models; the control writer, simulator and audit roles get nothing. `sim_truth`
  remains denied to the engine. Add `GRANT USAGE ON SCHEMA learning` explicitly.
- **DB4 — repositories.** Add `LearningRepository` ports plus in-memory and PostgreSQL
  adapters. Reuse the existing `ArtifactRegistry` for promotions; do not create a second
  registry.
- **DB5 — migration tests.** Apply `0017` from empty, assert `0017 (head)`, run grant,
  immutability, version and isolation tests, and verify downgrade drops only Phase 6 objects.

**Acceptance:** migration-check; DB suite at `0017`; grant matrix; immutability and version
guards; no truth grant.

### 5.8 API and UI (API)

- **API1 — read models.** Add:
  - `GET /v1/runs/{run_id}/learning/fitness`
  - `GET /v1/runs/{run_id}/learning/memory`
  - `GET /v1/runs/{run_id}/learning/checkpoints`
  - `GET /v1/runs/{run_id}/learning/checkpoints/{checkpoint_id}`
  - `GET /v1/runs/{run_id}/learning/audits`
  - `GET /v1/runs/{run_id}/learning/report`
  All support the existing cursor pagination convention and expose no identity.
- **API2 — commands.** Add:
  - `POST /v1/runs/{run_id}/learning/checkpoints/{checkpoint_id}/rollback` with
  `Idempotency-Key` and a `manager` role; delegates to the registry rollback.
  - `POST /v1/runs/{run_id}/learning/families/{family}/reinstate` with `Idempotency-Key` and a
  `manager` role; records an explicit reason.
  - `POST /v1/runs/{run_id}/learning/audits/{sample_id}/label` with `COUNT_L2` permission,
  `Idempotency-Key`, and an enumerated outcome/source.
  There is no endpoint to force a promotion or bypass checkpoint evaluation.
- **API3 — RBAC.** Read endpoints require `READ` (`viewer`). Audit labels require
  `COUNT_L2` (controller); rollback/reinstate require `manager`. No admin approval or stock
  write is involved.
- **API4 — OpenAPI.** Extend `contracts/openapi/query.v1.yaml` with request/response schemas and
  examples; add contract tests and a UI contract test.
- **API5 — UI.** Add a minimal Learning view: mode banner, fitness table, signature-memory
  table, checkpoint timeline/candidate decisions, audit coverage and a manager rollback button.
  The UI calls only the API. No polished product workflow.

**Acceptance:** endpoint/RBAC/idempotency tests; OpenAPI examples validate; UI contract; no
identity or free text in responses.

### 5.9 Observability (OBS)

- **OBS1 — metrics.** Add counters/gauges/histograms for labels received/applied/censored by
  source and outcome, fitness updates, memory updates, checkpoints by decision, candidates by
  family/decision, promotions/retirements, audit samples by stratum/status, audit coverage,
  IPW recall, checkpoint duration and rejected truth-label attempts (must be zero).
- **OBS2 — logs.** Structured logs with `run_id`, `family`, `checkpoint_id`, `candidate_id`,
  `sample_id` and enumerated reasons. No outcome free text, identity, raw payload or truth.
- **OBS3 — alerts.** Learning stalled (no labels for a configured window), checkpoint failure,
  promotion without minimum support, audit coverage below floor, audit backlog, retirement,
  registry rollback, and any truth-label rejection or truth-read attempt.
- **OBS4 — worker health.** The `worker` heartbeat covers checkpoint execution; a failed
  checkpoint is logged and retried idempotently, not silently skipped.

**Acceptance:** metrics endpoint test; log privacy test; alert fixtures; worker heartbeat.

### 5.10 Documentation and decisions (DOC)

- **DOC1 — ADRs.** Add ADR-0023 (labels, mode and learning boundary), ADR-0024 (fitness,
  attribution and signature memory), ADR-0025 (checkpoints, promotion and retirement),
  ADR-0026 (random audits and IPW). Update the ADR index.
- **DOC2 — normative protocol.** Add `docs/learning.md` covering labels, fitness, memory,
  checkpoints, audits, IPW, mode separation, censoring and truth isolation.
- **DOC3 — plan/report.** Link this plan from `docs/implementation-plan.md` and README; write
  `docs/phases/phase-6-report.md` with commands, counts, hashes and limitations.
- **DOC4 — evaluation protocol.** Add the pre-registration document/config and its hash to the
  report. The detection holdout remains sealed and is not mentioned as an input.

**Acceptance:** links resolve; ADRs accepted; protocol hash recorded; report reproducible.

### 5.11 Verification and gate (VER)

- **VER1 — fast loop.** `make lint`, `make typecheck`, `make test-imports`.
- **VER2 — unit/property.** `make test`, plus `make test-learning` for fitness, memory,
  checkpoints, IPW, late labels and censoring.
- **VER3 — contracts/API.** `make test-contract`, `make test-api`, OpenAPI and UI contract
  tests.
- **VER4 — database.** `make migrate-check`, `make test-db-invariants` from empty to `0017`;
  grants, immutability, version and truth-isolation tests.
- **VER5 — evaluation.** `make learning-eval` runs the pre-registered learning holdout and
  writes the report; `make learning-perf` runs the checkpoint/IPW slice. The detection holdout
  is still sealed.
- **VER6 — determinism.** Frozen Phase 5 golden hashes unchanged; repeated learning runs with
  the same seed and label schedule produce identical fitness, memory, candidate and promotion
  decisions; in-memory and PostgreSQL agree.
- **VER7 — security.** `make security`; secret scan, dependency audit, privacy tests and
  truth-grant tests.
- **VER8 — Compose.** Build `immune:phase6`, start all services, probe API/UI/metrics, verify
  learning read endpoints, audit verification and no truth access. Record Compose as passed or
  explicitly not run.
- **VER9 — gate.** Add `make verify-phase6` combining the checks, add CI jobs `learning` and
  `learning-perf`, and include them in branch-protection guidance.

## 6. Contracts and data formats

### 6.1 Learning policy

Add `configs/policy/learning.v1.yaml`:

```yaml
version: learning.v1
policy_version: policy.learning.v1
mode: frozen                       # frozen | learning; demo overrides explicitly
fitness:
  prior_tp: 1
  prior_fp: 1
  cost_prior_cents: 10000
  min_support: 20
  attribution: highest_pi
  excluded_outcomes: [inconclusive, duplicate, superseded]
memory:
  enabled: true
  recurrence_hits: 3
  severity_uplift_max: "0.15"
  prefill_action: L2_count
  prefill_level: L2
checkpoint:
  day_boundary_utc: "00:00"
  window_days: 7
  candidate_families: [residual_z, poisson_residual, dwell_sequence]
  threshold_jitter_pct: "0.05"
  seed: 17
  min_support: 30
  fitness_margin: "0.02"
  max_false_positive_rate: "0.10"
  max_candidates: 8
  compute_cap_seconds: 30
  retirement:
    min_evaluations: 100
    precision_floor: "0.50"
    sustained_days: 7
audit:
  minutes_per_count: 5
  strata: [value_bucket, zone_risk, confidence_bucket, archetype_family]
  min_per_stratum: 1
  bootstrap_resamples: 2000
  seed: 17
labels:
  sources: [human, sim_operator]
  reject: [sim_truth_eval]
```

`audit_reserve_share` stays in `configs/policy/triage.v1.yaml`; Phase 6 must not duplicate it.
The learning policy hash is part of every checkpoint, report and candidate record. Mode
precedence is: explicit evaluation flag or `IMMUNE_LEARNING_MODE` test override, then the
policy file. The API and worker load the same policy; there is no second mode source.

### 6.2 Canonical records

All canonical records use sorted keys, decimal strings, integer cents and UTC timestamps.
Wall-clock fields are excluded from hashes and replay decisions.

- **Fitness:** `run_id`, `family`, `artifact_id`, `tp`, `fp`, excluded counts,
  `value_tp_cents`, `value_fp_cents`, `fitness`, `cost_fitness`, `support`,
  `last_label_at`, `version`.
- **Credit:** `credit_id`, `run_id`, `case_id`, `outcome_id`, `family`, `artifact_id`,
  `role` (`highest_pi`/`contributor`), `probability`, `outcome`, `credit_kind`
  (`tp`/`fp`/`excluded`), `weight`.
- **Signature memory:** key fields, `hit_count`, `last_outcome`, `last_outcome_at`,
  `last_case_id`, `prefill_action`, `prefill_level`, `severity_uplift`, `version`.
- **Audit sample:** `sample_id`, `run_id`, `shift_key`, `stratum`, `gtin`, `location_key`,
  `zone_key`, `selection_probability`, `selected_at`, `due_at`, `status`.
- **Checkpoint:** `checkpoint_id`, `run_id`, `simulated_day`, `status`, window, `seed`,
  `config_hash`, `policy_version`, `candidates_evaluated`, `summary`.
- **Candidate:** `candidate_id`, `checkpoint_id`, `family`, base/candidate artifact IDs,
  `mutation`, `seed`, support/fitness/FP/compute metrics, `decision`, `reason_code`.

### 6.3 Fitness and attribution

For each labeled case:

```text
contributors = evidence cards linked to the case, with detector_family and probability
winner        = max by (probability, detector_family, alarm_id)
if outcome == confirmed: winner gets TP, others are reported contributors
if outcome == rejected:  winner gets FP, others are reported contributors
if outcome in {inconclusive, duplicate, superseded}: winner gets excluded, others reported
F_d = (TP_d + 1) / (TP_d + FP_d + 2)
F_cost_d = (value_tp_d + prior_cents) / (value_tp_d + value_fp_d + prior_cents)
```

A case with no detector evidence is reported as `unattributed`; it never updates fitness. A
case with multiple evidence versions uses the latest evidence version per alarm and the
highest probability for that alarm.

### 6.4 IPW estimator

For a shift/window with frame of size `N`, stratum `h`, selected sample size `n_h`, frame size
`N_h`, and selection probability `p_h = n_h / N_h`:

```text
TP_hat = sum over labelled audited locations of y_i / p_i
recall_hat = detected_true_positives / TP_hat
weighted_brier = sum(w_i * (p_i - y_i)^2) / sum(w_i),  w_i = 1 / p_i
```

`detected_true_positives` comes from confirmed case outcomes, not truth. Confidence intervals
use a cluster bootstrap over runs/strata with a fixed seed. Report `N`, `n_h`, `N_h`, `p_h`,
labelled and censored counts, effective sample size and any zero-probability stratum. If
`TP_hat = 0`, recall is reported as `null` with the zero-denominator reason, not as zero or
one. Audit labels are never merged into case precision.

### 6.5 Learning protocol

`configs/eval/learning_protocol.v1.yaml` is committed before the learning holdout is opened:

```yaml
version: learning-protocol.v1
split: learning_holdout
primary_metric: case_precision
success_margin: "0.02"             # pre-registered, not tuned after the run
label_delay_minutes: [15, 1440]
missing_label_rate: "0.10"
false_confirm_rate: "0.05"
false_reject_rate: "0.05"
audit_budget_sweep: ["0.00", "0.05", "0.10", "0.20"]
bootstrap_seed: 17
bootstrap_resamples: 2000
censor_open_cases: true
negative_control: shuffled_labels
detection_holdout: sealed
```

The protocol hash and a signed pre-registration note go into the report. Changing the protocol
after opening the holdout requires a new ADR and a new split; it is not a Phase 6 tweak.

### 6.6 API additions

The read models expose `fitness`, `memory`, `checkpoints`, `audits` and `report`. Commands are
limited to rollback, reinstatement and audit labelling; there is no force-promote endpoint.
The OpenAPI contract follows the Phase 5 cursor and RFC 7807 conventions.

### 6.7 Event contract

No new event type or envelope field is introduced. Case labels reuse the existing `outcome`
decision event and `triage.case_outcome`. Audit labels are append-only `learning` records with
event time and an audit-chain entry; they are not stock decisions and do not enter the control
path. The v1 event contract remains frozen.

## 7. Migration `0017` and invariants

### 7.1 Alembic shape

`migrations/learning/versions/0017_phase6_learning.py`, revision `0017`, down revision `0016`.
The `learning` schema already exists from `0006`; `0017` creates tables, indexes, triggers and
grants, and its downgrade drops only those objects. It does not drop the schema.

### 7.2 Tables

| Table | Purpose | Mutability |
|---|---|---|
| `learning.fitness` | Per run/family/artifact TP/FP/excluded and fitness | Mutable with `version` |
| `learning.credit` | Per outcome/contributor attribution | Append-only |
| `learning.signature_memory` | Recurrence key, hits, last outcome, prefill | Mutable with `version` |
| `learning.calibration_stats` | Score/outcome bins per family/artifact | Mutable with `version` |
| `learning.audit_sample` | Stratified sample and selection probability | Insert once; status/label link mutable |
| `learning.audit_label` | Audit outcome label | Append-only, unique sample |
| `learning.checkpoint` | Day-boundary checkpoint and summary | Insert once; terminal status update |
| `learning.candidate` | Candidate artifact, metrics and decision | Insert once |
| `learning.family_state` | Active/retired state and precision | Mutable with `version` |
| `learning.retirement` | Retire/reinstate history | Append-only |

Every table has `run_id` leading its indexes. Unique constraints include
`(run_id, family, artifact_id)` for fitness/calibration, the signature key for memory,
`(run_id, shift_key, gtin, location_key)` for audit samples, `(run_id, simulated_day)` for
checkpoints, and `(checkpoint_id, family, candidate_artifact_id)` for candidates.

### 7.3 Triggers and grants

- `learning.credit`, `learning.audit_label`, `learning.candidate` and `learning.retirement`
  reject UPDATE and DELETE.
- `learning.audit_sample` allows only status/label-link updates; probabilities and frame fields
  are immutable.
- `learning.checkpoint` allows only `status`, `completed_at`, `candidates_evaluated` and
  `summary` after insert.
- Mutable aggregates require `NEW.version = OLD.version + 1` and reject DELETE.
- `learning.audit_label` and `learning.credit` are unique by their source IDs.
- `immune_app`: SELECT/INSERT on all learning tables; UPDATE on `fitness`,
  `signature_memory`, `calibration_stats`, `family_state`, `audit_sample`
  (status/label link only) and terminal `checkpoint` fields only.
- `immune_readonly` and `immune_eval`: SELECT on all learning tables.
- `immune_control_writer`, `immune_simulator`, `immune_audit`: no learning grants.
- `sim_truth` remains denied to `immune_app`; add a grant assertion to the DB suite.

### 7.4 Invariant tests

Add DB tests for migration head `0017`, table/column presence, unique keys, append-only
triggers, version guards, checkpoint terminal transitions, grant matrix, `sim_truth` denial,
and downgrade. Extend `tests/integration/db/test_schema.py` and
`tests/integration/db/test_grants.py`; add `tests/integration/db/test_phase6_learning.py`.

## 8. Test plan

| Area | Tests |
|---|---|
| Labels | Human/sim_operator accepted; truth source rejected at API/application/DB; duplicate outcome idempotent; late/out-of-order labels deterministic; open-case censoring |
| Fitness | Formula with priors; TP/FP/excluded; highest-π attribution and tie-break; unattributed cases; cost-weighted units; calibration counters |
| Memory | Key construction and `unknown` fallback; hit increment; last-outcome ordering; uplift cap; prefill; no auto-execute; frozen bypass |
| Checkpoints | Day boundary/watermark; deterministic candidate IDs and metrics; support/margin/FP/compute gates; promotion pointer; no-op/skip; crash/retry; in-memory/PostgreSQL parity |
| Registry | Active artifact immutability; promotion history; rollback restores pointer; retirement/reinstatement; audit entry per decision |
| Audits | Stratified frame independent of alarms; probabilities recorded; known-population IPW; bootstrap CI reproducibility; 0/5/10/20% sweep; coverage/censoring; audit labels do not enter case precision |
| Evaluation | Protocol hash before access; detection holdout refused; learning holdout gated; learning-on/frozen/strong-baseline report; shuffled-label control; truth-leak import and runtime tests |
| API/UI | Read endpoints, cursor pagination, RBAC, idempotency, OpenAPI examples, UI contract, no identity |
| DB | Migration from empty, grants, immutability, version guards, head `0017`, downgrade |
| Determinism | Frozen Phase 5 golden hashes unchanged; repeated learning run hashes identical; late-label replay identical |
| Security | Secret scan, dependency audit, privacy keys, no truth read, no operator/device IDs |
| Performance | Outcome update p95, checkpoint over 10k labels, IPW bootstrap, memory lookup |

## 9. Determinism, safety, privacy and performance

- **Hash scope.** Mutable fitness, memory, checkpoint and audit state are excluded from the
  Phase 5 action-log hash. Promotions change the active artifact and therefore future detector
  outputs; the active artifact IDs and policy hashes are recorded in the evaluation manifest
  and report, not retroactively inserted into past action logs.
- **Frozen mode.** Frozen mode disables memory use, candidate generation and promotion. It may
  still record fitness for reporting. Golden tests run the Phase 5 scenarios and compare
  action-log/evidence hashes before and after Phase 6.
- **Late labels.** TP/FP counters are commutative. Memory last-outcome and checkpoint windows
  use `(recorded_at, outcome_id)`; replaying labels in a different arrival order yields the
  same state.
- **Truth isolation.** `immune.application`, `immune.policy`, `immune.memory` and
  `immune.detectors` must not import `immune.eval` or `sim_truth`. The evaluation harness is
  the only place truth is joined, after learning decisions. DB grants enforce the same.
- **Privacy.** No approver identity, operator ID, device ID, customer data or free text in
  learning tables, logs, metrics or reports. Signature memory uses operational keys only.
- **Performance targets.** Outcome update p95 < 100 ms; memory lookup p95 < 10 ms; checkpoint
  over 10,000 labels < 5 s in-memory; 2,000-resample IPW bootstrap < 5 s; 30-day learning
  replay target < 10 minutes in-memory. Record measured values; a miss is a reported finding,
  not a hidden pass.

## 10. Sequencing and critical path

1. ADR-0023/0024/0025/0026, `docs/learning.md` skeleton and `learning.v1.yaml`.
2. Pure domain/memory modules: fitness, credit, signature memory, candidate mutation.
3. In-memory label/fitness/memory path with unit and property tests.
4. Migration `0017`, repositories and DB invariant tests.
5. Checkpoint service, registry promotion/rollback/retirement, worker integration.
6. Audit sampler, IPW estimator and report data.
7. API/UI read models, metrics and alerts.
8. Learning evaluation harness, protocol pre-registration, holdout run and report.
9. Verification gate, Compose evidence, ADR/report links.

**Critical path:** labels → fitness/credit → memory → checkpoint/registry → learning report.
Audits can proceed in parallel after the label model is stable. The protocol must be frozen
before step 8; do not defer it until after seeing results.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Truth leaks into labels or candidates | Source validation at three layers; import tests; DB grants; truth-read monkeypatch test |
| Selection bias inflates learning | Alarm-independent stratified audits; recorded probabilities; IPW; censoring; coverage report |
| Learning degrades precision | Frozen default; support/margin/FP gates; promotion only after shadow evaluation; rollback; negative results published |
| Late or missing labels break determinism | Event-time ordering; commutative counters; idempotent outcome IDs; missing-label evaluation arm |
| Checkpoint nondeterminism | Deterministic seeds/hashes; simulated day boundaries; advisory lock; candidate ID replay test |
| Overfitting the demo or holdout | Pre-registered protocol; held-out learning split; CIs; shuffled-label control; no detection-holdout access |
| Signature memory amplifies false alarms | Capped uplift; recurrence threshold; no auto-execute; frozen regression test |
| Audit labour cost | Reuse 10% reserve; 0/5/10/20% sweep; report value and coverage |
| Scope creep into full clonal research | Scalar-threshold candidates only; V/clonal evolution is an optional spike and cut first |
| Runtime overhead in the live path | Worker checkpoint execution; compute cap; async/queued evaluation; measured p95 |
| Migration/grant regression | Empty-database migration; grant matrix; immutability/version tests; downgrade |
| Contract drift | OpenAPI examples, UI contract tests, additive schema changes only |

## 12. Phase 7 handoff

Phase 7 may start when:

- [ ] Phase 6 labels, fitness, memory, checkpoint, audit and learning-report deliverables are
      verified; `docs/phases/phase-6-report.md` links the evidence.
- [ ] Learning-on/frozen/strong-baseline results are published with CIs; IPW recall, coverage
      and open-case censoring are reported; a negative result is acceptable.
- [ ] Promotion and rollback are exercised; the active artifact pointer and promotion history
      are reproducible; no active artifact was mutated.
- [ ] Frozen Phase 5 golden hashes are unchanged; no truth leakage was found.
- [ ] The detection holdout is still sealed; only the learning holdout was opened under the
      pre-registered protocol.
- [ ] The learning report manifest includes protocol/config/seed/artifact hashes for Phase 7
      scale reproduction.
- [ ] Known limitations (simulator labels, demo persistence, single node, optional clonal
      spike) are recorded.

## 13. Manual demonstration script

```text
1. Start the demo in learning mode with the deterministic simulator.
   -> mode banner shows "learning"; frozen evaluation commands still force frozen.

2. Deliver a confirmed outcome for a case.
   -> fitness panel increments TP, cost fitness updates, and the attributed family is shown;
      other contributors are reported without credit.

3. Deliver a second confirmed outcome for the same signature key.
   -> signature memory hit count increases; the next case shows a capped severity uplift and
      a prefilled L2 count; no approval, task or stock write is created automatically.

4. Cross a simulated day boundary.
   -> checkpoint lists deterministic candidates, support/margin/FP/compute metrics and a
      promotion or rejection reason; the registry pointer changes only on promotion.

5. Roll back the promotion as a manager.
   -> the pointer returns to the previous artifact; the rollback appears in audit and history.

6. Complete a random audit sample.
   -> audit coverage and IPW recall update; an unflagged audit true positive does not change
      case precision; censored samples are reported separately.

7. Run the learning holdout report.
   -> learning-on vs frozen vs strong baseline, IPW recall with CI, censoring, shuffled-label
      control and protocol hash; detection holdout remains sealed.
```

## 14. Decisions to confirm before implementation

These are implementation defaults, not architecture changes:

1. **Mode source.** `configs/policy/learning.v1.yaml` is the single source; API and worker both
   load it; evaluation flags override for tests. No second `IMMUNE_LEARNING_MODE` production
   default. Confirm before wiring the worker.
2. **Cost-weighted fitness.** Use confirmed value-at-risk cents and false-positive cost cents
   with a configured prior (§6.3). Confirm the valuation source with triage.
3. **Signature key.** `sku_family` comes from twin metadata; fallback is `"unknown"`. Confirm
   the metadata field and whether a missing family should suppress the uplift.
4. **Candidate scope.** Default scalar-threshold jitter for residual/poisson/dwell only.
   V-detector/clonal repertoire mutation is an optional spike, disabled by default.
5. **Promotion reason.** Extend the `twin.detector_promotion` check constraint with
   `learning_checkpoint` and `retirement` (additive enum extension). Confirm the migration
   approach with the detection owner.
6. **Retirement model.** `learning.family_state` controls runtime skipping; artifacts and
   promotion history are never deleted. Reinstatement is manager-only.
7. **Audit label storage.** Audit labels live in `learning.audit_label`, not a new event type;
   they are replayable learning records with event time. Confirm this does not weaken the
   "human decisions are events" rule.
8. **IPW strata.** Unflagged locations use an explicit `"unflagged"` archetype stratum until a
   deterministic predicted-archetype assignment exists. Confirm the estimator and strata with
   the evaluation owner.
9. **Learning holdout authority.** The protocol hash and sign-off must be recorded before
   `make learning-eval`; the detection holdout remains Phase 7. Confirm the sign-off role.
10. **UI scope.** Minimal read-only learning views plus manager rollback/reinstate; no
    interactive candidate promotion or polished queue until Phase 8.

Any change to the truth boundary, label taxonomy, holdout policy, registry grant or promotion
authority needs an accepted ADR and a `progress.md` `Blocked` entry until decided.
