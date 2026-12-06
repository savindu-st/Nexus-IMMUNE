# IMMUNE Threat Model — Phase 0

**Scope:** local demo and the Phase 0 skeleton. The pilot adds TLS, OIDC, a secret manager,
network segmentation and managed PostgreSQL backups/PITR.
**Assets:** the event log, physical truth (`sim_truth`), approvals and the control path,
audit integrity, and the privacy of the people behind warehouse work.

## 1. Trust boundaries

```text
 Sources / simulator ──► Gateway API ──► engine (immune_app) ──► PostgreSQL
                              │                                   ├─ ingestion/triage/audit
                              │                                   ├─ twin/learning/query
                              │                                   └─ sim_truth  (sealed)
                              └─ control writer (immune_control_writer) ──► WMS (Phase 5)
 UI ──► Query API only
 Audit sink (immune_audit) — append-only
 Evaluation (immune_eval) — read-only truth + engine outputs
```

- The simulator owns physical truth and **cannot** write engine schemas.
- The engine has **no** grant on `sim_truth` and no WMS credentials.
- The control writer is the only holder of WMS write credentials and the only role that
  reserves/consumes approvals.
- The UI never touches the database.
- The audit sink is append-only; approver identity is isolated and access-controlled.

## 2. Threats and controls

| # | Threat | Impact | Control | Evidence |
|---|---|---|---|---|
| T1 | A control event is written without a human approval | Unauthorised stock change | Trigger checks approval existence, binding hashes, consumption, expiry, action type and role; public gateway rejects control events | `test_control_event_without_approval_is_rejected`, `test_control_event_hash_mismatch_is_rejected`, `test_control_events_are_rejected_at_the_public_gateway` |
| T2 | An approval is reused for a second command | Extra stock change | One `approval_use` row per approval; consumed state is terminal; unique partial index on control events; trigger raises `APPROVAL_ALREADY_CONSUMED` | `test_approval_reuse_is_rejected`, `test_second_reservation_for_one_approval_is_rejected` |
| T3 | Requester approves their own action | Separation-of-duties failure | Ref equality check in policy and database; trigger repeats it | `test_requester_cannot_approve_their_own_action` |
| T4 | Admin approves a stock write | Privilege escalation | Role check constraint excludes `admin`; policy matrix forbids it | `test_admin_cannot_approve_a_stock_write` |
| T5 | Wrong role or level approves a control event | Unauthorised action | Level/action/role compatibility checks: L3 controller/QA/manager, L4 manager | `test_incompatible_level_action_role_combinations_are_rejected` |
| T6 | Approval is mutated after use or deleted | Covering tracks | Immutability triggers on `triage.approval`; one-way `approval_use` guard | `test_approvals_are_immutable`, `test_approval_use_is_immutable_except_consumption` |
| T7 | Approval expires, but a late reservation is accepted | Stale action | Reservation trigger requires `reserved_at < expires_at`; consumption may be later | `test_reservation_after_expiry_is_rejected`, `test_reservation_before_expiry_survives_late_consumption` |
| T8 | The detector learns the answer key | Invalid evaluation | Engine has no `sim_truth` grant or usage; eval is read-only; labels reject `sim_truth_eval` (Phase 6); Phase 3 `sim_truth` grants and immutability triggers | `test_engine_and_read_only_roles_cannot_read_truth`, `test_eval_role_reads_and_simulator_writes`, `test_truth_rows_are_immutable`, `test_no_cross_schema_foreign_keys` |
| T9 | Operator/device IDs or free text enter events | Privacy and worker-surveillance risk | Strict schemas, forbidden-key/free-text tests, HMAC references, no free-text fields | contract tests, `test_event_fixtures_have_no_forbidden_keys` |
| T10 | Audit rows are altered or deleted | No tamper evidence | Append-only trigger; hash chain verified on insert and by function; only `immune_audit` can read approver identity | `test_audit_rejects_updates_and_deletes`, `test_audit_chain_verifies` |
| T11 | Secrets enter the repository or image | Credential compromise | `.gitignore`, secret scan, no secrets in images, localhost-only demo password, external secret manager in pilot | `make security`, `.env.example` |
| T12 | Demo auth is silently insecure | Unauthorised ingest | Explicit `X-Immune-Demo-Role: ingest`; OIDC mode returns `AUTH_NOT_CONFIGURED` instead of open access | `test_demo_auth_is_explicit`, `test_oidc_mode_refuses_ingest_in_phase_zero` |
| T13 | Event sequence changes under the same key | Silent correction | Unique sequence + canonical hash comparison; 422 on changed bytes | contract test `test_idempotency_and_changed_sequence` |
| T14 | Unresolved correction target | Dangling evidence | `supersedes_event_id` must resolve in the run | `test_correction_requires_a_resolvable_target` |
| T15 | Engine deletes the event log | Loss of source of truth | No DELETE grant for `immune_app`; archive-before-retention is Phase 8 | `test_engine_cannot_delete_event_log` |

## 3. Approver identity exception

Events, cases and evidence carry **role and approval reference only**. The one deliberate
personal-data exception is the approver identity in `audit.approval_identity`, which is
separately granted and never joined to inventory events. This is documented because the
"no PII" promise means no operator/device identifiers and no worker-level metrics — it does
not mean there is no accountability for a stock write.

## 4. Local demo versus pilot

| Concern | Demo (Phase 0) | Pilot |
|---|---|---|
| Transport | localhost HTTP | TLS required |
| Auth | explicit demo header, localhost only | OIDC bearer tokens |
| Secrets | `.env`/Compose demo defaults | external secret manager |
| Database | single-node container | managed PostgreSQL, backups/PITR |
| Network | single host | segmented; control writer isolated |
| Audit anchor | local chain only | head hash anchored externally |
| Retention | 90 days, archive-before-delete | policy-driven, restore tested |

## 5. Residual risks

- Demo auth is not authentication; it is a deliberate localhost convenience. Do not expose
  the demo port beyond `127.0.0.1`.
- The database is the final enforcement point, but a superuser can disable triggers. In the
  pilot, application roles are not superusers and changes to triggers require change control.
- Phase 0 has no TLS, WMS integration, archive restore or PITR; these are Phase 8/pilot
  controls and are not claimed yet.
- A compromised gateway process can read events it ingests. The privacy controls limit what
  may enter the event log; they do not protect a fully compromised host.
