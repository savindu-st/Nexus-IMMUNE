# ADR-0021 — Approval workflow and control-writer saga

- **Status:** Accepted
- **Date:** 2026-12-07
- **References:** architecture §7.5, §11.1–11.2; ADR-0006; `triage.approval`,
  `triage.approval_use`, `triage.control_command`; `docs/triage.md` §5–7

## Context

Phase 0–1 established immutable approvals, single-use reservations and a database trigger
that rejects unapproved control events. Phase 5 must complete the human approval workflow,
connect it to an idempotent WMS saga, record audit and offer a safe shadow mode without
changing the frozen event contract.

## Decision

1. Approval creation happens on the human decision, not at request time. The selected plan
   item is the proposed action; the server computes target/parameters hashes from it.
2. The API decision requires a triage role, a pseudonymous approver reference and an
   `Idempotency-Key`. Separation of duties and L3/L4 role rules are checked in the policy and
   the database.
3. Approver identity is stored only in the access-controlled `audit.approval_identity` table.
   Cases, evidence and Query responses carry role and reference only.
4. Approval TTL/SLA are event-time deadlines. A tick escalates at the SLA and expires at the
   deadline; there is no auto-approval.
5. The control command is the durable saga state. Pending/applied/failed/unknown/shadowed are
   command/audit states, not new event types. Control event hashes are written through a
   dedicated sink so the public gateway cannot set them.
6. Assisted mode reserves before the WMS call and consumes atomically with `control.applied`.
   Timeout/lost acknowledgement becomes `control.unknown`; query before retry. Restart
   reconciles every pending/unknown command first.
7. Shadow mode validates the binding and records what would have happened without reserving,
   consuming or calling the WMS. Assisted mode is opt-in and requires a go/no-go record.
8. A late correction after a completed action opens reconciliation; it never auto-reverses
   stock. Audit entries use the existing append-only hash chain.

## Consequences

- The database remains the final enforcement point for the zero-unapproved-write invariant.
- The event contract stays frozen; saga state is queryable through `triage` tables and audit.
- Shadow/assisted evidence and the go/no-go record are part of the Phase 5 gate.
