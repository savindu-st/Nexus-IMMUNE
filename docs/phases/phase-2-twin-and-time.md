# Phase 2 — Twin and Time: Implementation Plan

**Version 1.0** · **2026-12-01**

| Field | Value |
|---|---|
| Status | Implemented — see `docs/phases/phase-2-report.md`; PostgreSQL/Compose verification pending |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1 |
| Phase | 2 — Twin and time |
| Entry state | Phase 1 complete at `9f24d47`; `make verify-phase1` passed |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 2 of the delivery plan into executable work. `docs/architecture.md`
> remains normative for behaviour and `contracts/` for syntax. If this plan conflicts with
> either, the architecture and contracts win.
>
> Phase 2 is the **event-contract freeze point**. Freeze the schema before changing twin
> behaviour; after that, any schema change needs a version bump and an upcaster.

## 1. Objective

Make canonical state correct and recoverable when the input is late, out of order, duplicated
or missing. Phase 1 proved one path with a single ordered writer and a snapshot-backed cache.
Phase 2 turns that slice into an event-time twin:

- live speculative state and canonical event-time state;
- per-source watermarks, deterministic ticks and source health;
- normalized twin tables for stock, serials, allocations, lots, locations, confidence,
  graph edges, obligations and feature windows;
- full obligation matching, partial closes, cancellation and overdue handling;
- late-event and correction replay with a bounded, deterministic diff;
- snapshots, cursor recovery, `LISTEN/NOTIFY` plus a safety poll and a dead-letter path;
- provisional-to-final promotion and supersession;
- finalized-only action-log hashing with in-memory/PostgreSQL equivalence.

Phase 2 is successful when a scenario with disorder, lateness and a source outage converges
to the same canonical state as an ordered replay, survives a kill between snapshot and cursor,
and meets the p95 processing-latency target.

## 2. Entry conditions and Phase 1 carry-over

Phase 2 starts from the Phase 1 implementation, not from a blank slate. The following
carry-over rules are part of the phase:

| Phase 1 state | Phase 2 treatment |
|---|---|
| `TwinProjection` is a pure ordered fold over arrival order | Split into a live fold and a canonical event-time fold. Keep the aggregate rules shared so they cannot drift. |
| The twin is stored as one `twin_state` snapshot keyed by run | Normalized twin tables become authoritative. Snapshots remain the recovery and correction checkpoint. |
| State hash is the Phase 1 canonical dict | Introduce `state_hash_version = "twin.v2"`. Phase 1 hashes are labelled v1 and are not claimed to equal v2. |
| The action-log hash uses the fixed-arrival scope and includes provisional records | Default to the finalized-only scope. Keep the fixed-arrival scope as an explicit test/replay option. |
| The simulator emits `clock.tick` events | The clock module owns tick emission. The simulator supplies time through the `Clock` port and emits no ticks. |
| The case stays `OPEN` and `provisional_basis` is never cleared | Implement promotion and `SUPERSEDED`; keep cooldown and case lifecycle beyond that for Phase 5. |
| Evidence cards carry `state_revision`, `aggregate_version`, `state_hash` | Add `state_basis`, `state_hash_version` and feature-window references. Evidence remains immutable. |
| `source_health` is a per-source last-seen record inside twin state | Move it to `twin.source_registry`, `twin.source_health` and `twin.source_gap`; exclude dead sources from the watermark. |
| Shadow control records no approval and no WMS call | Unchanged. Phase 2 adds no control path and no stock write. |

**Golden-hash policy.** A deliberate Phase 2 change to the canonical state or action-log scope
must regenerate the affected golden fixtures in the same commit, with the diff reviewed and
recorded in the phase report and ADR-0011. Never relax a hash test to make a change pass.
Phase 1's historical hash stays in `docs/phases/phase-1-report.md`.

## 3. Scope

### 3.1 In scope

- Freeze the v1 event contract and record a freeze manifest.
- Two clocks: live speculative state and canonical event-time state, with system,
  simulator-backed and log-backed clock adapters.
- Tick ownership, deterministic tick index, per-source watermarks and the global watermark.
- `source_registry`, `source_health`, `DATA_GAP` classification, gap records and alarm
  suppression for dead sources.
- Normalized twin tables for every aggregate in architecture §5.3.
- Full quantity semantics from architecture §5.2 for observation and control event types.
- `available = on_hand − allocated` and as-of available reconstruction.
- Obligation matching for putaway, inspection/putaway, count decision and QA hold, including
  partial closes, cancellation and overdue handling.
- Late-event, out-of-order and `supersedes_event_id` corrections, bounded replay, state diff
  and `twin.correction`.
- Provisional-basis promotion and supersession; no cooldown on supersession.
- Per-aggregate snapshots with a consistent canonical checkpoint and event offset.
- Transactional state delta and cursor commits; restart from snapshot to cursor.
- `LISTEN/NOTIFY` plus a safety poll and a dead-letter table.
- Versioned feature windows and evidence references to window IDs and versions.
- Query API additions for watermarks, source health, corrections and state basis; minimal UI
  markers.
- Metrics for finalization lag, watermark age, correction rate, replay length, snapshot age,
  notification fallback and open gaps.
- ADRs, contract/determinism documentation and a Phase 2 verification report.

### 3.2 Out of scope

- Adaptive detection, features for detectors beyond the minimal window set, calibration,
  detector tournaments and evidence-card factories for detectors (Phase 4).
- Truth store, truth episodes, matcher, ABC baseline, Parquet datasets and evaluation metrics
  (Phase 3).
- Full case lifecycle, cooldown, reopening, capacity planning, triage plans, approvals and the
  control-writer saga (Phase 5). Phase 2 only implements promotion, supersession and the
  correction hooks that Phase 5 will consume.
- Real WMS writes and WMS credentials. The control writer remains shadow-only.
- Learning, fitness, signature memory, registry checkpoints and random audits (Phase 6).
- Archive-backed rebuild beyond `max_correction_replay`, DLQ replay procedures, 50–100× stress
  and archive restore drills (Phase 7). Phase 2 records the bound and the required rebuild;
  it does not silently replay unbounded history.
- Full Streamlit product UI, OIDC, TLS, secret manager, backup/PITR and pilot packaging
  (Phase 8). Compose still runs the Phase 0 worker/simulator stubs; wiring the event-time
  worker into the Compose scenario player is Phase 8.
