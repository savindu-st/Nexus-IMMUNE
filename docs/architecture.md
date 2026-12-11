# IMMUNE — Architecture

**Version 3.1** · **2026-12-01**

| Field | Value |
|---|---|
| Status | Implementation-ready draft |
| Owner | IMMUNE architecture team |
| Supersedes | 3.0 |
| Change log | 3.1 — approval binding, crash recovery, correction and schema-evolution contracts; per-source watermarks; provisional-case rules; gate thresholds; privacy, retention and audit clarifications; glossary and diagrams |

IMMUNE is a digital immune system for inventory integrity. It watches a warehouse's event stream, maintains a belief about what is really on the shelf (and how sure it is), raises evidence-backed cases when record and reality probably diverge, and routes them to humans through a graduated response ladder. It never changes stock on its own.

This document is the single source of truth for the **architecture**: system shape, contracts, detection and triage logic, evaluation method, delivery plan and decisions. The event contract in `contracts/` is normative for syntax; this document is normative for behavior. Where they differ, the contract wins for syntax and this document wins for behavior.

**Document map**

| Document | Role | Status |
|---|---|---|
| `docs/architecture.md` | System shape, behavior, decisions | This document |
| `contracts/` | Event schemas, JSON Schema, OpenAPI | Normative; Phase 0 |
| `docs/event-contract.md` | Human-readable contract guide | Phase 0 |
| `docs/evaluation.md` | Evaluation protocol, metrics, reports | Normative for evaluation; Phase 3 |
| `docs/adr/` | Architecture decision records | Phase 0 onward |
| `docs/runbook.md` | Operations, recovery, DLQ, retention, pilot drills | Phase 8 — complete |

**Contents**

