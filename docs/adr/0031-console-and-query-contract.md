# ADR-0031 — Operator console and Query API contract (Phase 8)

- **Status:** Accepted; **runtime decision superseded by ADR-0038** (React SPA + BFF).
  The read-only, API-only, no-decision-form and no-approver-identity decisions remain in force.
- **Date:** 2026-12-09
- **Scope:** Phase 8 console, Query v1 finalization, OpenAPI conformance
- **References:** architecture §3.2, §10; ADR-0007; `contracts/openapi/query.v1.yaml`;
  `contracts/openapi/demo.v1.yaml`; `docs/api-errors.md`

## Context

The Phase 5 UI was a minimal server-rendered page. The Query API had 30+ handlers but no
executable conformance check against the committed OpenAPI document, and some collection
endpoints used raw integer cursors or filtered after pagination. The pilot needs a reviewer
and an operator to read the queue, a case, its evidence, plans, learning and the audit trail
without reading Python.

## Decision

1. Keep the dependency-free, server-rendered, API-driven console. Do not add a browser build
   or Streamlit. The UI imports only the standard library and `immune.ui`. *(Runtime superseded
   by ADR-0038: a React SPA served by a Python BFF; the API-only and read-only constraints
   remain.)*
2. The Query API v1 remains additive. Cursor pagination is opaque, has a stable total order and
   returns `next_cursor: null` at the end. Malformed, stale or cross-run cursors return a 422
   RFC 7807 problem.
3. Every error path returns `application/problem+json` with `type`, `title`, `status`,
   `detail`, `instance`, `code` and `trace_id`. No stack trace, SQL, secret or raw payload is
   echoed.
4. `scripts/check_openapi.py` compares the FastAPI app's documented path/method set with the
   committed Query, gateway and demo documents, validates the documents and checks the named
   schemas and fields the UI reads. `tests/integration/contract/test_ui_contract.py` fails on
   an unknown UI path, a missing schema or a removed field.
5. The console is read-only for stock-changing decisions. Approvals and outcomes remain
   explicit API/CLI actions with an approver reference; the browser never holds or displays
   that identity.
6. A decision form is a post-pilot increment, not part of this phase.

## Consequences

- The UI contract is enforced in CI, so a route rename cannot silently break the console.
- The bounded configuration lists (detectors, learning status) remain complete documented
  lists; they are not cursor-paginated.
- No event contract, safety invariant or database grant changes.
