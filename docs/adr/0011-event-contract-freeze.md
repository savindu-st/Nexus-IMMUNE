# ADR-0011 — Event-contract freeze and Phase 2 hash scopes

**Status:** Accepted
**Date:** 2026-12-06
**Companions:** ADR-0003 (event contract), ADR-0004 (canonical hashing), ADR-0010
(Phase 1 vertical slice)

## Context

Phase 2 is the event-contract freeze point. The Phase 1 schema was deliberately allowed to
evolve while the slice was proven. After the freeze, additive changes inside v1 are no longer
allowed: replay compatibility needs a major version and an upcaster. Phase 2 also intentionally
changes the canonical state scope by normalizing the twin, so the Phase 1 hash cannot be
silently reused.

## Decision

1. **Freeze event contract v1.** `contracts/events/v1-freeze.json` records the SHA-256 of every
   committed event schema. `tests/integration/contract/test_freeze.py` fails if a committed
   schema differs from the manifest. A schema change requires a new manifest produced by
   `make freeze-events`, an accepted ADR, and a version/upcaster plan once v1 is released.

2. **`serial` is an optional envelope field in v1.** It is needed to populate
   `twin.stock_serial`. It remains optional, so existing producers do not change. The field was
   added before the freeze and the schemas were regenerated together with the manifest.

3. **State hash is `twin.v2`.** The hash covers canonical `stock_balance`, `stock_serial`,
   `allocation`, `stock_lot`, `location`, `sku`, `obligation`, `confidence`, `graph_edge`,
   `state_revision` and `state_hash_version`. It excludes wall-clock fields, live revisions,
   arrival offsets, watermarks, source health, feature windows, task references and
   provisional-only records. Phase 1 hashes remain labelled `twin.v1` and are not claimed to
   equal v2.

4. **Action-log scope is explicit.** `finalized` is the default Phase 2 scope; provisional
   cases and provisional evidence are excluded. `fixed_arrival` is retained for Phase 1 replay
   tests and explicitly includes provisional records. A hash is never compared across scopes.

5. **The freeze is a gate, not a formality.** No Phase 2 twin change starts before the manifest,
   ADR and N-1 harness are green. The generated Pydantic models, JSON Schema files and fixtures
   move together.

## Consequences

- The Phase 1 action-log hash `5ed4125f…708f` remains the historical fixed-arrival value. The
  Phase 2 scenario has a different deliberate hash and version.
- A future schema change fails CI until the manifest/ADR is updated deliberately.
- A correction targeting a control event is rejected; reconciliation is required instead.

## Alternatives considered

- **Keep v1 additive forever.** Rejected: post-freeze additive fields break the committed
  replay assurance.
- **Reuse the Phase 1 state hash.** Rejected: normalized aggregates and the revision field
  are a different scope.