- Cross-site transfers, multi-warehouse runs and network-dependent runtime behaviour.

### 3.3 Assumptions and constraints

- One warehouse per run; UTC event timestamps; calendar features use one configured local
  timezone.
- Single-node demo and a single writer per aggregate. Exactly-once delivery is not claimed;
  effects are idempotent.
- Quantities are `Decimal(18,3)`; money is integer cents; no floats in hashed domain
  records.
- `source_id` is a logical feed, never a person or device. No operator, employee, user or
  device identifiers. No free text anywhere.
- The event log is the durable source; hot state is a cache. External side effects are never
  inside a transaction.
- Reference data (locations, SKUs, source registry and policy) is fixed for a run; a mid-run
  change requires a new run and a new manifest.
- Domain decisions never read the wall clock. `Clock` is injected; ticks are events.
- PostgreSQL 16 is the demo and pilot database. In-memory adapters remain the reference for
  tests and evaluation.
- Docker may be unavailable in the development environment; Compose evidence is recorded as
  not run rather than implied.

## 4. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D2.1** | Frozen v1 event contract and freeze manifest | `make test-contract`; freeze-drift test |
| **D2.2** | Clock module with system, simulator-backed and replay clocks; deterministic ticks | Unit tests; tick fixture |
| **D2.3** | Per-source watermarks, source registry/health, `DATA_GAP` and suppression | Source-outage suite; Query endpoint |
| **D2.4** | Normalized event-time twin and canonical state hash v2 | Migration `0011`; golden state test |
| **D2.5** | Full obligation matching, partial close, cancellation and overdue handling | Table-driven obligation tests |
| **D2.6** | Correction pipeline with bounded replay, diff and `twin.correction` | Correction scenario; property tests |
| **D2.7** | Provisional promotion and supersession | Case/evidence tests |
| **D2.8** | Snapshot/cursor recovery, `LISTEN/NOTIFY` plus poll and dead letter | Recovery suite |
| **D2.9** | Versioned feature windows with evidence references | Feature-window tests; evidence fixture |
| **D2.10** | Query/UI provisional/final state, watermarks and source health | API and UI tests |
| **D2.11** | Observability and the p95 latency evidence | `make test-perf`; `run_metrics` |
| **D2.12** | ADRs, contract/determinism docs and the Phase 2 report | Review and linked evidence |

### Phase 2 exit gate

- [ ] p95 processing latency is below 2 s on the reference workload.
- [ ] A late correction converges to the same canonical state as a full canonical replay.
- [ ] A source outage is classified `DATA_GAP`, excluded from the watermark, and does not
      raise inventory alarms from that source.
- [ ] Incremental rebuild equals a full replay at the end of the run (state hash equality).
- [ ] A kill between snapshot and cursor recovers without loss (same state and action-log
      hashes).
- [ ] The event contract is frozen; the freeze manifest and N-1 harness are green.
- [ ] The default action-log hash covers finalized records only; provisional records are
      excluded; the in-memory and PostgreSQL adapters agree.
- [ ] Provisional-basis cases are promoted or `SUPERSEDED` on canonical confirmation, with
      immutable evidence versions and no cooldown.
- [ ] Corrections are deterministic, bounded by `max_correction_replay`, and never auto-reverse
      a control action.
- [ ] `make verify-phase2` passes, with Compose smoke either passing or explicitly recorded as
      not run because Docker is unavailable.
- [ ] The Phase 2 report links the evidence and the Phase 3 handoff is signed off.

The gate is met by evidence in `docs/phases/phase-2-report.md`, not by this plan.

## 5. Work breakdown

**Suggested ownership**

| Workstream | Lead role | Supporting roles |
|---|---|---|
| Freeze, contracts and hashing | Contracts/domain | Evaluation and statistics; platform and twin |
| Clocks, ticks and watermarks | Platform and twin | Evaluation and statistics |
| Normalized twin and obligations | Platform and twin | Contracts/domain |
| Corrections and recovery | Platform and twin | Evaluation and statistics |
| Feature windows | Detection and ML | Platform and twin |
| Query API, UI and observability | Product and operations | Platform and twin |
| ADRs and phase report | Contracts/domain | All |

### 5.1 Freeze and baseline (FZ)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **FZ1** | Freeze the v1 event contract | `contracts/events/v1-freeze.json` with each schema path and SHA-256; `docs/event-contract.md` status changed to frozen; ADR-0011 | A contract test fails if any committed event schema drifts from the manifest; the frozen guide records the control-target correction rejection rule |
| **FZ2** | Freeze the state-hash and action-log scopes | `state_hash_version = "twin.v2"`; scope enum `finalized` / `fixed_arrival`; ADR-0011 and `docs/determinism.md` | Mutation tests prove excluded fields do not hash and included fields do; provisional records are excluded by default |
| **FZ3** | Record the Phase 1 baseline | Phase 1 action-log/state hashes and observed p95 in the Phase 2 report appendix | Baseline reproduced by `make demo` and `make demo-db` |
| **FZ4** | Keep the N-1 harness green | Synthetic v1/v2 compatibility pair | Current and previous versions accepted; unsupported versions rejected |
| **FZ5** | Freeze the Phase 2 policy defaults | `configs/policy/sources.v1.yaml`, `configs/policy/obligations.v1.yaml` with version strings and config hashes | Policy version and config hash recorded on rows, corrections and the run manifest |
| **FZ6** | Freeze the tick and watermark rules | ADR-0012; tick interval and index rules | Tick identity and watermark math are documented before implementation |

The freeze is a gate, not a formality. After FZ1:

- additive fields inside v1 are no longer allowed; a change needs a new major version and an
  upcaster;
- the committed JSON Schema, Pydantic models and fixtures must move together (`make schemas`);
- a schema change without an accepted ADR and a version bump fails CI.

