# IMMUNE — React Operator Console: Implementation Plan

| Field | Value |
|---|---|
| Status | **Implemented and locally verified** (2026-12-11); Docker/Compose gate pending |
| Date | 2026-12-10 |
| Supersedes | The runtime/CSP parts of [`docs/ui-redesign-plan.md`](ui-redesign-plan.md); its design tokens, page specs and accessibility rules remain the visual reference |
| Scope | `frontend/`, `src/immune/ui/`, UI tests, Docker/CI/Makefile, console docs |
| Runtime | React 19 SPA + Python BFF/static host; browser holds no API token or approver identity |
| Contracts | No event, Query, OpenAPI, migration or database change. All API access remains through the Query/demo API |
| Gate | Post-Phase-8 increment; **not** a new phase gate |
| Decision record | [ADR-0038](adr/0038-react-operator-console.md) |

> The owner chose a React frontend for a materially better operator experience. This plan keeps
> the safety properties of ADR-0031 — read-only, API-only, no approver identity in the browser,
> no raw payloads — while replacing the server-rendered HTML with a typed single-page app. A
> small Python BFF serves the built assets and proxies the allowlisted Query/demo calls with
> server-side roles and credentials. The browser never talks to the database and never receives
> a bearer token.

---

## 1. Why React

The stdlib console proved the data flow and contract, but its presentation has structural
limits: every page is a stack of tables and definition lists, sections silently disappear on
API failure, filters reset the run, wide tables overflow on mobile, and there is no component
or state model to build on. React gives us:

- a real component system and typed API models;
- URL-driven filters, pagination and run context;
- per-section loading, error and empty states;
- a responsive table/card switch instead of horizontal overflow;
- accessible disclosures, theme switching and copy actions;
- a testable frontend (Vitest + Testing Library) alongside the existing Python contract tests.

The trade-off is a build step and a Node toolchain. That is accepted by the owner and isolated:
Node runs only at build/test time; the deployed image has no Node runtime.

---

## 2. Architecture

```text
browser
  │  same-origin /ui-api/*  (JSON, CSRF header on mutations)
  ▼
Python BFF  (src/immune/ui/server.py)
  │  allowlisted paths, server-side role/token, no CORS
  ▼
Query API / demo API  (FastAPI)
  │
  ▼
PostgreSQL and domain services

Python BFF also serves:
  /            -> built index.html
  /assets/*    -> hashed JS/CSS/font assets (immutable cache)
  /healthz     -> liveness JSON
```

### 2.1 Trust boundary

| Concern | Stdlib console | React console |
|---|---|---|
| API access | Server-side proxy | **Same** server-side BFF allowlist |
| API bearer token | Server env/file, never browser | **Same**, never browser |
| Demo admin role | Server-side header | **Same**, BFF chooses role per endpoint |
| Approver identity | Never rendered | **Same**, never rendered or stored |
| CSRF | Hidden form field, server-verified | Token from `/ui-api/session` in `X-Immune-CSRF`, server-verified |
| Decision/approval form | Not present | **Not present** |
| Database access | None | **None** |

The BFF forwards only documented paths. The browser cannot choose an arbitrary upstream URL,
role, or token.

### 2.2 BFF surface

| Method | Path | Upstream | Role |
|---|---|---|---|
| GET | `/ui-api/session` | — | session metadata + CSRF token |
| GET | `/ui-api/v1/cases` | `/v1/cases` | viewer |
| GET | `/ui-api/v1/cases/{id}` | `/v1/cases/{id}` | viewer |
| GET | `/ui-api/v1/cases/{id}/evidence` | `/v1/cases/{id}/evidence` | viewer |
| GET | `/ui-api/v1/cases/{id}/tasks` | `/v1/cases/{id}/tasks` | viewer |
| GET | `/ui-api/v1/plans` | `/v1/plans` | viewer |
| GET | `/ui-api/v1/plans/{id}` | `/v1/plans/{id}` | viewer |
| GET | `/ui-api/v1/runs/{run}/approvals` | `/v1/runs/{run}/approvals` | viewer |
| GET | `/ui-api/v1/runs/{run}/alarms` | `/v1/runs/{run}/alarms` | viewer |
| GET | `/ui-api/v1/runs/{run}/watermarks` | `/v1/runs/{run}/watermarks` | viewer |
| GET | `/ui-api/v1/runs/{run}/metrics` | `/v1/runs/{run}/metrics` | viewer |
| GET | `/ui-api/v1/runs/{run}/audit` | `/v1/runs/{run}/audit` | viewer |
| GET | `/ui-api/v1/runs/{run}/audit/verify` | `/v1/runs/{run}/audit/verify` | viewer |
| GET | `/ui-api/v1/runs/{run}/learning/report` | `/v1/runs/{run}/learning/report` | viewer |
| GET | `/ui-api/v1/demo/scenarios` | `/v1/demo/scenarios` | admin |
| POST | `/ui-api/v1/demo/scenarios/{id}/{start,pause,resume,reset}` | same | admin, CSRF + idempotency key |

