# IMMUNE — Implementation Plan

**Version 1.0** · **2026-12-01**

| Field | Value |
|---|---|
| Status | Draft for review |
| Companion to | `docs/architecture.md` v3.1 |
| Scope | Build, evaluate and package IMMUNE |
| Scheduling | Dependency-ordered phases with exit gates; no hard deadline |

> `docs/architecture.md` remains normative for behavior. `contracts/` is normative for syntax. This plan is the execution view of the delivery plan in §12; where they differ, the architecture and contracts win.

## 1. How to use this plan

- Phases are ordered by dependency, not by calendar. A phase starts only when its prerequisites' exit criteria are met.
- Each phase has a goal, work items, deliverables and exit criteria. The exit criteria are the gate.
- Workstreams run in parallel inside a phase. The critical path is **P0 → P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8**.
- Safety, determinism and contracts are built from Phase 0, never retrofitted.
- A feature is complete only when it has tests, documentation, and the relevant invariant check.
- No phase gate is passed on a demo alone; the evidence must be reproducible.

**Scope assumptions** (from architecture §1.4):

- One warehouse per run; cross-site transfers are out of scope.
- UTC event timestamps; no network is required at runtime.
- A single-node demo; the pilot is one instance with managed PostgreSQL.
- Humans approve every stock-changing action; the engine never writes stock on its own.
- The demo runs through Docker Compose; the full evaluation runs headless.

## 2. Phase map

| Phase | Theme | Primary outcome | Gate highlight |
|---|---|---|---|
| **0** | Foundation | Repo, contracts, ports, CI, Compose skeleton, safety invariants | Golden hash works; contracts green; unapproved write and approval reuse blocked |
| **1** | Vertical slice | One scenario from simulator event to case and UI, in-process | End-to-end run; replay hash stable; snapshot/cursor works |
| **2** | Twin and time | Canonical event-time state under lateness, disorder and outages | p95 < 2 s; corrections converge; restart recovers |
| **3** | Evaluation spine | Sealed truth, matcher, baseline, datasets, metrics | Metrics on slice scenarios; adapter equivalence; fidelity documented |
| **4** | Detection | Innate + adaptive detectors with calibration and evidence | Calibration reported; evidence on every alarm; per-family attribution |
| **5** | Triage and control | Case lifecycle, capacity planning, approvals, control writer | Zero unapproved writes; approval binding tests; equal-budget curve |
| **6** | Learning | Fitness, memory, registry checkpoints, random audits | Learning-on/off report; IPW recall; rollback works |
| **7** | Evaluation at scale | Pre-registered evaluation, distribution shift, chaos, reports | Gates with CIs; manifest; archive restore and DLQ replay |
| **8** | Product and pilot readiness | Usable demo, complete docs, runbook, pilot package | Compose plays all scenarios; audit replay; runbook drills |

## 3. Workstreams

| Workstream | Scope | Primary phases |
|---|---|---|
| **Contracts and domain** | Event schemas, OpenAPI, domain types, ports, schema evolution | 0–2, then ongoing |
| **Platform and twin** | Gateway, event log, clock, twin projections, obligations, snapshots, recovery | 0–2 |
| **Simulator and evaluation** | Physical/scan simulator, truth store, matcher, baseline, statistics, reports | 1, 3, 7 |
| **Detection and ML** | Innate rules, feature windows, detectors, calibration, registry | 1, 4, 6 |
| **Triage and control** | Cases, policy, capacity, approvals, control writer, audit | 0, 1, 5 |
| **Product and operations** | API, UI, deployment, observability, docs, runbook | 0, 1, 8 |
| **Security and privacy** | RBAC, PII constraints, retention, audit integrity, threat model | 0, 5, 8 |

## 4. Dependencies