### 5.2 Clocks and ticks (CL)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **CL1** | Define the clock semantics | `SystemClock`, `SimulatorClock`, `ReplayClock`; domain never reads wall time | Aware UTC; monotonic where required; replay advances only to recorded event time |
| **CL2** | Implement the deterministic tick planner | `application/clock.py` pure `plan_ticks(last_tick, now, interval)` | No gaps or duplicates at boundaries; tick index starts at 0 and increases by 1 |
| **CL3** | Move tick ownership to the clock module | The clock module appends `clock.tick` through `EventSink`; the simulator emits no ticks | `tick.source_id == "clock"` and `tick.source_seq == tick_index`; the scenario still runs; restart resumes at the last logged tick index plus one |
| **CL4** | Make replay log-backed | Replay reads recorded ticks; it never mints a tick missing from the log | Replay of the same log produces the same tick set and index |
| **CL5** | Keep heartbeats source-owned | Sources and the simulator emit `source_heartbeat`; the clock module emits only ticks | Heartbeats prove liveness and do not change stock |
| **CL6** | Tick-driven deadline checks | Ticks advance event time and run obligation/source-health checks | Overdue detection works with no data events between ticks |
| **CL7** | Preserve or deliberately change the Phase 1 tick fixture | Golden scenario and hash diff | If tick identity changes, the regeneration is reviewed and recorded under FZ2 |

**Clock rules to keep executable**

- Live uses the system clock; demo and evaluation use the simulator-backed clock; replay uses
  the log.
- The clock module owns tick emission. The simulator supplies time and data events only; it
  advances simulated time through the clock module, which emits any crossed ticks before the
  data event is handed to the gateway.
- A tick advances event time but does **not** refresh a data source's `last_seen`. It is not
  evidence that the source is complete.
- The `clock` source participates in the global watermark as a healthy source when ticks are
  flowing. It is active from its first tick, not from a heartbeat. It never makes a silent data
  source healthy.
- A tick advances the clock source's `last_seen`; it does not advance any data source's
  `last_seen`. Data sources advance only on their own events or heartbeats.
- Tick timestamps are UTC and aligned to the configured interval from the run start.

### 5.3 Watermarks and source health (WM)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **WM1** | Add the source registry and policy | `twin.source_registry`; `sources.v1.yaml` with class, `allowed_lateness`, `max_idle`, heartbeat cadence and shift/day-type overrides | Registry rows are created from policy and recorded per run |
| **WM2** | Implement per-source watermarks | `source_watermark = max(occurred_at) - allowed_lateness` over events and heartbeats | Monotonic per source; no wall-clock read; a heartbeat advances liveness but adds no inventory semantics |
| **WM3** | Implement the global watermark | `min(source_watermark)` over healthy active sources | A data source with no first heartbeat is excluded; the `clock` source is active from its first tick; a `DATA_GAP` source is excluded |
| **WM4** | Implement the source-health state machine | `UNKNOWN → HEALTHY/SLOW → DATA_GAP → HEALTHY`; `twin.source_health` | Transitions are tick-driven and deterministic; `SLOW` is older than the expected heartbeat cadence but still within `max_idle` and remains in the watermark |
| **WM5** | Record and expose gaps | `twin.source_gap` with start/end, last seen and an enumerated reason | A gap is queryable and closes when the source resumes |
| **WM6** | Suppress inventory alarms from a dead source | Innate rule checks source status before raising | No phantom-receipt alarm while the source is `DATA_GAP` |
| **WM7** | Treat post-gap events as corrections | Resume closes the gap; events below the watermark take the correction path | Late events are never dropped |
| **WM8** | Emit source telemetry | Watermark age, last seen, event rate, gap count | Metrics and Query endpoint agree |

**Watermark defaults**

| Setting | Default | Source |
|---|---|---|
| `allowed_lateness` | 15 minutes | Architecture §4.1 |
| `max_idle` (scanner) | 30 minutes | Architecture §4.1 |
| `max_idle` (manual feed) | 2 hours | Architecture §4.1 |
| `max_idle` (sensor) | 30 minutes | Initial policy; confirm in `sources.v1.yaml` |
| `max_idle` (clock) | Two tick intervals | Tick health only |
| Tick interval | 1 minute | Architecture §4.6 |
| Safety poll | 5 seconds | Initial value; measurable through the fallback metric |

The watermark is a barrier, not a promise. A source that is silent within `max_idle` holds the
global watermark; a source silent beyond it is excluded and its later events are corrections.
This prevents one dead scanner from stalling the warehouse without letting a fast source
finalize ahead of a slow but healthy one. In Phase 2, the `source_gap` record is the
operations-facing data-quality alarm; wiring gaps into the case/triage queue is Phase 5.

### 5.4 Normalized twin (TW)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **TW1** | Split the projection | `LiveProjection` and `CanonicalProjection` share aggregate functions; live state is canonical state plus the sorted pending buffer | Ordered input produces identical live and canonical aggregates |
| **TW2** | Add the pending buffer | Unfinalized events sorted by `canonical_order`; rebuild the live fold on out-of-order insertion or after a correction | Any arrival permutation of the same buffered set produces the same live state |
| **TW3** | Implement stock balance semantics | `twin.stock_balance`; all §5.2 observation and control types | Table-driven tests per event type; `available = on_hand − allocated` |
| **TW4** | Implement serials, allocations, lots, locations, SKUs and task references | `twin.stock_serial`, `twin.allocation`, `twin.stock_lot`, `twin.location`, `twin.sku`, `twin.task_reference` | Unique `(run_id, serial)`; allocation keyed by order/line; lot and location attributes stored; task reference uses a hashed `task_id` and is optional |
| **TW5** | Implement belief confidence | `twin.confidence` with coverage, staleness, integrity, value and version | Components clamped to `[0, 1]`; quantized decimal strings in the state hash, never floats; version recorded; property test |
| **TW6** | Implement graph edges | `twin.graph_edge` per observed SKU/location transition | Counts and first/last seen are deterministic |
| **TW7** | Implement as-of available | Reconstruct on-hand and allocated at a requested event time | Allocate/deallocate/pick sequence reconstructs correctly |
| **TW8** | Define the v2 state hash | Canonical dict over canonical aggregates, sorted by key, with `state_hash_version` | In-memory and PostgreSQL hashes agree; mutation test |
| **TW9** | Add migration `0011_twin_normalized` | Twin tables, constraints, partial indexes and grants | `make migrate-check` applies from empty; DB invariants pass |
| **TW10** | Enforce one writer and aggregate versions | Expected-version writes; explicit conflicts | A stale write raises `AggregateVersionConflict`; no lost update |
| **TW11** | Preserve the control boundary | Control events are applied only from the log; the gateway still rejects them | The Phase 0 approval guard and zero-unapproved-write tests stay green |

**Canonical order**

```text
(occurred_at, source_id, source_seq, event_id)
```

