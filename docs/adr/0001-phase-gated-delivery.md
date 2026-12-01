# ADR-0001 — Phase-gated delivery and no hard deadline

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** IMMUNE architecture team
- **References:** architecture §12; implementation plan §1

## Context

IMMUNE is a safety-critical reconstruction system. Its value depends on determinism,
auditability and a sealed evaluation, not on shipping a feature on a date. Calendar
deadlines encourage shortcuts that are expensive or impossible to retrofit: weak
approvals, hidden walls, truth leakage, non-reproducible replay.

## Decision

Phases are ordered by dependency and gated by exit criteria. There is no hard deadline.
A phase starts only when its prerequisites' evidence is accepted. Scope pressure is handled
by the pre-agreed cut order, never by cutting determinism, audit, recovery or the
zero-unapproved-write test.

Each phase gate attaches reproducible evidence: test output, a report or a recorded demo.
No gate passes on a demo alone.

## Consequences

- Delivery dates are communicated as phase progress, not as promises.
- The cut order is explicit and applied deliberately.
- Slower scope growth is accepted in exchange for a foundation that later phases can trust.
- Every phase report links the commands that reproduce its evidence.