```mermaid
flowchart LR
  P0[0 Foundation] --> P1[1 Vertical slice]
  P1 --> P2[2 Twin and time]
  P2 --> P3[3 Evaluation spine]
  P2 --> P4[4 Detection]
  P3 --> P4
  P4 --> P5[5 Triage and control]
  P5 --> P6[6 Learning]
  P3 --> P7[7 Evaluation at scale]
  P4 --> P7
  P5 --> P7
  P6 --> P7
  P5 --> P8[8 Product and pilot readiness]
  P6 --> P8
  P7 --> P8
```

Phase 8 UI and documentation work can begin once the Query contract and case model are stable, but the phase gate remains after Phase 7.

---

# Phase 0 — Foundation

**Detailed execution plan:** [`docs/phases/phase-0-foundation.md`](phases/phase-0-foundation.md).

**Goal.** Establish the repository, contracts, safety invariants, CI and skeletons so later phases build on stable ground.

**Depends on.** Nothing.

### Work

- **Repository and tooling**
  - Create the package layout from §3.6, `pyproject.toml`/lock file, `Makefile`, Compose skeleton, config directories and test layout.
  - Add linting, typing, formatting, `import-linter` rules and pre-commit hooks.
- **Contracts**
  - Define the event envelope, event classes, per-type payloads, quantity semantics, idempotency and correction rules.
  - Create JSON Schema files and a human-readable `docs/event-contract.md`.
  - Draft versioned OpenAPI skeletons for the gateway and Query API with cursor pagination and RFC 7807 errors.
  - Define schema-version and N-1 compatibility rules.
- **Domain and ports**
  - Define pure domain types, aggregate keys and the ports from §3.3.
  - Add in-memory adapter stubs and PostgreSQL adapter skeletons.
- **Determinism harness**
  - Implement canonical JSON (RFC 8785 JCS), action-log/state hashing, seeded RNG utilities and a fixed clock.
  - Add a golden-hash test harness.
- **Database foundation**
  - Create per-module schemas and Alembic migration setup.
  - Create `run`, `event_log`, `state_snapshot`, `ingest_reject`, `raw_event_archive` metadata, audit log and approval tables.
  - Add the unique `(run_id, source_id, source_seq)` constraint.
  - Implement the approval/`approval_use` schema and the database constraint that rejects control events without a valid, bound approval.
  - Add audit hash-chain structure.
- **Security and privacy baseline**
  - Define RBAC roles from §11.2.
  - Add forbidden-key and free-text tests.
  - Keep secrets out of images and logs.
- **CI and Compose**
  - CI: contract tests, N-1 schema compatibility, OpenAPI validation, import rules, unit/property tests and a golden-hash smoke test.
  - Compose: PostgreSQL, core app, control writer stub, simulator stub and UI stub with health checks.
- **Observability baseline**
  - Structured JSON logs with `run_id`, `source_id`, `case_id` and `event_id`.
  - Basic metrics and health endpoints.
- **ADRs**
  - Record the resolved decisions in §15, prioritizing decisions needed by Phases 0–2.

### Deliverables

- Repository scaffold and CI pipeline.
- Event contract and JSON Schemas.
- OpenAPI skeletons.
- Port interfaces and adapter skeletons.
- Determinism and replay harness.
- Database schemas and migrations, including approval constraints.
- Compose skeleton.
- Initial ADR set.

### Exit criteria

- Golden-hash harness runs.
- Contract tests are green.
- An unapproved control-event insert fails.
- Approval reuse fails.
- `docker compose up` brings up the skeleton.
- CI enforces the dependency rule.

### Notes

- Do not build detection logic here.
- The event schema freezes once Phase 2 begins. Later changes require a version bump and an upcaster.

---

# Phase 1 — Vertical slice

**Goal.** Prove one complete path through the system with one scenario and one innate rule.

**Depends on.** Phase 0.

### Work

- **Simulator**
  - Build the minimal physical-stock and observed-scan layers for one scenario.
  - Use deterministic UUIDv5 IDs and a simulator-backed `Clock`.
  - Emit events through the normal gateway path, never by writing engine schemas.