Sorting is bytewise on the normalized string fields and numeric on `source_seq`; UUIDs compare
by their canonical bytes. Source sequences are never compared across sources. The event log's
arrival offset is transport metadata and is excluded from the state hash.

**State hash v2 scope**

Included: `stock_balance`, `stock_serial`, `allocation`, `stock_lot`, `location`, `sku`,
`obligation`, `confidence`, `graph_edge`, `state_revision` and `state_hash_version`.
Excluded: wall-clock fields, live-only revisions, arrival offsets, watermarks, source health,
feature windows, task references and provisional-only records. Evidence records the state
hash, revision, version and feature-window references; source health is recorded separately.

`twin.run_state` holds the monotonic canonical `state_revision` and the speculative
`live_revision`; evidence records which basis it used.

Normalized storage is authoritative after Phase 2. The Phase 1 projection may remain as a test
oracle for the slice; it must agree with the normalized projection on the Phase 1 scenario, but
it is not a second production writer.

### 5.5 Obligations (OB)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **OB1** | Generalize the obligation model | `twin.obligation` with kind, matching key, deadline, status, remaining quantity, tolerance, policy version and close records | Kinds and statuses match architecture §5.2 |
| **OB2** | Putaway matching | Same `lot_id` and `gtin`; from dock; quantity within ±2% or ±1 unit; within `putaway_due` | Boundary tests at tolerance and deadline |
| **OB3** | Multi-receipt close rule | One putaway closes several receipts only when lot and quantity are unambiguous; otherwise oldest receipt closes and the rest stay open with an enumerated reason | Test covers both branches |
| **OB4** | Return inspection matching | `return` opens inspection/putaway; `putaway` or `adjustment` closes; same lot, tolerance, `return_due` | Close and partial-close tests |
| **OB5** | Count decision matching | Count variance above the noise threshold opens; `adjustment` or an approved case outcome closes | No case/triage dependency; the outcome event is an input |
| **OB6** | QA-hold matching | Temperature excursion above threshold and duration opens; `quarantine` or `release` closes | Lot/zone matching; no free text |
| **OB7** | Deadline-ordered queue | Partial index `(run_id, deadline) WHERE status = 'open'` | Tick scans only due rows; EXPLAIN test shows the index |
| **OB8** | Cancellation | Explicit contract cancellation, or `deallocate` for an allocation, closes as `CANCELLED` | No alarm and no overdue classification |
| **OB9** | Policy versioning | `obligations.v1.yaml`; policy version stored on every obligation and close | Old rows are never reinterpreted by a new policy |
| **OB10** | Overdue semantics | Deadline passed while open is not loss; capped probability and a confidence penalty | Evidence reason codes and confidence reflect the penalty |

Obligation closes are append-only in `twin.obligation_event`; the obligation row carries the
current remaining quantity and status. Partial closes reduce the remainder proportionally; the
obligation stays open until the remainder is within tolerance, cancelled or explicitly closed.

### 5.6 Corrections and supersession (CR)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **CR1** | Classify lateness and disorder | `late` when `occurred_at <= global_watermark`; out-of-order when `source_seq < last_applied_source_seq` for the same source; correction when `supersedes_event_id` is set | Unit tests for each case and combinations |
| **CR2** | Never drop an accepted event | Append first, then classify | Every accepted event is visible to audit |
| **CR3** | Resolve supersession chains | Effective canonical stream drops events superseded by a later event in the replay range; last correction wins | Property test with chained corrections |
| **CR4** | Guard control events | A correction targeting a control event is rejected; reconciliation is required instead | Gateway/DB test; no auto-reversal |
| **CR5** | Select the replay base | Latest snapshot with a canonical key before both the trigger and the superseded event | Test with snapshots on both sides of the trigger |
| **CR6** | Replay, diff and publish | Replay canonical events from the snapshot through the watermark; persist `twin.correction`, `twin.correction_effect` and `twin.correction_window` | Same input and snapshot produce the same diff hash |
| **CR7** | Bound the replay | `max_correction_replay` default 7 days; if exceeded or no snapshot is available, record `BOUND_EXCEEDED` and require a rebuild | No unbounded replay; alert and Query surface. The archive is not populated before the retention job, so Phase 2 enforces the bound and records the rebuild requirement; Phase 7 exercises the archive rebuild |
| **CR8** | Supersede provisional records | Clear `provisional_basis` on promotion; set `SUPERSEDED` on supersession; append canonical evidence | No cooldown on supersession; no duplicate case |
| **CR9** | Rebuild feature windows | Append a new `feature_version` for affected windows; keep old versions | Evidence records both the used and rebuilt versions |
| **CR10** | Record downstream hooks | `plan_revision_required` if a plan ran; `reconciliation_required` if control was applied | Flags are persisted; Phase 5 consumes them |
| **CR11** | Prove determinism | Same late event and snapshot produce the same diff; arrival permutations converge | Property and golden tests |
| **CR12** | Keep corrections immutable | `twin.correction` and effects are append-only | DB trigger rejects update/delete |

**Correction pipeline**

```text
late event or correction arrives
  -> append with late=true / supersedes_event_id
  -> classify per source; never drop
  -> identify affected aggregates and the superseded event
  -> choose the latest snapshot before both canonical keys
  -> replay the effective canonical stream through the watermark
  -> compute old/new state hashes and the affected feature windows
  -> persist twin.correction + effects; publish to Query/metrics
  -> promote or supersede provisional alarms and provisional-basis cases
  -> append a new feature-window version
  -> set plan_revision_required if a plan ran
  -> set reconciliation_required if control was applied; never auto-reverse
```

A late event with a new `source_seq` is late but is not a correction. A correction must resolve
its target and must mint a new `source_seq`. The original event remains in the log; both are
visible to audit.

