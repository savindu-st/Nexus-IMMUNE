# Phase 1 Backlog — Vertical Slice

**Status:** Complete (see [`phase-1-report.md`](phase-1-report.md))
**Goal:** prove one complete path from simulator event to case, in-process, with a stable
replay hash.

**Outcome:** all P1.1–P1.12 items are delivered, one scenario runs end to end, the replay
hash is stable across two runs and the in-memory and PostgreSQL action logs agree.

## Scenario: phantom receipt

A seeded seven-day slice contains a receipt at `DOCK-1` with no physical putaway. The
observed record shows stock at the dock; the physical world does not. The twin opens a
putaway obligation, the deadline passes, and the innate rule opens one case with an
evidence card.

## Work items

| ID | Item | Acceptance |
|---|---|---|
| P1.1 | Minimal simulator physical + scan layers | Deterministic UUIDv5 IDs; simulator-backed `Clock`; events enter through the gateway; no engine-schema writes |
| P1.2 | Gateway validation and append | Contract validation, idempotency, rejection path, run creation |
| P1.3 | Minimal twin projection | Receipt/putaway stock at location; `available = on_hand − allocated`; dock quantity |
| P1.4 | Putaway obligation | Opened by receipt, deadline policy, closes on putaway, overdue classification |
| P1.5 | Innate rule `phantom_receipt → overdue_putaway` | Fires only on an overdue obligation from a healthy source; provisional flag |
| P1.6 | Case + evidence card | One case for the episode; immutable evidence with state revision, aggregate version and state hash |
| P1.7 | Stub control writer (shadow) | Records what would have happened; does not reserve/consume an approval or call a WMS |
| P1.8 | Query API surface | Case list/detail and evidence from the Query contract; no database access from UI |
| P1.9 | Minimal UI | Queue, case detail, evidence, provisional/final marker |
| P1.10 | Snapshot/cursor | State delta and cursor per batch; restart replays; in-memory and PostgreSQL hashes agree |
| P1.11 | Metrics | Ingest rate and processing latency (`live_updated_at − ingested_at`) |
| P1.12 | Replay test | Two runs produce the same canonical action-log hash |

## Exit criteria

- One scenario runs end to end from simulator event to case and evidence.
- Replay hash is stable across two runs.
- Clock adapter and snapshot/cursor work; restart recovers.
- In-memory and PostgreSQL action-log hashes agree.
- No unapproved stock write is possible; shadow mode reserves nothing.
- The event contract and port interfaces remain backward compatible.

## Out of scope

Watermarks, corrections, adaptive detection, real WMS writes, learning, full triage,
multiple archetypes, pilot auth/TLS. Do not add them to this slice.