- **Gateway**
  - Validation, idempotency, append to the event log and rejection path.
- **Twin**
  - Minimal stock projection for receipts and putaways.
  - Putaway obligation and overdue detection.
  - Phantom-receipt → overdue-putaway innate rule.
- **Cases and evidence**
  - Open a case from the alarm.
  - Create the first immutable evidence card.
- **Control stub**
  - Stub control writer in shadow mode; record what would have happened.
  - No WMS credentials or external writes.
- **Query and UI**
  - Minimal API plus a minimal Streamlit or CLI queue, case detail and evidence view.
- **Persistence and replay**
  - Basic snapshot/cursor support.
  - Run the same slice through the in-memory adapter and check replay hashing.
- **Metrics**
  - Ingest rate and processing latency.

### Deliverables

- One seeded scenario with a phantom receipt.
- End-to-end test from simulator event to case.
- Stable replay hash.
- Minimal demo UI.

### Exit criteria

- One scenario runs end to end.
- Replay hash is stable.
- Clock adapter and snapshot/cursor work.

### Notes

- This is deliberately thin. Do not add full triage, learning or multiple archetypes.

---

# Phase 2 — Twin and time

**Detailed execution plan:** [`docs/phases/phase-2-twin-and-time.md`](phases/phase-2-twin-and-time.md).

**Implementation status:** Implemented; evidence and the remaining PostgreSQL/Compose checks
are recorded in [`docs/phases/phase-2-report.md`](phases/phase-2-report.md).

**Goal.** Make canonical state correct and recoverable under late, out-of-order and missing input.

**Depends on.** Phase 1.

### Work

- **Two clocks**
  - Live speculative state and canonical event-time state.
  - System clock, simulator-backed clock and log-backed replay clock.
- **Watermarks and ticks**
  - Per-source watermarks with `allowed_lateness` and `max_idle`.
  - Tick emission owned by the clock module; deterministic tick index.
  - Global watermark over healthy sources.
  - Out-of-order detection per source; cross-source order is established only at finalization.
- **Source health**
  - `source_registry` and `source_health`.
  - `DATA_GAP` classification and exclusion from the watermark.
  - Suppression of inventory alarms from a dead source.
- **Twin model**
  - Implement all observation and control event types with the quantity semantics in §5.2.
  - Project `stock_balance`, `stock_serial`, `allocation`, `stock_lot`, `location`, `confidence`, `graph_edge`, `obligation` and `feature_window`.
  - Implement `available = on_hand − allocated` and as-of reconstruction.
- **Obligations**
  - Deadline-ordered queue backed by a partial index.
  - Putaway, inspection, count-decision and QA-hold matching.
  - Partial closes, cancellation and overdue handling.
- **Corrections**
  - Late-event and `supersedes_event_id` path.
  - Restore the nearest snapshot, replay in canonical order, compute the diff and publish `twin.correction`.
  - Bound replay by `max_correction_replay` (default 7 days); rebuild from the archive beyond that.
  - Supersede provisional alarms and provisional-basis cases.
  - Append a new feature-window version.
  - Emit a plan revision if a plan already ran.
  - Open `reconciliation_required` if control was already applied.
- **Snapshots and recovery**
  - Per-aggregate snapshots with a consistent `last_event_offset`.
  - Commit state delta and cursor in one batch.
  - Restart from snapshot to cursor.
  - `LISTEN/NOTIFY` plus a safety poll and dead-letter table.
- **Feature windows**
  - Versioned identity and rebuild support.
  - Evidence records the window IDs and versions used.
- **Tests**
  - Property tests for out-of-order, late, duplicate and correction behavior.
  - Source-outage and kill-between-snapshot-and-cursor tests.

### Deliverables

- Event-time twin.
- Watermark and source-health subsystem.
- Snapshot and correction pipeline.
- Recovery test suite.
- Provisional/final state surfaced through the API.

### Exit criteria

