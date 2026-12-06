# ADR-0013 — Canonical ordering, snapshot checkpoints and correction replay

**Status:** Accepted
**Date:** 2026-12-06
**Companions:** Architecture §4.4, §4.5; ADR-0004; ADR-0011

## Context

Late events and corrections must converge to the same canonical state as an ordered replay
without unbounded work or mutating audit history. The Phase 1 snapshot had only an arrival
offset, which is not sufficient to choose a replay base across sources.

## Decision

1. **Canonical order is fixed.**
   `(occurred_at, source_id, source_seq, event_id)` with bytewise strings, numeric
   `source_seq` and canonical UUID bytes. Arrival offsets are transport metadata.

2. **Corrections append and never mutate.** An accepted correction carries a new
   `source_seq` and a resolvable `supersedes_event_id`. The original remains in the log. The
   effective canonical stream drops superseded events; a chain resolves to its last
   correction. A correction targeting a control event is rejected and requires reconciliation.

3. **Snapshots carry a canonical checkpoint.** `ingestion.state_snapshot` records
   `state_hash_version`, `last_canonical_key` and `canonical_occurred_at` beside the offset.
   A snapshot never claims an offset ahead of its writer's committed cursor. Snapshot metadata
   is excluded from the state hash.

4. **Correction replay is bounded.** The replay base is the latest valid snapshot before the
   trigger and the superseded event. `max_correction_replay` defaults to seven days. Beyond it,
   or when no valid snapshot exists, the correction records `BOUND_EXCEEDED` and an archive
   rebuild is required; Phase 2 does not silently replay unbounded history.

5. **Correction records are append-only.** `twin.correction`, `twin.correction_effect` and
   `twin.correction_window` are immutable at the database. They carry old/new state hashes,
   a deterministic diff hash, affected feature windows and the `plan_revision_required` /
   `reconciliation_required` downstream hooks. No stock is auto-reversed.

6. **State and cursor commit together.** A batch commits touched normalized aggregates, the
   canonical checkpoint, the cursor and metrics in one transaction where supported. A kill
   between snapshot and cursor is safe; the next run replays from the snapshot.

## Consequences

- A late correction and a full canonical replay produce the same state hash.
- Same input and snapshot produce the same correction ID and diff hash.
- A correction after a control action records a reconciliation flag, never a reversal.
- The archive-backed rebuild beyond the bound is a Phase 7 follow-up, documented explicitly.
