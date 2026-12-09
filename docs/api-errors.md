# API Errors — RFC 7807 Catalogue

Every failure returns `application/problem+json` with:

```json
{
  "type": "https://immune.local/problems/invalid-cursor",
  "title": "Invalid cursor",
  "status": 422,
  "detail": "The cursor is opaque; use next_cursor from the previous page.",
  "instance": "/v1/cases",
  "code": "INVALID_CURSOR",
  "trace_id": "..."
}
```

`type` is stable, `code` is stable for clients, `trace_id` identifies the log entry and `detail`
never contains a stack trace, SQL, secret or raw payload.

## Catalogue

| Status | Code | Meaning | Client action |
|---|---|---|---|
| 400 | `INVALID_JSON` | The body is not JSON | Fix the body |
| 400 | `INVALID_CURSOR` | Obsolete alias; malformed cursors now use 422 | Use `next_cursor` |
| 401 | `AUTH_REQUIRED` | No OIDC bearer token | Authenticate |
| 401 | `AUTH_INVALID` | Token rejected (signature, issuer, audience, expiry, algorithm, role) | Obtain a valid token |
| 401 | `DEMO_ROLE_REQUIRED` | Demo ingest header missing | Send the explicit demo header |
| 401 | `DEMO_READ_ROLE_REQUIRED` | Demo read header missing | Send the explicit demo header |
| 401 | `APPROVER_REF_REQUIRED` | Demo decision missing the approver reference | Send a pseudonymous reference |
| 403 | `ROLE_REQUIRED` | Authenticated principal lacks the role | Use a permitted role |
| 403 | `TRIAGE_ROLE_REQUIRED` | Only controller/QA/manager may decide | Use a triage role |
| 403 | `MANAGER_ROLE_REQUIRED` | Manager-only action | Use a manager |
| 403 | `CONTROLLER_ROLE_REQUIRED` | Controller-only audit label | Use a controller |
| 403 | `INGEST_ROLE_REQUIRED` | Principal may not submit events | Use the ingest/admin role |
| 403 | `CONTROL_PATH_REQUIRED` | Control event submitted to the public gateway | Use the control writer with a bound approval |
| 404 | `NOT_FOUND` | Unknown route or resource | Fix the path |
| 404 | `CASE_NOT_FOUND` / `PLAN_NOT_FOUND` / `APPROVAL_NOT_FOUND` / `RUN_NOT_FOUND` | Missing resource | Re-read the queue |
| 405 | `METHOD_NOT_ALLOWED` | Wrong method | Use the documented method |
| 409 | `AGGREGATE_VERSION_CONFLICT` | `expected_case_version` is stale | Re-read the case and retry |
| 409 | `APPROVAL_EXPIRED` / `APPROVAL_ALREADY_CONSUMED` | Approval is no longer usable | Create a new plan/approval |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Event body is not `application/json` | Fix the content type |
| 422 | `REQUEST_VALIDATION_ERROR` | Body/query does not satisfy the contract | Fix the named fields |
| 422 | `INVALID_EVENT` | Event violates the frozen contract | Fix the event |
| 422 | `EVENT_SEQUENCE_CONFLICT` | Same `(run_id, source_id, source_seq)` changed bytes | Never mutate an event |
| 422 | `INVALID_STATUS` / `INVALID_RUN_ID` / `INVALID_CURSOR` | Bad filter or opaque cursor | Use a documented value / `next_cursor` |
| 422 | `IDEMPOTENCY_KEY_REQUIRED` / `INVALID_IDEMPOTENCY_KEY` | Mutation missing or oversized key | Send one `Idempotency-Key` |
| 422 | `INVALID_APPROVER_REF` | Reference is not a single short token | Fix the reference |
| 422 | `CONTROL_CORRECTION_REJECTED` / `SUPERSEDES_TARGET_NOT_FOUND` / `UNSUPPORTED_SCHEMA_VERSION` | Correction/contract failure | Follow the correction runbook |
| 429 | `RATE_LIMITED` | Too many requests (reserved) | Honour `Retry-After` |
| 500 | `INTERNAL_ERROR` | Unexpected failure | Retry once; quote `trace_id` to the operator |
| 503 | `NOT_READY` | Database unavailable | Wait and retry; check `/readyz` |
| 503 | `AUTH_NOT_CONFIGURED` / `SECRET_MISSING` | Pilot auth/secret misconfiguration | Fix configuration; do not bypass |
| 503 | `NOT_READY` / `AUTH_NOT_CONFIGURED` | Startup is fail-closed | Fix the dependency |

## Pagination

- `limit` is 1–100 for most collections; learning fitness/memory allow up to 200 and audits
  up to 500.
- `cursor` is opaque. Pass `next_cursor` unchanged; `null` means the end.
- A malformed, stale or cross-run cursor is 422 `INVALID_CURSOR`, not 500.
- Bounded configuration lists (detectors, families, status) are complete documented lists.

## Idempotency

`POST /v1/cases/{id}/decision`, `/outcome`, learning mutations and demo scenario mutations
require `Idempotency-Key`. A replay with the same key and body returns the original result; a
changed body for the same key is rejected as a contract violation.

## Examples

A stale decision:

```http
POST /v1/cases/0192.../decision
Idempotency-Key: decision-1
X-Immune-Demo-Role: controller
X-Immune-Demo-Approver-Ref: reviewer-1
```

```json
{
  "type": "https://immune.local/problems/aggregate-version-conflict",
  "title": "Aggregate Version Conflict",
  "status": 409,
  "detail": "case version mismatch",
  "instance": "/v1/cases/0192.../decision",
  "code": "AGGREGATE_VERSION_CONFLICT",
  "trace_id": "..."
}
```

Re-read the case and retry with the current version.
