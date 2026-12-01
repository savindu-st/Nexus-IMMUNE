# Determinism and Hashing

**Scope:** Phase 0 harness and the Phase 1 vertical slice; expanded by the replay and
evaluation phases
**Normative decisions:** ADR-0004, ADR-0010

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

Human decisions are recorded as events in canonical order and injected at the same position
on replay. Wall-clock approval timestamps are excluded. Human decisions are never
re-derived.

The audit chain starts at 32 zero bytes. Each entry's `entry_hash` is
`SHA-256(prev_hash ‖ payload)`. The PostgreSQL trigger recomputes it; `audit.verify_chain(run_id)`
walks the run and checks for gaps and mismatch.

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

Run:

```bash
make test-golden
```

If a model change intentionally changes the canonical form, regenerate hashes with a
reviewed commit — never by weakening the test.

## 5. Run manifest

`immune/eval/manifest.py` records scenario, seed, noise profile and calibration version,
config hash, code version, container digests, dependency-lock hash, model artifact hashes,
event/feature schema versions, feature-window versions and source sequences. The skeleton is
generated now; Phase 3 fills datasets and artifacts. `generated_at` is wall-clock and is
excluded from the config hash.

## 6. Reproducibility boundary

Bit-identical results are promised inside the pinned reference container. Outside it,
agreement is within documented tolerances; cross-CPU floating-point identity is not
guaranteed. Quantize model scores before policy comparison and record near-ties before the
deterministic tie-break.