Path shapes are regex-validated; query parameters are filtered to
`run_id`, `status`, `archetype_family`, `cursor`, `limit`, `family`. Demo paths are absent in
pilot mode.

### 2.3 Static delivery

- Vite builds `frontend/dist`; the BFF serves it from `IMMUNE_UI_STATIC_DIR` (Docker:
  `src/immune/ui/static`; local default: `frontend/dist`, then `src/immune/ui/static`).
- Hashed `/assets/*` responses are `immutable`; `index.html` and API responses are `no-store`.
- SPA deep links (`/cases/...`, `/plans/...`) fall back to `index.html`.
- If the build is missing, the BFF returns a clear 503 page with the build command, not a stack
  trace.
- No Node runtime is present in the deployed image.

---

## 3. Stack

| Layer | Choice | Why |
|---|---|---|
| UI | React 19 + TypeScript 5.9 | Typed components; owner request |
| Build | Vite 7 | Fast, static output, no server runtime |
| Styling | Tailwind CSS 4 via `@tailwindcss/vite` | Token-driven utility styling; no runtime CSS-in-JS |
| Components | Small in-repo shadcn-style kit (`Button`, `Card`, `Badge`, `Table`, `Banner`, …) | No generated component sprawl; native semantics first |
| Data | TanStack Query 5 | Loading/error/refetch/invalidations without bespoke state |
| Routing | React Router 7 | URL-driven pages and filters |
| Icons | `@phosphor-icons/react` | Consistent vector family, tree-shaken |
| Fonts | `@fontsource-variable/inter`, `@fontsource-variable/jetbrains-mono` | Bundled, offline, no CDN |
| Tests | Vitest + Testing Library + jsdom | Fast DOM tests; no browser download in CI |
| API types | Hand-written TypeScript models mirroring the committed OpenAPI | The committed spec has a pre-existing duplicate `AuditPage` schema name that breaks code generation; the Python contract test remains the field lock |
| Lint | ESLint 9 + typescript-eslint + react-hooks | Standard React checks |

No component library runtime, chart library, CSS-in-JS or external asset is added.

---

## 4. UX direction

The visual system from [`ui-redesign-plan.md`](ui-redesign-plan.md) is retained:

- **Control-room Swiss**: dark-first, dense, high-signal, system-adjacent.
- One interaction accent (cyan); green/amber/red reserved for verified/warning/incident, always
  with icon and text.
- Inter for prose, JetBrains Mono for identifiers, hashes and numeric cells.
- 4/8 px rhythm, 13 px table text, 15 px body, 1 px borders, 6/10 px radii.
- Tokens verified for WCAG contrast; light theme uses the same semantic roles.
- No hover-only information, no colour-only status, no emoji icons.
- Native `<details>`, `<select>`, `<meter>` and buttons are preferred to custom widgets.

### 4.1 Shell

- Desktop: 240 px sidebar with brand, primary nav, environment badge, run switcher, theme
  toggle and a read-only statement.
- Mobile: compact top bar + horizontally scrollable nav; no focus-trapping drawer.
- Main column: page header, content, footer.
- Global states: session bootstrap skeleton, API-unavailable screen, per-section degradation.

### 4.2 Routes

| Route | Page |
|---|---|
| `/` | Queue command view: KPIs, filters, cases, approvals, source health, plans, alarms |
| `/cases/:caseId` | Case identity, decision, timeline, evidence, tasks, linked plan, run activity |
| `/plans` | Plan index with cursor pagination |
| `/plans/:planId` | Capacity ledger, selected/deferred/suppressed items |
| `/learning` | Learning/fitness, memory, checkpoints, audits, exploratory notice |
| `/audit` | Chain/anchor status, metrics, entries |
| `/scenarios` | Demo scenario player (demo mode only) |
| `*` | NotFound page |