### 5.7 Snapshots, recovery and notifications (RC)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **RC1** | Define the snapshot policy | Per aggregate every 5,000 applied events or 6 simulated hours | Cadence test; snapshot never claims an offset ahead of the cursor |
| **RC2** | Add the canonical checkpoint | Snapshot records `last_event_offset`, `last_canonical_key`, `state_hash_version` and `aggregate_version` | A snapshot can be replayed deterministically |
| **RC3** | Commit state delta and cursor atomically | All touched aggregates, watermarks and the cursor in one transaction | Kill/fault injection leaves no partial batch |
| **RC4** | Restart the live path | Load snapshots, replay live events from cursor to head | Live state and action-log hash match the uninterrupted run |
| **RC5** | Restart the canonical path | Rebuild from the canonical checkpoint to the watermark | Canonical state hash matches a full replay |
| **RC6** | Handle snapshot/cursor skew | Snapshot ahead of cursor and cursor ahead of snapshot are both safe | Recovery tests for both orderings |
| **RC7** | Add `LISTEN/NOTIFY` and the safety poll | Worker wakes on notify; poll catches a lost notification | Fallback counter increments; no stall |
| **RC8** | Add the dead-letter path | Poison event writes a body hash and reason to `ops.dead_letter`; cursor advances | No infinite retry; visible open DLQ |
| **RC9** | Snapshot retention | Keep the latest N snapshots per aggregate; never delete a referenced snapshot | GC test |
| **RC10** | Keep in-memory parity | The in-memory adapter implements the same recovery semantics | Adapter equivalence test |

**Snapshot rules**

- A snapshot's `last_event_offset` is never ahead of the committed cursor for its writer.
- A snapshot's canonical key is the last event applied to that aggregate, not the last event
  read.
- A correction replays from a snapshot before the affected canonical key; it never starts
  from the head of the log if a valid snapshot exists inside the bound.
- Snapshot bytes are canonical JSON; the state hash is stored beside them. Snapshot metadata
  (offsets, timestamps) is excluded from the state hash.

### 5.8 Feature windows (FW)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **FW1** | Define the identity | `(run_id, entity_key, window_type, window_start, window_end, feature_version)` | Unique constraint; identity is documented |
| **FW2** | Build finalized windows only | Windows are emitted when canonical state finalizes | No live window is scored |
| **FW3** | Implement the minimal feature set | Event counts by type, quantities in/out, allocation quantity, obligation opens/closes/overdue, dwell, scan gap, missingness, confidence components and graph degree | Fixture covers one entity and one window |
| **FW4** | Rebuild on correction | Append a new `feature_version`; retain old versions | Old version remains readable for audit |
| **FW5** | Reference windows from evidence | Evidence stores window IDs and versions used | API/DB test |
| **FW6** | Prove determinism | The same canonical stream produces the same windows | Golden feature-window hash |

Feature payloads may contain decimal strings and integers. Do not put floats into a hashed
record; detector scores are quantized before policy comparison in Phase 4. Feature windows are
not part of the state hash; they reference the state revision that built them.

### 5.9 Cases, evidence and provisional/final state (CS)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **CS1** | Implement promotion | Clear `provisional_basis`, record the canonical state revision and finalization time | The case becomes final exactly once |
| **CS2** | Implement supersession | Set `SUPERSEDED`, link the correction, append immutable evidence | No cooldown; no second case for the same episode |
| **CS3** | Add evidence basis fields | `state_basis`, `state_hash_version`, feature-window references | Provisional and canonical evidence are distinguishable |
| **CS4** | Keep case identity stable | The same `case_key` is reused; a correction never mints a duplicate case | Case-count test |
| **CS5** | Apply the finalized-only hash scope | Provisional cases/evidence are excluded by default; `SUPERSEDED` cases are finalized records and remain in the hash | Golden action-log test |
| **CS6** | Surface state basis | Query and UI show provisional/final, finalization time and state revision | API/UI test |

A provisional alarm may open a case with `provisional_basis = true` or attach as evidence to
an existing case. It never triggers a control action. When canonical state finalizes, the case
is either promoted (basis cleared) or closed `SUPERSEDED`. Supersession does not start a
cooldown; cooldown itself is Phase 5.

### 5.10 Query API and UI (API)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **API1** | Add the watermarks endpoint | `GET /v1/runs/{run_id}/watermarks` with global watermark, tick index and per-source watermark/status/lag | Contract and API tests |
| **API2** | Add the corrections endpoint | `GET /v1/runs/{run_id}/corrections` with cursor pagination and effect summaries | Cursor is stable; no raw payloads |
| **API3** | Extend case and evidence fields | `state_basis`, `canonical_state_revision`, `finalized_at`, `feature_window_ids` | Query contract and API tests |
| **API4** | Extend run metrics | Finalization lag, watermark age, correction count, replay length, snapshot age, notify fallbacks, open gaps | API test |
| **API5** | Keep the contract additive | Query OpenAPI v1; RFC 7807 errors; opaque cursors | OpenAPI lint and example validation |
| **API6** | Update the minimal UI | Provisional/final badge, finalization time, source-gap list | UI unit test |
| **API7** | Keep the UI API-only | No domain, adapter or database imports | `make test-imports` |

The UI does not poll the database. It reads the Query API only. A correction is shown as a new
case/evidence version and a new feature-window version, never by rewriting the old evidence.

### 5.11 Observability and performance (OBS)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **OBS1** | Add the Phase 2 metrics | Ingest rate, live update rate, finalization lag, per-source watermark age, correction rate, replay length, snapshot age, notify fallback count, open gaps, DLQ depth | `/metrics` test |
| **OBS2** | Extend structured logs | `run_id`, `source_id`, `event_id`, `correction_id`, watermark, no PII | Log fixture |
| **OBS3** | Measure processing latency | `ingested_at` to `live_updated_at`; p95 per batch/run | Perf test reports p95 |
| **OBS4** | Measure finalization lag | `occurred_at` to `finalized_at`; report p50/p95 | Perf/metrics test |
| **OBS5** | Add the reference workload | One Phase 2 scenario with 7 days of ticks, disorder and a correction | `make test-perf` |
| **OBS6** | Persist run metrics | `ops.run_metrics` carries the Phase 2 fields | DB test |
| **OBS7** | Document alerts and runbook placeholders | Metric-to-alert mapping; full runbook is Phase 8 | Docs review |

Wall-clock timestamps are allowed for latency measurement only. They never enter a domain
decision, a state hash or an action-log hash. The perf harness injects a system clock at the
gateway boundary so `ingested_at` and `live_updated_at` are real elapsed time; simulated-time
runs measure correctness, not the p95 gate.