- p95 processing latency < 2 s.
- Late corrections converge to the same state as canonical replay.
- Source outage is classified correctly.
- Incremental rebuild equals full replay.
- Kill between snapshot and cursor recovers without loss.

### Notes

- Freeze the event schema at the start of this phase.
- No wall-clock reads in domain decisions.

---

# Phase 3 — Evaluation spine

**Detailed execution plan:** [`docs/phases/phase-3-evaluation-spine.md`](phases/phase-3-evaluation-spine.md).

**Implementation status:** Implemented. SimPy world, sealed `sim_truth` migration `0013`,
truth episodes, Parquet datasets and manifests, matcher, metrics, ABC baseline, in-memory and
PostgreSQL parity, reports, splits and sealed holdout. Evidence:
[`docs/phases/phase-3-report.md`](phases/phase-3-report.md). The primary metric and holdout
policy are recorded in [ADR-0016](adr/0016-truth-episodes-matcher-holdout.md).

**Goal.** Build an honest measurement system before optimizing detection.

**Depends on.** Phase 2.

### Work

- **Simulator**
  - Physical world and separate observed scan layer.
  - Failure archetypes from §9.2.
  - Configurable noise profiles for scan misses, delays, duplicates and sensor latency.
  - Synthetic demand by default; optional derived M5 data if licensed.
  - Generate each `(scenario, seed, noise_profile)` once as a Parquet dataset with a manifest.
- **Truth store**
  - `physical_balance`, `injection` and `episode` in `sim_truth`.
  - Sealed grants so engine roles cannot read truth.
  - Compute truth episodes at ticks with configured tolerances.
- **Matcher and metrics**
  - Case-to-episode matching on GTIN, compatible location/zone, archetype family and grace windows.
  - Case-level precision, recall, detection latency and unresolved-case handling.
  - Separate provisional, superseded, injection-only and all-truth reporting.
- **Baseline**
  - ABC cycle counting against the same physical world.
  - Configurable count time, blind-count error, labour cost and immediate correction.
  - Equal-budget comparison scaffold.
- **Evaluation harness**
  - In-memory adapters, run manifest and metrics skeleton.
  - JSON and Markdown reports.
  - DuckDB/report query scaffold.
  - PostgreSQL versus in-memory action-log equivalence test.
- **Simulator fidelity**
  - Calibrate noise profiles against pilot/WMS data where available.
  - Otherwise document the limitation and keep a sensitivity analysis plan.
  - Record the noise-profile calibration version in the manifest.
- **Splits**
  - Self, calibration, detection holdout and learning holdout definitions.
  - Short demo slices around injected failures.

### Deliverables

- Full simulator and truth store.
- Matcher and baseline.
- Generated datasets with manifests.
- Metrics, reports and sealed holdout.
- Normative `docs/evaluation.md` and power analysis.
- Simulator fidelity and sensitivity note.

### Exit criteria

- Injection-only and all-truth metrics run on slice scenarios.
- PostgreSQL equivalence test passes.
- Noise-profile calibration is documented.
- Truth access is enforced by grants.

### Notes

- The evaluation runner must never touch live latency.
- Do not tune detectors on the holdout.

---

# Phase 4 — Detection

**Detailed execution plan:** [`docs/phases/phase-4-detection.md`](phases/phase-4-detection.md).

**Implementation status:** Implemented — innate rules, `features.v2`, hierarchical
empirical-Bayes baseline, Stage 2 zoo, calibration, tournament, immutable evidence/registry,
migrations `0014`/`0015`, Query/UI read models and reports. Verification evidence is in
[`docs/phases/phase-4-report.md`](phases/phase-4-report.md); the detection holdout remains
sealed. PostgreSQL and Compose checks still need a capable environment.

**Normative protocol:** [`docs/detection.md`](detection.md); ADR-0017/0018.

**Goal.** Produce calibrated, explainable alarms that earn their place in the tournament.

**Depends on.** Phase 2 (feature windows) and Phase 3 (splits and metrics).

### Work

