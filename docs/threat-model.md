# IMMUNE Threat Model — Phase 8 Pilot

**Scope:** demo and single-instance pilot: OIDC, TLS, file/env secrets, managed PostgreSQL,
retention/backup/PITR, the WMS adapters, the scenario player and the operator console.
**Assets:** the event log, physical truth (`sim_truth`), approval binding and the control path,
audit integrity and anchoring, backups, secrets and the privacy of warehouse workers.

## 1. Trust boundaries

```text
 Sources / simulator ──► TLS proxy ──► Gateway API ──► engine (immune_app) ──► PostgreSQL
                                           │                                  ├─ ingestion/triage/audit
                                           │                                  ├─ twin/learning/query
                                           │                                  └─ sim_truth (sealed)
                                           └─ control writer (immune_control_writer) ──► WMS
 OIDC IdP ──► bearer token ──► RBAC claim map ──► API
 Operator ──► console (API-only, read-only)
 Audit sink (immune_audit) ──► append-only anchor ledger + file/webhook
 Evaluation (immune_eval) ──► read-only truth + engine outputs
```

- The simulator owns physical truth and cannot write engine schemas.
- The engine has no `sim_truth` grant and no WMS credentials.
- The control writer is the only holder of WMS write credentials and the only role that
  reserves/consumes approvals.
- The UI never touches the database, never holds an approver identity and cannot approve.
- The audit sink is append-only; approver identity is confined to `audit.approval_identity`.
- The proxy is the only published pilot port; the application binds localhost.

## 2. Threats and controls

| # | Threat | Impact | Control | Evidence |
|---|---|---|---|---|
| T1 | Control event without a human approval | Unauthorised stock change | Trigger checks approval existence, binding hashes, consumption, expiry, action type and role; public gateway rejects control events | `test_approval_invariant.py` |
| T2 | Approval reuse | Extra stock change | One `approval_use` row; terminal consumed state; unique partial index; trigger raises `APPROVAL_ALREADY_CONSUMED` | DB invariant tests |
| T3 | Self-approval or admin approval | Separation-of-duties failure | Ref equality and role checks in policy and database | `test_triage_approval.py` |
| T4 | Wrong level/role/action | Unauthorised action | L3 controller/QA/manager; L4 manager; action/hash binding | DB invariant tests |
| T5 | Approval mutation or deletion | Covering tracks | Immutability triggers; append-only `approval_use` | DB invariant tests |
| T6 | Detector learns truth | Invalid evaluation | Engine has no truth grant; eval read-only; frozen v1 contract | `test_phase3_truth.py`, `test_grants.py` |
| T7 | PII, operator/device IDs or free text enter records | Privacy and worker surveillance | Strict schemas, forbidden-key tests, HMAC references, no free text | contract and privacy tests |
| T8 | OIDC token forgery or misconfiguration | Account takeover | Signature allowlist RS256/ES256; issuer/audience/expiry/nbf/iat; unknown `kid` refresh throttle; demo header refused in OIDC mode; fail closed | `test_oidc.py` |
| T9 | RBAC bypass through an unknown claim | Privilege escalation | Claim map denies unknown values; roles re-checked at each endpoint; separation of duties stays in policy and DB | `test_oidc.py`, triage API tests |
| T10 | Plaintext exposure | Credential/session theft | TLS at the pinned proxy; HSTS/CSP/nosniff/referrer policy; app localhost-only; demo stays localhost HTTP | `compose.pilot.yaml`, `ops/pilot/Caddyfile` |
| T11 | Secret leakage in logs, reports or images | Credential compromise | Env/file secret providers; missing required secret fails closed; secret scan; no token/password in fixtures or reports | `test_secrets.py`, `scripts/check_secrets.py` |
| T12 | Audit head rewrite or anchor deletion | Loss of audit integrity | Append-only audit log; `audit.anchor` rejects UPDATE/DELETE; head recomputation; mismatch is an incident and a drill row | `test_phase8_pilot.py` |
| T13 | Retention deletes unarchived data | Data loss | Dry-run default; separate maintenance credential; archive SHA verification; abort on archive failure; app role has no `DELETE` | retention tests + drills |
| T14 | Backup is corrupt or unverified | Unrecoverable loss | Custom dump SHA-256; restore into a fresh DB; event count, audit head, anchor and state hash verify; managed PITR documented | `pilot_backup.sh`, `pilot_restore.sh` |
| T15 | Projection swap loses data or claims zero downtime | Wrong read model / false confidence | Maintenance window, quiesce, hash equality, pointer transaction, rollback, ledger; no zero-downtime claim | `immune-maintenance swap` |
| T16 | WMS retry double-writes | Duplicate stock change | Stable external idempotency key; query-before-retry; 409 mapping; fake-WMS lost-ack test | `test_wms_adapters.py` |
| T17 | WMS credentials leak or are used without a site decision | Unauthorised real writes | Real writes require pilot env and explicit configuration; default shadow; ADR-0037 NO-GO; no token logging | `test_wms_adapters.py`, ADR-0037 |
| T18 | Scenario player deletes or rewrites history | Data loss / audit gap | Reset starts a new run and rewrites deterministic ids only; no delete path; every mutation audited; demo-only router | `test_scenario_player.py`, `test_demo_api.py` |
| T19 | Console CSRF or XSS | Unauthorised action / data theft | Read-only console; no decision form; React text escaping (no raw HTML); BFF path allowlist and CSRF token for demo mutations; strict CSP; self-hosted bundle and fonts; no external assets | Frontend tests, BFF CSRF/allowlist tests, UI contract |
| T20 | Approval identity exposed to the browser | Privacy breach | UI shows role and reference only; approver `sub` stays in the approval audit table | `test_privacy.py`, UI contract |
| T21 | Demo control API exposed in pilot | Unauthorised scenario control | Router mounted only when `IMMUNE_ENV=demo`; admin role and idempotency; 404 in pilot | `test_demo_api.py` |
| T22 | Dashboards reference missing signals | False operational confidence | CI parses alert rules and checks every metric against the registry | `test_observability.py` |

## 3. Residual risks

- **Real-WMS assisted writes are NO-GO.** A real-site shadow period and a superseding ADR are
  required. The adapter is contract-verified against a fake WMS only.
- **Managed PITR is not exercised here.** The local backup/restore drill is required; the
  managed drill is `not_run` until a managed instance exists.
- **Single instance, one warehouse.** No broker, cluster, autoscaling or multi-tenant routing.
- **Synthetic simulator.** Detector precision, count efficiency and profile-B shift findings
  remain published; the demo is not production evidence.
- **Lot-expiry ledger deferred.** Truth reconstructs quantity and negative-available
  differences only; the full physical/observed lot-expiry ledger is a separate increment.
- **Approver identity exception.** The OIDC `sub` is stored in `audit.approval_identity` and
  nowhere else. This is the only personal-data exception.
- **Docker/managed drills.** 50×/100× load and Docker notification/WMS-ack drills remain
  deferred by the project owner; the gate records the same partial status.
- **Anchor sink.** A file anchor is local evidence; a pilot requires an external sink or
  managed immutable store. Deleting both the database and the sink is outside the threat model.
