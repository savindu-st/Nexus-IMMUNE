# ADR-0009 — Trust boundaries and `sim_truth` isolation

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §3.1, §5.7, §11.2; migration `0007_roles_grants.py`

## Context

The most damaging failure in a simulated ML project is the detector learning the answer key.
A logical convention is not enough: the engine must be physically unable to read physical
truth, and the control writer must be the only holder of WMS write credentials.

## Decision

- **Engine (`immune_app`):** ingest, cases, approvals (create), audit append. No `DELETE`
  on the event log. **No grant on `sim_truth`.**
- **Control writer (`immune_control_writer`):** select approvals, insert/update
  `control_command`, insert/consume `approval_use`, append control events and audit entries.
  No approval updates, no event-log deletes, no truth.
- **Simulator (`immune_simulator`):** `USAGE, CREATE` on `sim_truth` only. No engine schema
  usage; it emits through the gateway and never writes engine projections.
- **Evaluation (`immune_eval`):** read-only truth and engine outputs; no writes.
- **Audit (`immune_audit`):** append and read `audit.audit_log` and
  `audit.approval_identity`; no update/delete. Only this role may read approver identity.
- **Read-only (`immune_readonly`):** cases and approvals only; no truth, no identity, no
  audit.
- **UI:** Query API only; no database credentials.
- **Approver identity:** the only deliberate personal data in the audit path, kept in
  `audit.approval_identity`; events, cases and evidence carry a role and approval reference
  only. It is never joined to inventory events.
- **No worker-level metrics:** no operator/employee/user/device identifiers in events; task,
  order, line and source references are per-run HMACs.

## Consequences

- Grant and role tests are part of the required database gate (DB-15, DB-16 and friends).
- Any new table must be added to the grant matrix and the tests.
- A pilot that introduces OIDC or a secret manager changes deployment configuration, not
  these boundaries.