- **Stage 1 baseline**
  - Hierarchical empirical-Bayes residuals across SKU-location, SKU, family × zone, family, zone and global contexts.
  - Gamma–Poisson for counts and normal–normal for log quantities.
  - Robust score with the specified variance floor.
  - Shift × day-type calendar strata and robust EWMA profiles with ABC-dependent half-life.
- **Additional signals**
  - Dwell time, scan gaps, learned sequence transitions, zone/graph deviation, missingness and confidence.
- **Stage 2 detector zoo**
  - Robust residual z, Poisson/negative-binomial, Isolation Forest, MCD and LOF.
  - Dwell and sequence-transition models.
  - Candidate-generation rate limit.
  - V-detector negative selection as an optional research spike.
- **Calibration**
  - Per-family label attribution; never replicate a case label to every family.
  - Platt/logistic calibration by default; isotonic only with at least 200 positives.
  - `π_case = max(π_i)` as the default.
  - Evaluate the logistic meta-model as an ablation.
  - Report Brier score, ECE, reliability diagrams and bin counts.
- **Tournament**
  - Evaluate families on the calibration split; keep the detection holdout sealed until Phase 7.
  - Pre-register selection multiplicity.
  - Disable families that do not earn their place; publish the result.
- **Evidence and explainability**
  - Every detector returns family, artifact hash, feature window IDs/versions, score, threshold, calibrated probability, event IDs and a templated reason.
  - Every alarm gets an immutable evidence card.

### Deliverables

- Feature and baseline pipeline.
- Detector families and tournament harness.
- Calibration reports.
- Artifact registry with active pointers.
- Evidence-card factory.
- Documented V-detector decision.

### Exit criteria

- Calibration is reported with Brier score and ECE.
- V-detector decision is documented.
- Every alarm has an evidence card.
- Per-family label attribution works.
- Tournament results are recorded on the calibration split; the detection holdout remains sealed.

### Notes

- V-detectors and clonal selection are spikes and the first things cut.
- The explainable Stage 1 signal remains primary.

---

# Phase 5 — Triage and control

**Detailed execution plan:** [`docs/phases/phase-5-triage-and-control.md`](phases/phase-5-triage-and-control.md).

**Implementation status:** Verified — case lifecycle, severity/cost, capacity planner,
approvals, control-writer saga, audit writer, migration `0016`, Query/UI read models and the
equal-budget curve. `make verify-phase5`, **75 PostgreSQL DB tests**, the `immune:phase5`
Compose stack and the assisted-mode go/no-go (ADR-0022: GO stub, NO-GO real WMS) pass.
Evidence: [`docs/phases/phase-5-report.md`](phases/phase-5-report.md).

**Normative protocol:** [`docs/triage.md`](triage.md); ADR-0019/0020/0021/0022.

**Goal.** Turn alarms into capacity-aware cases and let humans approve safe stock actions.

**Depends on.** Phase 4 (alarms and evidence) and Phase 0 (approval schema).

### Work

- **Case lifecycle**
  - `OPEN → TRIAGED → AWAITING_APPROVAL → ACTIONED → CLOSED_CONFIRMED | CLOSED_REJECTED | SUPERSEDED | EXPIRED`.
  - Stable `case_key`, cooldown, reopening, linked child cases and long episodes.
  - Provisional-basis promotion or supersession.
  - Evidence is append-only.
- **Severity and cost**
  - Versioned policy YAML with integer cents.
  - Pure decision function, table tests and deterministic tie-breaks.
  - Guardrails: cold chain ≥ L3, negative available ≥ L2, every control event requires approval.
- **Capacity-constrained triage**
  - Shift-level plans, triggered by a tick after shift end plus allowed lateness.
  - Rank by benefit per minute.
  - Controller, supervisor and QA minute budgets plus an alert cap.
  - Reserved audit budget, aging and fairness.
  - Immutable plans with revisions; selected, deferred and suppressed reasons and expiry.
