# Determinism and Hashing

**Scope:** Phase 0 harness, the Phase 1 vertical slice, the Phase 2 event-time twin and the
Phase 5 triage/control records
**Normative decisions:** ADR-0004, ADR-0010, ADR-0011, ADR-0013, ADR-0020, ADR-0021

Replay is only credible if two independent runs produce the same bytes for the same logical
input. This note explains what is hashed, what is excluded, and how to reproduce the
golden values.

## 1. Canonical JSON

Hashing uses **RFC 8785 JSON Canonicalization Scheme (JCS)** in UTF-8:

- object keys sorted by UTF-16 code units, no insignificant whitespace;
- strings escaped per the scheme;
- no NaN or Infinity;
- numbers follow the ECMAScript JSON number algorithm.

Domain values are normalized before canonicalization:

| Value | Canonical form |
|---|---|
| `datetime` | UTC ISO-8601 with `Z`; fractional part only if non-zero, trailing zeros removed |
| `date` | `YYYY-MM-DD` |
| `UUID` | lowercase hyphenated string |
| `Decimal` | fixed-scale string, no exponent (`"12.000"`, `"-18.50"`) |
| enum | its wire value |
| `None` | JSON `null`; optional event fields are dropped from the event canonical form |

**Floats are forbidden in hashed records.** Money is integer cents; quantities are
`Decimal`. The JCS vector test still exercises float canonicalization directly, but any
attempt to hash a domain record containing a float raises `ContractViolation`.

## 2. Hash scope

| Hash | Input | Excludes | Used by |
|---|---|---|---|
| Event | envelope and payload | `ingested_at`, arrival metadata | idempotency comparison |
| State | canonical aggregate fields | `updated_at`, `live_updated_at` | snapshot/replay checks |
| Action log | ordered finalized cases, tasks, approvals, control commands, outcomes and evidence | wall-clock fields (`ingested_at`, `created_at`, `updated_at`, `reserved_at`, `consumed_at`, `archived_at`, `verified_at`); provisional records by default | `make verify-replay` (Phase 2+) |
| Audit entry | `prev_hash ‖ canonical payload` | nothing in the payload | audit-chain verification |

The action-log hash is over an **ordered list**; order is part of the value. Callers pass
records in canonical order and exclude provisional records. A replay with fixed arrival
order may include provisional records under a separate scope.

Phase 1 uses exactly that fixed-arrival scope. The slice has one writer and a deterministic
event stream, so its action log includes the provisional case, its immutable evidence card
and the shadow-control record; wall-clock `created_at` fields are still excluded. Arrival
offsets are transport metadata and are **not** state-hash inputs: the in-memory and
PostgreSQL adapters assign different global offsets, while the canonical state and action
log must agree. Snapshot metadata carries the offset for recovery.

### 2.1 Phase 2 scopes

Phase 2 deliberately versions both hashes:

| Item | Phase 1 | Phase 2 |
|---|---|---|
| State hash | `twin.v1` over the snapshot-backed slice | `twin.v2` over the normalized canonical aggregates |
| Action-log scope | `fixed_arrival` (provisional records included) | `finalized` by default; `fixed_arrival` kept for replay |
| Canonical order | append order | `(occurred_at, source_id, source_seq, event_id)` |

The `twin.v2` state hash includes `stock_balance`, `stock_serial`, `allocation`, `stock_lot`,
`location`, `sku`, `obligation`, `confidence`, `graph_edge`, `state_revision` and
`state_hash_version`. It excludes wall-clock fields, live revisions, arrival offsets,
watermarks, source health, feature windows, task references and provisional-only records.
Feature windows are versioned and referenced from evidence; they are not part of the state
hash. `SUPERSEDED` cases are finalized records and remain in the finalized action log.
Cross-scope comparisons are invalid and must be labelled in every report.

Human decisions are recorded as events in canonical order and injected at the same position
on replay. Wall-clock approval timestamps are excluded. Human decisions are never
re-derived.

### 2.2 Phase 5 triage scopes

Phase 5 adds immutable plans/items, approvals, action tasks, control commands, outcomes and
reconciliations to the finalized action log. Plan records include the capacity snapshot and
sorted items; `created_at` is excluded. Approvals include the binding hashes, action and
policy version but not the approver reference/identity or wall-clock timestamps. Control
commands include the stable command ID, approval ID, idempotency key, action, binding hashes
and terminal state; `external_ref`, retry timestamps and wall-clock fields are excluded.
Outcomes include outcome, reason and label source (`human`/`sim_operator`); truth labels are
never stored.

A plan is identified by its content hash. Re-emitting the same plan must produce the same
hash; a revision has a new plan ID and `previous_plan_id`. Plan ID is derived from
`(run_id, shift_key, revision)`. The same inputs and policy produce the same hash in memory
and PostgreSQL.

The audit chain starts at 32 zero bytes. Each entry's `entry_hash` is
`SHA-256(prev_hash ‖ payload)`. The PostgreSQL trigger recomputes it; `audit.verify_chain(run_id)`
walks the run and checks for gaps and mismatch.

### 2.3 Phase 6 learning scopes

Mutable learning state (fitness, signature memory, calibration bins, checkpoints, candidates,
family state, audits) is excluded from the Phase 5 action-log hash. Learning labels reference
the existing outcome record; they do not append a new event type. Promotion changes the active
artifact pointer and therefore future detector outputs; the active artifact IDs, policy hash
and report hash are recorded in the learning report and evaluation manifest, not retroactively
inserted into past action logs.

