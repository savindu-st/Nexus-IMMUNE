# ADR-0035 — Maintenance-window projection swap (Phase 8)

- **Status:** Accepted
- **Date:** 2026-12-09
- **Scope:** Phase 8 projection rebuild and pointer swap
- **References:** architecture §10; ADR-0028; `docs/runbook.md`

## Context

Phase 7 added a headless rebuild that verifies the state hash but never swaps a live
projection. The pilot needs a controlled way to move the read model after a rebuild without
claiming zero downtime.

## Decision

1. Rebuild the projection from the event log and compare the expected and actual state hashes.
2. `immune-maintenance swap --from ... --to ... --run-id ...` runs in a maintenance window. It
   verifies hash equality, optionally pauses for a configured quiesce interval, updates
   `twin.projection_pointer` in one transaction and records a `projection_swap` recovery drill
   with from/to revisions, expected/actual hashes, active revision and rollback flag.
3. `--rollback` moves the pointer back to the previous revision. The old projection is never
   deleted by the swap.
4. This is a maintenance-window operation, not a zero-downtime blue/green data migration. The
   documentation and the drill report say so explicitly.

## Consequences

- A hash mismatch refuses the swap; a failed swap is visible in the ledger, metric and alert.
- The event log remains the source of truth; a rebuild is always possible.
- A true zero-downtime swap would require a separate design and is not claimed here.
