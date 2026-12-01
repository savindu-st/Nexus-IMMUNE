# ADR-0003 — Event contract source, strictness and N-1 evolution

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §5.1–§5.2; `docs/event-contract.md`

## Context

The event log is the source of truth. Unknown fields would let PII, free text or device
identifiers ride along unnoticed. A permissive contract would make replay and privacy
claims unverifiable. Producers need a stable contract while the schema still evolves
before the Phase 2 freeze.

## Decision

1. **Source of truth:** Pydantic boundary models in `immune.domain.events` are executable;
   JSON Schema files under `contracts/events/` are generated from them and drift-checked in
   CI. `clients` never edit generated schemas by hand.
2. **Strictness:** every event model uses `extra="forbid"`; unknown envelope and payload
   fields are rejected. No `operator_id`, `employee_id`, `user_id`, `device_id`, note or
   annotation fields exist. Quantities are decimal strings; floats, signs and non-UTC
   timestamps are rejected.
3. **Envelope:** `event_id`, `run_id`, `type`, `event_class`, `occurred_at`, `source_id`,
   `source_seq`, `schema_version` and a nullable `supersedes_event_id` are required.
   `schema_version` is per event type and currently `1`.
4. **Evolution:** current plus previous version (N-1) accepted; additive fields only within
   a major; breaking changes require a new major and an upcaster. The N-1 harness is tested
   with a synthetic v1/v2 pair until a second version exists. The schema freezes at the
   start of Phase 2.
5. **Idempotency:** `(run_id, source_id, source_seq)` is unique. Canonically identical
   duplicates succeed with `duplicate: true`; changed bytes on the same sequence are 422.
6. **Corrections:** a corrected re-export needs a new `source_seq` and a resolvable
   `supersedes_event_id`. Unresolved targets are 422.
7. **Control events:** the public gateway rejects them; only the control writer may write
   them, with a bound approval. The database enforces the binding.

## Consequences

- Adding a field is a contract change with a regenerated schema and a review.
- Unsupported versions fail loudly rather than being partially interpreted.
- The privacy gate is enforceable at the schema level.
- The event log is never rewritten; upcasters are a replay concern.