### 5.12 Documentation and ADRs (DOC)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **DOC1** | ADR-0011 | Event contract v1 freeze and state-hash/action-log versioning | Accepted before FZ1 lands |
| **DOC2** | ADR-0012 | Two clocks, tick ownership, watermarks and source health | Accepted before CL/WM implementation |
| **DOC3** | ADR-0013 | Canonical ordering, snapshot checkpoints and correction replay | Accepted before CR implementation |
| **DOC4** | ADR-0014 | Normalized twin storage and migration from the Phase 1 snapshot cache | Accepted before `0011` |
| **DOC5** | Update the event-contract guide | Frozen status, late/correction path, tick rules, freeze procedure | `make test-contract` |
| **DOC6** | Update the determinism note | Finalized-only scope, state hash v2, feature-window references | Mutation tests and review |
| **DOC7** | Write the Phase 2 report | Evidence tables, hashes, perf results and known limitations | Linked from `progress.md` |
| **DOC8** | Update README, Makefile and CI | New targets and required checks | `make help` and CI config review |

### 5.13 Verification (VER)

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **VER1** | Add `make verify-phase2` and the Phase 2 demo | Target covering lint, typecheck, imports, tests, migrations, DB, recovery, security and perf; `make demo-phase2` / `make demo-db-phase2` | Passes end to end; the demo reproduces the correction and recovery transcript |
| **VER2** | Add the recovery suite | `make test-recovery`; `recovery` pytest marker | Kill/restart, lost notify, DLQ and source-gap tests |
| **VER3** | Add the perf suite | `make test-perf`; `perf` pytest marker; PostgreSQL service | p95 < 2 s on the reference workload |
| **VER4** | Extend DB invariants | New twin, snapshot, correction, grant and immutability tests | `make test-db-invariants` |
| **VER5** | Add CI jobs | `recovery` and `perf`; extend `db`, `golden`, `contract` | Required checks green |
| **VER6** | Run Compose smoke | `make compose-smoke` if Docker is available | All services healthy; otherwise recorded as not run |
| **VER7** | Produce the Phase 2 report | `docs/phases/phase-2-report.md` | Every exit criterion linked to evidence |
| **VER8** | Sign off the Phase 3 handoff | Checklist in §10 | No open blocker |

### 5.14 Migrations

| Migration | Contents | Notes |
|---|---|---|
| **`0011_twin_normalized`** | `twin.run_state`, `twin.stock_balance`, `twin.stock_serial`, `twin.allocation`, `twin.stock_lot`, `twin.location`, `twin.sku`, `twin.task_reference`, `twin.obligation`, `twin.obligation_event`, `twin.confidence`, `twin.graph_edge`, `twin.feature_window`, `twin.source_registry`, `twin.source_health`, `twin.source_gap`; constraints, indexes, partial obligation index and least-privilege grants | Expand/contract; no Phase 1 table is dropped |
| **`0012_phase2_recovery`** | Extend `ingestion.state_snapshot` with `state_hash_version` and the canonical checkpoint; add `twin.correction`, `twin.correction_effect`, `twin.correction_window`; extend evidence with `state_basis`, `state_hash_version`, window references; extend `triage.case` with canonical revision/finalization/supersession; extend `ops.run_metrics`; triggers and grants | Expected head is `0012`; update `make migrate-check` and the report if the implementation splits it |

Every migration must apply from an empty database, preserve the Phase 0 approval guard and
Phase 1 evidence immutability, and add grants and invariant tests in the same change. No
existing grant is widened; `immune_app` gets no delete on twin or correction tables.

## 6. Sequencing and critical path

Work is dependency-ordered. The waves are not calendar estimates.

| Wave | Work | Outcome |
|---|---|---|
| **Wave 0** | FZ1–FZ6, DOC1 | Frozen contract, hash scopes and policy defaults |
| **Wave 1** | CL1–CL7, WM1–WM3, TW1–TW2, TW8, DOC2 | Clocks, ticks, watermark math, projection split and v2 hash definition |
| **Wave 2** | TW3–TW10, WM4–WM8, OB1–OB10, migration `0011` | Normalized twin, obligations and source health |
| **Wave 3** | RC1–RC10, migration `0012`, OBS1–OBS6 | Snapshots, recovery, notifications, DLQ and metrics |
| **Wave 4** | CR1–CR12, FW1–FW6, CS1–CS6 | Corrections, feature windows, promotion and supersession |
| **Wave 5** | API1–API7, DOC3–DOC8, VER1–VER8 | Query/UI surface, documentation, recovery/perf evidence and the gate |

**Critical path:** FZ1 → CL2/CL3 → WM2/WM3 → TW3/TW8 → migration `0011` → RC2/RC3 →
CR5/CR6 → recovery tests → VER7.

Parallel tracks:

- Source health (WM) can proceed once watermark math and the registry exist.
- Obligations (OB) can proceed alongside normalized stock tables.
- Feature windows (FW) need canonical finalization but not corrections; correction rebuild
  follows.
- Query/UI (API) can start once the read models exist.
- Documentation and ADRs run continuously; the report is written after the gate evidence.

## 7. Test plan

Tests are grouped by the suite that will run them. IDs are referenced from the Phase 2 report.

### 7.1 Contract and freeze

| ID | Test | Expected |
|---|---|---|
| **F-01** | Committed event schemas match `v1-freeze.json` | Pass |
| **F-02** | A schema byte change without a manifest/ADR update | Fails CI |
| **F-03** | N-1 compatibility harness | Current and previous versions accepted |
| **F-04** | Tick event uses `source_id = "clock"` and `source_seq = tick_index` | Valid; any other source/sequence rejected |
| **F-05** | Correction with a new sequence and a resolvable target | Accepted and marked as a correction |
| **F-06** | Correction targeting a control event | Rejected; reconciliation required |

### 7.2 Clocks, watermarks and source health

| ID | Test | Expected |
|---|---|---|
| **W-01** | Source watermark = max occurred-at minus lateness | Exact value |
| **W-02** | Global watermark = min over healthy active sources | Exact value |
| **W-03** | Registered source with no first heartbeat | Excluded from the minimum |
| **W-04** | Source silent beyond `max_idle` | `DATA_GAP`; excluded; gap recorded |
| **W-05** | Tick while a data source is silent | Time advances; source `last_seen` unchanged |
| **W-06** | Tick index across a day boundary | Deterministic, gap-free, monotonic |
| **W-07** | Replay of a log with ticks | Same tick set; no minted ticks |
| **W-08** | Lower `source_seq` from the same source | Out-of-order; not a cross-source comparison |
| **W-09** | Same events in different arrival orders | Same canonical order and final state |
| **W-10** | Event at the watermark boundary | Treated as late; not silently applied |
| **W-11** | Duplicate event bytes | Idempotent duplicate; no state change |
| **W-12** | Correction chain A→B→C | Last correction wins; deterministic |
| **W-13** | Source gap while an overdue obligation exists | Inventory alarm suppressed; gap alarm/record only |
| **W-14** | Source resumes after a gap | Gap closes; late events become corrections |

