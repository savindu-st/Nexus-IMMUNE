# ADR-0007 — OpenAPI versioning, cursor pagination and RFC 7807 errors

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §3.3, §5.4, §11.2; `contracts/openapi/`

## Context

The UI must integrate against a contract, not the database. The engine's read models will
evolve, and a growing case list cannot use offset pagination: new cases arrive while a page
is being read, which duplicates or skips rows.

## Decision

- **Versioning:** URL major version (`/v1/...`); one gateway contract and one Query contract.
  The current major and the previous major remain supported after the first freeze. Breaking
  changes require a new URL major.
- **Gateway:** `POST /v1/events`, `/healthz`, `/readyz`, `/metrics`. Event syntax remains
  normative in JSON Schema; OpenAPI describes transport, errors and auth.
- **Query:** cases, case detail, evidence, plans and run metrics.
- **Pagination:** `limit` (1–100, default 20), opaque `cursor`, `next_cursor`; stable
  ordering with a deterministic tie-break. Cursors are opaque; clients must not parse them.
- **Errors:** `application/problem+json` with `type`, `title`, `status`, `detail`,
  `instance`, `code`, `trace_id`, and optional safe extensions such as `invalid_fields`.
  Payload values and free text are never echoed.
- **Backpressure:** 429 and 503 carry `Retry-After`.
- **Auth:** demo mode uses an explicit `X-Immune-Demo-Role: ingest` header and is
  localhost-only. OIDC bearer auth is declared for the pilot. A deployment set to OIDC
  without a provider refuses ingest with `AUTH_NOT_CONFIGURED`; it never falls back to open
  access.
- **Validation:** OpenAPI lint (`openapi-spec-validator`) and example validation against
  component schemas run in CI. The UI is validated against the Query contract in Phase 8.

## Consequences

- Cursor encoding is an implementation detail and can change without a major.
- Error `code` is the stable machine contract; `detail` is human-readable and may change.
- Approver identity is never exposed by the Query API; only role and an approval reference.