Determinism rules:

- label counters are commutative; memory last-outcome and checkpoint windows use
  `(recorded_at, outcome_id)`;
- checkpoint and candidate IDs derive from `(run_id, simulated_day, family, artifact, policy)`;
- candidate thresholds use SHA-256-derived integer seeds, not Python `hash()` or wall time;
- audit selection probabilities are `n_h/N_h` and the PRNG is seeded by
  `(run_id, shift_key, policy_version)`;
- IPW bootstrap CIs use the protocol seed and resample count;
- `learning` records contain no floats, no wall-clock fields in hashed bodies and no personal
  identity.

Frozen mode leaves the Phase 5 golden action-log/evidence hashes unchanged; the learning
golden tests compare them byte-for-byte.

## 3. Seeds and environment

`immune.application.seeding.seed_everything(seed)`:

- seeds Python `random`;
- seeds NumPy, SimPy and scikit-learn when installed;
- is idempotent and returns the seed for the run manifest.

CI and the reference container set:

```text
PYTHONHASHSEED=0
OMP_NUM_THREADS=1
OPENBLAS_NUM_THREADS=1
MKL_NUM_THREADS=1
NUMEXPR_NUM_THREADS=1
```

The demo/eval clock is injected; domain code never reads the wall clock. `Clock` adapters
are system, fixed and replay/log-backed. `ingested_at` may use wall time because it is
outside every decision and hash.

## 4. Golden fixtures

`tests/golden/fixtures/` contains:

- one canonical event per type and its expected SHA-256 (`expected_hashes.json`);
- a state fixture and expected hash;
- an ordered action-log fixture and expected hash;
- an audit-entry fixture and expected hash;
- the Phase 1 phantom-receipt scenario's action-log and state hashes
  (`phase1_expected.json`).

Mutation tests assert both directions:

- changing an excluded wall-clock field does **not** change the hash;
- changing an included decision field **does** change the hash.

Phase 2 adds mutation coverage for the excluded field set of `state_hash` (watermarks, source
health, feature windows, live revisions) and for `finalized` versus `fixed_arrival` action-log
scopes. A feature-window rebuild appends a new `feature_version`; the old version remains
readable.

Run:

```bash
make test-golden
```

If a model change intentionally changes the canonical form, regenerate hashes with a
reviewed commit — never by weakening the test.

## 5. Run manifest

`immune/eval/manifest.py` records scenario, seed, noise profile and calibration version,
config hash, code version, container digests, dependency-lock hash, model artifact hashes,
event/feature schema versions, feature-window versions and source sequences. Phase 3 adds
`DatasetManifest` and `ReportManifest`:

- a dataset's `manifest_hash` covers dataset ID, scenario/seed/split, scenario/noise/config/
  split hashes, code version, lock hash, counts, file hashes, truth hash, source sequences and
  schema/feature versions; `generated_at` is excluded;
- a report manifest records the dataset manifest hash, truth hash, metrics hash, tolerance
  version, noise-profile hash, code version and lock hash;
- `truth_hash` is SHA-256 over canonical injection and episode rows, so changing one sealed
  truth row changes the dataset truth hash.

Wall-clock `generated_at` is excluded from both manifest hashes.

Evaluation replays a cached dataset in canonical order (`occurred_at`, `source_id`,
`source_seq`, `event_id`). Arrival disorder, lateness and recovery remain Phase 2 live-path
tests; the evaluation harness uses `canonical_order=True` and occurrence-time ticks so the
canonical result is not perturbed by delivery timing and the 10-minute budget is achievable.

## 6. Reproducibility boundary

Bit-identical results are promised inside the pinned reference container. Outside it,
agreement is within documented tolerances; cross-CPU floating-point identity is not
guaranteed. Quantize model scores before policy comparison and record near-ties before the
deterministic tie-break.

### 2.4 Phase 7 campaign, archive and replay scopes

Phase 7 adds evaluation and recovery evidence without changing the canonical action log.

| Hash | Input | Excludes |
|---|---|---|
| Protocol | canonical `phase7_protocol.v1` mapping | nothing; the frozen values are the contract |
| Campaign matrix | canonical `phase7_campaign.v1` mapping | nothing |
| Campaign manifest | protocol/matrix/config/dataset/artifact/code/lock/cell hashes | `generated_at`, `elapsed_seconds` and per-cell wall-clock timings |
| Cell ID | campaign ID, scenario hash, seed, noise hash, arm, code version | run order and completion order |
| Score file | canonical detector results plus joined labels | wall-clock fields |
| Pooled report | per-cell counts, intervals, design effect, gates | raw payloads, identities and free text |
| Archive file | Parquet bytes; SHA-256 stored in `ingestion.raw_event_archive` | none |
| Restore | archived event JSON and canonical hash; offsets preserved | original run mutation (never performed) |
| Recovery drill | append-only ledger row | nothing after insert |

The action log remains the finalized cases/evidence/shadow/plan/approval/control/outcome scope
from Phases 1–6. Campaign outputs are excluded from it; active artifact IDs and policy hashes
live in the campaign manifest, not retroactively in past logs. A two-replay check compares
the canonical action log, evidence/scores and state hashes and the campaign manifest hash
excluding wall-clock fields.
