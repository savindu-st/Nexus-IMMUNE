# ADR-0006 — Approval binding and zero-unapproved-write enforcement

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §7.5, §11.1; `triage.approval`, `triage.approval_use`,
  `ingestion.enforce_control_approval()`

## Context

The product promise is that the engine never changes stock without a human approval. An
application-level check is necessary but not sufficient: a bug, a second writer or a
migration can bypass it. Approvals must be bound to the exact action, single-use and
time-limited, and separation of duties must be structural.

## Decision

1. `triage.approval` is immutable. It stores the binding
   `(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)`,
   the requester and approver references/roles, `expires_at` and `created_at`.
   Database checks enforce: L3/L4 only; requester ≠ approver; role compatible with level
   (L3: controller/QA/manager; L4: manager); admin cannot approve; action type compatible
   with level.
2. `triage.approval_use` has one row per approval (`approval_id` primary key). Insert
   requires `reserved_at < expires_at` and the command foreign key. Only the null-to-set
   `consumed_at` transition is allowed; all other updates and deletes are rejected. The
   trigger permits consumption after expiry when the reservation was made before it, as
   architecture §7.5 requires.
3. The control writer reserves before the WMS call and consumes atomically with
   `control.applied`. A second reservation for one approval is impossible by primary key.
4. A trigger on `ingestion.event_log` rejects a control event unless: approval exists in
   the same run; hashes match; an `approval_use` row exists and is consumed; the reservation
   preceded expiry; the action type matches; the role is allowed; requester ≠ approver; and
   no prior control event used the approval. A unique partial index protects the reuse rule
   under races.
5. `admin` is excluded from approval roles; the triage requester role is not an approver
   role. Approver identity is stored in `audit.approval_identity`, not on events/evidence.
6. The public gateway rejects control events. Only the control-writer path writes them.

## Consequences

- Negative tests are mandatory: unapproved insert, hash mismatch, expiry, reuse, self
  approval, admin approval, wrong role, immutable approval and reservation mutation.
- The database, not the application, is the final arbiter; application code may still
  pre-validate for a friendly error.
- Shadow mode must not reserve or consume approvals (Phase 5).
- A late correction after a control action never auto-reverses stock; it opens
  reconciliation.
