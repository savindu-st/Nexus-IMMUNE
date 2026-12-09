# Assisted Mode and the Real-WMS Boundary

## Decision

- **GO** for assisted mode against the deterministic fake WMS, for test/demo only.
- **NO-GO** for real-WMS assisted writes. Default control mode is `shadow`.
- A real-site shadow period and a superseding ADR are required before any real write.
- A full physical/observed lot-expiry ledger is deferred (ADR-0037).

## External contract

```text
POST {base}/stock-commands
  Idempotency-Key: <command.idempotency_key>
  Authorization: Bearer <token>
  body: {command_id, action, target, parameters}
  -> 200/201 {status: applied|pending|failed|unknown, external_ref}
  -> 202 {status: pending, external_ref}
  -> 409 duplicate -> GET the key
  -> 5xx/429 -> retry with the same key

GET {base}/stock-commands/{idempotency_key}
  -> 200 {status, external_ref}
  -> 404 not found

GET {base}/tasks/{task_ref}
  -> 200 {expected_gtin}
  -> 404/401/403/timeout -> degraded mode, no substitution
```

Mapping:

| Result | State | Action |
|---|---|---|
| 2xx / `applied` | `APPLIED` | consume the approval, append the bound control event |
| 202 / `pending` | `PENDING` | reconcile later |
| 409 duplicate | query and map | never write twice |
| 5xx/429 | retry same key, then `UNKNOWN` | reconciliation |
| timeout / reset / malformed | `UNKNOWN` | query before retry; reconcile if unresolved |
| 401/403 | `FAILED` | fix credentials; no retry |
| 404 task | read degraded | no substitution; record the degradation |

The adapter never logs a payload, token, target hash or parameters hash. Credentials come
from the `SecretProvider`.

## Shadow period

The local harness (`scripts/phase8_assisted_shadow.py`) records:

- zero unapproved writes and zero control events in shadow;
- 100% evidence cards on its control run;
- shadow/assisted parity (same command, same processed count; shadow `SHADOWED`, assisted
  `APPLIED`);
- a single external write with the stable idempotency key;
- adapter/config/code hashes;
- `real_site_shadow: not_run` when no site exists.

A real-site period must record the same signals plus approval SLA (due vs decided), no
double-write, retry/reconciliation counts and the exact site adapter/config. Until then,
real-WMS assisted writes remain **NO-GO** and the report says so.

## Enabling and rollback

- Shadow is the default. Assisted mode is opt-in via the control policy and
  `IMMUNE_CONTROL_MODE=assisted`, followed by a restart. It is never enabled by omission.
- Rollback is configuration-only: set `IMMUNE_CONTROL_MODE=shadow` and the policy mode to
  `shadow`, then restart the control writer.
- A timeout/lost acknowledgement is `UNKNOWN`; query before retrying. A second command for one
  approval is rejected by the database regardless of the adapter.

## What the pilot package may claim

The adapter contract is verified against the fake WMS. The pilot package may claim that the
control safety chain is unchanged, the external idempotency and query-before-retry behaviour
is tested, and real writes are disabled. It may not claim real-WMS production readiness.
