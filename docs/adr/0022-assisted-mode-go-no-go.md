# ADR-0022 — Assisted-mode go/no-go (Phase 5)

- **Status:** Accepted; extended by [ADR-0037](0037-assisted-mode-and-lot-expiry.md)
- **Date:** 2026-12-07
- **Owner:** Project owner
- **Scope:** Phase 5 triage/control, deterministic stub WMS only
- **References:** architecture §7.5, §11.1–11.2; ADR-0006; ADR-0021; `docs/triage.md` §6;
  `docs/phases/phase-5-report.md`

## Context

Phase 5 implements two control modes. Shadow validates the approval binding and records
`control.shadowed` without reserving or consuming the approval and without calling the WMS.
Assisted reserves before the WMS call, consumes the approval atomically with `control.applied`,
and records `unknown` plus reconciliation on timeout or lost acknowledgement.

The architecture requires a shadow period with zero invariant violations, approval SLA met and
precision parity with shadow before assisted mode is enabled, and requires the go/no-go to be
documented (architecture §7.5; Phase 5 exit gate).

The only WMS available in Phase 5 is the deterministic stub. There is no real HTTP adapter, no
credentials, no external idempotency/query-before-retry contract and no live shadow-period
measurement.

## Decision

1. **GO** for assisted mode against the deterministic stub, for demo and test use only.
2. **NO-GO** for assisted writes to a real WMS. Real-WMS assisted mode remains disabled until:
   - Phase 8 provides a real WMS adapter with credentials and a documented idempotency key and
     query-before-retry contract;
   - a measured shadow period on that adapter shows zero invariant violations;
   - approval SLA is met and shadow/assisted precision parity holds;
   - a new ADR supersedes this one.
3. The default control mode remains `shadow`. Assisted mode is opt-in; it is never enabled by
   omission or by falling back to a default.
4. Stub-assisted runs require both `configs/policy/control.v1.yaml` (`mode: assisted`, because
   the API stamps the command mode from this file) and `IMMUNE_CONTROL_MODE=assisted` for the
   control writer, followed by a restart/rebuild of both. Rollback is the reverse and is
   configuration-only.
5. Stub-assisted evidence is test evidence only. It does not satisfy the real-WMS criteria and
   must not be described as production readiness.

## Evidence

| Criterion | Required | Evidence | Result |
|---|---|---|---|
| Zero unapproved writes | DB trigger rejects control events without a bound approval | `test_approval_invariant.py` **25 passed** | Pass |
| Binding, single-use, reuse, expiry, self/admin approval | Policy and database reject | `test_triage_approval.py`; `approval_use` trigger | Pass |
| Shadow mode | No reserve, no consume, no WMS call | `test_shadow_mode_does_not_reserve_or_call_wms` | Pass |
| Assisted mode (stub) | Consume approval and write bound control event | `test_assisted_mode_consumes_approval_and_writes_control_event` | Pass |
| Timeout / lost acknowledgement | `control.unknown`, reconciliation, no consumption | `test_timeout_opens_reconciliation_without_consuming_approval` | Pass |
| WMS failure | `control.failed`, reconciliation | `test_failed_wms_opens_reconciliation` | Pass |
| Audit chain | `audit_chain_ok=true` | Compose `/v1/runs/{run_id}/audit/verify` | Pass |
| Database invariants | 75 DB tests at head `0016` | `pytest -m db tests/integration/db` | Pass |
| Full Phase 5 gate | `make verify-phase5` | final line `Phase 5 verification complete ...` | Pass |
| Compose | Six healthy services and probes | `immune:phase5`, `0016 (head)` | Pass |
| Approval SLA | Measured on a live shadow period | Not measured on a live feed | Not met |
| Precision parity, shadow vs assisted | Measured on the live shadow period | Not measured; the stub does not change stock | Not met |
| Real WMS idempotency | Adapter contract exists | No real adapter or credentials yet | Not met |

## Consequences

- The Phase 5 gate closes with a split decision: stub-assisted GO, real-WMS NO-GO.
- The demo stays in shadow mode; a stub-assisted demo is a controlled, reversible test.
- Real-WMS assisted writes remain blocked. Phase 8 must provide the adapter and measurements and
  supersede this ADR before any real write.
- No event-contract, safety-invariant or database-grant change is involved.
