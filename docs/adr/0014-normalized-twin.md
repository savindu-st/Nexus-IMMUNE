# ADR-0014 — Normalized twin storage and Phase 1 migration

**Status:** Accepted
**Date:** 2026-12-06
**Companions:** ADR-0010; Phase 2 migration `0011_twin_normalized`

## Context

Phase 1 stored the twin as one `twin_state` JSON snapshot. Phase 2 needs queryable stock,
serials, allocations, lots, locations, SKUs, obligations, confidence, graph edges, source
health and feature windows, while retaining deterministic replay and the Phase 1 oracle.

## Decision

1. **Normalized tables are authoritative in Phase 2.** Migration `0011_twin_normalized` adds
   the tables named in architecture §5.3. `twin.aggregate_state` and
   `ingestion.state_snapshot` remain the recovery checkpoint and the Phase 1 test oracle; they
   are not a second production writer.

2. **The Phase 1 projection remains a test oracle.** `TwinProjection` continues to validate the
   slice. `TwinProjectionV2` is the production event-time fold. Shared quantity and policy
   rules are kept aligned by tests; the Phase 1 hashes are labelled `twin.v1`.

3. **One writer per aggregate and explicit versions.** Normalized rows carry aggregate
   versions. A stale write is an error, never a silent overwrite. The database remains the
   final enforcement point for evidence immutability, approval binding and audit append-only.

4. **Corrections update current rows, not history.** Normalized aggregates reflect current
   canonical state; correction and evidence records are append-only. Obsolete zero-quantity
   rows may remain because the engine role has no DELETE grant on twin tables.

5. **Least privilege is preserved.** `immune_app` receives SELECT/INSERT/UPDATE on current
   twin rows and SELECT/INSERT on append-only correction/window/obligation-event rows. It
   receives no DELETE. `immune_readonly`, `immune_eval` and `immune_control_writer` are
   read-only on twin data. No grant is widened from Phase 0.

6. **Recovery is checkpoint-based.** The runner writes the full canonical state, hash,
   canonical key, watermarks, corrections, feature windows and metrics atomically where the
   adapter supports it. In-memory adapters implement the same semantics.

## Consequences

- Query/UI reads can use normalized rows and the Query API without a new writer.
- A migration from Phase 1 does not drop the old snapshot table; rollback is expand/contract.
- Correction history is auditable and immutable; current state is rebuildable from the log.
