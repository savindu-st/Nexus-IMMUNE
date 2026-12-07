# ADR-0019 — Case lifecycle, episode identity and suppression

- **Status:** Accepted
- **Date:** 2026-12-07
- **References:** architecture §4.2, §7.1, §7.3; `triage."case"`,
  `triage.case_link`, `triage.suppression`; `docs/triage.md` §2

## Context

Phase 1–4 created cases directly from alarms. They had the stable
`case_key = (run_id, gtin, location_key, archetype_family)` but no transition service, no
cooldown, no linked reopening and a database unique constraint that prevented a second
episode with the same key. Phase 5 needs one case per episode, historical closure and a
controlled way to reopen without mutating a closed decision.

## Decision

1. The architecture §7.1 transition matrix is enforced by a transition function and a
   database trigger. Invalid transitions are rejected.
2. While a case is active, compatible alarms attach evidence. `episode_count` increments only
   when a cooldown has passed and a distinct episode reopens the key.
3. A reopened case has a deterministic new `case_id` derived from the key and episode ordinal,
   `parent_case_id` and a `triage.case_link`. The closed case is historical and immutable.
4. `UNIQUE (run_id, case_key)` is replaced by a partial unique index over active statuses.
   Multiple closed episodes and one active episode can coexist.
5. `CLOSED_CONFIRMED` / `CLOSED_REJECTED` start cooldown. Alarms during cooldown are recorded
   as `triage.suppression` rows with reason and expiry, not as cases.
6. `SUPERSEDED` does not start cooldown. A correction after a completed action opens
   reconciliation instead of reversing stock.
7. `EXPIRED` is an explicit close reason and can re-enter triage as a linked case if evidence
   persists.

## Consequences

- Existing Phase 1–4 cases keep their IDs and hashes; episode 1 uses the original derivation.
- Case counts, evaluation matcher input and UI queues may include multiple historical cases
  with the same key; consumers use `case_id` and links, not key uniqueness.
- Cooldown/suppression and reopening need DB tests from an empty database.