- **Approvals and RBAC**
  - Immutable approval bound to case, action level, action type, target hash, parameters hash, policy version and expiry.
  - Unique `approval_use` with one reservation and one consumption.
  - Separation of duties; approval TTL (default 24 h) and escalation; no auto-approval.
  - Approver identity only in the access-controlled approval audit.
- **Control writer**
  - `action.approved → validate → control.pending → WMS → control.applied` or failure/unknown.
  - External idempotency, query-before-retry and restart reconciliation.
  - Only the control writer holds WMS write credentials.
  - Shadow mode and the assisted-mode go/no-go criteria.
- **Audit and UI**
  - Mandatory audit hash chain and verification.
  - Approval queue, plan view, capacity math and evidence cards.
- **Tests**
  - Unapproved write, approval reuse, expired approval, requester self-approval.
  - Long-episode test yields one case.
  - Equal-budget curve produced.

### Deliverables

- Case lifecycle and triage planner.
- Approval and RBAC implementation.
- Control writer saga and WMS adapter contract.
- Shadow-mode demo.
- Audit verification.
- Assisted-mode decision record.

### Exit criteria

- Zero unapproved writes.
- Approval binding, single-use and reuse tests pass.
- Long-episode test yields one case.
- Equal-budget curve is produced.
- Assisted-mode go/no-go is documented.

### Notes

- Safety constraints exist from Phase 0; this phase completes the full saga.
- No late correction may auto-reverse a completed control action.

---

# Phase 6 — Learning

**Detailed execution plan:** [`docs/phases/phase-6-learning.md`](phases/phase-6-learning.md).

**Implementation status:** Verified via `make verify-phase6`; migration head is `0017`. Case
labels, fitness, signature memory, checkpoints, promotion/rollback/retirement, random audits/IPW,
API/UI and the learning report exist. The gate includes **81 DB tests**; `immune:phase6` Compose
is healthy at `0017` with passing learning/metrics/audit probes. The detection and learning
holdouts remain sealed. See
`docs/phases/phase-6-report.md`.

**Goal.** Adapt detection and response safely from outcomes without leaking truth.

**Depends on.** Phase 5 (case outcomes and approvals).

### Work

- **Labels**
  - Outcome taxonomy: `confirmed`, `rejected`, `inconclusive`, `duplicate`, `superseded`.
  - Accept `human` and `sim_operator`; reject `sim_truth_eval` at the API and database grant.
  - Realistic label delay, noise and missing labels.
  - Censor open cases; never treat them as negatives.
- **Fitness and memory**
  - Update fitness immediately on outcome; report count and cost-weighted fitness.
  - Attribute credit to the highest-π contributing detector and report the others.
  - Signature memory for recurrence, severity uplift and response prefill.
- **Checkpoints and registry**
  - Clone, mutate, shadow-evaluate, promote and retire at simulated day boundaries.
  - Deterministic seeds, minimum support, fitness margin, false-positive budget and candidate compute cap.
  - Promotion is a registry pointer change with audit and rollback.
  - Never mutate an active artifact.
- **Random audits**
  - Risk-stratified sampling independent of alarms.
  - Reserved count budget: default 10% of count minutes, with a 0/5/10/20% sweep.
  - Record sampling probability and apply IPW.
  - Report coverage and open-case censoring.
- **Learning evaluation**
  - Separate learning holdout with distinct seeds/days.
  - Compare learning-on, frozen and a strong baseline.
  - Metrics: precision/recall over time, calibration, fitness calibration, promotions, retirement, latency trend and regret.
  - Pre-register the success margin.

### Deliverables

- Fitness and signature-memory subsystem.
- Registry checkpoint workflow and rollback.
- Random-audit sampler and IPW estimator.
- Learning-on/off evaluation report.

### Exit criteria

- Learning-on versus learning-off report is published.
- IPW recall estimate is reported.
- Rollback works.
- Open-case censoring is reported.
- No truth leakage in labels or artifacts.

