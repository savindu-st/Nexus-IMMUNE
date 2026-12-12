# ADR-0036 — Deterministic demo scenario player (Phase 8)

- **Status:** Accepted
- **Date:** 2026-12-09
- **Scope:** Phase 8 turnkey demo, player state machine and demo control API
- **References:** architecture §13; ADR-0008; `docs/demo-video-script.md`;
  `contracts/openapi/demo.v1.yaml`

## Context

The Phase 7 Compose simulator was a stub: the database stayed empty unless a reviewer ran a
script. A turnkey demo needs seeded 7-day slices, deterministic replay, a small control surface
and a reset that never destroys the event log or audit trail.

## Decision

1. The **seed** job generates deterministic datasets through the existing Phase 3 simulator
   and writes a manifest (scenario, seed, event count, truth hash, manifest hash, code version,
   created time). It does not write the event log.
2. The **player** replays seeded events through `POST /v1/events` with the ingest demo role and
   deterministic IDs. Simulated time drives release; wall-clock speed is a display multiplier
   only and never enters a hash. The player persists `scenario_id`, `run_id`, status, offset,
   speed and elapsed simulated seconds in a JSON state file under `IMMUNE_STATE_DIR`.
3. The demo control API is mounted only when `IMMUNE_ENV=demo`. It requires the admin role,
   an `Idempotency-Key` and writes an audit entry for every start/pause/resume/reset. Reset
   starts a new run id and rewrites only deterministic IDs; it never deletes events or audit
   rows. In pilot mode the router is absent, so the paths return 404.
4. The UI proxies scenario mutations server-side with a CSRF token and the demo admin header;
   the browser never holds a token or approver identity.
5. Three 7-day scenarios (profile A, profile B, chaos) plus a legitimate control are committed.
   Profile A and B are reported separately; the Phase 7 shift finding is not merged.

## Consequences

- `docker compose up --build --wait` produces a populated read model without manual SQL.
- Two runs of the same scenario produce the same action-log and state hashes; a replay from
  offset zero is idempotent.
- Reset is a new run, not a deletion. Retention remains the only delete path and is
  archive-gated.
