# ADR-0038 — React operator console with a Python BFF

- **Status:** Accepted
- **Date:** 2026-12-10
- **Scope:** Operator console runtime, frontend build, static delivery, console security boundary
- **Supersedes:** ADR-0031 runtime decision (stdlib server-rendered console). ADR-0031's
  read-only, API-only, no-decision-form and no-approver-identity decisions remain in force.
- **References:** `docs/ui-react-plan.md`, `docs/architecture.md` §11.6, D27,
  `docs/threat-model.md` T19, `src/immune/ui/server.py`, `frontend/`

## Context

Phase 8 delivered a dependency-free, server-rendered console. It proved the Query contract,
read-only boundary and demo flow, but its presentation had structural limits: a single
1,191-line module, no component or state model, silent section failures, lost run context on
navigation, and wide tables that overflowed on mobile. The owner asked for a React frontend to
raise the UI/UX quality.

A naive SPA would make the browser call the Query API directly. That would expose the demo role
or the pilot bearer token to the browser and weaken the trust boundary. The console must remain
read-only and must never hold approver identity.

## Decision

1. Build the console as a **React 19 + TypeScript SPA** with Vite, Tailwind CSS, TanStack Query
   and React Router. The source lives in `frontend/`; the Node toolchain is build/test-only.
2. Keep a **Python BFF/static host** (`src/immune/ui/server.py`) as the only browser-facing
   process. It serves the built SPA and proxies a regex-validated allowlist of Query/demo paths.
   The BFF chooses the viewer/admin role, holds `IMMUNE_QUERY_TOKEN`/file and never exposes it.
3. Keep the **read-only boundary**. No decision, approval, outcome or reconciliation form is
   added. Demo scenario control is the only mutation and remains demo-only, audited, idempotent
   and CSRF-protected.
4. Serve hashed assets with immutable caching; serve `index.html` and API responses with
   `no-store`. The CSP is tightened to `default-src 'none'; script-src 'self'; style-src 'self';
   font-src 'self' data:; connect-src 'self'; ...` with no `unsafe-inline`.
5. Build the frontend in a Docker multi-stage build and copy only `dist` into the runtime image.
   Node is **not** present in the deployed image.
6. Add `/plans` as an additive console route. The Query API, event contract, migrations, RBAC and
   database grants are unchanged.
7. Test the frontend with Vitest/Testing Library and the BFF with the existing Python `ui` and
   contract tests. CI installs Node 22 for the `ui` job.

## Consequences

- The console is materially more usable: component system, URL-driven filters/run, responsive
  case cards, per-section loading/error/empty states, theme switching, native disclosures and a
  first-class plans index.
- The project gains a Node build step and a lockfile. The demo still needs only Docker; local
  frontend development needs Node 22 and `npm ci`.
- The browser-facing surface is a BFF, not the Query API. The BFF allowlist and CSRF/role tests
  are now load-bearing security tests.
- The stdlib page renderers and their Python snapshot tests are replaced. The UI import rule
  (`immune.ui` imports only the stdlib and itself) and the UI-calls-API-only rule remain.
- A future decision form still requires a separate ADR and approval design; this ADR does not
  authorise one.