### 7.3 Twin and obligations

| ID | Test | Expected |
|---|---|---|
| **T-01** | Quantity semantics for receipt, putaway, move, allocate, deallocate, pick, return, count, temperature | Table matches architecture §5.2 |
| **T-02** | `available = on_hand − allocated` | Exact decimal result; negative available is representable |
| **T-03** | As-of available after allocate/deallocate/pick | Correct at each timestamp |
| **T-04** | Duplicate serial | Unique constraint/classification |
| **T-05** | Allocation keyed by order/line | One row per `(order_id, line_id)` |
| **T-06** | Lot expiry, temperature regime and quarantine status | Stored and projected |
| **T-07** | Confidence components | Clamped to `[0, 1]`; version recorded |
| **T-08** | Graph edge counts and first/last seen | Deterministic under event permutations |
| **T-09** | Putaway partial close | Remainder stays open; close when within tolerance |
| **T-10** | One putaway and two receipts | Unambiguous closes both; ambiguous closes the oldest and leaves the rest open with a reason |
| **T-11** | Return inspection close via putaway and via adjustment | Both close; quantity tolerance enforced |
| **T-12** | Count variance above threshold | Obligation opens; adjustment/outcome closes |
| **T-13** | Temperature excursion beyond duration | QA-hold obligation opens; quarantine/release closes |
| **T-14** | Explicit cancellation or deallocation | `CANCELLED`; no alarm |
| **T-15** | Overdue obligation | Not loss; capped probability and confidence penalty |
| **T-16** | Open-obligation queue query | Uses the partial index; no full obligation scan |

### 7.4 Corrections and recovery

| ID | Test | Expected |
|---|---|---|
| **C-01** | Late event after the watermark | Applied through the correction path |
| **C-02** | Late correction vs full canonical replay | Same final state hash |
| **C-03** | Two runs of the same correction | Same diff hash and correction ID |
| **C-04** | Arrival permutations around a correction | Same canonical state |
| **C-05** | Correction with a snapshot after the original event | Earlier snapshot selected; replay correct |
| **C-06** | Replay distance beyond `max_correction_replay` | `BOUND_EXCEEDED`; no unbounded replay |
| **C-07** | Correction supersedes a provisional case | `SUPERSEDED`; canonical evidence appended; no cooldown |
| **C-08** | Canonical confirmation promotes a provisional case | Basis cleared; final revision recorded |
| **C-09** | Correction rebuilds a feature window | New version appended; old version retained |
| **C-10** | Correction with a prior plan/control hook | Flags set; no stock reversal |
| **R-01** | Kill between snapshot and cursor | Restart recovers; same state/action-log hash |
| **R-02** | Snapshot ahead of cursor | Resume from the snapshot offset |
| **R-03** | Cursor ahead of snapshot | Replay from the snapshot to the cursor |
| **R-04** | Lost `LISTEN/NOTIFY` | Safety poll catches up; fallback counter increments |
| **R-05** | Poison event | Dead-letter row; cursor advances; no infinite retry |
| **R-06** | End-of-run incremental rebuild vs full replay | State hash equality |
| **R-07** | Source outage and recovery | `DATA_GAP` closes; late events are corrections |
| **R-08** | In-memory vs PostgreSQL recovery | Same state/action-log hash |

### 7.5 API and UI

| ID | Test | Expected |
|---|---|---|
| **A-01** | `GET /v1/runs/{run_id}/watermarks` | Global and per-source values; RFC 7807 for unknown run |
| **A-02** | Source status and gaps in the response | `HEALTHY`, `SLOW`, `DATA_GAP`, `UNKNOWN` as applicable |
| **A-03** | `GET /v1/runs/{run_id}/corrections` | Stable cursor; no raw payloads |
| **A-04** | Case detail `state_basis`, `canonical_state_revision`, `finalized_at` | Present and correct |
| **A-05** | Evidence `state_hash_version` and feature-window references | Present and immutable |
| **A-06** | Run metrics Phase 2 fields | Present and numeric |
| **A-07** | Invalid run ID / cursor | RFC 7807 problem response |
| **A-08** | UI provisional/final badge | Reflects the API value |

### 7.6 Database invariants

| ID | Test | Expected |
|---|---|---|
| **DB-01** | Migrations from empty; head `0012` | Success |
| **DB-02** | `state_hash_version` and canonical checkpoint | Required and consistent |
| **DB-03** | Snapshot offset never ahead of the cursor for its writer | Constraint/test |
| **DB-04** | Update or delete a correction | Rejected |
| **DB-05** | Source gap and source health constraints | Invalid status/interval rejected |
| **DB-06** | Open obligation partial index | Exists and is used |
| **DB-07** | `available` / non-negative allocated | Check enforced |
| **DB-08** | Duplicate serial | Rejected |
| **DB-09** | Grants: app cannot delete twins/corrections; eval read-only; engine cannot read `sim_truth` | Enforced |
| **DB-10** | Evidence immutability | Unchanged from Phase 1 |
| **DB-11** | Control-event guard | Unchanged from Phase 0 |

### 7.7 Performance, security and operations

| ID | Test | Expected |
|---|---|---|
| **P-01** | Reference workload p95 `live_updated_at − ingested_at` | < 2 s |
| **P-02** | Finalization lag reported | p50/p95 present |
| **P-03** | Batch throughput (report only) | Recorded, not gated |
| **S-01** | Forbidden keys and free text in new records | None |
| **S-02** | Secret scan | Clean |
| **S-03** | Engine role reads `sim_truth` | Permission denied |
| **O-01** | `make lint`, `make typecheck`, `make test-imports` | Pass |
| **O-02** | `make verify-phase2` | Pass |
| **O-03** | `make compose-smoke` | Pass or explicitly not run |

## 8. Acceptance evidence

Phase 2 is complete when all of the following exist and are linked from the Phase 2 report:

1. **Freeze evidence**
   - `contracts/events/v1-freeze.json` committed.
   - Freeze-drift test green.
   - ADR-0011 accepted.
   - N-1 harness green.