---

# Phase 7 — Evaluation at scale

**Detailed execution plan:** [`docs/phases/phase-7-evaluation-at-scale.md`](phases/phase-7-evaluation-at-scale.md).

**Completion plan:** [`docs/phases/phase-7-completion-plan.md`](phases/phase-7-completion-plan.md).

**Implementation status:** Core implemented. Protocol, campaign runner, pooled statistics,
holdout guard, recovery migration/CLI and replay verification are in the tree. The full
ten-seed campaign, powered holdout unseal/evaluation and Docker-only drills are `not_run`;
the detection holdout remains sealed. Evidence: [`docs/phases/phase-7-report.md`](phases/phase-7-report.md).

**Goal.** Produce defensible statistical evidence and prove robustness under stress.

**Depends on.** Phases 3–6.

### Work

- **Pre-registration**
  - Freeze protocol, metrics, thresholds, power analysis, minimum episode count and design effect.
  - Pre-register detector-tournament multiplicity and distribution-shift limits.
  - Open the detection holdout only after registration.
- **Scale**
  - Start with 10 seeds; generate datasets for seeds, scenarios and noise profiles.
  - Run seeds, ablations and scenarios in a process pool.
  - Optimize the in-memory path toward the < 10-minute full-run target.
- **Distribution shift and negative controls**
  - Tune on noise profile A and evaluate on profile B.
  - Held-out archetype variants and a legitimate-pattern set that must not alarm.
  - Negative controls: random alarms, shuffled labels and detector ablations.
  - Report in-distribution and shifted results separately.
- **Ablations**
  - Innate only → Stage 1 → Isolation Forest → MCD/LOF → V-detectors → meta-calibrator → memory/clonal → capacity-constrained triage.
  - Learning on versus off.
  - Each increment must earn its place against the holdout.
- **Stress and chaos**
  - 40% missing scans, duplicates, out-of-order and late corrections.
  - Source outage and recovery, quiet nights, delayed sensor batches.
  - 50–100× load and dock-receipt bursts.
  - Process kills, database restarts, lost notifications.
  - WMS acknowledgement loss.
  - Archive restore, DLQ replay and projection rebuild.
  - End-of-run incremental-versus-replay equality.
- **Reporting**
  - Wilson intervals for proportions and cluster bootstrap by episode/run.
  - Per-archetype results with confidence intervals; pool families for gate decisions.
  - Report injection-only gate metrics and all-truth diagnostics side by side.
  - Report effective sample size, all gates, negative results, fidelity and sensitivity.
  - Generate the run manifest and JSON/Markdown report.

### Deliverables

- Pre-registered evaluation protocol.
- Full evaluation results and confidence intervals.
- Distribution-shift report.
- Ablation and learning reports.
- Stress and chaos evidence.
- Run manifest and reproducibility report.

### Exit criteria

- Pre-registered protocol is in place.
- Gates are evaluated with confidence intervals.
- Run manifest is generated.
- Archive restore and DLQ replay pass.
- Two identical replays produce the same canonical action-log hash.

### Notes

- Do not tune after the holdout opens.
- A negative learning or V-detector result is published as a finding.

---

# Phase 8 — Product and pilot readiness

**Detailed execution plan:** [`docs/phases/phase-8-product-and-pilot-readiness.md`](phases/phase-8-product-and-pilot-readiness.md).
**Evidence:** [`docs/phases/phase-8-report.md`](phases/phase-8-report.md).

**Status:** implemented and locally verified; Docker, managed-PITR and real-site WMS drills are
recorded separately and are not claimed.

**Goal.** Deliver a demo a reviewer can run and a pilot package an operator can trust.

**Depends on.** Phases 5–7.

### Work

- **UI**
  - Server-rendered read-only console: queue, case detail, evidence cards, provisional/final
    markers and plan revisions.
  - Capacity math, deferred/suppressed reasons, audit view, learning/fitness panel and
    scenario player.
