# ADR-0010 — Phase 1 vertical-slice decisions

**Status:** Accepted
**Date:** 2026-12-01
**Companions:** ADR-0003 (event contract), ADR-0004 (canonical hashing), ADR-0005 (schemas
and migrations)

## Context

Phase 1 must prove one complete path — simulator event to case and evidence — with a stable
replay hash, without pulling Phase 2 time semantics or Phase 5 triage into the slice. The
slice therefore needs explicit, minimal choices for deterministic IDs, twin persistence,
evidence immutability, shadow control and the hash scope.

## Decision

1. **Simulated identity is derived, not random.** Events use UUIDv5 over
   `(run_id, source_id, source_seq)`. Obligations, alarms, cases, evidence versions and
   shadow actions use derived UUIDv5 namespaces rooted in the same constant
   (`domain/ids.py`). A replay therefore reproduces every identifier.

2. **The twin is a snapshot-backed cache in Phase 1.** `TwinProjection` is a pure ordered
   fold over the event log; `TwinState` is canonicalized to JCS bytes and stored in
   `ingestion.state_snapshot` under `aggregate_type = twin_state`. Phase 2 replaces the
   projection with normalized twin tables and watermarks; the snapshot/cursor contract is
   already exercised.

3. **Arrival offsets are excluded from state hashes.** `event_offset` is transport metadata
   (architecture §4.1). In-memory offsets are per run; PostgreSQL offsets are global. The
   canonical twin state and evidence state hashes must agree across adapters, so offsets live
   in snapshot metadata rather than in hashed state. This is a direct application of the
   existing determinism rule, not a new hash scope.

4. **Evidence is immutable and append-only.** A receipt opens a putaway obligation; an
   overdue obligation from a healthy source raises one provisional `phantom_receipt` alarm;
   one alarm produces one case (stable `case_key`) and one initial evidence version. Evidence
   is written once per `(case_id, version)` and once per `(case_id, obligation_id,
   reason_code)`, so replaying a tick cannot mint a second card. PostgreSQL triggers reject
   updates and deletes. Cards carry `state_revision`, `aggregate_version`, `state_hash`,
   event IDs and the versioned policy.

5. **Shadow control records intent without an approval.** `triage.shadow_action` records the
   L2 count that would have been proposed and hard-codes `execution_mode = shadow`,
   `approval_reserved = false`, `approval_consumed = false` and `wms_called = false`. It is
   not a control event and never enters the approval path.

6. **The Phase 1 action-log hash uses the fixed-arrival scope.** The slice has one writer and
   a deterministic stream, so provisional case/evidence records are included; wall-clock
   fields are excluded. Phase 2 introduces finalized-only default hashing with watermarks.

7. **Gateway rejection is recorded without payloads.** `ingestion.ingest_reject` stores a
   SHA-256 of the raw body and enumerated reason codes only; the raw payload is never stored.

## Consequences

- Two runs of the phantom-receipt scenario produce the same action-log and state hashes; the
  in-memory and PostgreSQL adapters agree after migration `0010`.
- A restart can load the latest snapshot and continue; a crash between snapshot and cursor
  is safe because the snapshot is ahead and the processor resumes from its offset.
- Phase 2 must keep the same canonical fields when it normalizes twin storage, or deliberately
  version the state-hash scope.
- Phase 5 replaces the shadow record with the full `control.pending`/`control.applied` saga;
  the Phase 1 record is intentionally not an approval.

## Alternatives considered

- **Random UUIDv7 for cases/evidence in the demo.** Rejected: replay hashes would differ.
- **State hash including event offsets.** Rejected: offsets differ across adapters and are
  explicitly transport-only.
- **Opening a case directly from the receipt.** Rejected: the slice must prove the overdue
  obligation and source-health path, not just event handling.
- **Writing shadow actions into the case metadata.** Rejected: the record must be queryable
  and auditable as its own immutable row.
