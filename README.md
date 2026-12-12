# IMMUNE

**A digital immune system for warehouse inventory integrity.**

Warehouse records and physical stock drift apart. Scans are missed, receipts are entered but
never put away, counts shrink, items expire, and events arrive late or out of order. IMMUNE
watches the warehouse event stream, keeps an explicit and time-aware belief about what should
be on the shelf, raises evidence-backed cases when record and reality probably disagree, and
routes those cases to humans. **It never changes stock on its own.**

IMMUNE is built around four ideas:

- **Evidence before action.** Every case carries immutable evidence cards explaining why it was
  raised, which detector fired, which state revision was used and which values were observed.
- **Humans own consequences.** A stock-changing action requires a bound, single-use human
  approval. The engine can read stock; only the control writer can send an approved action.
- **Capacity is part of the decision.** Triage ranks work by benefit per minute under a real
  shift-capacity budget instead of producing an endless alert queue.
- **Evaluation must be honest.** Simulation truth is sealed, metrics are pre-registered,
  holdouts are opened once, and negative results are published unchanged.

> **Fast path:** with Docker and Compose v2 installed, run
> `docker compose up --build --wait`, then open <http://localhost:8501>.
> Full instructions, expected output and troubleshooting are below.

**Project status:** Phases 0–7 are complete, verified and signed off. Phase 8 (product and
pilot readiness) is implemented and locally verified by `make verify-phase8`; its report awaits
owner sign-off, and a later backup/restore fix still needs a final single-target rerun. Database
migration head is `0019`. The environment-dependent Phase 8 evidence (Docker Compose/pilot
probes, managed PITR and a real-site WMS shadow period) is recorded separately as `not_run`, not
as a pass. Real-WMS assisted writes remain **NO-GO** (ADR-0022/ADR-0037). The Phase 7 precision
and count-efficiency failures are published unchanged; see
[Results and limitations](#results-and-limitations).

## Contents

- [What IMMUNE is](#what-immune-is)
- [Architecture](#architecture)
  - [Design goals and constraints](#design-goals-and-constraints)
  - [Three planes and one control boundary](#three-planes-and-one-control-boundary)
  - [End-to-end flow](#end-to-end-flow)
  - [Deployables and why the boundaries exist](#deployables-and-why-the-boundaries-exist)
  - [Ports, adapters and dependency direction](#ports-adapters-and-dependency-direction)
  - [Aggregates, contracts and storage](#aggregates-contracts-and-storage)
  - [Time, ordering, finalization and recovery](#time-ordering-finalization-and-recovery)
  - [Detection pipeline](#detection-pipeline)
  - [Cases, triage and control](#cases-triage-and-control)
  - [Learning and memory](#learning-and-memory)
  - [Evaluation and truth boundary](#evaluation-and-truth-boundary)
  - [Runtime profiles and performance](#runtime-profiles-and-performance)
  - [Security, privacy and observability](#security-privacy-and-observability)
  - [Key architecture decisions](#key-architecture-decisions)
- [Safety model](#safety-model)
- [Quickstart: run the demo](#quickstart-run-the-demo)
- [Local development](#local-development)
- [Pilot deployment](#pilot-deployment)
- [Configuration](#configuration)
- [Repository layout](#repository-layout)
- [Tests and verification](#tests-and-verification)
- [Results and limitations](#results-and-limitations)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Contributing](#contributing)

## What IMMUNE is

A warehouse management system records what it was told. It does not know what is actually on the
shelf. The gap shows up as phantom inventory, unexplained shrink, expired stock, duplicate serials,
wrong-location putaways and stock that is available on paper but not physically there.

Traditional approaches either trust the record or run expensive cycle counts everywhere. IMMUNE
takes a third path:

1. **Maintain a digital twin.** It projects stock, locations, lots, open obligations and a
   confidence value from the event log. Missing scans are treated as weak evidence, not proof.
2. **Detect probable divergence.** Explainable innate rules and a calibrated statistical
   baseline raise alarm candidates for patterns such as phantom receipts, overdue putaway,
   duplicate serials, negative availability, wrong-location stock, substitution, expiry drift,
   recurring shrink and cold-chain problems.
3. **Turn alarms into cases.** Alarms are clustered into a case with severity, cost, evidence
   cards and an explicit state revision. An alert is a claim; a case is the decision context a
   human can act on.
4. **Plan the cheapest useful response.** Triage ranks work by benefit per minute under
   controller, QA, supervisor and alert-reserve capacity.
5. **Require a human decision.** An approval is bound to the exact plan, action, target and
   parameters, is single-use and time-limited, and enforces separation of duties.
6. **Send only approved actions.** The control writer is the only component with WMS write
   credentials. It records a saga around the external call and writes an append-only audit
   entry.
7. **Learn from outcomes.** Learning uses case outcomes, never hidden simulator truth. Open cases
   are censored rather than counted as failures, and random audits are corrected with inverse
   probability weighting (IPW).

IMMUNE is **not** a WMS replacement, an autonomous stock-writing system, a worker-monitoring
tool, or a multi-tenant SaaS product. One run covers one warehouse and one event stream.

## Architecture

The normative design is [`docs/architecture.md`](docs/architecture.md); `contracts/` is normative
for syntax. This section is the condensed map: boundaries, data flow, time model, detection and
control path, and evaluation design. Some items are design targets or research spikes; the
[Results and limitations](#results-and-limitations) section records what is implemented and what
is still `not_run`.

### Design goals and constraints

| Driver | Architectural consequence |
|---|---|
| Missing scans are normal, not exceptional | The twin tracks obligations and confidence; silence is weak evidence, never proof. |
| Every decision must be defensible | Event-sourced state, as-of reconstruction, immutable evidence, versioned detectors and policies. |
| Replay must be reproducible | Event-time processing, fixed seeds, canonical JSON, no wall-clock input to decisions, human decisions recorded as events. |
| Safety and privacy are product promises | Human approval for every stock write; RBAC; database-enforced invariants; no operator/device identifiers or free text. |
| Recovery must be boring | State and cursor commit per batch; consistent snapshots; accepted events survive a crash; archive before retention. |
| Evaluation must be honest | Physical and observed simulator layers, sealed truth, pre-registered holdouts, confidence intervals, published negative results. |
| The system must be simple to run | One-command Compose demo, seeded scenarios, offline runtime, no broker at this scale. |

Sizing assumptions: about 6,000 events/day (roughly 0.07 events/s average and 0.13 events/s
peak), ~720k inventory events plus ~173k one-minute ticks over 120 days, ~4,000 SKU-location
states and a few hundred cases. One run covers one warehouse. The demo is single-node; the pilot
is one instance with managed PostgreSQL. Timestamps are UTC, no network is required at runtime,
and no LLM is in the decision path.

### Three planes and one control boundary

| Plane | Question it answers | Main pieces |
|---|---|---|
| **Evidence** | What do we believe is on the shelf, and why? | Gateway, event log, event-time twin, obligations, confidence, feature windows |
| **Decision** | What is worth doing next? | Innate rules, adaptive detectors, calibration, cases, severity, capacity plans |
| **Control** | Who may change stock? | Human approvals, control writer, WMS adapter, append-only audit |
| **Learning** | What should we remember? | Outcome labels, fitness, signature memory, checkpoints, random audits |

The control boundary is the important one: the evidence and decision planes may propose, but
**only the control writer may send a stock-changing action**, and only with a bound, single-use
approval. The engine can read stock; it cannot write it.

### End-to-end flow

```text
  WMS export / simulator / scanner feeds
                  │
                  │  observed events (idempotent, validated)
                  ▼
          ┌───────────────┐
          │  API gateway  │  auth, schema validation, dedupe
          └───────┬───────┘
                  ▼
          ┌───────────────┐        ┌─────────────────────────────┐
          │   Event log   │───────▶│  Digital twin               │
          │  PostgreSQL   │        │  stock, serials, lots,      │
          │  source of    │        │  locations, obligations,    │
          │  truth        │        │  confidence, watermarks     │
          └───────┬───────┘        └──────────────┬──────────────┘
                  │                               ▼
                  │                 ┌─────────────────────────────┐
                  │                 │  Detection + cases          │
                  │                 │  innate rules, baseline,    │
                  │                 │  calibrated probability,    │
                  │                 │  evidence cards             │
                  │                 └──────────────┬──────────────┘
                  │                                ▼
                  │                 ┌─────────────────────────────┐
                  │                 │  Triage + capacity plan     │
                  │                 │  severity, cost, benefit,   │
                  │                 │  minutes, approvals         │
                  │                 └──────────────┬──────────────┘
                  │                                ▼
                  │                          human decision
                  │                                │
                  │                 ┌──────────────▼──────────────┐
                  └────────────────▶│  Control writer              │──▶ WMS
                                    │  bound, single-use approval  │    (shadow by default)
                                    └──────────────┬──────────────┘
                                                   ▼
                                    audit hash chain + learning from outcomes
```

Ingestion is append-only and idempotent. The gateway validates the strict event schema, rejects
control events, and appends observations. The twin projects state as events arrive; detection
raises provisional alarms and, after finalization, canonical alarms; triage groups alarms into
cases and plans; a human decision creates the approval; the control writer executes the approved
action; audit and learning consume the result.

### Deployables and why the boundaries exist

| Service | Lifetime | Responsibility |
|---|---|---|
| `postgres` | long-running | Event log, twin projections, cases, plans, approvals, audit, learning, sealed `sim_truth` |
| `migrate` | one-shot | Applies Alembic migrations; current head is `0019` |
| `seed` | one-shot | Generates four deterministic 7-day demo datasets (A, B, chaos, legitimate control) |
| `api` | long-running | Gateway for `POST /v1/events`; Query API v1; demo scenario control API in demo mode |
| `worker` | long-running | Event-time processing, detection, case promotion, planning and metrics |
| `control-writer` | long-running | Consumes approved commands; the only WMS write path; **shadow mode by default** |
| `simulator` | long-running | Deterministic scenario player; submits seeded events through the real gateway |
| `ui` | long-running | Read-only React console served by a Python BFF; calls the API only, never the database |
| `maintenance` | `ops` profile | Retention scheduling, audit anchors and recovery drills; not started by default |

The boundaries buy something specific:

- The **core app** is a modular monolith, not a microservice mesh. Modules meet through
  in-process interfaces and the event log; there is one writer per aggregate.
- The **control writer** is separate because it is the only holder of WMS write credentials and
  its failure must not corrupt triage.
- The **simulator/truth** process has a hard trust boundary: the engine role has no grants on
  `sim_truth`.
- The **evaluation runner** is headless, in-memory and read-only against truth; it never touches
  live latency.
- The **UI** is a React SPA served by a Python BFF. The browser calls only the BFF, which
  proxies an allowlisted subset of Query/demo calls; it never reads the database and never
  receives the API token. PostgreSQL is the durable event log and projection store, not a UI
  contract.

### Ports, adapters and dependency direction

The architecture defines seven core ports: `EventSource`, `EventSink`, `StateRepository`,
`CaseRepository`, `ArtifactStore`, `Clock` and `WmsWriter`. The implementation adds
module-specific protocols for triage, learning, audit/anchor, recovery and detection, plus
`EventSubmitter`, `ControlEventSink` and `SecretProvider`; all are implemented behind the same
adapter boundary.

| Port | Demo/pilot adapter | Evaluation adapter |
|---|---|---|
| `EventSource` / `EventSink` | PostgreSQL event log, gateway | In-memory event log |
| `StateRepository` | PostgreSQL twin projections | In-memory projections |
| `CaseRepository` | PostgreSQL cases and read models | In-memory repositories |
| `TriageRepository` (module-specific) | PostgreSQL plans, approvals, commands and links | In-memory triage repository |
| `ArtifactStore` | Hash-addressed artifacts, registry pointers | In-memory/artifact fixtures |
| `Clock` | System clock (live), simulator-backed (demo) | Simulator-backed |
| `WmsWriter` | Deterministic stub (shadow), HTTP adapter (pilot, still NO-GO for real writes) | Stub/no-op |

PostgreSQL plus `LISTEN/NOTIFY` and a low-frequency safety poll is sufficient at this scale. A
Kafka-compatible broker is adopted only for sustained load above ~50 events/s, independent
replay consumers, multi-tenancy, or a pilot requirement; the `EventSource` port keeps that swap
local. The dependency rule (`domain` imports nothing inward; `application` defines ports;
`adapters` implement them; UI calls the API only) is enforced by `import-linter`.

### Aggregates, contracts and storage

- **Aggregates and single writers.** Initial aggregates are `stock_balance` per
  `(run_id, gtin, location_id, lot_id, status)`, `stock_serial`, `allocation`, `case` and
  `obligation`. Each has one writer and a monotonically increasing `aggregate_version`; commands
  carry the expected version, and a mismatch is a conflict rather than a silent overwrite.
- **Strict event contract.** Events are discriminated JSON payloads; unknown fields are rejected.
  Quantities are positive `Decimal(18,3)` with direction from the event type; money is integer
  cents. `(run_id, source_id, source_seq)` is unique for idempotency. A correction mints a new
  sequence and sets `supersedes_event_id`; a changed row with the same sequence is a 422, never a
  silent update. Event types are versioned per type; consumers support N-1 and replay uses an
  upcaster.
- **Privacy in the schema.** No operator, employee, user or `device_id` field; `source_id` is a
  feed, not a person. No free-text payloads, including case notes. Business references that can
  be joined to people (`task_id`, `order_id`, `line_id`, `source_ref`) are HMACed with a per-run
  secret. Approver identity is the documented exception and lives in a separate access-controlled
  audit table, not in inventory events.
- **Storage layout.** One schema per module (gateway, ingestion, twin, models, triage, learning,
  query, audit, ops, `sim_truth`); no cross-schema joins. Every index leads with `run_id`. JSONB
  is limited to evidence payloads, model parameters and policy snapshots. `audit_log` is
  append-only with a mandatory hash chain; approvals are immutable and `approval_use` is unique
  per approval. Raw events are archived before the default 90-day retention job deletes them;
  the retention window is configurable.
- **Immutable artifacts.** Detector artifacts are content-addressed and record family, version,
  parameters, preprocessing, calibration, feature-schema version, training manifest and code
  version. The registry holds an active pointer per `(family, scope)`; rollback is a pointer
  change. Online learning never mutates an active artifact.
- **Evidence cards.** Every alarm and case carries an immutable evidence card with the event
  timeline, state before/after, state revision and hash, feature-window versions, baseline and
  shrinkage, detector artifact hash, score and calibrated probability, cost inputs, policy
  version, chosen action and alternatives, approver role/reference, and linked outcome. Cards
  are versioned; a change appends a new version and links the predecessor.

### Time, ordering, finalization and recovery

The event log is the source of truth; projections are rebuildable caches.

- **Two clocks.** `occurred_at` is source event time; `ingested_at` is gateway receipt and is used
  only for processing latency. `source_seq` is monotonic per `(run_id, source_id)`. Canonical
  order is `(occurred_at, source_id, source_seq, event_id)`; arrival order is transport only and
  never a decision input.
- **Watermarks.** The global watermark is the minimum per-source watermark over healthy sources.
  `allowed_lateness` defaults to 15 minutes. A source silent beyond its `max_idle` (30 minutes
  for scanners, 2 hours for manual feeds by default) is marked `DATA_GAP` and excluded from the
  minimum, so one dead scanner cannot stall the warehouse. A missed scan becomes an overdue
  obligation with capped probability and a confidence penalty; it is never proof of loss.
- **Ticks.** The clock module owns `clock.tick` emission (default one per minute) with
  `source_seq = tick_index`. Ticks are in the log, so replay is exact and event time advances even
  when nothing happens.
- **Live versus canonical.** Arrival applies `live_state` and publishes a provisional revision
  and innate alarms immediately. When the watermark passes an event's `occurred_at`, buffered
  events are processed in canonical order and finalized. A provisional-basis case is either
  promoted when canonical state confirms it or closed `SUPERSEDED` when contradicted; it never
  triggers a control action.
- **Corrections.** A late correction retraces the audit trail: restore the nearest snapshot before
  `occurred_at`, replay canonical events to the watermark, compute the diff and affected feature
  windows, publish `twin.correction`, supersede affected provisional alarms, create a new plan
  revision if triage already ran, and open `reconciliation_required` if a control action was
  already taken. It never auto-reverses stock. Snapshot cadence is every 5,000 events or 6 hours
  per aggregate; replay is bounded by `max_correction_replay` (default 7 days), otherwise the
  aggregate is rebuilt from the archive.
- **Determinism.** One writer per aggregate; sorted collections; no wall-clock reads in domain
  decisions; seeded Python/NumPy/SimPy/scikit-learn; `PYTHONHASHSEED=0`; single-thread BLAS;
  canonical JSON (RFC 8785 JCS); money in integer cents; quantities in `Decimal`. Delivery is
  at-least-once with idempotent effects; exactly-once is not claimed. The canonical action-log
  hash covers finalized cases, tasks, approvals, commands, outcomes and evidence, excludes
  wall-clock fields, and injects human decisions at their recorded canonical position.
- **Recovery.** A worker batch commits the state delta, cursor and snapshot boundary in one
  transaction. On restart the worker loads the latest snapshot and replays from its offset to the
  committed cursor. `LISTEN/NOTIFY` is backed by a safety poll, so a lost notification cannot
  stall processing. Dead letters are replayed with payload-hash verification; archive restore and
  projection rebuild are runbook procedures. Demo targets are zero lost acknowledged events and
  RTO 15 minutes; pilot targets are RPO 15 minutes (managed PITR) and RTO 1 hour.

### Detection pipeline

Detection runs in three stages, with explainability as a hard requirement:

1. **Stage 0 — innate rules, per event.** Negative available, duplicate lot/serial, scanned GTIN
   ≠ task GTIN, cold-chain threshold or rate breach, impossible sequences (pick before putaway,
   unknown location), control without approval, and source data gaps. These are immediate and
   provisional; they can open a provisional-basis case but cannot trigger a control action.
2. **Stage 1 — hierarchical empirical-Bayes residuals.** Contexts pool from specific to broad:
   SKU-location → SKU → family × zone → family → zone → global. Observations are shrunk toward
   their parent rather than switched by a hard sample threshold; every alarm records the
   shrinkage weight and effective sample size. A robust score on the `log1p` scale uses a
   variance floor so sparse, zero-MAD cells do not produce infinite scores. Calendar strata are
   shift × day-type, with hour-of-day as a covariate. The baseline is refit at checkpoints and
   its degradation is a model-health signal, not an inventory alarm.
3. **Stage 2 — detector tournament.** Candidates include robust residual z, Poisson/negative-
   binomial residual, Isolation Forest, robust covariance (MCD), LOF, bounded V-detector
   negative selection and dwell/sequence-transition models. Stage 2 runs only on candidate
   windows or a fixed cadence with a rate limit, so the explainable Stage 1 signal stays primary.
   Families earn their place on the calibration split and are confirmed on the holdout;
   multiplicity is pre-registered. Phase 7 selected **innate-only**; adaptive families were
   disabled because they did not earn their place. V-detector and clonal work are research
   spikes, not critical path.

Calibration uses Platt/logistic by default (isotonic only with enough positives), reports
reliability, Brier score and ECE, and keeps label provenance explicit. `π_case = max(π_i)` is the
default conservative case probability; corroboration across independent families raises severity,
not probability. Every score reaches triage only with an evidence card.

### Cases, triage and control

- **Case identity.** `case_key = (run_id, gtin, location_key, archetype_family)`, where
  `location_key` is the finest location known at creation and a zone-level case records a
  resolved location later. `primary_archetype` can be reclassified; a genuinely different
  location opens a linked child case rather than mutating the key. `shift_bucket` is a feature,
  not identity, so an issue spanning a shift change stays one case.
- **Lifecycle.** `OPEN → TRIAGED → AWAITING_APPROVAL → ACTIONED → CLOSED_CONFIRMED |
  CLOSED_REJECTED | SUPERSEDED | EXPIRED`. New alarms for the same episode attach as evidence;
  contradictions link to prior cases. A provisional basis that is confirmed is promoted; if
  contradicted it is `SUPERSEDED`. A confirmed/rejected closure starts a cooldown; a superseded
  case does not. Reopening requires a distinct episode and a parent link. Long episodes store
  `first_seen`, `last_seen` and `episode_count`; recurring shrink is one case with periodic
  snapshots, not a new case every day.
- **Severity and expected cost.** Severity combines calibrated probability, value at risk,
  perishability, zone criticality and the robust score. The action benefit is
  `benefit(a) = π·r_a·C_miss − C_act(a) − (1 − π)·C_false(a)`: choose the highest positive
  benefit, break ties by lower action level then action ID, and record near-ties within one cent.
  Guardrails override the cost calculation: cold-chain has a minimum L3, negative available a
  minimum L2, and every control event requires approval.
- **Capacity-constrained triage.** A plan ranks open cases by `benefit / minutes`, applies
  controller, supervisor and QA minute budgets plus an alert cap, reserves a configurable share
  of count minutes for random audits, and applies aging/fairness so low-severity cases do not
  starve. Plans are deterministic, versioned and triggered by ticks. A plan is immutable once
  emitted; a correction or new evidence creates a new revision and the old one stays visible.
- **Action ladder.** L1 observe/monitor and L2 count are non-writes (a count variance creates an
  adjustment proposal). L3 quarantine a lot requires QA/controller approval. L4 freeze a zone
  requires manager approval. A stock-changing action always needs a bound approval.

The **control writer saga** is the only WMS write path:

1. Triage emits `action.approved` with case, action parameters hash, policy version,
   idempotency key and expiry.
2. The writer validates that the approval is unused and bound to this exact action, persists
   `control.pending` with the approval reserved and the idempotency key, then calls the WMS.
3. On acknowledgement it records `control.applied` and the audit event, and consumes
   `approval_use` in the same transaction.
4. On failure it retries with backoff using the same command and reservation; after exhaustion it
   records `control.failed` and opens reconciliation. A new command needs a new approval.
5. If the request was sent but the acknowledgement was lost, it records `control.unknown` and
   queries WMS state before retrying. It never double-writes. A restart reconciles every pending
   command before any retry.

Approval binding covers `(case_id, action_level, action_type, target_hash, parameters_hash,
policy_version)` with `expires_at`; `approval_use` is unique per approval and records reservation
and consumption. Separation of duties applies: the requester cannot approve, an admin cannot
approve a stock write, L3 needs QA/controller and L4 needs a manager. There is no auto-approval.
**Shadow mode** validates the approval and records what would have happened without reserving,
consuming or calling WMS. **Assisted mode** performs the call; real-WMS assisted writes remain
NO-GO until a real-site shadow period and a superseding ADR.

### Learning and memory

Learning uses **case outcomes only**, never hidden simulator truth. Label sources are `human`,
`sim_operator` (noisy counts, not an oracle) and `sim_truth_eval` for evaluation only; the
learning module rejects truth labels at the API and database grant. Case labels exist only for
flagged cases, so fitness and calibration never see misses.

- **Censoring and audits.** Cases still open at the end of a window are censored, not treated as
  negatives. A risk-stratified random audit samples SKU-locations independently of alarms (value
  bucket × zone risk × confidence bucket × archetype family), records the sampling probability,
  and applies inverse-probability weighting (IPW) to estimate population recall and calibration
  with confidence intervals. Audit coverage and open-case censoring are reported.
- **Fitness and credit.** Count fitness is `(TP + 1) / (TP + FP + 2)`, with a cost-weighted
  fitness reported alongside it. `inconclusive`, `duplicate` and `superseded` outcomes are
  excluded from TP/FP and reported separately. When several detectors contribute to one case,
  credit goes to the highest-π contributor; per-family and leave-one-out attribution are also
  reported.
- **Signature memory.** `(archetype, family, zone, shift_type, detector_family)` stores hit
  count, last outcome and a response prefill. Recurrence raises severity and prefills the action;
  it never auto-executes a stock change.
- **Checkpoints and modes.** Outcomes update fitness and memory immediately. At simulated day
  boundaries, candidates (jittered thresholds, radius or feature weights with a deterministic
  seed) are shadow-evaluated under minimum support, fitness margin, false-positive budget and
  compute cap; promotion is a registry pointer change with audit and rollback, and retirement
  follows sustained low precision after minimum evaluations. **Frozen mode** keeps models and
  thresholds fixed for detection evaluation; **learning mode** is for the demo/learning report.
  Phase 6 does not retrain detectors, so learning-on/off/frozen arms are identical by
  construction and the result is exploratory.

### Evaluation and truth boundary

The simulator has three layers: **physical truth** (what is on the shelf), the **observed event
stream** (what the WMS and IMMUNE see), and **IMMUNE belief** (the twin's reconstruction with
confidence and obligations). The simulator emits events through the normal gateway, never by
writing engine schemas, and truth lives in `sim_truth`, which engine roles cannot read. This is
the hard anti-circularity boundary: a detector cannot quietly learn the answer key.

| Split | Days | Use |
|---|---|---|
| Self | 1–60 | Injection-free natural drift; baseline fitting and self set |
| Calibration | 61–90 | Injected episodes for thresholds, calibrators, costs and the detector tournament |
| Detection holdout | 91–120 | Frozen models; never used for fitting, threshold selection or learning |
| Learning holdout | Separate seeds/days | Learning enabled with delayed, noisy labels; remains sealed |

The simulator covers eight archetypes: phantom receipt, wrong-location putaway, SKU substitution,
negative available, duplicate lot/serial, cold-chain excursion, expiry drift and recurring shrink,
plus legitimate patterns (slow putaway, bulk moves, quiet nights) that must not alarm. Truth
episodes are contiguous divergences between physical state and record. A case matches an episode
on GTIN, compatible location/zone, compatible archetype family and a grace window (2 h before,
24 h after by default).

Primary precision is case-level (matched cases ÷ all cases); extra cases on one episode are false
positives, and unresolved cases count as unmatched in the primary denominator. Recall is episodes
with at least one match; latency is the first match minus episode start. The gate is on
injection-only metrics, with all-truth metrics reported side by side. Statistics use Wilson
intervals for proportions and cluster bootstrap by episode/run, with design effect, effective
sample size, per-archetype intervals, control of secondary multiplicity and negative controls.
The equal-budget comparison runs IMMUNE, ABC cycle counting and random selection under the same
audit budget. Distribution shift is pre-registered (profile A training, profile B evaluation),
and ablations must earn their complexity. Confidence intervals cover simulator sampling
variation, not simulator misspecification; the fidelity/sensitivity report says so. The run
manifest records scenario, seed, noise profile, config hash, container digests, lock hash,
artifact hashes, schema/feature versions and code version. Replay is bit-identical inside the
pinned reference container; cross-CPU agreement is within documented tolerances.

### Runtime profiles and performance

| Profile | What runs | Storage |
|---|---|---|
| `dev` | Single process, in-memory adapters | None |
| `demo` | Compose stack, seeded 7-day slices, player through the gateway | PostgreSQL |
| `eval` | Headless campaign, in-memory adapters, process pool, Parquet | Separate DB/schema set, sealed truth |
| `pilot` | Same images, managed PostgreSQL, OIDC, TLS proxy, mounted secrets | Managed PostgreSQL + archive |
| `replay` | Log-backed clock and adapters, no external side effects | Event log/archive |

The live path targets p95 processing latency under 2 seconds; writes are batched, `LISTEN/NOTIFY`
wakes the worker with a safety poll, and backpressure returns 429/503 with retry metadata. The
evaluation path is the real compute cost. The architecture's nominal full workload is about 720k
inventory events plus 173k ticks per run, and the target is one full run in under 10 minutes
(~0.67 ms/event including ticks). Phase 7 measured a reference scenario of **122,893 events and
172,801 ticks at 4,378.983 s** (14.809 ms/event including ticks), so the 600 s target is missed;
that result remains a published finding. Migrations are per module (Alembic, expand/contract),
dependencies are locked, and Compose is the reference demo/pilot deployment.

### Security, privacy and observability

RBAC roles are `viewer`, `supervisor`, `controller`, `QA`, `manager` and `admin`. Separation of
duties is enforced in policy and the database: requester ≠ approver, admin cannot approve a stock
write, L3 requires QA/controller and L4 requires manager. Approvals expire after `approval_ttl`
(default 24 h) and escalate on `approval_sla`; there is no auto-approval. Approver identity is
retained only in the access-controlled approval audit; cases and evidence carry role and
reference. Task/order/line references are HMACed where they can be joined to people. The full
trust-boundary and threat model is in [docs/threat-model.md](docs/threat-model.md).

Structured JSON logs carry `run_id`, `source_id`, `case_id` and `event_id` but no PII. Metrics
cover ingest rate, consumer lag, processing p95, finalization lag, watermark age, corrections,
snapshot age, notification-poll fallback, open cases, queue depth, approval SLA/expiry, DLQ
depth, audit-chain/anchor verification, schema versions, feature-window rebuilds, audit coverage
and model drift. Alerts fire on lag, source outage, correction spikes, notification loss,
snapshot lag, approval SLA breach, unapproved-write attempts, evidence-card gaps and audit-chain
breaks.

Important failure behaviors: the gateway is replaceable (sources retry; idempotency protects);
a worker killed between snapshot and cursor reloads the snapshot and replays to the cursor;
`LISTEN/NOTIFY` loss is covered by the safety poll; adaptive scoring or learning outages fall
back to innate rules and the frozen registry; a control-writer restart reconciles every pending
command before retry; a WMS acknowledgement loss becomes `control.unknown` and is reconciled, not
double-written; a late correction after a control action opens reconciliation, never an automatic
reversal; an expired approval expires the case or escalates it. The [runbook](docs/runbook.md)
is the operational counterpart.

### Key architecture decisions

| Decision | Choice |
|---|---|
| Delivery | Phase-gated with exit criteria; no hard deadline; explicit cut order |
| Deployment | Docker Compose is the deliverable; Kubernetes is documented, not built |
| Event backbone | PostgreSQL behind `EventSource`; broker only when adoption triggers are met |
| Scale | One warehouse per run; single-node demo; one pilot instance |
| Truth | Sealed `sim_truth` schema; engine roles have no grants |
| Decision path | No LLM; detectors are pure functions of features and immutable artifacts |
| Determinism | Bit-identical in the reference container; documented tolerance across CPUs |
| Human decisions | Recorded as canonical events and injected at the same position on replay |
| Approver identity | Separate access-controlled audit; role and reference in case/evidence |
| Audit integrity | Append-only hash chain plus an external head anchor |
| Projection swap | Maintenance-window hash-checked pointer swap with rollback; no zero-downtime claim |
| Real WMS | GO for the fake-WMS test path; **NO-GO** for real assisted writes |

The complete decision table (D1–D33) is in
[`docs/architecture.md` §15](docs/architecture.md#15-decisions), with rationale and revisit
conditions; the ADR index is [`docs/adr/README.md`](docs/adr/README.md).

## Safety model

The safety guarantees are enforced in code, contracts and PostgreSQL triggers, not only in
documentation:

- **No unapproved stock write.** A control event is rejected by a database trigger unless a
  bound, single-use approval is reserved and consumed.
- **The public gateway cannot write control events.** Only the control-writer path may do so.
- **Approvals are immutable.** Reuse, deletion and mutation are rejected; requester self-approval
  is blocked by separation of duties.
- **The audit log is append-only and hash-chained.** Tampering with a row breaks verification;
  audit anchors provide an external head record.
- **Hidden truth is isolated.** Engine roles have no grants on the `sim_truth` schema. Truth-derived
  labels are rejected at the API and the database.
- **Privacy is in the schema.** Events contain no operator, employee, user or device identifiers
  and no free-text notes. Approver identity is the documented exception and lives in a separate
  access-controlled audit table.
- **Replay is deterministic and testable.** In-memory and PostgreSQL paths must agree; golden
  hashes and `make verify-replay` guard changes.
- **The console is read-only.** The React console renders the queue, cases, evidence, plans,
  learning, audit and scenarios; approvals remain explicit API or CLI actions. The BFF holds
  the API token and the browser never sees approver identity.

## Quickstart: run the demo

The fastest path needs **only Docker with Compose v2**. The image builds Python 3.12, the
React bundle and all dependencies, so Python, Node and `uv` are not required on the host.

### Prerequisites

| Requirement | Why |
|---|---|
| Docker Engine 24+ with Compose v2 (`docker compose version`) | Builds and runs the full stack |
| `git` | Clone the repository |
| Optional: `make` | Convenience targets such as `make demo-up` |
| Optional: `uv` | Make targets that run local Python (`make demo-status`, evaluation, tests) |
| Free ports `8000`, `8501` and `55432` | API, UI and the host PostgreSQL port |

If port `55432` is occupied, set `POSTGRES_PORT` in `.env` before starting. The API and UI ports
are fixed in `compose.yaml`.

### 1. Clone and configure

```bash
git clone https://github.com/savindu-st/Nexus-IMMUNE.git immune
cd immune
cp .env.example .env   # optional; the Compose defaults work without it
```

`.env.example` contains documented localhost-only demo defaults, not real secrets. Compose reads
`.env` automatically. The demo password is safe only for a local machine; never reuse it for a
pilot or any shared environment.

### 2. Start the stack

```bash
docker compose up --build --wait
```

or, if `make` is installed:

```bash
make demo-up
```

`--wait` returns after the long-running services pass their health checks. The first build takes
several minutes; later starts are faster. Once the image is built, the demo runs offline and
needs no external services.

### 3. What happens during startup

1. **PostgreSQL starts.** It listens on `127.0.0.1:55432` by default and stores its data in the
   `immune-pgdata` volume.
2. **Migrations run.** The one-shot `migrate` service applies every module migration to head
   `0019`.
3. **Demo datasets are seeded.** The `seed` service generates four deterministic 7-day scenarios
   into the `immune-demo-data` volume: `demo_7day_a` (profile A), `demo_7day_b` (shifted profile
   B), `demo_7day_chaos` (missing/duplicate/disordered scans) and `demo_legitimate` (clean
   control).
4. **The API starts.** `/readyz` reports PostgreSQL storage, and the Query/demo read models become
   available.
5. **The player starts.** The `simulator` submits the seeded events through the real gateway at
   roughly 1008× real time, so seven simulated days take about ten real minutes. The worker
   processes events every two seconds, raises alarms, promotes cases and builds plans.
6. **The console starts.** The read-only UI is served on port `8501`; the API is on port `8000`.
7. **The control writer starts in shadow mode.** Approved actions are recorded but no stock is
   changed. This is the safe default.

The worker follows `IMMUNE_RUN_ID`, which defaults to `demo-7day-a`. The seed job still stages all
four scenarios; the console defaults to the same run. To focus a fresh stack on another scenario,
set `IMMUNE_RUN_ID` before the first start (for example `IMMUNE_RUN_ID=demo-7day-b`).

### 4. Verify that it is running

```bash
docker compose ps -a
curl -fsS http://localhost:8000/healthz
curl -fsS http://localhost:8000/readyz
curl -fsS http://localhost:8000/metrics | grep '^immune_' | head
```

Expected:

- `postgres`, `api`, `worker`, `control-writer`, `simulator` and `ui` are `healthy`;
  `migrate` and `seed` show `Exited (0)`.
- `/healthz` returns `{"status":"ok",...}`.
- `/readyz` returns `{"status":"ready","storage":"postgresql"}`.
- `/metrics` exposes `immune_*` counters and histograms.

The queue fills as the player advances. If it is still empty, wait for the seed/player and the
worker; do not run SQL against the database.

### 5. Open the console and API

- **Console:** <http://localhost:8501> — a React 19 console with a queue, case detail, evidence
  cards, plans and capacity math, learning/fitness, audit verification and scenario control.
- **API:** <http://localhost:8000> — gateway, Query API v1 and demo endpoints.
- **Interactive API schema:** <http://localhost:8000/docs>.

Demo authentication is explicit. Send a demo role header on API calls:

```bash
curl -fsS -H 'X-Immune-Demo-Role: viewer' \
  'http://localhost:8000/v1/cases?run_id=demo-7day-a' | head
```

Common roles:

| Role | Use |
|---|---|
| `viewer` | Read cases, evidence, plans, audit and learning pages |
| `controller`, `QA`, `manager` | Triage and approve actions, subject to separation of duties |
| `admin` | Demo scenario control |
| `ingest` | Submit observations through `POST /v1/events` |

Demo authentication is intended for localhost and is refused in OIDC mode. In the pilot profile,
use an OIDC bearer token instead.

### Frontend development

The console source is in `frontend/` (React 19, Vite, TypeScript, Tailwind). Node is a
build/test-time tool only; the deployed image contains the built assets and no Node runtime.
Use Node 22.24 or newer.

```bash
cd frontend
npm ci
npm run dev        # Vite on :5173, proxying /ui-api to the BFF on :8501
npm run test       # Vitest + Testing Library
npm run typecheck
npm run lint
npm run build      # production bundle in frontend/dist
```

Run the Python BFF alongside Vite (with the demo API already running on `:8000`):

```bash
uv run python -m immune.ui.app
```

The BFF serves `frontend/dist` when present, or `src/immune/ui/static` in the Docker image.
`make ui-install` installs the lockfile; `make test-ui` runs lint, typecheck, frontend tests,
the production build and the BFF/contract tests.

### 6. Control the demo

Use the `/scenarios` page in the console, or the API/Make targets:

```bash
# List scenarios and their player state (the API needs the admin role)
curl -fsS -H 'X-Immune-Demo-Role: admin' \
  http://localhost:8000/v1/demo/scenarios

# With uv and the local environment installed:
make demo-status
make demo-reset       # starts a new run id; never deletes events or audit rows
```

`make demo-reset` resets `demo_7day_a` by default. Set
`IMMUNE_DEMO_SCENARIO=demo_7day_b` to reset another scenario. A reset starts a new run and keeps
all prior events, audit entries and reports. The Compose worker continues to follow
`IMMUNE_RUN_ID`, so restart the stack with the new run id if you want that run processed live.

Stop the stack with:

```bash
docker compose down          # or: make demo-down
```

This keeps the database and demo-data volumes. To delete the database and all demo data and start
from an empty database:

```bash
docker compose down -v
```

Do not use `down -v` unless you intend to lose the data.

### 7. Rebuild after code or migration changes

```bash
docker compose up -d --build --wait
```

The API image is tagged `immune:phase8`, so a new migration set does not silently reuse an older
cached image. A `Can't locate revision identified by '...'` error usually means the persisted
database and the image disagree: rebuild the image first. Do not hand-edit `alembic_version`, and
do not delete the volume unless a fresh database is intended.

## Local development

The Compose demo is the product path. The local Python workflow is for development, tests and
evaluation.

### Install the environment

Prerequisites: [`uv`](https://docs.astral.sh/uv/) and `make`. `uv` provisions Python 3.12 from
`.python-version` and installs the locked dependency set; a system Python installation is not
required.

```bash
make setup          # uv sync --frozen
```

`make setup` is reproducible by design: it uses `uv.lock` and does not upgrade dependencies. Use
`make lock` only when intentionally refreshing the lock file.

### Fast checks

```bash
make lint           # Ruff lint + format check
make typecheck      # mypy
make test-imports   # import-linter dependency rule
make test           # unit, property, contract, golden and API tests
make security       # privacy tests, secret scan and dependency audit
```

Run `make help` for the complete target list.

### Run the in-memory scenarios and reports

These targets need no database and are a good way to see the system without Docker:

```bash
make demo               # Phase 1 phantom-receipt vertical slice
make demo-phase2        # Phase 2 disorder, correction and source-gap scenario
make eval-demo          # Phase 3 dataset, evaluation and JSON/Markdown reports
make detect-eval        # Phase 4 calibrated detection tournament
make triage-eval        # D1-D4 faithful equal-budget triage curve
make improvement-b4     # B4 calibration iteration (no holdout)
make improvement-d5     # D5 count-efficiency re-run and production decision
make learning-eval      # Phase 6 learning report (demo split; holdout remains sealed)
make verify-replay      # two replays must produce identical action-log and state hashes
```

The demos print canonical action-log and state hashes. Two runs of the same scenario must print
the same values. Reports are written under `artifacts/`, which is gitignored.

### Database-backed checks

Use either the throwaway local cluster or the Compose PostgreSQL. `make db-local-up` needs the
PostgreSQL 16 server binaries (`initdb`, `pg_ctl`, `createdb`, `psql`) on the host; if they are
not installed, use the Compose PostgreSQL instead.

```bash
make db-local-up
```

The script prints the URLs to export. For a local cluster:

```bash
export IMMUNE_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:55432/immune_test
export IMMUNE_TEST_DATABASE_URL="$IMMUNE_DATABASE_URL"

make migrate             # apply migrations to IMMUNE_DATABASE_URL
make test-db-invariants  # approval, audit, grant and role tests
make migrate-check       # apply the full chain to an empty scratch database
make db-local-down
```

For the Compose PostgreSQL:

```bash
export IMMUNE_DATABASE_URL=postgresql+psycopg://immune:local-demo-password-not-a-secret@127.0.0.1:55432/immune
export IMMUNE_TEST_DATABASE_URL="$IMMUNE_DATABASE_URL"
```

Important: `docker compose` reads `.env` automatically, but `make` and `uv run` do not. Export
variables in your shell for local commands. `make migrate-check` needs a role that can create and
drop a scratch database. DB tests are skipped when `IMMUNE_TEST_DATABASE_URL` (or
`IMMUNE_DATABASE_URL`) is unset.

### Run the API locally

```bash
uv run uvicorn immune.adapters.api.main:app --reload
```

Without `IMMUNE_DATABASE_URL`, the API uses in-memory storage and has no seeded data. For a
populated local database, export `IMMUNE_DATABASE_URL` and run the demo player separately, or use
the Compose stack.

## Pilot deployment

The pilot is a deployment profile using the same images, not a separate build. It requires
managed PostgreSQL 16, an OIDC issuer, TLS certificates and mounted secrets. The API and UI bind
to localhost; the TLS proxy adds the pilot entry point on port `8443`.

```bash
bash scripts/pilot_tls_cert.sh
docker compose -f compose.yaml -f compose.pilot.yaml \
  --profile pilot --profile ops up -d --build --wait
curl -kfsS https://localhost:8443/healthz
```

`IMMUNE_ENV=pilot` requires `IMMUNE_AUTH_MODE=oidc`; missing required secrets fail closed. Demo
header authentication is refused. The demo seed and simulator services are disabled. Real-WMS
assisted writes are **NO-GO** until a real-site shadow period and a superseding ADR; the default
control mode is `shadow`.

See the [pilot package](docs/pilot/README.md) for the deployment, security, backup/restore,
assisted-mode and Kubernetes guidance, and the [runbook](docs/runbook.md) for day-2 operations.

## Configuration

The main settings are environment variables. Copy `.env.example` for local Compose defaults.

| Variable | Default | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | local demo value | Password for the Compose PostgreSQL; never reuse outside localhost |
| `POSTGRES_PORT` | `55432` | Host port for the Compose PostgreSQL |
| `IMMUNE_ENV` | `dev` (`demo` in Compose) | Runtime profile: `dev`, `demo`, `test` or `pilot` |
| `IMMUNE_AUTH_MODE` | `demo` | `demo` role headers or `oidc` bearer verification; pilot requires `oidc` |
| `IMMUNE_DATABASE_URL` | unset | SQLAlchemy URL, for example `postgresql+psycopg://...` |
| `IMMUNE_TEST_DATABASE_URL` | falls back to `IMMUNE_DATABASE_URL` | Database used by the DB invariant tests |
| `IMMUNE_LOG_LEVEL` | `INFO` | Structured JSON log level |
| `IMMUNE_RUN_ID` | `demo-7day-a` | Run the worker follows and the console shows by default |
| `IMMUNE_LIVE_RUNS` | `IMMUNE_RUN_ID` | Comma-separated run ids for the live worker |
| `IMMUNE_CONTROL_MODE` | `shadow` | `shadow` records decisions without stock writes; `assisted` is restricted |
| `IMMUNE_STATE_DIR` | `/tmp/immune` | Scenario-player state and heartbeat location |
| `IMMUNE_HEARTBEAT_DIR` | `/tmp/immune` | Worker heartbeat files used by health checks |
| `IMMUNE_SCENARIO_DIR` | `configs/scenarios` | Committed demo/evaluation scenario files |
| `IMMUNE_RETENTION_DAYS` | `90` | Retention window for the maintenance scheduler |
| `IMMUNE_RETENTION_APPLY` | `0` | `0` keeps retention in dry-run; `1` permits deletion with the maintenance credential |

Pilot-only settings include `IMMUNE_OIDC_ISSUER`, `IMMUNE_OIDC_AUDIENCE`,
`IMMUNE_OIDC_JWKS_URL` or `IMMUNE_OIDC_JWKS_FILE`, `IMMUNE_TLS_CERT_FILE`,
`IMMUNE_TLS_KEY_FILE`, `IMMUNE_SECRET_BACKEND`, `IMMUNE_SECRET_DIR`, `IMMUNE_WMS_BASE_URL` and
the WMS token settings. See [pilot deployment](docs/pilot/deployment.md) and
[pilot security](docs/pilot/security.md). Never commit secrets; `secrets/` is gitignored.

## Repository layout

```text
contracts/              committed JSON Schema and OpenAPI contracts
configs/                scenarios, noise profiles, detector, evaluation and policy configs
migrations/             Alembic migrations, one branch per module
ops/                    pilot proxy, Prometheus rules and Grafana dashboards
scripts/                generators, guards, demo control and drill utilities
frontend/               React 19 + Vite + TypeScript operator console
src/immune/
  domain/               pure types: events, quantities, aggregates, cases, audit
  application/          use cases, canonical hashing, ports and the scenario player
  policy/               RBAC and approval eligibility (pure)
  detectors/            innate rules, features, baseline, signals, detector zoo, calibration
  memory/               fitness, signatures and learning memory
  adapters/             API, PostgreSQL, in-memory, clock, simulator, WMS, secrets, anchors
  workers/              worker, control-writer, maintenance and heartbeat processes
  eval/                 simulator, sealed truth, matcher, metrics, tournaments and campaigns
  demo/                 seed/player orchestration for the turnkey demo
  ui/                   Python BFF and static host for the React console; calls the API only
  observability/        structured JSON logging and Prometheus metrics
tests/                  unit, property, contract, golden, API, DB, recovery, perf and security
```

The dependency direction is enforced by `import-linter`:

- `domain` imports nothing inside IMMUNE.
- `application` orchestrates `domain` and `policy` and defines the ports.
- `policy`, `detectors` and `memory` depend only on the domain.
- `adapters` implement ports and do not import workers, UI or evaluation.
- `workers` may import adapters but not the UI or evaluation harness.
- The UI calls the API only.
- `eval` may import everything; it is a harness, not a deployed service.

## Tests and verification

Use the smallest relevant suite during development, then the phase gate for phase-level work.

| Goal | Command | Notes |
|---|---|---|
| Lint and formatting | `make lint` | Ruff check plus format check over `src`, `tests`, `scripts` |
| Type checking | `make typecheck` | mypy over `src` |
| Dependency rule | `make test-imports` | import-linter contracts |
| Non-database tests | `make test` | unit, property, contract, golden and API |
| Security | `make security` | privacy tests, secret scan and `pip-audit` |
| Database invariants | `make test-db-invariants` | Requires a migrated PostgreSQL via `IMMUNE_TEST_DATABASE_URL` (or `IMMUNE_DATABASE_URL`) |
| Empty-database migration | `make migrate-check` | Creates and drops a scratch database; needs `IMMUNE_DATABASE_URL` |
| OpenAPI conformance | `make test-openapi` | Documented operations must match the FastAPI app |
| Console and contracts | `make test-ui` | React lint/typecheck/tests/build plus BFF, CSRF and Query contract tests; installs npm dependencies if needed (Node 22+) |
| WMS fault matrix | `make test-wms` | Fake-WMS success, timeout, lost ack, duplicate, 5xx, 409, 401, malformed |
| Pilot security | `make test-pilot` | OIDC, RBAC, secret providers and audit anchor |
| Demo and player | `make test-demo` | Seed, play, reset and demo API |
| Runbook drills | `make runbook-drills` | Local drills; Docker/managed drills are reported `not_run` |
| Compose smoke | `make compose-smoke` | Starts, probes and tears down the stack; requires Docker |
| Replay equality | `make verify-replay` | Compares two replays |

Phase gates:

```bash
make verify-phase0   # foundation, including Compose smoke (needs Docker)
make verify-phase1
make verify-phase2
make verify-phase3
make verify-phase4
make verify-phase5
make verify-phase6
make verify-phase7
make verify-phase8   # current full product/pilot gate
```

`make verify-phase8` covers lint, formatting, typing, the dependency rule, unit/property/contract/
golden/API/frontend/BFF/WMS/pilot/demo/Phase 8 tests, detection/triage/learning/evaluation/recovery/
performance suites, DB invariants, security, OpenAPI conformance, runbook drills, the demo
evaluation and replay verification. It needs a migrated PostgreSQL, permission to create a
scratch database for `migrate-check` and Node 22+ for the console tests/build (`make test-ui`
installs npm dependencies if needed). Docker is not required by the gate itself; Docker-dependent evidence is recorded
separately.

Last recorded single-target Phase 8 gate (2026-12-09): Ruff/format clean (282 files), mypy 151
files, import-linter 6/6, **412 non-DB tests**, **93 DB tests** at head `0019`, OpenAPI 39
documented = 39 app operations. A subsequent local backup/restore fix reports **413 non-DB
tests**, **283 lint files** and a passing restore drill; the final single-target rerun is still
pending. The full, dated evidence is in [`progress.md`](progress.md).

`make schemas` regenerates the committed JSON Schema files from the Pydantic boundary models.
CI fails on drift; commit regenerated schemas with the model change. `make freeze-events` is the
contract-freeze workflow. See [Contributing](CONTRIBUTING.md) before changing contracts,
migrations, hashes or safety invariants.

## Results and limitations

The project publishes negative and underpowered results rather than hiding them. The Phase 7
evidence is final and signed off; the detection holdout was opened and evaluated once.

| Measurement | Result | How to read it |
|---|---|---|
| Powered holdout precision | **0.665049** (95% CI 0.618932–0.708738) | **Fail** against the pre-registered gate. Do not quote as field accuracy. |
| Powered holdout recall | **0.856250** (0.815625–0.893750) | Pass |
| Profile-B precision drop | **11.68 points** | **Finding** against the 10-point limit; profile A and B are never merged |
| Count efficiency | **−33.86%** (95% CI −56.76% to −12.04%) | **Fail**; triage did not beat the simple cycle-count baseline at scale |
| Learning | Exploratory | Phase 6 does not retrain detectors; learning-on/off/frozen arms are identical by construction; the learning holdout remains sealed |
| Reference workload | **4,378.983 s** (72.98 min) for 122,893 events and 172,801 ticks | **Finding**; the 600 s target is missed |
| Stress/chaos | **Partial** by owner deferral | 50×/100× load and Docker notification/WMS-ack drills were not run; they never become a pass |

Other important limitations:

- **Real-WMS assisted writes are NO-GO.** The HTTP adapter is contract-verified against a fake
  WMS. A real-site shadow period and a superseding ADR are required before any real write.
- **Phase 8 environment-dependent evidence is mixed.** The local PostgreSQL 16.4 backup/restore
  drill now passes; Docker Compose/pilot probes, managed PITR and a real-site WMS shadow period
  were not exercised here. Phase 8 owner sign-off is pending.
- **The console is read-only for stock-changing decisions.** Approvals remain explicit API/CLI
  actions; a decision form is post-pilot.
- **Phantom-receipt recall drops under source outages** (10/30 in the powered run). Detector
  quality depends on source health.
- **The learning holdout is sealed.** Opening it requires the pre-registered protocol and a signed
  access record. Do not reopen the detection holdout or tune post-unseal.
- **The demo is demo evidence, not field accuracy.** The demo uses small seeded slices and a demo
  probability mapping; the signed statistical evidence is the Phase 7 campaign.

See [known limitations](docs/known-limitations.md) and the
[Phase 7 report](docs/phases/phase-7-report.md) for the complete record.

## Troubleshooting

| Symptom | First response |
|---|---|
| A service is not healthy | `docker compose ps`, then `docker compose logs <service>`; wait for `migrate` and `seed` to exit 0 |
| `Can't locate revision identified by '...'` | The persisted database and image disagree; rebuild with `docker compose up -d --build --wait`; do not hand-edit `alembic_version` |
| Queue is empty | Wait for the simulator/worker; check `docker compose logs seed simulator worker`; verify the console's run id |
| Port `55432` is in use | Set `POSTGRES_PORT` in `.env`; the API (`8000`) and UI (`8501`) ports are fixed in `compose.yaml` |
| `make` target says `uv: command not found` | Install `uv` or use the Docker path; Make targets run local Python |
| DB tests are skipped | Set `IMMUNE_TEST_DATABASE_URL` (or `IMMUNE_DATABASE_URL`) and run `make migrate` |
| `make migrate-check` cannot create a database | Use a role with `CREATEDB`, or the local cluster from `make db-local-up` |
| API returns 401 (`DEMO_ROLE_REQUIRED` / `DEMO_READ_ROLE_REQUIRED`) | Send `X-Immune-Demo-Role: viewer` (or a triage role); demo auth is explicit |
| Pilot startup fails closed | A required OIDC/TLS/WMS secret is missing; check the service logs and [pilot security](docs/pilot/security.md) |
| Hash mismatch between runs | Use the Make targets, which pin `PYTHONHASHSEED` and threading; do not compare runs from different code or seeds |
| Docker permission denied | Ensure your user can access the Docker socket, or run Docker rootless; never disable authentication or safety checks as a workaround |

## Documentation

| Area | Documents |
|---|---|
| Start here | [Architecture (normative)](docs/architecture.md) · [Implementation plan](docs/implementation-plan.md) · [Status report](docs/status-report.md) · [Technical report — Round 2 (PDF)](docs/reports/technical-report-round2.pdf) · [Living progress log](progress.md) · [ADR index](docs/adr/README.md) |
| Contracts | [Event contract guide](docs/event-contract.md) · [Determinism and hashing](docs/determinism.md) · [API error catalogue](docs/api-errors.md) · [Threat model](docs/threat-model.md) |
| Evaluation | [Evaluation protocol](docs/evaluation.md) · [Evaluation at scale](docs/evaluation-at-scale.md) · [Power analysis](docs/power-analysis.md) · [Performance](docs/performance.md) · [Simulator fidelity](docs/simulator-fidelity.md) · [Detection](docs/detection.md) · [Triage](docs/triage.md) · [Learning](docs/learning.md) |
| Improvement program | [Implementation plan](docs/improvement-implementation-plan.md) · [Report](docs/improvement-report.md) · [Governance](docs/improvement-governance.md) · [Frozen protocol](docs/improvement-protocol.md) · [Holdout access template](docs/improvement-holdout-access-template.md) |
| Operations and pilot | [Runbook](docs/runbook.md) · [5-minute video script](docs/demo-video-script.md) · [Pilot package](docs/pilot/README.md) · [Known limitations](docs/known-limitations.md) · [Agent rules](AGENTS.md) · [Contributing](CONTRIBUTING.md) |

Phase plans and verification reports:

| Phase | Plan | Report |
|---|---|---|
| 0 — Foundation | [phase-0-foundation.md](docs/phases/phase-0-foundation.md) | [phase-0-report.md](docs/phases/phase-0-report.md) |
| 1 — Vertical slice | [phase-1-backlog.md](docs/phases/phase-1-backlog.md) | [phase-1-report.md](docs/phases/phase-1-report.md) |
| 2 — Twin and time | [phase-2-twin-and-time.md](docs/phases/phase-2-twin-and-time.md) | [phase-2-report.md](docs/phases/phase-2-report.md) |
| 3 — Evaluation spine | [phase-3-evaluation-spine.md](docs/phases/phase-3-evaluation-spine.md) | [phase-3-report.md](docs/phases/phase-3-report.md) |
| 4 — Detection | [phase-4-detection.md](docs/phases/phase-4-detection.md) | [phase-4-report.md](docs/phases/phase-4-report.md) |
| 5 — Triage and control | [phase-5-triage-and-control.md](docs/phases/phase-5-triage-and-control.md) | [phase-5-report.md](docs/phases/phase-5-report.md) |
| 6 — Learning | [phase-6-learning.md](docs/phases/phase-6-learning.md) | [phase-6-report.md](docs/phases/phase-6-report.md) |
| 7 — Evaluation at scale | [phase-7-evaluation-at-scale.md](docs/phases/phase-7-evaluation-at-scale.md) · [completion plan](docs/phases/phase-7-completion-plan.md) | [phase-7-report.md](docs/phases/phase-7-report.md) |
| 8 — Product and pilot readiness | [phase-8-product-and-pilot-readiness.md](docs/phases/phase-8-product-and-pilot-readiness.md) | [phase-8-report.md](docs/phases/phase-8-report.md) |

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`AGENTS.md`](AGENTS.md) before changing code.
Changes must include tests and documentation, and must not weaken safety, determinism, privacy or
audit checks to make a gate pass. Keep [`progress.md`](progress.md) current; it is the living
project state, not a changelog.

Useful starting points:

```bash
make setup
make help
make lint typecheck test-imports test
```

Do not commit, amend, push, tag or open a pull request unless explicitly asked. Never commit
secrets or local `.env` files.

The project is **proprietary**; see `pyproject.toml`.