- **API**
  - Finalize Query OpenAPI, cursor pagination and RFC 7807 errors.
  - Validate the UI against the Query contract in CI.
- **Documentation**
  - Complete architecture, event contract, evaluation protocol, ADRs and runbook.
  - Write the demo script and known-limitations section.
- **Operations**
  - One-command `docker compose up` with seeded 7-day slices.
  - 90-day raw-event retention with archive-before-delete and a tested restore procedure.
  - DLQ replay, projection rebuild and approval-SLA procedures.
  - Dashboards and alerts for ingest, lag, finalization, corrections, approvals, DLQ and audit-chain health.
- **Pilot package**
  - Same images, managed PostgreSQL, OIDC, external secrets, TLS and backup/PITR.
  - Document the Kubernetes/Helm path; write a chart only if needed.
  - Assisted-mode go/no-go and shadow-period evidence.
- **Final verification**
  - `make eval` produces the full report.
  - `make verify-replay` produces identical hashes.
  - Runbook drills are exercised, not just written.

### Deliverables

- Complete demo UI and Query API.
- Full documentation set.
- Operational runbook and drills.
- Compose demo and pilot deployment package.
- Final definition-of-done evidence.

### Exit criteria

- `docker compose up` plays all scenarios.
- Audit replay works.
- Runbook drills pass.
- `make eval` and `make verify-replay` pass.
- Definition of done is satisfied.

### Notes

- Pilot rollout is a follow-on operational activity, not a new build phase.
- Demo must work offline.

---

# Phase gate checklist

Every phase gate should have the following evidence:

- [ ] Exit criteria met and attached (test output, report or recorded demo).
- [ ] Invariant tests pass: zero unapproved writes, evidence cards, no operator/device identifiers, deterministic replay.
- [ ] Contract tests and N-1 schema compatibility pass.
- [ ] No open blocker defects.
- [ ] ADRs updated for new or changed decisions.
- [ ] Documentation updated.
- [ ] Reproduction manifest generated where the phase produces evaluation results.
- [ ] Scope decision recorded: continue, or apply the cut order.

# Cross-cutting rules

- **Safety from day one.** The zero-unapproved-write constraint, approval binding and stub control writer are Phase 0–1 deliverables.
- **Contracts are frozen at Phase 2.** Later changes require a version bump, N-1 support and an upcaster.
- **Determinism is a test, not a claim.** Canonical JSON, fixed seeds, event-time processing, human decisions as events and action-log hashing are exercised in CI.
- **Privacy by schema.** No operator/device fields, no free-text payloads and no worker-level metrics. Approver identity remains the documented exception.
- **Evaluation is adversarial.** Sealed truth, random audits, negative controls, distribution shift and pre-registered gates.
- **Research stays off the critical path.** V-detectors and clonal selection are spikes and the first things cut.
- **Do not add services to compensate for missing people.** Use the workstream roles and combine them in a small team.

# Cut order and non-negotiables

If scope must shrink, cut in this order:

1. Optional challenger models.
2. V-detector and clonal-selection spikes.
3. Third scenario.
4. UI polish.
5. Broker and cluster-deployment work.

Never cut:

- Determinism.
- Audit.
- The zero-unapproved-write test.
- Recovery and archive.
- The evaluation harness.

# Definition of done

- All acceptance gates in §13 are evaluated with reported confidence intervals.
- `docker compose up` runs the scenarios from a clean checkout.
- `make eval` produces the full statistical report.
- `make verify-replay` produces identical action-log and evidence hashes.
- Long-episode, source-outage, late-correction, duplicate, kill/restart, notification-loss, WMS-ack-loss and 50–100× stress tests pass.
- Zero unapproved writes and 100% evidence cards.
- No operator/device identifiers or worker-level metrics.
- Archive restore, DLQ replay and projection rebuild are exercised.
- The learning-on/off report is published, including negative results.
- Architecture, event contract, evaluation protocol, ADRs and runbook are complete.
