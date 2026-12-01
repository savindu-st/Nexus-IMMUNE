# ADR-0004 — Canonical JSON, hash algorithm and hash scope

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §4.5, §5.1; `docs/determinism.md`

## Context

Idempotency, snapshot equality, action-log replay and audit tamper evidence all depend on
two processes producing the same bytes for the same logical value. Floating point,
locale-dependent formatting and wall-clock fields make that impossible to guarantee.

## Decision

- **Canonicalization:** RFC 8785 JSON Canonicalization Scheme (JCS), UTF-8.
- **Digest:** SHA-256. Public hex form is lowercase; database hashes are `bytea` of 32 bytes.
- **Normalization:** UUIDs are lowercase strings; timestamps are UTC `Z` with trailing
  fractional zeros removed; decimals are fixed-scale strings with no exponent; enums are
  their wire values. **Floats are rejected** in hashed records; money is integer cents and
  quantities are `Decimal`.
- **Decimal context:** precision 28, rounding `ROUND_HALF_UP`; stored quantities are
  `Decimal(18,3)`, temperatures `(5,2)`.
- **Hash scope:**

| Hash | Inputs | Excludes |
|---|---|---|
| Event | envelope + payload | `ingested_at`, arrival metadata |
| State | canonical aggregate fields | `updated_at`, `live_updated_at` |
| Action log | ordered finalized cases, tasks, approvals, control commands, outcomes, evidence | wall-clock fields; provisional records |
| Audit entry | `prev_hash ‖ canonical payload` | nothing in the payload |

- **Audit:** the genesis hash is 32 zero bytes; each entry stores `prev_hash` and
  `entry_hash`; the database recomputes and verifies the chain.
- **Human decisions:** approvals, rejections and outcomes are events in canonical order and
  are replayed at the same position; wall-clock approval timestamps are excluded.
- **Seeds:** `seed_everything` seeds stdlib random (and NumPy/SimPy/scikit-learn when
  installed); `PYTHONHASHSEED=0` and single-thread BLAS variables are set in CI and images.

## Consequences

- Published JCS vectors and golden fixtures are part of the test suite.
- A field that is not in the hash scope can change without invalidating replay; this is
  intentional and documented per hash.
- Any new hashed record needs a scope decision and a mutation test.