Filters, run and pagination are URL search params (`run_id`, `status`, `archetype_family`,
`cursor`). Navigation preserves `run_id`.

### 4.3 Page behaviour

- **Queue**: six KPI cards; status/archetype filters with active-filter chips; responsive case
  table (cards below `md`); pending approvals; source health; plans; latest alarms; legend.
  Optional sections show a visible degraded banner instead of disappearing.
- **Case**: decision and timeline first, evidence cards with native disclosure for provenance,
  tasks, linked plan and explicitly run-wide activity.
- **Plans**: first-class index; detail page with humanised capacity keys, `<meter>` workload and
  disposition switcher with counts.
- **Learning**: exploratory framing, KPI cards, fitness/memory/checkpoints tables, censoring and
  audit coverage.
- **Audit**: status hero with three states (verified / pending / incident), chain and anchor
  cards, metrics strip, entries.
- **Scenarios**: status pills, run/offset/speed, start/pause/resume, reset behind a disclosure
  with an explicit warning; mutation errors inline.
- **Global**: manual refresh, window-focus refetch, theme toggle, copy-to-clipboard for IDs and
  hashes, skeleton loading, retryable error states.

---

## 5. Security and privacy

| Control | Implementation |
|---|---|
| Read-only | No decision/approval/outcome UI; demo control is the only mutation |
| No API secrets in browser | BFF holds `IMMUNE_QUERY_TOKEN`/file; browser only calls `/ui-api` |
| Roles | BFF selects viewer/admin; client cannot set `X-Immune-Demo-Role` |
| CSRF | Stable server token from `/ui-api/session`; `X-Immune-CSRF` required on POST |
| Idempotency | Client supplies `Idempotency-Key`; BFF requires and forwards it |
| Allowlist | Regex path validation; query/body parameter filtering |
| XSS | React escapes text; no `dangerouslySetInnerHTML`; no raw payload rendering |
| CSP | `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'` |
| Headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy` |
| Cache | `no-store` for HTML/API; immutable hashed assets |
| Pilot | Demo routes 404 and nav item absent when `IMMUNE_ENV != demo` |

No approver identity, free text, token, secret or raw event payload is rendered. The BFF logs
route/status/duration only.

---

## 6. Accessibility and responsive

- WCAG 2.2 AA: 4.5:1 text, 3:1 non-text, visible focus, 24 px targets.
- Skip link; one `h1`; landmarks; labelled inputs; `aria-current`; `aria-busy` on loading
  regions; `role="alert"` on incidents.
- Tables use `<caption>` and scoped headers; case table switches to cards on narrow screens.
- Native disclosures (`<details>`) for hashes, legends and reset confirmation.
- `prefers-reduced-motion` disables transitions; `forced-colors` keeps borders/focus.
- Responsive at 320/375/768/1024/1440; no page-level horizontal scroll.
- Theme toggle with `aria-label`; system/dark/light persisted in `localStorage`.

---

## 7. Testing and verification

| Layer | Command | Coverage |
|---|---|---|
| Frontend lint | `npm run lint` | TypeScript/React rules |
| Frontend types | `npm run typecheck` | `tsc --noEmit` |
| Frontend unit/DOM | `npm run test` | formatting, components, queue/case/audit/scenario states, a11y roles, theme |
| Frontend build | `npm run build` | production bundle + static assets |
| Python BFF | `make test-ui-python` | allowlist, CSRF, headers, static fallback, contract |
| Contract | `make test-contract` | OpenAPI paths/schema fields unchanged |
| Non-DB gate | `make test` | existing Python suite |
| Smoke | `make demo-up` / Compose | built SPA served at `:8501`, API/UI probes |
| Manual | browser | keyboard, 200 % zoom, 320 px, reduced motion, light/dark, print |

`make test-ui` runs frontend lint/typecheck/test/build and the Python BFF/contract tests. CI
installs Node 22 and runs `npm ci` in the `ui` job. No browser automation dependency is added.

---

## 8. Work breakdown

| Unit | Work | Acceptance |
|---|---|---|
| R0 | Plan, ADR-0038, BFF allowlist/contract, Node toolchain wiring | `make test-ui-python` green; allowlist rejects unknown paths |
| R1 | Scaffold Vite/React/TS/Tailwind; tokens; app shell; session/run/theme providers | Build succeeds; shell renders; session bootstrap works |
| R2 | Queue page with KPIs, filters, responsive cases, approvals, source health, plans, alarms | All states covered; no silent section loss; URL filters work |
| R3 | Case and plans pages | Evidence/provenance complete; capacity ledger; 404s |
| R4 | Learning, audit, scenarios, errors | Incident/empty/degraded states; CSRF mutations; reset disclosure |
| R5 | Docker multi-stage build, CI, docs, progress, full verification | `npm run build`, Python UI/contract tests, Docker config; evidence recorded |

Estimates: ~8–10 engineer-days including review; R2–R4 are the bulk.

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| BFF accidentally exposes a token or role | Allowlist + role chosen server-side; tests; browser never sets auth headers |
| CSRF regression | Token endpoint + header check + tests; no CORS |
| React XSS via raw HTML | No `dangerouslySetInnerHTML`; text rendering only |
| Build assets missing in deployment | Docker copies dist; BFF returns a clear 503; smoke check |
| Node toolchain absent locally | Documented `make ui-install`; CI uses Node 22; build verified where available |
| CSP blocks Vite assets | Production build has no eval/inline; CSP tested; dev server uses its own config |
| Existing Python UI tests break | BFF/contract tests replace renderer tests; phase-8 e2e assertion updated |
| Scope creep into decision forms | Explicit non-goal; requires a separate ADR and approval decision |
| Theme contrast drift | Semantic tokens + manual contrast check; dark-first |

---

## 10. Out of scope

- Decision, approval, outcome or reconciliation forms; approver identity in the browser.
- Direct browser-to-API calls, CORS, OIDC UI, role switching.
- Charts/time-series visualisation, websockets, SSE, background polling toggles.
- Bulk actions, CSV export, saved filters, command palette.
- Changes to Query/event/OpenAPI/DB contracts, migrations, RBAC or Phase 7 results.
- Rewriting the demo player or simulator.

---

## 11. Definition of done

- [x] React app builds to static assets and is served by the Python BFF.
- [x] All six console pages plus Plans index, NotFound and error states implemented.
- [x] BFF allowlist, CSRF, roles, static fallback and security headers tested.
- [x] Frontend lint, typecheck, tests and production build pass.
- [x] Python UI/BFF and contract tests pass.
- [x] `API_CALLS`/`SCHEMA_FIELDS` remain in sync with the committed OpenAPI.
- [x] Demo-only scenarios; pilot mode hides/404s them.
- [x] No approver identity, token, secret, raw payload or free text rendered.
- [x] Docker multi-stage build and CI `ui` job updated.
- [x] ADR, architecture, threat model, README, demo script and progress updated.
- [ ] Full `make verify-phase8` rerun (needs Docker/DB; record `not_run` if unavailable).

## 12. As-built verification (2026-12-11)

- Frontend: `npm run lint` clean, `npm run typecheck` clean, **28 tests in 9 files** pass,
  production build succeeds (initial chunk ~515 KB / 152 KB gzip, route-level chunks for
  case/plan/learning/audit/scenarios).
- Python: BFF/contract **18 tests** pass; phase-8 end-to-end **2 tests** pass; non-DB suite
  **425 passed, 95 deselected**; Ruff/format clean (**287 files**); mypy **154 files**;
  import-linter **6/6**; OpenAPI **39=39**; secret scan clean.
- Live BFF probes: `/healthz` 200, `/` 200, SPA deep link 200, `/ui-api/session` 200,
  strict CSP and `no-store` present, invalid upstream returns 503.
- Chromium smoke through the BFF with intercepted Query responses: queue, case, audit and
  390 px mobile queue rendered with **no console/page errors**, **no external requests**, and
  `document.scrollWidth == clientWidth` (390 px). The first run found a Vite-inlined
  `data:font/woff2` blocked by `font-src 'self'`; the policy now allows
  `font-src 'self' data:`. Card `min-w-0`, mobile nav wrapping and in-table scroll hints were
  added after the responsive pass.
- **Not run:** Docker build/Compose demo and `make verify-phase8` (Docker unavailable). `make`
  itself is not installed in the agent shell; equivalent npm/pytest commands were run directly.