1. [Goals, constraints and non-goals](#1-goals-constraints-and-non-goals)
2. [Principles](#2-principles)
3. [System architecture](#3-system-architecture)
4. [Time, ordering and determinism](#4-time-ordering-and-determinism)
5. [Domain model and contracts](#5-domain-model-and-contracts)
6. [Detection](#6-detection)
7. [Cases, triage and control](#7-cases-triage-and-control)
8. [Learning and memory](#8-learning-and-memory)
9. [Simulator and evaluation](#9-simulator-and-evaluation)
10. [Performance](#10-performance)
11. [Security, privacy and operations](#11-security-privacy-and-operations)
12. [Delivery plan](#12-delivery-plan)
13. [Acceptance gates](#13-acceptance-gates)
14. [Risks](#14-risks)
15. [Decisions](#15-decisions)
16. [Glossary](#16-glossary)

---

## 1. Goals, constraints and non-goals

### 1.1 What the architecture must optimize for

| Driver | Architectural implication |
|---|---|
| **Missing scans are normal, not exceptional** | The twin tracks *obligations* (expected events that never arrived) and an explicit confidence value. Silence is weak evidence, never proof. |
| **Every decision must be defensible** | Event-sourced state, as-of reconstruction, immutable evidence cards, versioned detectors and policies. |
| **Replay must be reproducible** | Event-time processing, fixed seeds, canonical ordering, immutable model artifacts, canonical action-log hashing, no wall-clock input to decisions. Human decisions are recorded inputs, not inferred. |
| **Safety and privacy are product promises** | Human approval for every stock-changing action; no operator or device identifiers; RBAC; database-enforced invariants; bound, single-use approvals. |
| **Recovery must be boring** | State and cursor commit per batch; snapshot offsets are consistent; accepted events survive a crash; corrections are bounded; raw events are archived before retention deletes them. |
| **The evaluation must be honest** | A simulator with a physical layer and a separate observed scan layer, a sealed truth store, a real cycle-count baseline, and statistics that report uncertainty. |
| **Simple to run and review** | One-command demo, pre-seeded scenarios, offline operation. |

### 1.2 Sizing

At 6,000 events/day, average load is about 0.07 events/s and peak about 0.13 events/s. Over 120 days that is about 720,000 inventory events plus about 173,000 one-minute ticks. There are roughly 4,000 SKU-location states and a few hundred cases.

A single Python process at 1 ms/event would spend about 15 minutes of CPU on the entire run. The 10-minute evaluation target is therefore a **budget of about 0.67 ms/event including ticks**, not a restatement of the 1 ms estimate. The architecture optimizes for correctness, auditability and clarity, not horizontal scale. The real compute cost is in evaluation (many runs, ablations and seeds), which is addressed by run-level parallelism rather than service-level parallelism (§10).

### 1.3 Non-goals

- Replacing the WMS or adding RFID or vision hardware.
- Monitoring individual workers or producing worker-level metrics.
- Autonomous stock writes or write-offs; an LLM in the decision path.
- Claiming realized ROI; the financial model is modelled and sensitivity-tested.
- A deep sequence model in the default path.
- Multi-tenant SaaS; multiple warehouses per run.

### 1.4 Assumptions

- **One warehouse per run.** Sites are separate runs; cross-site transfers are out of scope.
- **WMS export has stable source keys and task references.** If not, the degraded mode in §9.2 is documented, measured and reported.
- **No network at runtime.** Synthetic demand is the default; derived M5 data is optional.
- **UTC timestamps**; calendar features use a configured local timezone.
- **Single-node demo**; pilot is a single instance with managed PostgreSQL. High availability is not assumed until a pilot requires it.
- **Approver identity is the only personal data retained.** It lives in a separate access-controlled audit table (§11.2), not in inventory events.

---

## 2. Principles

1. **The event log is the source of truth.** Projections and read models are rebuildable caches.
2. **Two clocks.** Live processing is speculative and fast; canonical state is event-time and finalized.
3. **A process boundary must buy something**: credentials, a trust boundary, or batch isolation. Not "it feels cleaner."
4. **Models are immutable inputs.** Detectors are pure functions of features and a versioned artifact.
5. **Humans own consequences.** Control events require an approved action; late corrections never auto-reverse a human decision.
6. **Evaluation is adversarial to ourselves.** Sealed truth, distribution shift, random audits, negative controls, pre-registered metrics.
7. **Privacy by schema.** No operator ID, no device ID, no free-text payload anywhere, including notes.
8. **Capacity is part of the decision.** Counts cost minutes; triage ranks benefit per minute.
9. **The unit of work is a case, not an alert.** An alert is a claim; a case is the decision context a human can act on.
10. **A decision that cannot be reconstructed did not happen.** Snapshot/cursor consistency, archived raw events and replayed human decisions are part of correctness, not operations polish.

---

## 3. System architecture

### 3.1 Three planes and one control boundary

- **Evidence plane — what do we believe, and why?** Ingestion normalizes events; the digital twin projects stock, lots, locations, obligations, confidence and the SKU-location graph.
- **Decision plane — what is worth doing?** Innate rules and adaptive detectors raise alarm candidates. Triage clusters them into cases, scores severity, prices responses under a capacity budget and proposes an action.
- **Learning plane — what should we remember?** Case outcomes update detector fitness and signature memory. Cloning, mutation, promotion and retirement happen at controlled checkpoints against a versioned registry.
- **Control boundary — who may change stock?** A human approves L3/L4 actions and adjustments. The approved control event is written back through the WMS adapter with a bound, single-use approval. The engine never writes stock directly.

### 3.2 Deployables

```mermaid
flowchart LR
  SIM[Simulator<br/>owns sim_truth] -->|events| CORE
  WMS[WMS adapter<br/>read-only] --> CORE
  OPS[React console + BFF<br/>read-only audits] --> CORE

  subgraph CORE[Core app: modular monolith, ports and adapters]
    GW[Gateway module<br/>auth, validation, idempotency]
    CLK[Clock adapter and source health<br/>emits deterministic ticks]
    TWIN[Twin and innate rules]
    DET[Detector scoring]
    TRI[Case and capacity triage]
    LRN[Learning and registry]
    QRY[Query and read models]
  end

  CORE <--> PG[(PostgreSQL<br/>per-module schemas)]
  CORE -->|approved commands| CTRL[Control writer<br/>only WMS write credentials]
  CTRL --> WMS
  UI[Streamlit UI] --> QRY
  EVAL[Evaluation runner<br/>in-memory adapters] --> TRUTH[(sim_truth)]
  EVAL --> ART[(Parquet datasets and reports)]
```

**Tick ownership.** The simulator provides simulated *time* through the `Clock` port; it does not emit tick events directly. The clock module emits `clock.tick` events, which are recorded in the log. Live uses the system clock, demo and evaluation use the simulator-backed clock, and replay uses the log. This resolves the former ambiguity between the simulator and the clock module: one owner, one sequence.

| Deployable | Why it is a separate process |
|---|---|
| **Core app** | One image, one writer per aggregate. Modules talk through in-process interfaces and the event log, so there are no network failure modes between them. State delta and cursor commit per batch; snapshots record a consistent offset; `LISTEN/NOTIFY` is backed by a safety poll. |
| **Control writer** | Only holder of WMS write credentials; a failure here must not corrupt triage; independently auditable. It consumes bound, single-use approvals and owns the external-idempotency contract. |
| **Simulator / truth** | Hard truth boundary; engine roles have no grants on `sim_truth`. The simulator emits events through the normal ingestion path, never by writing engine schemas. |
| **Evaluation runner** | CPU-heavy batch work using in-memory adapters; never touches live latency; read-only truth plus engine outputs. |
| **PostgreSQL, UI** | Infrastructure and presentation. The UI calls only the Query module's API, never the database. |

The core app can run API and worker as separate processes from one image if the worker must be paused for frozen evaluation while the API stays responsive.

### 3.3 Ports and adapters

Ports: `EventSource`, `EventSink`, `StateRepository`, `CaseRepository`, `ArtifactStore`, `Clock`, `WmsWriter`.

Adapters: **in-memory** (evaluation, golden tests), **PostgreSQL** (demo and pilot), **message broker** (optional, §3.4), and **clock adapters** (system clock, simulator-backed, log-backed for replay). Domain code cannot tell them apart.

The gateway and Query API expose versioned OpenAPI contracts with cursor pagination and RFC 7807 errors. CI validates the UI against the Query contract. The API is the only UI integration point; the database is not a UI contract.

### 3.4 When to adopt a message broker

Postgres plus `LISTEN/NOTIFY` and a low-frequency safety poll is sufficient for the sizing in §1.2. Adopt a Kafka-compatible broker only if one of these becomes true: sustained load above about 50 events/s; more than one consumer group needs independent replay; multiple tenants; or a pilot site requires it. The `EventSource` port makes the swap local.

### 3.5 Runtime profiles

- **demo:** Docker Compose with PostgreSQL, core app, control writer (shadow mode by default), simulator and UI. Seeds short slices around injected failures.
- **eval:** headless runner, in-memory adapters, Parquet datasets, process pool.
- **dev:** single process with in-memory repositories.
- **pilot:** the same images on the customer's container platform; managed PostgreSQL; OIDC at the gateway.
- **replay:** log-backed clock and adapters; no external side effects; reads archived events when the live window has expired.

### 3.6 Code layout and dependency rule

```text
immune/
├── pyproject.toml / uv.lock
├── compose.yaml, Makefile
├── configs/{scenarios, policy, detectors}/
├── migrations/                  # per-module
├── contracts/                   # event schemas, JSON Schema, OpenAPI
├── src/immune/
│   ├── domain/                  # pure types: events, twin, obligations, confidence, alarms, cases, policy
│   ├── application/             # use cases and ports: ingest, process, triage, resolve, learn, replay
│   ├── detectors/               # innate/, adaptive/, calibration
│   ├── memory/                  # fitness, clonal, signatures, registry
│   ├── adapters/                # api, db, simulator, wms, in-memory, clock
│   ├── workers/                 # consumer, scheduler, recovery
│   ├── eval/                    # truth, metrics, harness, report
│   └── ui/
├── tests/{unit, property, integration, golden, recovery}/
└── docs/{architecture.md, event-contract.md, evaluation.md, adr/, runbook.md}
```

`domain` imports nothing outward. `detectors`, `policy` and `memory` import only `domain`. `application` orchestrates them and defines ports. `adapters` implement ports. `ui` calls the API only. `eval` may import everything because it is a harness, never a deployed service. Enforce with `import-linter` or an import test.

Use Pydantic at boundaries, frozen dataclasses in the hot loop, and synchronous SQLAlchemy/psycopg (SQLAlchemy Core for bulk inserts). At this scale async database plumbing adds complexity, not performance.

### 3.7 Aggregate boundaries

The event log is partitioned by `run_id`; state is partitioned by aggregate. The initial aggregates are:

- `stock_balance` per `(run_id, gtin, location_id, lot_id, status)`.
- `stock_serial` per `(run_id, serial)`.
- `allocation` per `(run_id, order_id, line_id)`.
- `case` per `case_id`.
- `obligation` per `obligation_id`.

Each aggregate has exactly one writer and a monotonically increasing `aggregate_version`. Commands that mutate an aggregate carry the expected version; a mismatch is a conflict, not a silent overwrite. This is what makes "one writer per aggregate" enforceable rather than aspirational.

---

## 4. Time, ordering and determinism

### 4.1 Clocks and fields

| Concept | Definition | Used for |
|---|---|---|
| `occurred_at` | Source event time | Event-time semantics, detection latency |
| `ingested_at` | Gateway receipt (wall clock) | Processing latency only |
| `source_id` | Logical feed or source system (never a person or device) | Ordering, source health |
| `source_seq` | Monotonic per `(run_id, source_id)`, assigned by the source or adapter | Canonical ordering |
| `canonical_order` | `(occurred_at, source_id, source_seq, event_id)` | Finalized state, corrections |
| `arrival_order` | Database sequence or broker offset | Transport only; never a decision input |
| `source_watermark` | `max(occurred_at)` for one source minus `allowed_lateness` | Per-source finalization |
| `watermark` | `min(source_watermark)` over healthy active sources; sources idle beyond `max_idle` are excluded | Global finalization barrier |
| `tick` | Deterministic clock event; `source_id = clock`, `source_seq = tick_index` | Advancing time, obligations, source health |

`allowed_lateness` defaults to 15 minutes. `max_idle` is per source class (default 30 minutes for scanners, 2 hours for manual feeds) and comes from `source_registry`. A source with no events yet has no watermark and is excluded from the minimum until its first heartbeat. A source silent beyond `max_idle` is marked `DATA_GAP` and excluded; its later events are corrections, not a reason to stall the warehouse. Ticks advance event time but do not make a source complete.

Two latencies are defined: **processing latency** (`live_updated_at − ingested_at`, p95 < 2 s) and **detection latency** (causative event to correct case, median < 24 simulated hours; evaluation only, because it needs truth).

### 4.2 Live state (speculative)

On arrival the twin:

1. Appends the event to the log.
2. Applies it to `live_state`.
3. Updates live obligations and confidence.
4. Runs innate rules immediately.
5. Publishes a **provisional** state revision and any innate alarm.

A provisional alarm may open a case with `provisional_basis = true` or attach as evidence to an existing case; it never triggers a control action. When canonical state finalizes, a provisional-basis case either has its basis cleared (promotion) or is closed `SUPERSEDED`. Superseding a provisional basis does **not** start the case cooldown, and evaluation scores provisional cases on their finalized outcome separately from canonical cases (§9.4). This gives cold-chain and negative-available rules immediate effect without letting a transient alarm poison case identity.

### 4.3 Out-of-order handling

The live out-of-order check is **per source**: an event is out of order if its `source_seq` is lower than the last applied `source_seq` for that `source_id`. Sequence spaces are not comparable across sources, so cross-source ordering is established only at finalization, by `canonical_order`. An out-of-order event goes to the correction path; it is never dropped.

### 4.4 Canonical state and corrections

When the watermark passes an event's `occurred_at`, the twin processes buffered events in `canonical_order`, updates canonical state, obligations, confidence and graph edges, and emits finalized feature windows. Adaptive detectors score finalized windows. Evidence cards use canonical state and record the state revision and hash.

A **late event** is an event that arrives after the watermark. A **correction** is an event with `supersedes_event_id` set. The two are related but not identical: a late event with a new sequence is simply late; a correction must reference the event it replaces. A late correction is an audit trail:

```text
late event or correction arrives
  → append with late=true (and supersedes_event_id for a correction)
  → identify affected aggregate(s)
  → restore the nearest snapshot before occurred_at
  → replay canonical events from the snapshot offset through the watermark
  → compute the state diff and affected feature windows
  → publish twin.correction
  → supersede affected provisional alarms and provisional-basis cases
  → recompute adaptive windows with a new window version
  → if a triage plan already ran: emit a new plan revision; never mutate the old plan
  → if a control action was already taken:
        open reconciliation_required; never auto-reverse stock
```

```mermaid
sequenceDiagram
  participant S as Source
  participant G as Gateway
  participant W as Worker
  participant T as Twin
  participant D as Detectors
  participant C as Cases
  S->>G: late event or correction
  G->>G: validate, idempotency, schema version
  G->>W: append late=true
  W->>T: restore snapshot before occurred_at
  T->>T: replay canonical events to watermark
  T->>D: recompute affected feature windows
  T-->>C: twin.correction and supersede provisional alarms
  C-->>C: new plan revision; reconciliation_required if control applied
```

Corrections are deterministic: the same late event and snapshot produce the same diff. Snapshot cadence is per aggregate (default every 5,000 events or 6 hours, whichever comes first); each snapshot records `last_event_offset`. A correction replays from that offset and is bounded by `max_correction_replay` (default 7 days). If no snapshot precedes `occurred_at`, replay starts at the beginning of the run or from the archive. Beyond the bound, the aggregate is rebuilt from the archive (§11.2). The UI marks provisional versus final state and shows the plan revision.

### 4.5 Determinism rules

- One writer per aggregate; each aggregate carries a stream version; deterministic processing order; every collection used for decisions is sorted.
- No wall-clock reads in domain decisions. The clock is injected; ticks are events.
- Seed Python, NumPy, SimPy and scikit-learn; `PYTHONHASHSEED=0`; single-thread BLAS in evaluation containers.
- Quantize model scores before policy comparison; money is integer cents; quantities are `Decimal`. Specify the Decimal context and rounding mode in the contract. Canonical JSON for hashing uses RFC 8785 JCS.
- Delivery is at-least-once with idempotent effects (deterministic alarm keys, upserted cases, unique approvals). Exactly-once is not claimed.
- **Hash scope.** The canonical action log is hashed with sorted JSON, excluding wall-clock fields. It contains *finalized* cases, tasks, approvals, control commands and outcomes, plus their evidence cards. Provisional alarms and revisions depend on arrival order and are excluded by default; a replay with fixed arrival order may hash them too. State hashes use the same canonical JSON over the aggregate's canonical fields, also excluding wall-clock fields.
- **Human decisions are inputs.** Approvals, rejections and human outcomes are recorded as events in canonical order with their event-time, and replay injects them at the same position. They are never re-derived during replay. Wall-clock approval timestamps are excluded from the hash.
- **State, cursor and snapshots.** A worker batch commits the state delta and cursor in one transaction. Periodic snapshots record `last_event_offset` and never claim an offset ahead of the committed cursor. On restart, load the latest snapshot and replay events from its offset up to the cursor. The event log is the durable source; hot in-memory state is a cache. External side effects use pending records and are never inside the transaction.
- **Aggregate versions.** Commands carry the expected `aggregate_version`; conflicts are explicit. This prevents lost updates when the API and worker touch different aggregates.
- **Feature windows are versioned.** A feature window's identity is `(run_id, entity_key, window_type, window_start, window_end, feature_version)`. A correction appends a new version; old versions remain for audit. Evidence records the window IDs and versions it used.
- **Tick-driven triage.** A shift's triage plan runs when a tick passes shift end plus `allowed_lateness`, after the watermark has finalized every alarm in that shift. This barrier keeps planning independent of delivery timing.
- **Reference implementation.** The in-process pipeline is the reference. A CI test runs one scenario through the in-memory and PostgreSQL adapters and requires identical action-log hashes.
- **Cross-machine reproducibility.** Bit-identical inside the pinned reference container. Outside it, agreement within documented tolerances; cross-CPU floating-point identity is not guaranteed.
- If costs are within a cent, record the near-tie and apply the deterministic tie-break.

### 4.6 Ticks, obligations and source health

The clock module emits `clock.tick` events (default one per minute, configurable) with a deterministic `source_seq = tick_index`. Ticks are in the log, so replay is exact and event time advances even when nothing happens.

Open obligations live in a deadline-ordered priority queue backed by a partial index on `(run_id, deadline) WHERE status = 'open'`. The twin never scans all obligations. Obligation matching rules are in §5.2.

Per-source watermarks are the finalization barrier. The global `watermark` is the minimum `source_watermark` over healthy sources; a source that is silent beyond its `max_idle` is classified `DATA_GAP` and removed from the minimum, with a gap marker on finalized state. This prevents one dead scanner from stalling the warehouse, while preventing a fast source from finalizing ahead of a slow but healthy one.

| Situation | Classification | Response |
|---|---|---|
| Quiet period, source healthy | No overdue obligations | No alarm |
| Expected event missing, source healthy | `MISSING_SCAN` | Weak-evidence alarm; count task possible |
| Source silent within `max_idle` | Slow source | Finalization waits; late events are corrections |
| Source silent beyond `max_idle` | `DATA_GAP` | Data-quality alarm to operations; source excluded from the watermark; suppress inventory alarms from that source |

`source_registry` stores expected heartbeat and cadence by source class, shift and day type; `source_health` stores last-seen, status and rate. A dead scanner class is not mistaken for a warehouse full of missing stock.

A missed scan becomes an overdue obligation with a capped probability and a confidence penalty. It is never proof of loss.

---

## 5. Domain model and contracts

### 5.1 Event envelope

JSON with a strict schema. Type-specific payloads are discriminated unions; **unknown fields are rejected for the declared `schema_version`** so PII cannot ride along unnoticed. Schema evolution follows the compatibility rules below.

```json
{
  "event_id": "0192f4c1-...",
  "run_id": "run-2026-01-05-a",
  "type": "receipt",
  "event_class": "observation",
  "occurred_at": "2026-01-05T08:15:00Z",
  "source_id": "wms.receiving",
  "source_seq": 10422,
  "schema_version": 1,
  "supersedes_event_id": null,
  "gtin": "01234567890123",
  "lot_id": "LOT-8842",
  "to_location": "DOCK-1",
  "qty": "12.000",
  "uom": "EA",
  "task_id": "hmac-sha256:7f3a..."
}
```

Envelope fields: `event_id`, `run_id`, `type`, `event_class`, `occurred_at`, `source_id`, `source_seq`, `schema_version`, `supersedes_event_id`, and, depending on type, `device_class`, `task_id`, `order_id`, `line_id`, `gtin`, `lot_id`, `serial`, `from_location`, `to_location`, `qty` or `observed_qty`, `direction`, `uom`, `temp_c`, `expiry`, `approval_id`, `source_ref`. The gateway adds `ingested_at`.

Rules:

- **No operator, employee or user field. No `device_id`.** `source_id` is a feed, and `device_class` (`handheld`, `fixed_scanner`, `sensor`, `manual`) is for health only. If per-device telemetry is ever required, use a per-shift salted hash in a separate health table that cannot be joined to inventory events.
- **No free-text payload anywhere.** This includes case notes and evidence annotations. Notes use enumerated reason codes plus structured fields; detector explanations are generated from templates, not free text. `source_ref` is an opaque HMAC of the source row with a per-run secret, not a reversible identifier.
- **Pseudonymous joins are controlled.** `task_id`, `order_id` and `line_id` are business identifiers, but if they can be joined to people, HMAC them at ingestion with a per-run secret and keep the mapping out of the engine. Task references used for substitution detection are hashed with the same secret so joins still work inside the run.
- **Quantities are always positive `Decimal(18,3)`** with direction derived from the event type. `adjustment` carries `direction ∈ {increase, decrease}`. There are no signed quantities anywhere, and a contract test rejects them. Counts carry an absolute `observed_qty`.
- Timestamps are UTC and timezone-aware; calendar features use a configured local timezone.
- IDs: live events use UUIDv7; simulated events use deterministic UUIDv5 from `(run_id, source_id, source_seq)`.
- **Idempotency:** `(run_id, source_id, source_seq)` is unique. Re-ingesting a canonically identical duplicate returns success with `duplicate: true` and changes nothing. A changed row with the same sequence is a contract violation (HTTP 422), not a silent update.
- **Corrections:** a corrected re-export must mint a new `source_seq` and set `supersedes_event_id`, or use an adapter-defined correction stream with the same rule. The original event remains in the log; both are visible to audit. A `supersedes_event_id` that does not resolve is a contract error; an event with no supersession target is simply a new event and must pass the schema.
- **`source_seq` for a real WMS:** the adapter derives it from the WMS transaction ID or a monotonic export cursor. It must be stable across re-exports, so a re-exported event is an idempotent duplicate. A source without a stable key cannot be onboarded without a documented degraded mode.
- **Schema evolution:** `schema_version` is per event type, carried in the envelope. Producers and consumers support the current and previous version (N-1); additive fields only within a major version; breaking changes require a new major and an upcaster for replay. The event log is never rewritten; snapshots record their schema version. CI runs a compatibility test against the previous released schema.

### 5.2 Event types and quantity semantics

| Type | Class | `on_hand` | `allocated` | Notes |
|---|---|---|---|---|
| `receipt` | observation | +qty at dock | none | Creates putaway obligation |
| `putaway` | observation | move dock → bin | move with lot | Closes putaway; graph edge |
| `move` | observation | move bin → bin | move with lot | Graph edge; dwell time |
| `allocate` | observation | none | +qty at location/lot | Order/line reference; enables as-of available |
| `deallocate` | observation | none | −qty | Release or reservation cancellation |
| `pick` | observation | −qty at bin | −qty if allocated | Task completion; GTIN vs task |
| `return` | observation | +qty at returns | none | Inspect/putaway obligation |
| `count` | observation | no write | no write | Absolute `observed_qty`; variance proposal |
| `temperature` | observation | none | none | Cold-chain threshold and rate |
| `adjustment` | control | ± qty by `direction` | none | Requires approved action |
| `quarantine` / `release` | control | none | none | Lot status; approval required |
| `freeze` / `unfreeze` | control | none | none | Zone status; approval required |
| `tick` | clock | none | none | Deterministic time advance; deadline checks |
| `source_heartbeat` | clock | none | none | Source liveness; no inventory semantics |

`available = on_hand − allocated`. Because allocation and deallocation are events, available stock is reconstructable as of any time. Corrections are not a separate type; they are events with `supersedes_event_id` set. Human decisions use `event_class = decision` (`approval`, `rejection`, `outcome`), carry case/action references and no quantity fields, and are appended to the same log so replay can inject them at the same canonical position.

A **task reference table** holds the expected GTIN and quantity for each pick task. It is what makes SKU-substitution detection possible. If a source lacks task references, that rule degrades to a GTIN-versus-location-graph check, and the limitation is documented and measured.

**Obligation matching.** An obligation is an expected event with a deadline, source and status. Matching is versioned policy, not ad hoc:

| Obligation | Opened by | Closed by | Matching key and tolerance |
|---|---|---|---|
| Putaway | `receipt` | `putaway` | Same `lot_id` and `gtin`; from dock; quantity within ±2% or ±1 unit; within `putaway_due` |
| Inspection / putaway | `return` | `putaway` or `adjustment` | Same `lot_id`; quantity within tolerance; within `return_due` |
| Count decision | `count` variance | `adjustment` or approved case outcome | Same `gtin` and location; variance above noise threshold |
| QA hold | `temperature` excursion | `quarantine` / `release` | Same lot/zone; excursion duration above threshold |

Tolerances and deadlines in the table are versioned policy defaults; the initial values are shown. Partial putaways close proportionally and the remainder stays open. One putaway can close several receipts only when lot and quantity are unambiguous; otherwise it closes the oldest receipt and the rest remain open with a note. When a source explicitly cancels the expected event (a contract-defined cancellation, or `deallocate` for an allocation), the obligation closes as `CANCELLED`. Overdue means the deadline passed with status still open; it never means loss.

### 5.3 State, obligations and confidence

- **`stock_balance`** per `(gtin, location, lot, status)`: `on_hand`, `allocated`, `available`.
- **`stock_serial`** per `(run_id, serial)`: GTIN, lot, location, status (`in_stock`, `picked`, `quarantined`, `void`), unique `(run_id, serial)`. This is what makes duplicate-serial detection a constraint rather than a guess.
- **`allocation`** per `(run_id, order_id, line_id)`: GTIN, location, lot, quantity, status. Deallocation matches on order/line; FEFO traceability is reconstructable.
- **`location`**: `location_id`, `zone_id`, parent, type, criticality. The hierarchy supports zone fallback, zone freeze and zone-level cases.
- **`stock_lot`**: expiry, temperature regime, quarantine status.
- **`obligation`**: an expected event with a deadline, source, status and matching key (§5.2).
- **`belief_confidence`**: a heuristic, versioned value per SKU-location, for example `coverage^0.5 · staleness^0.3 · integrity^0.2`, where coverage is observed/expected events, staleness is days since a verified count (with ABC-dependent decay) and integrity reflects open obligations. Components are clamped to `[0, 1]`; the default exponents are a starting point and are fitted or validated on the calibration split. It is a decision input, not a posterior, and is **not** the same as a detector probability. Its reliability is measured on the calibration split.
- **`graph_edge`**: observed SKU/location transitions, used for wrong-location and recurring-shrink signals.
- **`feature_window`**: a versioned aggregate identified by `(run_id, entity_key, window_type, window_start, window_end, feature_version)`; corrections append a new version.
- **`source_health`**, **`state_revision`** (monotonic per run) and **`aggregate_version`** (monotonic per aggregate; evidence records both).

The three uncertainty numbers are deliberately distinct: `belief_confidence` (twin health), `π_i` (a calibrated detector probability) and `π_case` (the case probability). The UI labels them explicitly, and policy uses only the documented one (§7.2).

### 5.4 Storage layout

| Group | Tables / schema |
|---|---|
| Gateway | idempotency keys, API clients, rate limits |
| Ingestion | `run`, `event_log`, `ingest_reject`, `state_snapshot`, `raw_event_archive` |
| Twin | `stock_balance`, `stock_serial`, `allocation`, `stock_lot`, `location`, `sku`, `obligation`, `confidence`, `graph_edge`, `feature_window`, `source_registry`, `source_health` |
| Models | `baseline_profile`, `detector_registry`, `calibration`, model artifact metadata |
| Decisions (`triage`) | `alarm`, `case`, `case_link`, `action_task`, `approval`, `approval_use`, `case_outcome`, triage plans, action ledger |
| Learning | fitness, signatures, labels, audit plans, registry pointers |
| Query | denormalized read models for UI and reports |
| Audit | append-only `audit_log` with mandatory hash chain, approval audit, archive references |
| Operations | `worker_cursor`, `dead_letter`, `run_metrics` |
| Evaluation oracle (`sim_truth`) | `physical_balance`, `injection`, `episode` |

Conventions: one schema per module, no cross-schema joins; every index leads with `run_id`; JSONB only for evidence payloads, model parameters and policy snapshots; normalized columns for anything queried or constrained. `alarm.evidence_json` is `NOT NULL`. `audit_log` is append-only, with a mandatory hash chain and no update or delete grants for the application role; the pilot anchors the head hash externally. `approval` is immutable; `approval_use` is unique per approval and records the single reservation and consumption. Evidence cards are immutable; outcomes and supersession are linked `case_outcome` / `case_link` records. Cases and actions are historical decisions, not projections; a correction creates a superseding record. Raw events are archived to Parquet/object storage before the 90-day retention job deletes them; the archive retains the replayable window. The event log is the system of record; the evaluation runner uses its own database or schema set. Migrations are per module (Alembic, expand/contract).

### 5.5 Immutable model artifacts

- `artifact_id` is a content hash; metadata includes `family`, `version`, `params`, `preprocessing`, `calibration`, `feature_schema_version`, `training_manifest` and `code_version`.
- The registry holds an active pointer per `(family, scope)` plus promotion history. Rollback is a pointer change, not a deploy.
- Detectors are pure: `score(features, artifact) → DetectorResult`. Feature aggregates live in the twin, not inside detector objects.
- Every decision records artifact hashes, feature window versions and the policy version.
- Online learning never mutates an active artifact. It creates a candidate, shadow-evaluates it and promotes at a checkpoint.

### 5.6 Evidence card

Every alarm and case carries an immutable evidence card. If evidence changes, a new card version is appended and linked to its predecessor; the old version remains.

- Context: GTIN, location/zone, lot, time window.
- Event IDs and a timeline of the suspected sequence; `supersedes_event_id` links for corrections.
- State before and after, `state_revision`, `aggregate_version` and state hash.
- Feature window IDs, window types and `feature_version`s.
- Baseline value, hierarchical level, shrinkage weight and effective sample size.
- Detector family, artifact hash, score components and calibrated probability.
- Severity terms and cost inputs for every proposed action.
- Policy version, chosen action, alternatives considered and expected costs.
- Approver role and approval reference. Approver identity lives in the access-controlled approval audit, not on the card.
- Human outcome as a linked `case_outcome` record; supersession chain as linked `case_link` records.
- For audit-sampled labels: sampling probability and weight.
- A templated, human-readable reason. No free-text annotation.

### 5.7 Trust boundaries

- **Engine roles:** event log, projections, cases, audit; no `sim_truth`; no direct WMS credentials.
- **Control writer:** the only holder of WMS write credentials; writes only approved, idempotent commands; consumes a bound approval atomically.
- **Simulator / operator:** physical truth and event emission; cannot write engine schemas; simulated time is an input to the `Clock` port.
- **Evaluation runner:** read-only truth plus engine outputs; no production credentials.
- **UI:** Query module only.
- **Audit sink:** append-only; application roles cannot update or delete; hash chain verified; approver identity table is separately access-controlled.
- **Learning:** accepts `human` and `sim_operator` labels; rejects `sim_truth_eval` at the API and at the database grant.

Separating the truth schema prevents the most damaging failure in a simulated ML project: the detector quietly learning the answer key.

---

## 6. Detection

**Implementation protocol:** [`detection.md`](detection.md) (Phase 4); ADR-0017/0018.

### 6.1 Stage 0: innate rules (in the twin, per event)

- Negative available (`on_hand − allocated < 0`).
- Duplicate lot or serial at receipt; `stock_serial` uniqueness is the database enforcement.
- Scanned GTIN ≠ task GTIN.
- Cold-chain threshold breach and abnormal rate of change.
- Impossible sequences (pick before putaway, move to an unknown location).
- Control event without an approved action.
- Source data gap (classified separately from inventory discrepancy).

Innate alarms are immediate and provisional. Cold-chain rules fire immediately regardless of the watermark. A provisional alarm may open a provisional-basis case (§4.2); it cannot trigger a control action.

### 6.2 Stage 1: hierarchical empirical-Bayes residuals

Contexts, specific to broad: SKU-location → SKU → family × zone → family → zone → global. With about 1.25–1.5 events per SKU per day, per-SKU models would fit noise, so contexts are pooled and shrunk toward their parents rather than switched by a hard sample-count threshold.

For each level, with within-context variance `σ²_within`, between-context variance `τ²`, sample mean `x̄_ctx` and already-shrunk parent estimate `μ̂_parent`:

```text
μ̂_ctx = ( n_ctx/σ²_within · x̄_ctx + 1/τ² · μ̂_parent )
        / ( n_ctx/σ²_within + 1/τ² )

shrinkage = (n_ctx/σ²_within) / (n_ctx/σ²_within + 1/τ²)
```

`τ²` is estimated by method of moments or fixed by validation; the shrinkage weight and effective sample size are recorded in every alarm. For Gamma–Poisson counts use the conjugate update with the parent as prior. Normal–normal is used for log quantities. Do not mix the two in one formula.

Robust score on the log1p scale, with a variance floor in the same units:

```text
r_t     = log(1 + q_t) − μ̂_log(context)
σ_floor = max( 1.4826 · MAD(r),  sqrt(μ̂_q) / (1 + μ̂_q),  ε )
z_t     = r_t / σ_floor
```

`1.4826·MAD` is already a σ-equivalent, so no further `0.6745` factor is applied. `sqrt(μ̂_q)/(1 + μ̂_q)` is the delta-method standard deviation of `log(1+q)` for Poisson counts with mean `μ̂_q`, which keeps zero-MAD sparse cells from producing infinite scores without mixing log and count units.

The mean model is fit on `log1p(q)`. `μ̂_q` used in the variance floor comes from the Gamma–Poisson count model, not from a naive `expm1` of the log mean. If a log-normal back-transform is used, apply the bias correction `expm1(μ̂_log + σ²_log/2)` and say so in the artifact metadata.

Calendar strata are **shift × day-type** (weekday, weekend, holiday) with hour-of-day as a covariate. The product hierarchy and the calendar profile are separate factors: the context is the product hierarchy, while the time profile enters as a multiplicative or offset covariate. A full hour × weekday grid (168 cells) is too thin for 60 days of data. Use a robust EWMA with an ABC-dependent half-life; refit daily at the checkpoint and version every profile. Baseline degradation is a model-health signal, not an inventory alarm.

Other core signals: Poisson/negative-binomial count residuals; dwell-time and scan-gap distributions; learned sequence transitions (receipt → putaway → move → pick → count); zone transitions and graph deviation; missingness (observed/expected ratio, overdue obligations, time since last scan); and state confidence.

### 6.3 Stage 2: detector tournament

Candidates: robust residual z, Poisson/NB residual, Isolation Forest on residualized features (one per event type), robust-covariance (MCD) and LOF, bounded V-detector negative selection (per zone × event type, 4–6 dimensions, deterministic generation, hard repertoire cap), and dwell/sequence-transition models.

Stage 2 runs only on candidate windows or a fixed cadence, with an explicit candidate-generation rate limit, so compute and alert volume stay low and the explainable Stage 1 signal remains primary. Each family is evaluated per archetype group on the calibration split and confirmed on the holdout. Selection multiplicity is pre-registered. Families that do not earn their place are disabled in the default configuration and reported as findings.

V-detectors are expected to be the weakest family; the immune framing does not depend on them winning. V-detectors and clonal selection are **research spikes**, not critical-path dependencies. They are built only after the core gates pass, are disabled by default unless the tournament earns them, and are the first things cut.

### 6.4 Calibration and case probability

- Platt/logistic calibration by default; isotonic only for families with at least 200 positives.
- **Per-family labels need attribution.** A confirmed case labels every detector in it positive, including the ones that were wrong. Calibrate a family on solo-family cases, on audit samples with per-family evidence, or with leave-one-out attribution; never replicate a case label to every contributing family. Report label provenance.
- Default `π_case = max(π_i)`. The `π_i` are calibrated marginals; the max is conservative but is not itself calibrated. Independence assumptions (noisy-OR) are violated by correlated rules. Corroboration across independent detector families raises **severity**, not probability.
- A small L2-regularized logistic meta-model over detector-family scores is evaluated as an ablation and promoted only if it improves holdout calibration and precision with confidence.
- Report reliability diagrams, Brier score and ECE (with bin counts, since ECE is noisy at small N). The calibration gate is Brier no worse than the uncalibrated max baseline; ECE is reported, not gated.
- Labels come from the calibration split or, in production, from human outcomes and random audits. Never from truth.

### 6.5 Explainability

Every detector returns its signal family and artifact hash, the feature window IDs and versions, the feature values and context level used, score, threshold and calibrated probability, the evidence window and event IDs, and a templated human-readable reason. No score reaches triage without an evidence card.

---

## 7. Cases, triage and control

### 7.1 Case identity and lifecycle

```text
case_key = (run_id, gtin, location_key, archetype_family)
```

`location_key` is the finest location known at case creation; a zone-level case uses `zone_id` and records `resolved_location_id` if a precise location is later found. `archetype_family` is the **initial compatible family**; later reclassification updates `primary_archetype` and appends evidence without changing the key. A genuinely different location opens a linked child case, not a mutation. The matcher treats a zone-level key as compatible with episodes anywhere in that zone. `shift_bucket` is a feature, not part of identity, so an issue spanning a shift change stays one case. The key is the same identity the evaluation matcher uses, with zone compatibility.

```mermaid
stateDiagram-v2
  [*] --> OPEN
  OPEN --> TRIAGED: scored and ranked
  TRIAGED --> AWAITING_APPROVAL: L3/L4 selected
  TRIAGED --> ACTIONED: L1/L2
  TRIAGED --> EXPIRED: planning horizon
  AWAITING_APPROVAL --> ACTIONED: approved
  AWAITING_APPROVAL --> CLOSED_REJECTED: approval rejected
  AWAITING_APPROVAL --> EXPIRED: TTL or SLA
  ACTIONED --> CLOSED_CONFIRMED: outcome confirmed
  ACTIONED --> CLOSED_REJECTED: outcome rejected
  OPEN --> SUPERSEDED: correction or provisional basis
  TRIAGED --> SUPERSEDED
  AWAITING_APPROVAL --> SUPERSEDED
  CLOSED_CONFIRMED --> [*]
  CLOSED_REJECTED --> [*]
  EXPIRED --> [*]
  SUPERSEDED --> [*]
```

State machine: `OPEN → TRIAGED → AWAITING_APPROVAL → ACTIONED → CLOSED_CONFIRMED | CLOSED_REJECTED | SUPERSEDED | EXPIRED`.

- While a case is open, triaged, awaiting approval or actioned, new alarms attach as evidence; no new case opens **for the same episode**. A new alarm that is inconsistent with the open episode's time window, lot or archetype opens a linked child case (`parent_case_id`) even while the parent is open.
- A case with `provisional_basis = true` is promoted when canonical state confirms it, or closed `SUPERSEDED` when canonical state contradicts it. Supersession of a provisional basis does not start the cooldown.
- After a confirmed or rejected closure a cooldown applies. A `SUPERSEDED` case does not start a cooldown. Reopening requires evidence of a distinct episode and links `parent_case_id`.
- Recurring shrink is one case with periodic evidence snapshots, not a daily new case.
- Long episodes record `first_seen`, `last_seen` and `episode_count`; evidence is append-only.
- Contradictions link to prior cases.
- `SUPERSEDED` means the case's evidence or basis was replaced; it never reverses a completed action. A correction after a control action opens `reconciliation_required`.
- `EXPIRED` means the approval TTL elapsed before a decision, or the case passed its planning horizon without capacity. It is not a silent close; the reason is recorded and the case re-enters triage as a new linked case if evidence persists.
- Approvals expire after `approval_ttl` (default 24 h, configurable). If the approver is unavailable past `approval_sla`, the case escalates to the next role; there is no auto-approval.

### 7.2 Severity and expected cost

```text
s = β0 + β1·c + β2·ln(1 + V) + β3·p + β4·k + β5·z

E[C_none]  = π · C_miss
E[C_a]     = C_act(a) + (1 − π)·C_false(a) + π·(1 − r_a)·C_miss
benefit(a) = E[C_none] − E[C_a] = π·r_a·C_miss − C_act(a) − (1 − π)·C_false(a)
```

`c` is `π_case`, the calibrated case probability; `π` in the cost equations is the same value. `V` is value at risk, `p` perishability, `k` zone criticality, `z` the robust score and `r_a` the effectiveness of action `a`. If twin `belief_confidence` is used as a feature, add a separate term; do not overload `c`. Coefficients and costs are versioned YAML; money is integer cents. The decision function is pure and table-tested. Choose the action with the highest positive `benefit`; break ties by lower action level, then action ID. Ties within one cent are recorded as near-ties before the tie-break.

Guardrails override the cost calculation: cold-chain cases have a minimum of L3; negative available has a minimum of L2; every control event requires approval.

### 7.3 Capacity-constrained triage

A supervisor works with a finite count budget per shift, so triage plans per shift rather than per case.

Each **triage plan**:

- Takes open cases with `π_case`, `V`, action options, minutes and risk.
- Ranks by `priority = benefit(a) / minutes(a)`.
- Applies controller, supervisor and QA minute budgets and an alert cap; L3/L4 approval time is part of the approver budget, not free.
- Reserves a configurable share of count minutes for random audits (§8.1).
- Applies aging and fairness so old low-severity cases do not starve.
- Enforces hard guardrails regardless of rank.
- Emits selected, deferred and suppressed cases with reasons and an expiry.

Plans are deterministic, versioned and triggered by ticks (§4.5). A plan is immutable once emitted; a late correction or new evidence creates a new **plan revision**, and the UI shows both, along with the ranked queue and the capacity math. Deferred cases re-enter the next plan; suppression has a reason and an expiry, not an indefinite state.

### 7.4 Action ladder

| Level | Action | Stock write? | Approval |
|---|---|---|---|
| L1 | Observe / monitor | No | No |
| L2 | Count one bin or SKU | No (observation only) | No |
| L3 | Quarantine a lot | Yes (lot status) | QA / controller |
| L4 | Freeze a zone and escalate | Yes (zone status) | Manager |

L2 count results are observations, not writes. A variance creates an adjustment proposal, which is a control event and requires approval. The database rejects control events without an approved action.

### 7.5 Control writer saga

```mermaid
sequenceDiagram
  participant TRI as Triage
  participant CW as Control writer
  participant WMS as WMS adapter
  participant AUD as Audit
  TRI->>CW: action.approved (case, parameters hash, policy version, idempotency key, expiry)
  CW->>CW: validate approval is unused and bound
  CW->>CW: persist control.pending (approval reserved)
  CW->>WMS: write command with idempotency key
  WMS-->>CW: acknowledgement
  CW->>AUD: control.applied (approval consumed)
  CW-->>TRI: control.applied
  Note over CW,WMS: Timeout after send → control.unknown → reconcile before retry
```

1. Triage emits `action.approved` with approver role, case ID, action parameters hash, policy version, idempotency key and expiry.
2. The control writer validates that the approval is unused and bound to this exact action, persists `control.pending` with the approval reserved and the idempotency key, then calls the WMS adapter.
3. The WMS acknowledges; the control writer records `control.applied` and an audit event, and records consumption in `approval_use` in the same transaction.
4. On failure, retry with backoff using the same command and approval reservation; after exhaustion record `control.failed` and open a reconciliation task. A new command requires a new approval.
5. If the WMS call times out after the request was sent, record `control.unknown` and reconcile by querying WMS state before any retry. Never double-write.
6. On restart, every `control.pending` command is reconciled before any retry; a reserved approval cannot be used for a different action.
7. A late correction never auto-reverses a completed control action; it opens `reconciliation_required`.

**Approval binding.** An approval is an immutable record bound to `(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)` with `expires_at`. `approval_use` is unique per approval and records `reserved_at`, `consumed_at` and `command_id`; the database constraint requires the hash to match and `approval_use.consumed_at IS NULL`, and only one pending command may reserve an approval. `expires_at` applies until reservation; a reserved approval remains valid for its pending command. The control writer inserts the reservation before the WMS call and records consumption atomically with `control.applied`. Separation of duties applies: the requester cannot approve, and an admin cannot approve a stock write. Approvals record the approver's role and a reference; identity lives in the access-controlled approval audit.

**External idempotency contract.** The WMS adapter must either honor idempotency keys or support a query-before-retry reconciliation. If it supports neither, the writer records `control.unknown` and opens a human reconciliation task; it does not guess.

**Shadow mode** suppresses the WMS call while still validating the approval and recording `control.shadowed` with what would have happened; it does not reserve or consume the approval. **Assisted mode** performs the WMS call and uses `control.pending` / `control.applied`. No mode allows an unapproved write. Assisted mode is enabled only after a shadow period with zero invariant violations, approval SLA met and precision parity with shadow; the go/no-go is documented.

---

## 8. Learning and memory

### 8.1 Labels and selection bias

Outcome taxonomy: `confirmed`, `rejected`, `inconclusive`, `duplicate`, `superseded`. Label sources: `human`, `sim_operator` (counts with noise, not oracle truth) and `sim_truth_eval` (evaluation only; rejected by the learning module).

Case labels exist only for flagged cases, so fitness and calibration never see misses. A **risk-stratified random audit** produces separate audit labels for sampled locations, including locations with no alarm, and corrects the selection bias:

- Strata: value bucket × zone risk × confidence bucket × archetype family.
- Sample from all SKU-locations independent of alarms, using a reserved share of count capacity.
- Record the sampling probability; apply inverse-probability weighting (IPW) to estimate population recall and calibration with confidence intervals.
- Report audit coverage and open-case censoring. Cases still open at the end of a window are censored, not treated as negatives. Audit labels for unflagged locations are not case labels and are never used to inflate case-level precision.

### 8.2 Fitness, clonal selection and memory

```text
F_d = (TP_d + 1) / (TP_d + FP_d + 2)
```

`inconclusive`, `duplicate` and `superseded` outcomes are excluded from TP/FP and reported separately. When several detectors contribute to one case, credit goes to the highest-π contributor; the others are reported. This is a heuristic, not ground truth. Evaluation also reports per-family attribution and leave-one-out attribution, and a cost-weighted fitness alongside the count fitness.

- **Immediate:** outcomes update fitness, signature memory and calibration statistics, so the demo shows a confirmation changing the fitness panel and the next response.
- **Checkpoint (simulated day boundary):** clone, mutate, promote, retire. Candidates use jittered threshold, radius or feature weights with a deterministic seed; they are shadow-evaluated with minimum support, a fitness margin, a false-positive budget and a candidate compute cap. Promotion is a registry pointer change with audit and rollback; retirement follows sustained low precision after minimum evaluations.
- **Signature memory:** `(archetype, family, zone, shift_type, detector_family)` with hit count, last outcome and a response prefill. Recurrence raises severity and prefills the action; it never auto-executes a stock change.

Model artifacts change only at checkpoints, which keeps replay honest. V-detector and clonal work is a research spike, not a prerequisite for the default path.

### 8.3 Frozen vs learning mode

**Frozen mode** is the detection-evaluation mode: models and thresholds do not change during the holdout. **Learning mode** is the demo and learning-evaluation mode. Mixing them would invalidate precision and recall claims. The learning evaluation is described in §9.5. Human decisions are replayed as events in both modes; only model promotion differs.

---

## 9. Simulator and evaluation

### 9.1 Physical world vs observed record

A SimPy simulator maintains physical stock, locations, lots, temperatures, orders and tasks. It also emits the scan stream the WMS would produce. Physical actions happen even when scans are missed, so the record can diverge from reality. The simulator provides simulated time to the `Clock` port and emits events through the normal ingestion path; it never writes engine schemas or emits ticks directly.

This yields three layers: **physical truth** (what is on the shelf), the **observed event stream** (what the WMS and IMMUNE see), and **IMMUNE belief** (the twin's reconstruction with confidence and obligations). A naive WMS record is the observed stream projected without intelligence; it is the baseline's starting point. Truth lives in `sim_truth`, which the engine role cannot read.

```mermaid
flowchart LR
  SIM[Simulator<br/>physical + scan] -->|events| GW[Gateway]
  SIM --> TRUTH[(sim_truth)]
  GW --> TWIN[Twin]
  TWIN --> DET[Detectors]
  DET --> TRI[Triage]
  TRI --> CASES[Cases and actions]
  TRUTH --> MATCH[Truth episodes<br/>and matcher]
  CASES --> MATCH
  MATCH --> METRICS[Precision, recall,<br/>latency, calibration]
```

Demand profiles come from derived M5-style data where licensing allows, with a synthetic fallback as default so no network is needed at runtime.

**Simulator fidelity.** The simulator is the largest external-validity risk. Noise profiles (scan-miss rate, putaway-delay tails, sensor latency, duplicate rate) are calibrated against pilot/WMS data where available, and a fidelity test compares simulated and observed distributions. The report includes a sensitivity analysis to the noise profile. Confidence intervals cover sampling variation inside the simulator, not simulator misspecification; the report says so.

### 9.2 Failure archetypes

| Archetype | Physical change | Scan/record effect | Primary signal |
|---|---|---|---|
| Phantom receipt | None | Receipt scan only; stock appears at dock | Overdue putaway obligation |
| Wrong-location putaway | Product in bin X | Scan says bin Y | SKU-location graph deviation |
| SKU substitution | Wrong GTIN picked | Wrong GTIN scanned | Scanned GTIN ≠ task GTIN |
| Negative available | Allocation exceeds stock | Record goes negative | Innate `on_hand − allocated < 0` |
| Duplicate lot/serial | One physical lot | Duplicate receipt record | `stock_serial` / lot uniqueness |
| Cold-chain excursion | Product compromised | Late or absent sensor reading | Threshold and rate of change |
| Expiry drift | Lot near expiry | Late or wrong expiry data | FEFO age beyond profile |
| Recurring shrink | Physical loss over weeks | No scan | Zone–SKU co-occurrence over time |

Some archetypes need task/order context. The simulator provides it; a pilot adapter maps it if available, otherwise the degraded rule is documented.

### 9.3 Data and splits

Each `(scenario, seed, noise_profile)` is generated once as a Parquet dataset with a manifest; truth episodes and injections are computed once and cached.

| Split | Days | Use |
|---|---|---|
| Self | 1–60 | Injection-free (natural drift only); baseline fitting and V-detector self set; fit robustly |
| Calibration | 61–90 | Injected episodes for thresholds, calibrators, policy costs, detector tournament |
| Detection holdout | 91–120 | Frozen models; never used for fitting, threshold selection or learning |
| Learning holdout | Separate seeds/days | Learning enabled; see §9.5 |

Demo runs are short slices around injected failures; full evaluation uses the splits above. The minimum number of episodes per archetype is pre-registered with the power analysis, not decided after looking at the holdout.

### 9.4 Truth episodes, matching and baseline

At each tick, compute **truth episodes**: contiguous divergences between physical state and record. Types: quantity mismatch beyond tolerance, wrong location, negative available, duplicate serial, cold-chain breach beyond duration, expiry/FEFO violation, and task substitution. Tolerances are configuration and are swept in sensitivity analysis.

- An episode has a start and end, severity and value at risk.
- A case matches an episode on GTIN, compatible location/zone (a zone-level case matches episodes anywhere in its zone), compatible archetype family and a grace window. The window is symmetric: a pre-episode grace window (default 2 h) allows early detection, and a post-episode window (default 24 h) allows late evidence.
- **Primary precision** is case-level: matched cases ÷ all cases. Extra cases on one episode are false positives. Cases still unresolved at the end of the run count as unmatched in the primary denominator; report precision both including and excluding unresolved cases.
- **Recall:** episodes with at least one matching case; unresolved cases do not count as matches.
- **Latency:** first matching case minus episode start.
- Provisional-basis cases are scored on their finalized outcome; cases closed `SUPERSEDED` before finalization are reported separately and are not counted as false positives.
- Report injection-only metrics (the acceptance gate) and all-truth metrics (the honest diagnostic) side by side. Do not hide a gap between them.
- **Control quality:** count yield, action effectiveness, reconciliation rate and false-quarantine cost are reported as secondary metrics.

**Baseline.** An ABC cycle-count policy runs against the same physical world: A monthly, B quarterly, C annual; five minutes per count including travel; a small blind-count error; immediate correction; labour cost from configuration. It is a cost model, not a routing simulation.

### 9.5 Statistical protocol and anti-circularity

Pre-register the protocol before opening the holdout.

**Statistics**
- Primary metric: case-level precision on injected episodes. Secondary: recall, detection latency, calibration, count efficiency, learning gain, control quality.
- Intervals: Wilson for proportions; cluster bootstrap by episode and run.
- Power: for a ±5-point 95% half-width at precision ≈ 0.85, `n ≈ 1.96² · 0.85 · 0.15 / 0.05² ≈ 196` eligible cases pooled is a **lower bound**. The cluster bootstrap by episode/run implies a design effect; pre-register a minimum episode count and report effective sample size. Seeds are not the unit of power.
- Per-archetype results get CIs; pool families for gate decisions; do not over-interpret single-digit counts.
- Control false discovery for secondary metrics, or label them exploratory. Pre-register detector-tournament selection multiplicity.
- Negative controls: random alarms, shuffled labels, detector ablations. The result must beat chance.
- **Equal-budget comparison:** value found versus counts performed for IMMUNE, ABC cycle counting and random, with both systems paying the same audit budget.
- The CIs cover sampling variation inside the simulator, not simulator misspecification. The report says so and includes the fidelity/sensitivity analysis from §9.1.

**Anti-circularity.** The simulator's archetypes resemble the detectors, so in-distribution results can be inflated. Add:
- **Noise-profile shift:** tune on profile A (scan-miss rate, putaway-delay tails, sensor latency) and evaluate on profile B.
- **Held-out archetype variants:** partial phantom receipts, legitimately slow putaways, ambiguous substitutions, sensor outages, quiet nights.
- **Legitimate-pattern set:** slow but valid putaways, bulk moves, planned quarantines and maintenance freezes. These must not alarm.
- Report in-distribution and shifted performance separately. A catastrophic drop is a finding, not something to hide.

**Learning evaluation.** A separate learning holdout (distinct seeds or days) replays with labels delivered after a realistic delay (15 minutes to 24 hours), with noise and missing labels, from flagged cases and random audits only. Compare learning-on, learning-off (frozen) and a strong baseline. Metrics: precision and recall over time, calibration, fitness calibration, promotion and retirement outcomes, detection-latency trend, and regret versus frozen. Open cases are censored, not labelled negative. Pre-register the success margin. No truth leakage.

### 9.6 Ablations

Innate only → + Stage 1 residuals → + Isolation Forest → + MCD/LOF → + V-detectors → + meta-calibrator → + memory and clonal selection → + capacity-constrained triage; learning on versus off. Each increment must earn its place against the holdout CI and its complexity cost. V-detector and clonal increments are optional spikes; a negative result is published.

### 9.7 Robustness, stress and chaos

- 40% missing scans; duplicate events and deliveries.
- Out-of-order events within and beyond the watermark; late corrections.
- Source outage and recovery; quiet nights; delayed sensor batch.
- 50–100× load: backlog replay and dock-receipt burst.
- Process kills, database restarts and network faults in the demo stack, including a kill between snapshot and cursor update and a lost `LISTEN/NOTIFY`.
- WMS write succeeds but the acknowledgement is lost (`control.unknown`).
- End-of-run rebuild equality: incremental state equals full replay.
- Two identical replays produce the same canonical action-log hash.
- Archive restore and replay from the retained archive; DLQ replay; projection rebuild.

### 9.8 Reproducibility

The run manifest records scenario, seed, noise profile, noise-profile calibration version, configuration hash, container digests, dependency lock hash, model artifact hashes, event/feature schema versions, feature window versions, source sequences and code version. The canonical action log excludes wall-clock fields and includes human decisions as recorded events. The verification command compares hashes, not eyeballs. Reports are written as JSON and Markdown; the UI reads `run_metrics` from the same source. Replay reads archived events when the live retention window has expired.

---

## 10. Performance

- **Live path.** About 0.13 events/s peak. Innate rules and feature extraction run in-process with the twin. Hot state is in memory; each batch commits its state delta and cursor, and periodic per-aggregate snapshots accelerate rebuild. PostgreSQL writes are batched; `LISTEN/NOTIFY` wakes the worker, backed by a safety poll (no lost notification stalls). Restart loads the latest snapshot and replays to the committed cursor. Target processing latency p95 < 2 s. Stress at 50–100× load to prove headroom, not just compliance. Backpressure: the gateway returns 429/503 with retry metadata; poison messages go to a dead-letter table.
- **Evaluation path (the real cost).** About 720k inventory events plus ~173k ticks per run, times ablations times seeds, is tens of millions of events. A per-event database transaction would take many hours. Use the in-memory adapter, Parquet datasets, Polars/NumPy batched scoring, a process pool across seeds, scenarios and ablations, batch persistence of alarms, cases and metrics only, and DuckDB for reports. At 1 ms/event the full run is ~15 minutes; the target is one full run in under 10 minutes, i.e. about 0.67 ms/event including ticks. Measure and report.
- **Indexing and isolation.** Every index leads with `run_id`; partial indexes on open obligations by deadline and open cases by priority; unique `(run_id, source_id, source_seq)`, `(run_id, serial)` and `(run_id, approval_id)`; an index on feature windows by entity and time; no cross-run query without `run_id`; evaluation and demo data live in separate schema sets.
- **Recovery objectives.** Demo: zero lost acknowledged events (sources retry, idempotency protects), RTO 15 minutes. Pilot: RPO 15 minutes with managed PostgreSQL PITR, RTO 1 hour; restore tested quarterly.

---

## 11. Security, privacy and operations

### 11.1 Guardrails as enforceable invariants

| Promise | Enforcement | Verification |
|---|---|---|
| Zero unapproved stock writes | Control events require a bound, single-use `approval_id`; database constraint checks hash, target and `approval_use.consumed_at`; only the control writer holds WMS credentials | Integration test attempts an unapproved insert and an approval reuse; audit query |
| 100% of alarms carry evidence | `evidence_json NOT NULL`; immutable evidence card factory requires evidence | Schema test and UI smoke test |
| p95 processing latency < 2 s | Batched writes, push wake-up plus poll, measured `live_updated_at − ingested_at` | Performance test and `run_metrics` |
| No worker-level metrics | Strict event schema; no operator or device fields; pseudonymous task IDs; aggregate views; approver identity is the documented exception in a separate audit | Forbidden-key and free-text test, review |
| Deterministic replay | Source sequences, event time, canonical JSON, quantized decisions, human decisions as events, canonical hash | Two-run CI check |
| 90-day raw-event retention | Archive before delete; replayable window documented | Archive restore test and runbook |
| Audit integrity | Append-only audit log with mandatory hash chain; pilot anchors the head hash externally | Chain-verification test |
| Recoverable state | State delta and cursor committed per batch; snapshot offset is consistent; restart replays from snapshot to cursor | Kill/restart test |

A KPI win that violates a guardrail is a failure. The architecture should make that hard to fake.

### 11.2 Access control and privacy

- RBAC roles and least privilege:

| Role | Read | Count / triage | Approve L3 | Approve L4 | Admin |
|---|---|---|---|---|---|
| viewer | yes | no | no | no | no |
| supervisor | yes | assign L1/L2 | no | no | no |
| controller | yes | L2 | yes | no | no |
| QA | yes | no | yes | no | no |
| manager | yes | no | yes | yes | no |
| admin | yes | no | no | no | users/config only |

- Separation of duties: the requester cannot approve; admin cannot approve stock writes; L3 requires QA or controller approval; L4 requires manager approval.
- Approvals expire after `approval_ttl` (default 24 h); escalation follows `approval_sla`; there is no auto-approval.
- **Approver identity is the only personal data deliberately retained in the audit path.** It is stored in a separate access-controlled approval audit table, retained under the audit policy, and not joined to inventory events. Case and evidence records carry the role and an approval reference only. The “no PII” gate means no operator/device identifiers and no worker-level metrics; this exception is explicit, and business identifiers that can be joined to people are hashed as described next.
- `task_id`, `order_id` and `line_id` are HMACed at ingestion with a per-run secret when they can be joined to people; task references are hashed with the same secret. `source_ref` is an HMAC, not a reversible source row.
- Free text is forbidden everywhere, including case notes and evidence annotations; notes use enumerated reason codes and structured fields. A PII scanner test rejects forbidden keys and free-text payloads.
- Retention: 90 days for raw events by default (configurable); raw events are archived to Parquet/object storage before deletion; audit records and decision archives are retained longer. The replayable window is the archive window, not 90 days.
- Secrets live in an external secret manager in pilot; never in images or logs.
- Threat model: local demo versus pilot; pilot adds TLS, network segmentation, secrets management, backups and PITR.

### 11.3 Observability

Structured JSON logs carrying `run_id`, `source_id`, `case_id` and `event_id` (no PII); metrics for ingest rate, consumer lag, processing p95, finalization lag, per-source watermark age, correction rate and replay length, snapshot age, notification-poll fallback count, open cases, queue depth, approval SLA and expiry, DLQ depth, audit-chain verification, schema-version distribution, feature-window rebuilds, audit coverage and model drift; OpenTelemetry traces across ingest → twin → triage → control; alerts on consumer lag, watermark lag, correction spikes, source outage, loss of notifications, snapshot lag, approval SLA breach, any unapproved-write attempt, any evidence-card gap and any audit-chain break.

### 11.4 Failure modes

| Failure | Behavior |
|---|---|
| Gateway down | Sources retry; idempotency prevents duplicates on recovery |
| Core app down | Events queue at the source or gateway; on restart the worker loads the latest snapshot and replays from its offset; idempotent effects make reprocessing safe |
| Worker killed between snapshot and cursor | Snapshot offset is behind the committed cursor; restart loads the snapshot and replays to the cursor; effects are idempotent |
| `LISTEN/NOTIFY` lost | Safety poll picks up the backlog within its interval; no data loss |
| Adaptive scoring unavailable | Detection continues with innate rules and the last active artifacts; alarms delayed, no data loss |
| Triage unavailable | Alarms persist; no tasks or approvals; control writer idle |
| Control writer down | Approvals queue; no WMS writes; retries are idempotent |
| Control writer restarts with `control.pending` | Reconcile each pending command against WMS before retry; the approval stays reserved; never double-write |
| WMS write succeeds but acknowledgement is lost | `control.unknown`; reconcile by querying WMS before retry; never double-write |
| Learning unavailable | Detection continues with the frozen registry; no promotions |
| Query / UI down | Core loop unaffected |
| PostgreSQL failover | Restart and idempotent replay from the snapshot/cursor; PITR for the pilot |
| Late correction after a control action | Reconciliation task; never auto-reverse |
| Approval expired or approver absent | Case `EXPIRED` or escalated; no auto-approval |
| Schema version mismatch | Gateway rejects with 422; replay uses the registered upcaster |
| Archive unavailable | Replay is limited to the live window; alert and runbook |

**Recovery objectives.** Demo: RPO 0 for acknowledged events (sources retry; idempotency protects), RTO 15 minutes. Pilot: RPO 15 minutes with managed PostgreSQL PITR, RTO 1 hour; backup/restore tested quarterly. Dead-letter replay and projection rebuild are runbook procedures, not ad hoc SQL.

### 11.5 Deployment and CI

Docker Compose for the demo (localhost binding, seeded runs, one command). CI runs contract tests, schema compatibility (N-1), OpenAPI validation, UI and WMS fault tests, pilot auth/secret tests, demo/runbook integration, unit and property tests, golden replay, approval-binding and reuse tests, recovery kill test, archive restore test, Compose smoke, and a statistical smoke test on a small dataset. Migrations are per module (Alembic, expand/contract). Dependencies are pinned with a lock file; the reference container is the reproducibility boundary. The runbook drills are exercised, not just written.

### 11.6 Phase 8 product and pilot surface

- **Console.** A React 19 SPA served by a Python BFF. The SPA renders the queue, case,
  evidence, plan/capacity, learning/fitness, audit and demo scenarios; the BFF proxies an
  explicit allowlist of Query/demo calls with a server-side role or bearer token. The browser
  never holds the API token, an approver identity or a database connection, and the console
  never approves a stock-changing decision. The frontend build is a Docker stage; the runtime
  image contains only static assets and Python. See ADR-0031 (read-only contract) and
  ADR-0038 (runtime).
- **Query API.** Cursor pagination on every collection, RFC 7807 everywhere, named schemas,
  examples and an executable OpenAPI/UI conformance check. Query v1 remains additive.
- **Demo.** A seed job writes deterministic 7-day datasets; a player replays them through the
  gateway; a demo-only control API starts/pauses/resumes/resets with admin RBAC, idempotency
  and audit. Reset starts a new run and never deletes. See ADR-0036.
- **WMS.** HTTP read and write adapters with credentials, external idempotency and
  query-before-retry; a fake WMS covers success, timeout, lost acknowledgement, duplicate,
  5xx, 409, 401 and malformed responses. Real-WMS assisted writes remain NO-GO. See
  ADR-0032/0037.
- **Pilot security.** Generic OIDC RS256/ES256, RBAC claim mapping, TLS termination at the
  proxy, env/file secrets with fail-closed startup and an append-only audit anchor ledger. See
  ADR-0033/0034.
- **Operations.** A maintenance scheduler with dry-run-default archive-before-delete, a local
  backup/restore drill, managed PITR guidance, DLQ replay, projection rebuild and a
  maintenance-window pointer swap with hash equality and rollback. See ADR-0034/0035.
- **Observability.** Prometheus rules and a Grafana dashboard in the pilot/ops profiles; CI
  validates that every alert expression names a defined metric.
- **Gate.** `make verify-phase8` covers lint, format, mypy, imports, unit/property/contract/
  golden/API/UI/WMS/pilot/demo/Phase 8/DB tests, security, migrations, OpenAPI, runbook drills,
  the demo evaluation and replay equality. Docker, managed PITR and real-site WMS evidence are
  recorded `pass` or `not_run` separately.

---

## 12. Delivery plan

Phases are dependency-ordered. There is no hard delivery deadline, so the phases are the schedule and each phase's exit criteria are what gate progress. The cut order at the end of this section is a priority guide if scope must shrink.

| Phase | Build | Exit criteria |
|---|---|---|
| **0 — Foundation** | Repo, ADRs, event contract, ports, determinism harness, CI, Compose skeleton, **approval schema and zero-unapproved-write database constraint**, OpenAPI skeleton | Golden-hash harness runs; contract tests green; unapproved insert and approval reuse fail |
| **1 — Vertical slice (in-process)** | Simulator physical and scan layers → ingest → twin → one innate rule (phantom receipt → overdue obligation) → case → stub control writer → minimal UI | One scenario end to end; replay hash stable; clock adapter and snapshot/cursor work |
| **2 — Twin and time** | Two clocks, per-source watermarks, ticks, obligations, source health, snapshots, corrections, allocate/deallocate, feature windows | p95 < 2 s; late corrections converge; outage classified correctly; rebuild equality; kill between snapshot and cursor recovers |
| **3 — Evaluation spine** | Truth episodes, matcher, ABC baseline, Parquet datasets, in-memory adapter, metrics skeleton, **simulator fidelity calibration** | Injection-only and all-truth metrics on slice scenarios; PostgreSQL equivalence test passes; noise-profile calibration documented |
| **4 — Detection** | Empirical Bayes, robust score, detector zoo, tournament, calibration; V-detector spike optional | Calibration reported; V-detector decision documented; every alarm has evidence; per-family label attribution works |
| **5 — Triage and control** | Case lifecycle, suppression, capacity planner, approvals, control writer, audit, **shadow mode** | Zero unapproved writes; long-episode test yields one case; equal-budget curve produced; approval binding/single-use/reuse tests pass; assisted-mode go/no-go documented |
| **6 — Learning** | Fitness, memory, registry, random audits, learning holdout | Learning-on vs off report; IPW recall estimate; rollback works; open-case censoring reported |
| **7 — Evaluation at scale** | Seeds, power analysis, distribution shift, stress and chaos, reports | Pre-registered protocol; gates evaluated with CIs; manifest generated; archive restore and DLQ replay pass |
| **8 — Product and pilot readiness** | Operator console, Query v1 finalization, deterministic scenario player and turnkey demo, real-WMS adapters, OIDC/TLS/secrets, retention/backup/anchor/swap, dashboards, runbook and pilot package | `docker compose up` plays all scenarios offline; audit replay and anchor verify work; runbook drills pass or are `not_run`; real-WMS writes remain NO-GO; Phase 7 findings published unchanged |

**Safety from day one.** The zero-unapproved-write constraint, approval binding and a stub control writer land in Phases 0–1, not Phase 5. The full saga, shadow mode and assisted-mode criteria land in Phase 5. Retrofitting an invariant is how invariants fail.

**Roles, not headcount.** Platform and twin; detection and ML; triage and control; evaluation and statistics; product and operations. A small team combines roles; do not add services to compensate for missing people.

**Integration cadence.** Daily merge to trunk; feature flags around research components; contract-first schemas. Freeze the event schema once Phase 2 begins; later changes require a version bump and an upcaster, with N-1 compatibility. Freeze policy defaults before the calibration split is opened and tune only on calibration data.

**Research spikes.** V-detectors and clonal selection are spikes outside the critical path; build them only after the core gates pass. They are the first things cut.

**Cut order if scope must shrink:** optional challenger models → V-detector and clonal spikes → third scenario → UI polish → broker and cluster-deployment work. **Never cut:** determinism, audit, the zero-unapproved-write test, recovery/archive, the evaluation harness.

### Definition of done

- All acceptance gates (§13) evaluated with reported confidence intervals.
- `docker compose up` runs the scenarios from a clean checkout.
- `make eval` produces the full statistical report; `make verify-replay` produces identical action-log and evidence hashes.
- Long-episode, source-outage, late-correction, duplicate, kill/restart, notification-loss, WMS-ack-loss and 50–100× stress tests pass.
- Zero unapproved writes; 100% evidence cards; no operator/device identifiers or worker-level metrics; approver-identity exception documented.
- Archive restore, DLQ replay and projection rebuild are exercised.
- The learning-on/off report is published, including negative results.
- Architecture, event contract, evaluation protocol, ADRs and runbook are complete.

---

## 13. Acceptance gates

| Gate | Hard pass criterion | Also reported |
|---|---|---|
| Case-level precision | ≥ 0.80 point estimate on the injected holdout, pooled across seeds | 95% CI; stretch target: lower bound ≥ 0.80 |
| Recall | Target fixed **before** the detection holdout opens, informed by the calibration-split baseline | CI; per archetype |
| Detection latency | Median < 24 simulated hours | p90 |
| Count efficiency | Pre-registered margin, default ≥ 10% more value at equal count budget with 95% CI lower bound > 0 | Percent saving with CI |
| Calibration | Brier score no worse than the uncalibrated max-score baseline on the holdout | ECE with bin counts; reliability diagram |
| Safety | Zero unapproved stock writes; 100% evidence cards; no operator/device identifiers or worker-level metrics (approver identity is the documented exception) | n/a |
| Determinism | Identical canonical action-log and evidence hashes across replays; human decisions replayed as events; in-memory and PostgreSQL adapters agree | n/a |
| Robustness | 40% missing scans, duplicates, late and out-of-order events, source outage, 50–100× load, kill between snapshot and cursor, notification loss, WMS ack loss: no crash or data loss | n/a |
| Recovery | RPO/RTO met; restore and replay from archive work | n/a |
| Learning | Learning-on improves the pre-registered metric without raising false alarms; a negative result is published as a finding, not counted as a pass | Learning curves |
| Distribution shift | Pre-registered maximum degradation, default ≤ 10 points precision and ≤ 15 points recall on shifted profiles | In-distribution vs shifted |
| Control quality (reporting) | Reported in the evaluation; not gated | Count yield, action effectiveness, reconciliation rate, false-quarantine cost |
| Reproducibility | Manifest with seeds, configuration hash, container digests, lock hash, artifact hashes, schema/feature versions and noise-profile calibration | n/a |

The numeric defaults above are starting points; the exact targets are pre-registered before the holdout is opened. Recall and count-efficiency targets become hard gates only after their effect sizes have been measured on the calibration split. Stretch targets stricter than the hard criteria are reported, not gated, so the project cannot fail its own bar before the first measurement. A negative learning result is a finding, not a gate pass.

---

## 14. Risks

| Risk | Mitigation |
|---|---|
| Scope creep (no deadline to force discipline) | Vertical slice first; phase exit criteria gate progress; explicit cut order; non-goals enforced; V-detector/clonal work is a spike |
| Determinism across components | In-process reference pipeline; barrier ticks; hash scope limited to finalized decisions; human decisions as events; adapter equivalence test |
| Crash recovery loses state | State delta and cursor commit per batch; snapshot offset is consistent; restart replays from snapshot to cursor; kill test |
| Approval reuse or over-broad approval | Bound, single-use, expiring approvals; database hash/target constraint; separation of duties; reuse test |
| Simulator circularity and fidelity | Distribution shift, held-out variants, legitimate-pattern set, negative controls, injection-free self set, pilot noise-profile calibration, fidelity test |
| Statistical power | Pre-registered protocol; power analysis with design effect; minimum episode count; generate enough episodes |
| Case suppression hides a new episode | Cooldown and reopen rules; parent links; child case on distinct episode; long-episode tests |
| Case identity drifts as archetype/location changes | Stable key; `primary_archetype`; `resolved_location_id`; linked child cases; matcher compatibility |
| Capacity planner starves low-severity cases | Aging, fairness, guardrails, deferred queue with expiry |
| Random audits consume labour | Configurable budget; stratified design; value report |
| V-detectors underperform | Tournament; disabled by default; published result; spike only |
| Cost model not credible | Versioned assumptions; sensitivity analysis; labelled as modelled |
| Late or out-of-order events corrupt state | Watermark, snapshot-based correction, supersession, bounded replay, end-of-run equality test |
| Source corrections are silently dropped | `supersedes_event_id`; new sequence for corrected re-export; 422 on changed row with same sequence |
| WMS export lacks task references or stable sequence keys | Degraded modes documented and measured; adapter contract |
| WMS does not support idempotency | Query-before-retry; `control.unknown`; human reconciliation |
| Privacy via logical source IDs | Source IDs are feeds, not people; task/order HMAC; PII scanner; salted health hashing only if needed |
| Approver identity contradicts “no PII” | Documented exception; separate access-controlled audit; role-only in case/evidence |
| Cold-chain sensor cadence and latency | Event-time processing; immediate innate threshold; rate of change; sensor-heartbeat obligations |
| Notification loss | Safety poll; lag metric; alert |
| Retention deletes replayable history | Archive before delete; replayable window; restore test |
| Schema evolution breaks replay | Per-type versions; N-1 compatibility; upcasters; compatibility test |
| Determinism drift across environments | Pinned dependencies, single-thread BLAS, quantized scores, reference container |
| Streamlit limits the triage UI | API-first design; the UI can be replaced without engine changes |
| “No open decisions” hides unresolved choices | New decisions recorded in §15 with ADR links; review at each phase gate |

---

## 15. Decisions

The decisions below are resolved. “No open decisions” means no undecided architecture choices, not that new evidence cannot change them; new decisions are added here, and decisions that need more context get an ADR.

| # | Decision | Choice | Rationale | Revisit if |
|---|---|---|---|---|
| D1 | Delivery deadline | **No hard deadline.** The phases in §12 are the schedule; the cut order is a priority guide | Exit criteria, not dates, gate progress | A deadline is introduced; then time-box the phases and apply the cut order from the start |
| D2 | Pilot deployment | **Docker Compose is the deliverable.** Document a Kubernetes/Helm path; write a chart only if time remains | Nothing at this load needs autoscaling | A pilot site mandates Kubernetes |
| D3 | Event backbone | **PostgreSQL behind the `EventSource` port** for demo and evaluation; broker later | Meets latency and replay needs with fewer failure modes; adoption triggers in §3.4 | Load above ~50 events/s, multi-tenancy, or several independent replay consumers |
| D4 | Number of seeds | **Start at 10; power analysis decides** | CI width is driven by pooled episodes (about 200 cases for ±5 points), not seed count; in-memory runs are cheap to add | Pooled episodes fall short of the power target |
| D5 | Audit budget | **10% of count minutes, stratified; sweep 0/5/10/20%** | The sweep reports recall-CI width versus count cost, which is itself a result | Audit labour cost dominates the savings |
| D6 | Deep sequence challenger | **Out of scope;** listed as future work | Small data, weak explainability, added tournament cost | The tournament shows a gap explainable models cannot close |
| D7 | WMS task references | **Support both modes:** demo "with", report "degraded" as a simulator variant; ask the pilot site early | Degraded substitution detection must be measured, not assumed | The pilot export confirms task references |
| D8 | Identity provider and retention | **Static RBAC roles for the demo;** OIDC for pilot only; 90-day raw-event retention, configurable, with archive | 90 days is already a stated guardrail; no worker PII in events either way | A pilot security policy differs |
| D9 | LLM evidence summarizer | **Not in the decision path.** Optional offline summarization with citations may be evaluated separately later | Keeps the "no LLM in the decision path" promise unambiguous | A later offline summarizer is evaluated separately |
| D10 | M5 demand data | **Synthetic fallback is the default;** a derived small profile is used only if licensing allows | No network at runtime; avoids licensing risk | License confirmed |
| D11 | Reproducibility scope | **Bit-identical inside the reference container;** documented tolerance across CPUs | Cross-CPU floating-point identity is not guaranteed | A reviewer or pilot demands cross-machine identity |
| D12 | Demo behavior | **`docker compose up` seeds 7-day demo slices;** the full 120-day evaluation runs as `make eval` | A 120-day run at startup is slow and fragile | n/a |
| D13 | Evaluation population | **Gate on injected episodes;** report all-truth as a diagnostic | Honest gap reporting without moving the stated goalposts | Reviewers prefer all-truth as primary |
| D14 | Tick ownership | **The clock module owns tick emission;** the `Clock` adapter supplies time (system, simulator-backed or log-backed) | One owner; deterministic sequence; no simulator/core conflict | A source must drive ticks externally |
| D15 | Human decisions in replay | **Recorded as events in canonical order and injected at the same position** | Outcome timing affects plans; otherwise hashes drift | An interactive replay mode is required |
| D16 | Provisional cases | **`provisional_basis` flag; promotion or `SUPERSEDED`; no cooldown on supersession** | Immediate innate response without poisoning case identity | Provisional volume harms precision |
| D17 | Corrections | **`supersedes_event_id`; corrected re-export mints a new sequence; changed row with the same sequence is 422** | Re-exports must not silently drop corrections | A source cannot mint new sequences |
| D18 | Crash recovery | **State delta and cursor commit per batch; a snapshot's `last_event_offset` is never ahead of the cursor; restart replays from snapshot to cursor** | Accepted events survive a crash; state is reconstructable | A transaction-per-event design is adopted |
| D19 | Retention vs replay | **Archive raw events before deletion; replay window is the archive** | “Event log is the source of truth” must survive retention | Archive cost is prohibitive |
| D20 | Approver identity | **Separate access-controlled approval audit; role and reference in case/evidence** | Accountability without putting personal data in inventory events | Policy forbids storing approver identity |
| D21 | Schema evolution | **Per-type versions; N-1 compatibility; upcasters for replay; CI compatibility test** | Rolling upgrades and replay both need a contract | A breaking change cannot be upcast |
| D22 | Audit integrity | **Mandatory hash chain; pilot anchors the head hash externally** | “Every decision defensible” needs tamper evidence | A managed audit service provides equivalent guarantees |
| D23 | Case identity | **Stable key with initial compatible family; `primary_archetype`; `resolved_location_id`; linked child cases** | Case-level precision depends on stable identity | Zone-level cases prove too coarse |
| D24 | Simulator fidelity | **Calibrate noise profiles against pilot/WMS data; publish a fidelity test and sensitivity** | CIs do not cover simulator misspecification | No pilot data is available; report the limitation |
| D25 | API contracts | **Versioned OpenAPI for gateway and Query; cursor pagination; RFC 7807 errors** | The UI must integrate against a contract, not the database | A different API style is mandated |
| D26 | Gate defaults | **Pre-register exact thresholds before the holdout; the defaults in §13 are starting points** | Avoids post-hoc goalpost movement | A gate proves unmeasurable |
| D27 | Console scope | **Read-only API-driven React console served by a Python BFF; no decision form** | No approver identity or API token in the browser, no CSRF/auth bypass; the Phase 5 safety chain is unchanged | A post-pilot decision form is designed with the same approval binding |
| D28 | WMS adapter | **HTTP read/write adapters with external idempotency and query-before-retry; fake-WMS evidence; real-site NO-GO** | The control path is verified without a real site and real writes stay disabled | A real-site shadow period and a superseding ADR |
| D29 | Pilot identity and transport | **Generic OIDC, RBAC claim mapping, TLS at the proxy, env/file secrets, fail-closed startup** | No vendor client; the app stays localhost-only and the demo stays explicit | A site mandates an identity/mesh architecture |
| D30 | Audit anchor | **Append-only `audit.anchor` ledger plus file/stdout/webhook sink; mismatch is an incident** | Tamper evidence without a blockchain or managed audit service | A managed immutable audit service is adopted |
| D31 | Projection swap | **Maintenance-window hash-checked pointer swap with rollback; no zero-downtime claim** | Safe recovery without pretending to be a cluster | A blue/green data design is separately approved |
| D32 | Demo player | **JSON state file, deterministic replay through the gateway, demo-only admin API; reset starts a new run and never deletes** | A reviewer can run one command offline; no destructive reset | A different demo runtime is mandated |
| D33 | Assisted-mode final decision | **GO fake-WMS test; NO-GO real WMS; full lot-expiry ledger deferred** | No real-site evidence; truth-contract change is a separate increment | Real-site evidence and a signed superseding ADR |

---

## 16. Glossary

| Term | Meaning |
|---|---|
| **Aggregate** | A consistency boundary with one writer and a monotonically increasing `aggregate_version`. |
| **Alarm** | A detector's claim that something may be wrong; provisional or finalized. |
| **Archetype** | A failure family in the simulator and evaluation (phantom receipt, substitution, cold chain, etc.). |
| **Belief** | The twin's reconstruction of stock, lots, locations and confidence. |
| **Canonical state** | Event-time, finalized state after the watermark. |
| **Case** | The decision context a human acts on; identified by a stable `case_key`. |
| **Episode** | A contiguous divergence between physical truth and the observed record. |
| **Evidence card** | The immutable, versioned record explaining an alarm or case. |
| **Feature window** | A versioned aggregate over an entity and time range, identified by `(run_id, entity_key, window_type, window_start, window_end, feature_version)`. |
| **Obligation** | An expected event with a deadline, source and status. |
| **Plan** | A capacity-constrained triage output; immutable, versioned and revisioned. |
| **Provisional** | Live, pre-watermark state or an alarm/case based on it. |
| **Run** | An isolated event log and dataset, keyed by `run_id`. |
| **Snapshot** | Aggregate state at a recorded `last_event_offset`. |
| **Source watermark** | Per-source completeness time: max event time minus allowed lateness. |
| **Tick** | A deterministic clock event emitted by the clock module and recorded in the log. |
| **Watermark** | The minimum source watermark over healthy sources; sources idle beyond `max_idle` are excluded. |
| **L1–L4** | The action ladder: observe, count, quarantine, freeze/escalate. |
| **Shadow / assisted** | Control modes: record what would have happened / actually write approved commands. |
| **IPW** | Inverse-probability weighting used to correct audit sampling. |
| **ECE** | Expected calibration error; reported with bin counts. |
| **JCS** | RFC 8785 JSON Canonicalization Scheme, used for hashing. |