2. **Time evidence**
   - Tick fixture and watermark values.
   - Source-outage transcript showing `DATA_GAP`, exclusion and recovery.
   - No inventory alarm from a dead source.

3. **Twin evidence**
   - Normalized table inventory and migration head `0012`.
   - v2 state hash for the reference scenario.
   - As-of available reconstruction test.
   - Obligation table tests, including partial close and cancellation.

4. **Correction evidence**
   - Late-correction scenario with the correction record and diff.
   - Correction vs full replay state-hash equality.
   - Promotion and supersession transcripts.
   - Feature-window version transcript.

5. **Recovery evidence**
   - Kill-between-snapshot-and-cursor test output.
   - Lost-notification poll test output.
   - DLQ row and cursor-advance output.
   - End-of-run incremental-vs-replay equality.

6. **API and performance evidence**
   - Watermarks and corrections API examples.
   - Case/evidence final-state examples.
   - p95 latency report and finalization lag.

7. **Documentation**
   - ADR-0011–0014.
   - Updated event-contract and determinism notes.
   - Phase 2 report with known limitations and follow-ups.

### Manual demonstration script

The phase review should include a transcript showing:

```text
1. Run the Phase 2 scenario with a phantom receipt, a normal putaway, a late putaway
   correction and an out-of-order move.
   -> provisional case; global watermark before the correction; source watermarks.

2. Advance the clock past the watermark.
   -> provisional case promoted; canonical evidence version appended; state hash v2 shown.

3. Inject the late correction and an out-of-order event.
   -> twin.correction with replay range, diff hash and affected feature windows;
      new feature-window version; old version retained.

4. Kill the worker between the snapshot and cursor commit; restart.
   -> same state hash and action-log hash; no lost event; cursor advanced.

5. Mark the scanner silent beyond max_idle; tick.
   -> source status DATA_GAP; excluded from the global watermark; gap recorded;
      no phantom-receipt alarm from that source.

6. Resume the source with a late event.
   -> gap closed; event classified late; correction path; canonical state converges.
```

## 9. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| State-hash scope drift during normalization | Golden churn, false replay failures | Explicit `twin.v2` version, reviewed fixture regeneration, mutation tests |
| Live and canonical projections diverge | Provisional and final state disagree | Shared aggregate functions; permutation property tests; one writer per aggregate |
| Watermark stalls on a dead source | Warehouse finalization stops | `max_idle` exclusion, `DATA_GAP`, gap records and outage tests |
| Correction replay grows unbounded | Latency and memory blow-up | Snapshot checkpoints, `max_correction_replay`, `BOUND_EXCEEDED` and an archive rebuild follow-up |
| Snapshot checkpoint is ambiguous | Correction diff is not reproducible | Store the canonical key beside the offset; test snapshots on both sides of a trigger |
| Notification loss | Worker stalls silently | `LISTEN/NOTIFY` plus a safety poll; fallback metric and lost-notify test |
| Event schema changes after freeze | Replay breakage | Freeze manifest, ADR, version bump and upcaster; CI drift test |
| Clock ownership remains split | Duplicate or missing ticks | Clock module owns ticks; the simulator supplies time only; tick fixture test |
| Per-event database writes miss the latency target | p95 > 2 s | Batch deltas and cursor; snapshot cadence; perf gate on the reference workload |
| Correction of a control event reverses stock | Safety failure | Reject control-target corrections; reconciliation flag; no auto-reversal |
| Scope creep into detection or triage | Phase 2 delays | Out-of-scope list; no detector or plan implementation; hooks only |
| Migration or grant regression | Broken demo or privacy breach | Expand/contract migrations, from-empty check, grant tests, no widened roles |
| Phase 1 hashes are mistaken for v2 | False regression reports | Label v1/v2 explicitly; keep the historical Phase 1 report; record the deliberate change |

## 10. Phase 3 handoff

Phase 3 may start when:

- [ ] The event contract is frozen and the freeze manifest is green.
- [ ] Canonical state is deterministic under lateness, disorder and duplication.
- [ ] `twin.stock_balance`, `twin.allocation`, `twin.stock_serial`, `twin.stock_lot`,
      `twin.location`, `twin.obligation`, `twin.confidence` and `twin.graph_edge` are
      populated and queryable.
- [ ] Feature windows are versioned, rebuildable and referenced from evidence.
- [ ] Watermarks, source health and `DATA_GAP` are exposed through the Query API.
- [ ] The finalized-only action-log hash and the v2 state hash are documented.
- [ ] Recovery, correction and source-outage evidence is linked from the Phase 2 report.
- [ ] Known limitations are recorded, including the archive-backed rebuild follow-up.

## 11. Suggested implementation defaults

These are implementation choices to confirm in the ADR set; they do not change the
architecture.

| Area | Suggested default | Revisit if |
|---|---|---|
| Event freeze mechanism | SHA-256 manifest per committed schema plus a drift test | The schema generator changes format |
| State hash | `twin.v2` over canonical aggregates plus revision/version | Evaluation needs a different hash scope |
| Action-log scope | Finalized-only by default; fixed-arrival scope kept for tests | Provisional volume makes finalized-only too sparse |
| Tick index | Starts at 0, increments by 1 per interval | A source-driven tick contract is required |
| Clock source in the global watermark | Included as a healthy source; never refreshes a data source | It lets finalization run ahead of a healthy slow source |
| Source status set | `UNKNOWN`, `HEALTHY`, `SLOW`, `DATA_GAP` | Operations needs more granular states |
| Snapshot checkpoint | Add canonical key columns to `ingestion.state_snapshot` | A separate snapshot table is preferred |
| Correction bound | 7 days; record `BOUND_EXCEEDED` and require an archive rebuild | Archive restore lands earlier |
| Obligation deadlines | Putaway 1 h, return 4 h, count decision 24 h, QA hold 30 min | Policy calibration in Phase 3/5 |
| Confidence exponents | `coverage^0.5 · staleness^0.3 · integrity^0.2` | Calibration split shows a better fit |
| Feature windows | Finalized-only, hourly and shift windows, integer/decimal features | Phase 4 needs a different window set |
| Watermark poll | 5 seconds | The fallback metric shows a better interval |
| Performance workload | Phase 2 scenario, 7 days of ticks, 10k events, PostgreSQL | CI variance makes the gate unstable |
| Archive rebuild | Out of scope; record the requirement | Phase 7 brings archive restore forward |
