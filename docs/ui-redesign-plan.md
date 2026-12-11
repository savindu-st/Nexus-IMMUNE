# IMMUNE — Operator Console Redesign: Implementation Plan

| Field | Value |
|---|---|
| Status | Superseded in runtime by the React plan; visual reference only |
| Date | 2026-12-10 |
| Scope | `src/immune/ui/`, console copy, UI tests, demo/readme documentation |
| Runtime | Unchanged: dependency-free, server-rendered, API-only, no JavaScript |
| Contracts | No event, Query, OpenAPI, migration or database change |
| Gate | Post-Phase-8 increment; **not** a new phase gate |
| Companion | ADR-0031, Phase 8 plan §5.2, `docs/demo-script.md` |

> **Superseded 2026-12-10:** the owner chose a React frontend; see [`docs/ui-react-plan.md`](ui-react-plan.md) and ADR-0038. The design tokens, page specifications and accessibility rules below remain the visual reference; the stdlib runtime, CSP and loader decisions are replaced.

> The console already works and is contract-tested. This plan changes how it looks, reads and
> degrades, not what it is allowed to do. It keeps the stdlib runtime and the read-only
> boundary, adds a durable design system to the server-rendered pages, makes every data
> section honest about failure, and hardens delivery with token, contrast, structure and CSP
> tests. No new dependency, browser build or client-side state is introduced.

---

## 0. Decisions to confirm

The plan proceeds on the recommended option unless the owner says otherwise before U0 ends.

| # | Decision | Recommendation | Why |
|---|---|---|---|
| D1 | Theme | **Dark-only**; semantic tokens make a light theme a later token-only change | Matches the current console and the control-room context; halves contrast verification and demo churn |
| D2 | Plans navigation | **Add `/plans` index** (additive route) | Plans are currently reachable only through a case or the queue; a reviewer should be able to browse revisions directly |
| D3 | Refresh | **Manual refresh only**; show `as of HH:MM:SS UTC` | `<meta http-equiv="refresh">` steals focus and disrupts screen readers; JS auto-refresh is out of scope |
| D4 | Density | **Compact** (13 px tables, 8 px cell padding, 4/8 px rhythm) | The console is a scanning surface; the existing page is already dense but unstructured |
| D5 | Run switching | **Text input in the context bar**; changing it returns to `/` | There is no runs-list endpoint; adding one is an API change and out of scope |

If D1 is changed to dual-theme, U0 must add a `prefers-color-scheme` token block and the
contrast test must cover both palettes. No page markup changes are needed.

---

## 1. Current state and why redesign

### 1.1 Measured baseline (2026-12-10)

| Fact | Value |
|---|---|
| Console implementation | `src/immune/ui/app.py`, **1,191 lines**, one module |
| Pages | `/`, `/cases/{id}`, `/plans/{id}`, `/learning`, `/audit`, `/scenarios` demo-only, `/healthz` |
| Styling | One inline `<style>` string, **2,522 characters**, dark-only |
| JavaScript | None |
| External assets | None; CSP permits only `'self'` and inline styles |
| UI tests | **9 passed** via `uv run pytest tests/unit/test_ui.py tests/integration/contract/test_ui_contract.py` (the `make test-ui` file set) |
| Queue upstream calls | **5 sequential** calls (cases, watermarks, alarms, plans, approvals), 5 s timeout each |
| Queue worst case | ~25 s before the page renders if the API is slow; four sections are silently swallowed on failure |
| Render cost | ~0.08 ms for 20 rows, ~0.34 ms for 100 rows (local measurement) |
| Field locking | `SCHEMA_FIELDS` covers most read fields but omits `RunMetrics`, `WatermarkSnapshot` and `anchor_reason` |

### 1.2 Problems to solve

| Area | Current behaviour | Consequence |
|---|---|---|
| Hierarchy | Every page is a stack of tables and `<dl>` blocks with the same visual weight | A reviewer cannot see what needs attention first |
| Queue | Cases, plans, approvals, alarms and gaps are all below each other; no summary | The most urgent work is not visible above the fold |
| Failure states | `try/except` hides plans, approvals, alarms and gaps without saying so | A section can be missing and the page still looks complete |
| Navigation | Nav drops the current `run_id`; Plans has no index; active page is only a link attribute | Clicking Learning resets the run; plans are hard to discover |
| Comprehension | Raw enums (`AWAITING_APPROVAL`, `L2_count`), bare `π`, unexplained `L3`, 64-character hashes inline | New reviewers must decode the console |
| Evidence | A wall of definition lists; hashes, provenance and location all at equal weight | Hard to scan; the important reason/detector context is buried |
| Responsive | Wide tables have no scroll wrapper or fallback | Horizontal overflow at 375 px |
| Run context | Run id is small text in the nav; no environment badge, watermark or freshness | The operator cannot confirm what they are looking at |
| Accessibility | Focus is visible and a skip link exists, but links rely on colour, tables lack captions in some views, and status is mostly text in pills | Gaps against WCAG 2.2 AA and the skill checklist |
| CSS delivery | Inline styles require `'unsafe-inline'` in the CSP | Wider style injection surface than necessary |
| Test depth | Nine tests cover the happy path plus a few empty/incident states | No structural accessibility, token contrast, CSP or page-state matrix tests |
| Module shape | Client, routing, CSS and all six page renderers in one file | Every change touches a 1,191-line module; loaders are untestable in isolation |

The baseline is functional and contract-safe. The redesign is therefore incremental: keep the
routes, data fields and safety boundary; replace the presentation, information architecture and
failure handling underneath them.

---

## 2. Goals and non-goals

### 2.1 Goals

1. A reviewer can answer three questions in under ten seconds: **what needs attention**, **why
   was this case raised**, and **is the audit chain healthy**.
2. Every page has a clear primary object, one `h1`, scannable sections and a consistent shell.
3. Every section is either populated, explicitly empty, or explicitly degraded. No silent
   omission.
4. All status is conveyed by icon + text + colour, never colour alone.
5. The console is usable at 320 px wide, by keyboard only, at 200 % zoom, with reduced motion
   and in forced-colours mode.
6. Design tokens and components are testable in Python, with no browser dependency.
7. The UI remains API-only, read-only, offline-capable, JavaScript-free and dependency-free.
8. Delivery tightens the CSP (no `unsafe-inline`) and serves a cacheable stylesheet.

### 2.2 Success metrics

| Metric | Target |
|---|---|
| UI tests | ≥ 35 focused tests (render, state matrix, a11y structure, tokens, CSP) |
| Console pages using the shell | 7 of 7 (including error pages) |
| Inline `<style>` / `style=` / `<script>` in HTML | 0 |
| External origins in HTML or CSS | 0 |
| Token contrast | All defined text/surface pairs ≥ 4.5:1; control boundaries ≥ 3:1 |
| Page states covered by tests | populated, empty, degraded, upstream error, incident/404/403 |
| Queue upstream calls | ≤ 6 per page, fetched concurrently, **wall-clock bounded by one 5 s timeout** |
| Render budget | < 2 ms per 100-row page on CI-class hardware; HTML < 150 KB |
| CSP | `style-src 'self'` with no `unsafe-inline` |
| Existing contract tests | Unchanged and green |

### 2.3 Non-goals

- No decision, approval or outcome form. The browser never holds approver identity. A decision
  form remains a post-pilot increment requiring an ADR (ADR-0031 §5–6).
- No JavaScript, React/Vue/Svelte, Streamlit, Tailwind build, CDN, web font, icon font or chart
  library.
- No new runtime dependency, package data, service or background job.
- No API, OpenAPI, event, database, migration or RBAC change.
- No light theme in this increment (D1); no theme toggle.
- No new analytics product, alerting channel or WMS action.
- No change to the Phase 8 exit-gate record. The redesign is reviewed on its own acceptance
  checklist.

---

## 3. Invariants and constraints

These are non-negotiable and must be asserted by tests, not just documented.

| # | Invariant | Source |
|---|---|---|
| I1 | The UI imports only the standard library and `immune.ui` | ADR-0031; import-linter `immune.ui` contract |
| I2 | The UI reaches the system only through the Query/demo HTTP API | ADR-0031; architecture §3.2 |
| I3 | The console is read-only for stock-changing decisions | ADR-0031 §5; architecture D27 |
| I4 | No approver identity, token, secret, raw payload or free text is rendered | Phase 8 UI9; privacy rules |
| I5 | No external fonts, CDNs, images or network assets | ADR-0031; offline demo |
| I6 | No JavaScript is required for any read or demo action | Phase 8 UI9 |
| I7 | All dynamic values are escaped; no raw HTML interpolation | Phase 8 UI9 |
| I8 | Demo scenario routes are absent (404) outside demo mode | Phase 8 UI7 |
| I9 | CSRF protection and server-side demo mutation proxy remain unchanged | Phase 8 UI7 |
| I10 | Existing public URLs keep working; `/plans` is additive | Backward compatibility |
| I11 | `render_*` functions keep their names; new arguments are optional | Existing tests and phase-8 end-to-end |
| I12 | No event/query contract or database grant changes | ADR-0031 §Consequences |

If any work item would violate one of these, it stops and returns to the owner rather than
being worked around.

### 3.1 Traceability to the Phase 8 console requirements

| Phase 8 item | Redesign treatment |
|---|---|
| UI1 runtime decision | Unchanged: stdlib, server-rendered, API-driven; no Streamlit/build step |
| UI2 queue | §6.1: KPIs, filters, cursor pagination, case age, basis, severity, action, due |
| UI3 case detail | §6.2: identity, decision, every evidence field, tasks, plan, run activity |
| UI4 plan detail | §6.3: shift, revision, policy, hashes, capacity ledger, dispositions, predecessor |
| UI5 learning | §6.4: mode, hashes, fitness, memory, checkpoints, censoring, audits, exploratory label |
| UI6 audit | §6.5: chain/anchor status, head hash, latest anchor, entries, metrics |
| UI7 scenario player | §6.6: list, status, run/offset/speed, start/pause/resume/reset, CSRF, pilot 404 |
| UI8 safety boundary | §2.3 and §3: read-only; no decision form; no approver identity |
| UI9 quality | §9–§10: semantics, labels, keyboard, focus, contrast, no external assets, no JS, escaping |
| UI10 dependency rule | §8.1: UI imports only stdlib and `immune.ui`; import-linter stays green |

---

## 4. Design direction

### 4.1 Skill inputs and deliberate adaptations

The direction comes from the `ui-ux-pro-max` design-system search (enterprise, dense,
data-heavy) and the `ui-styling` token/component guidance:

- Resolved style: **Minimalism & Swiss Style** — flat surfaces, grid discipline, high
  contrast, essential content only, no ornament.
- Dials: variance **3–4/10**, motion **1–2/10**, density **8–9/10**.
- Applied UX rules: no colour-only status, table overflow handling, visible focus, labelled
  forms, 8 px rhythm, reduced motion, contrast, explicit empty/error states.
- Rejected: Google Fonts (Outfit/Work Sans/Fira) because ADR-0031 forbids external assets and
  the demo must work offline; GSAP/scroll reveals because the console is server-rendered and
  motion would distract from scanning; shadcn/Tailwind because they require a browser build
  and new dependencies.

The adapted direction is **“Control-room Swiss”**: calm, dense, high-signal, unmistakably an
operations tool.

### 4.2 Principles

1. **Attention first.** The queue is a command surface: open work, approvals due, source gaps
   and dead letters before secondary detail.
2. **Evidence before decoration.** No chart, gradient or animation that does not encode data.
3. **One accent.** Cyan is for interaction and selection. Green/amber/red are reserved for
   verified/warning/incident states, always with an icon and text.
4. **Truthful sections.** A missing section says why it is missing; it never disappears.
5. **Density with rhythm.** Compact tables, generous grouping, one vertical rhythm (4/8).
6. **Identifiers are data.** Hashes and IDs use tabular monospace and wrap deliberately; they
   are never truncated without a way to read the full value.
7. **Nothing hidden behind hover.** No hover-only detail, no tooltip-only labels.
8. **Keyboard and print are first-class.** Focus, order, skip link and print layout are part of
   the component contract.
9. **Read-only looks read-only.** No button styling on non-actions; demo scenario controls are
   clearly separated and labelled as demo-only.
10. **No client state.** Filters, run, pagination and disclosures are URL/HTML-native.

### 4.3 Visual language

| Element | Treatment |
|---|---|
| Surface | Deep navy canvas, slightly raised cards, 1 px borders; no glass or blur |
| Accent | Ice cyan for links, focus and selected nav; never used for status |
| Status | Muted tinted surfaces with a matching icon and text label |
| Type | System UI sans for prose; system monospace for IDs, hashes, event names and numeric cells |
| Numbers | `font-variant-numeric: tabular-nums`; thousands separators; no floats recomputed |
| Radius | 6 px controls, 10 px cards, 999 px pills |
| Shadow | Single top highlight on cards; no drop shadows on tables |
| Icons | Inline SVG, 1.75 px stroke, 16/20/24 px tokens, `currentColor`, decorative ones `aria-hidden` |
| Motion | 120–160 ms colour/border only; none under `prefers-reduced-motion` |
| Density | 13 px table text, 15 px body, 40 px default row, 8 px cell padding |

### 4.4 Design tokens

Tokens live in `theme.py` as CSS custom properties. The table records the verified contrast
against the stated background (WCAG relative luminance; AA normal text = 4.5:1, UI
boundary = 3:1).

| Token | Value | Role | Verified contrast |
|---|---|---|---|
| `--bg-canvas` | `#0B1220` | Page background | — |
| `--bg-surface` | `#111A2B` | Cards, tables | — |
| `--bg-raised` | `#16213A` | Raised panels, table headers | — |
| `--bg-inset` | `#080E19` | Code blocks, inset wells | — |
| `--border-subtle` | `#243149` | Decorative dividers only | Not used for control boundaries |
| `--border-strong` | `#5E7495` | Input/control boundaries | **3.93:1** on canvas; **3.65:1** on surface; **3.36:1** on raised |
| `--text-primary` | `#E8EEF7` | Body and headings | **16.05:1** on canvas; **14.92:1** on surface; **13.71:1** on raised |
| `--text-secondary` | `#A3B0C2` | Muted labels, metadata | **8.51:1** on canvas; **7.91:1** on surface; **7.27:1** on raised |
| `--text-inverse` | `#06101C` | Text on accent fills | **11.46:1** on accent |
| `--accent` | `#7DD3FC` | Links, focus, selected nav | **11.23:1** on canvas; **10.44:1** on surface; **9.59:1** on raised |
| `--accent-strong` | `#38BDF8` | Hover/active accent | **8.74:1** on canvas; **8.13:1** on surface; **7.47:1** on raised |
| `--success-text` | `#86EFAC` | Verified/final text | **13.33:1** on canvas; **10.91:1** on success tint |
| `--success-surface` | `#0F2A1E` | Success badge background | — |
| `--warning-text` | `#FDE68A` | Provisional/pending text | **15.03:1** on canvas; **12.73:1** on warning tint |
| `--warning-surface` | `#2B210B` | Warning badge background | — |
| `--danger-text` | `#FCA5A5` | Incident/overdue text | **9.86:1** on canvas; **9.08:1** on danger tint |
| `--danger-surface` | `#2C1416` | Incident badge background | — |
| `--info-text` | `#93C5FD` | Informational text | **10.38:1** on canvas; **8.80:1** on info tint |
| `--info-surface` | `#10233A` | Info badge background | — |
| `--focus-ring` | `#7DD3FC` | Focus outline | 11.23:1 on canvas |

`--border-subtle` is decorative only. Every control that needs a boundary uses
`--border-strong`; a 3:1 test enforces it.

### 4.5 Typography, spacing and motion

```css
--font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto,
             "Helvetica Neue", Arial, sans-serif;
--font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas,
             "Liberation Mono", monospace;

--text-xs: 0.75rem;    /* 12 px labels, table headers */
--text-sm: 0.8125rem;  /* 13 px tables */
--text-body: 0.9375rem;/* 15 px prose */
--text-md: 1rem;       /* 16 px lead */
--text-lg: 1.25rem;    /* 20 px section */
--text-xl: 1.5rem;     /* 24 px page */
--text-2xl: 2rem;      /* 32 px exception only */

--space-1: 0.25rem;  --space-2: 0.5rem;  --space-3: 0.75rem;
--space-4: 1rem;     --space-6: 1.5rem;  --space-8: 2rem;
--space-12: 3rem;    --space-16: 4rem;

--radius-sm: 6px;  --radius-md: 10px;  --radius-pill: 999px;
--content-max: 90rem;
--motion-fast: 120ms;  --motion-base: 160ms;
```

- Headings: 600 weight, `line-height: 1.2`, sentence case.
- Body: 400 weight, `line-height: 1.55`, max measure 75 characters for prose.
- Table cells: 13 px, `line-height: 1.35`, tabular numerals.
- Motion only transitions `color`, `background-color`, `border-color` and `opacity`. No
  transform-based layout shifts, no scroll reveal, no autoplay.
- `@media (prefers-reduced-motion: reduce)` sets all durations to `0.01ms` and disables
  transitions.

### 4.6 Iconography

Use a small embedded SVG registry in `components.py`; no icon font, no external file, no emoji.

| Name | Use | Accessibility |
|---|---|---|
| `alert-triangle` | Incidents, degraded sections | decorative when adjacent to text; `aria-hidden="true"` |
| `check-circle` | Verified/final | same |
| `clock` | Due/overdue, age | same |
| `shield-check` | Audit chain/anchor | same |
| `activity` | Source health, metrics | same |
| `database` | Gaps/dead letters | same |
| `file-text` | Plans/evidence | same |
| `search` | Filter submit | button has visible text; icon decorative |
| `chevron-right` | Next/back navigation | decorative |
| `play`, `pause`, `rotate-ccw` | Demo scenario controls | button text is the accessible name |

Rules: one stroke family (1.75 px), one filled/outline convention per hierarchy level, 24 px
default with 16/20 px compact variants, never colour-only. A standalone icon control would
need `aria-label`; the plan avoids icon-only controls.

### 4.7 Copy and terminology

- Sentence case headings; no all-caps headings.
- Humanise machine enums but keep the raw code visible in a mono sub-label where an auditor
  needs it (evidence, audit, plan items).
- Replace bare `π` with **Probability (π)** in headers; keep the numeric value to three
  decimals as supplied by the API.
- Use **Provisional** and **Final** with a one-line legend: “Provisional cases may still be
  revised by late events; final cases are stable.”
- Use **Shadow** and **Assisted** with the legend: “Shadow records the decision only; assisted
  requires a human approval. The console never approves.”
- Money is integer cents. Display with thousands separators and `¢`, header **Benefit (¢)**;
  do not invent a currency symbol.
- Absolute times are `YYYY-MM-DD HH:MM:SS UTC` inside `<time datetime="…">`; relative ages are
  secondary (`12 min`), never the only representation.
- Long hashes: show a 12-character prefix inline and the full value in a native `<details>`
  labelled “Full hash”. Never truncate without access to the full value.
- Empty states say what to do next, not just “none”.

Status labels (machine / display):

| Machine | Display |
|---|---|
| `OPEN` | Open |
| `TRIAGED` | Triaged |
| `AWAITING_APPROVAL` | Awaiting approval |
| `ACTIONED` | Actioned |
| `CLOSED_CONFIRMED` | Closed — confirmed |
| `CLOSED_REJECTED` | Closed — rejected |
| `SUPERSEDED` | Superseded |
| `EXPIRED` | Expired |

Action labels:

| Machine | Display |
|---|---|
| `L1_observe` | L1 · Observe |
| `L2_count` | L2 · Count |
| `L3_quarantine` | L3 · Quarantine |
| `L4_freeze` | L4 · Freeze |

Plan reason codes are humanised the same way (`ranked` → Ranked, `data_gap` → Data gap) with the
raw code in a muted mono span.

---

## 5. Information architecture

### 5.1 Route map

| Route | Status | Purpose | API calls |
|---|---|---|---|
| `/` | existing | Command queue: KPIs, filters, cases, approvals, source health, plans, alarms | cases, metrics, watermarks, plans, approvals, alarms |
| `/cases/{id}` | existing | Case identity, decision, evidence, tasks, linked plan, run activity | case, evidence, tasks, plan, audit |
| `/plans` | **new** | Browse shift plans and revisions | plans |
| `/plans/{id}` | existing | Plan detail, capacity ledger, selected/deferred/suppressed | plan |
| `/learning` | existing | Learning/fitness panel, exploratory framing | learning report |
| `/audit` | existing | Chain/anchor verification, run metrics, entries | audit verify, audit, metrics |
| `/scenarios` | existing (demo only) | Scenario player and controls | scenarios + demo mutations |
| `/static/console.css` | **new** | Versioned stylesheet | none |
| `/healthz` | existing | Liveness JSON | none |

No route is removed. `/plans` is additive and uses the already-documented
`GET /v1/plans`. `API_CALLS` does not gain a new path; it already contains every call used
above.

### 5.2 Application shell

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ IMMUNE   Cases   Plans   Learning   Audit   Scenarios(demo)     [DEMO]        │
│ ──────────────────────────────────────────────────────────────────────────── │
│ Run demo-7day-a [change]   Watermark 2026-01-05 09:45:00Z   as of 10:02:11Z  ⟳  │
├──────────────────────────────────────────────────────────────────────────────┤
│  page content                                                                │
│                                                                              │
│ IMMUNE · read-only console · API-driven · no stock changes                  │
└──────────────────────────────────────────────────────────────────────────────┘
```

- Header: brand, primary nav, environment badge (`DEMO` warning tint or `PILOT` neutral).
- Context bar: current run, a GET form to change it, global watermark (from watermarks when
  available), server render time, refresh link. On case/plan pages, the object’s run is shown
  and the global run change returns to `/`.
- Nav: `aria-current="page"`, active underline plus text weight (not colour alone). Every
  internal link preserves `run_id` where the target accepts it.
- Footer: read-only statement and build/service identifier; no links that imply actions.
- Skip link is the first focusable element and targets `#main`.
- `scroll-margin-top` on section anchors prevents the sticky header from obscuring focus.

### 5.3 Navigation rules

1. The queue is home. Breadcrumbs (`← Queue`) appear on every detail page and preserve the
   run.
2. Plans become a first-class nav item; Learning, Audit and Scenarios keep their positions.
3. Scenarios appears only in demo mode; in pilot mode the route returns 404 and the nav item
   is absent.
4. Filter state lives in the URL (`run_id`, `status`, `archetype_family`, `cursor`); links
   copy the state. An empty filter is omitted, not serialised as `status=`.
5. Pagination is forward-only (opaque cursor) and always offers “Back to first page”, which is
   the only way to reset a cursor.

---

## 6. Page specifications

Each page lists purpose, layout, required content and states. The state matrix is in
Appendix A. Acceptance for every page includes: one `h1`, shell, skip link, labelled controls,
escaped values, no external assets, no inline script/style, keyboard order matching visual
order.

### 6.1 Queue — `/`

**Purpose:** answer “what needs attention in this run?” before anything else.

```
Case queue                                     [as of 10:02:11Z] [Refresh]
Triage queue for run demo-7day-a. Read-only.

┌ Open cases 4 ┐ ┌ Awaiting approval 2 ┐ ┌ Source gaps 0 ┐ ┌ Dead letters 0 ┐
┌ Ingested 10,422 ┐ ┌ Watermark age 9m ┐

[Status ▾ any] [Archetype ____________] [Apply filters] [Clear]   Showing 20

┌──────────────────────────────────────────────────────────────────────────────┐
│ CASE (severity)              STATUS          BASIS  ACTION  AGE   DUE         │
│ ▮▮▮▮▯ 0.82  0192f4c1         Awaiting appr.  prov.  L2      12m   10:00       │
│            phantom_receipt                                                   │
│ ▮▮▯▯▯ 0.41  0192f4c2         Open            final  L1      4m    —           │
│            cold_chain                                                        │
└──────────────────────────────────────────────────────────────────────────────┘
[Next page →]  [Back to first page]

┌ Pending approvals (2) ─────────────┐ ┌ Source health ──────────────────────┐
│ Case / action / due / benefit      │ │ ● wms.receiving  HEALTHY  42 ev     │
└────────────────────────────────────┘ └─────────────────────────────────────┘
┌ Shift plans (3) ───────────────────┐ ┌ Recent alarms (4) ──────────────────┐
│ Plan / shift / rev / counts        │ │ Family / archetype / π / raised     │
└────────────────────────────────────┘ └─────────────────────────────────────┘

<details> Legend: actions, basis, execution modes, probability </details>
```

Content rules:

- KPI strip uses `RunMetrics` and `WatermarkSnapshot`; each stat has a label, value, unit and a
  link to the relevant section/filter. No sparklines.
- Cases table columns: case cell (5-segment severity bar + numeric severity, short case id,
  archetype and priority sub-label), status pill, basis pill, action label, age, approval due
  countdown. The full case key is in the detail page, not the row.
- Sort order is whatever the API returns; the UI does not claim a sort it cannot control.
- Filter bar labels are visible; status is a select, archetype a text input; “Apply filters”
  submits, “Clear” links to `/?run_id=…`.
- “Showing N” is honest: the API does not return a total.
- Pending approvals display due state (`overdue`, `due in 8 min`, `due 10:00Z`) with icon +
  text; they remain read-only.
- Source health lists each source with status pill, watermark and lag; gaps appear as a nested
  list using only `source_id`, `opened_at` and `closed_at` (the gap object is free-form, so no
  other key is echoed). If watermarks fail, a compact degraded banner replaces the panel.
- Plans and alarms are secondary panels below cases. Each has an “all” link (`/plans`, and a
  filtered alarm view is out of scope, so the alarm panel states “latest 100”).
- Empty state: “No cases yet.” plus the demo start link in demo mode, or “No cases match these
  filters.” in pilot mode, with a Clear action. Preserve the string `No cases yet` for the
  existing phase-8 test.
- API error: full-page 502/503 with a retry/refresh link; partial errors render the page plus
  one banner per failed section.

Acceptance: populated, empty, filtered-empty, degraded metrics, degraded watermarks, full API
error; 5 s worst-case fan-out; no silent section loss.

### 6.2 Case detail — `/cases/{id}`

**Purpose:** answer “why was this raised and what is the evidence?” with the decision context
visible before the raw provenance.

```
← Queue / Case
Case 0192f4c1…                         [Open] [Provisional]
Decision · Evidence (3) · Plan · Activity · Identity

┌ Decision ─────────────────────────────┐ ┌ Timeline ──────────────────────────┐
│ Severity 0.82   Priority 0.41         │ │ Created   08:00:00Z                │
│ Action   L2 · Count                   │ │ First seen 08:15:00Z               │
│ Mode     Shadow                       │ │ Last seen  09:15:00Z               │
│ Approval Controller · due 10:00Z      │ │ Finalized  09:30:00Z               │
│ Revision 12                           │ │ Plan revision required: no         │
└───────────────────────────────────────┘ └────────────────────────────────────┘

[Reconciliation required] (incident banner when true)

Evidence
┌ 1  phantom_receipt   innate   π 0.800   [Provisional] ──────────────────────┐
│ Location DOCK-1 · Lot LOT-8842 · Qty 12.000 · Deadline 09:15Z              │
│ State rev 12 · Aggregate v3 · <details>Full hash</details>                 │
│ <details>Detector provenance: baseline, shrinkage, effective sample</details>│
└─────────────────────────────────────────────────────────────────────────────┘

Action tasks (table: action, role, status, due)
Linked plan (card: plan id, revision, hash, link)
Run activity (table: seq, event, role, time) + “View full audit”
```

Content rules:

- Header shows case id (wrapped mono), status, basis, severity/priority as labelled values.
- Decision card groups severity, priority, action, execution mode, approval role/due, canonical
  revision; the approval reference is shown but no approver identity.
- Timeline card covers created/first seen/last seen/finalized, window, zone/location, and
  plan-revision-required.
- Reconciliation banner is a `role="alert"` incident, not a generic note.
- Evidence cards are ordered and numbered. Primary line: reason code, detector family,
  probability and provisional/final. Secondary: GTIN, location, lot, quantity, deadline.
  Tertiary in native `<details>`: state revision, aggregate version, full hash, baseline,
  shrinkage, effective sample. Every field the current page renders remains available.
- Tasks table labels the status and due time; an absent list says “No action tasks.”
- Linked plan card links to `/plans/{id}`; absent says “No linked plan yet.”
- “Run activity” is explicitly run-wide (the API has no case-scoped audit filter); it links to
  `/audit`. This fixes the current label “Recent audit entries”, which implies case scope.
- Identity card holds case key, archetype, parent/superseded references, evidence version and
  suppression reason/expiry when present.

Acceptance: full evidence; no evidence; plan unavailable; activity unavailable; reconciliation;
long/hostile values escaped; layout at 375 px.

### 6.3 Plans — `/plans` and `/plans/{id}`

**Purpose:** make capacity and triage order auditable without reading Python.

`/plans` index:

```
Shift plans                                              [Refresh]
Run demo-7day-a · newest first (API order)

┌ Plan ────── Shift ───────── Revision Selected Deferred Suppressed Hash ┐
│ 0192f4c1…  2026-01-05 day   1        3        1        0          c3a1… │
└────────────────────────────────────────────────────────────────────────┘
[Next page →] [Back to first page]
```

`/plans/{id}` detail:

```
← Queue / Plans / Plan
Plan 0192f4c1…b1                  Shift 2026-01-05|day · revision 1
Policy triage.v1 · plan hash <details>full</details> · previous revision (or “First revision”)

┌ Capacity ──────────────────────────────────────────────────────────────────┐
│ Controller 180 min · QA 60 min · Supervisor 45 min · Alerts 8 · reserve 36 │
│ Selected minutes 120 / 180  [██████████████░░░░░░]  No overrun            │
└────────────────────────────────────────────────────────────────────────────┘

Selected (3)   [table: case, rank, action, reason, priority, minutes, benefit,
                adjusted, overrun, near tie, expires]
Deferred (1)   [same columns]
Suppressed (0) [empty state]
```

Content rules:

- Capacity ledger humanises the seven known keys (`controller_minutes`,
  `supervisor_minutes`, `qa_minutes`, `alert_cap`, `audit_reserve_minutes`,
  `controller_overrun_minutes`, `qa_overrun_minutes`) and shows any unknown key as its raw
  key/value so nothing is hidden.
- Selected workload is the sum of `selected[].minutes`; render a native `<meter>` with
  `min=0`, `max=capacity_minutes`, plus text “120 / 180 min”. Label it **Selected workload /
  controller capacity** and add the note “indicative total; the capacity ledger and per-item
  overrun flags are authoritative”. No inline styles.
- Overrun and near-tie are text + icon pills, not colour alone.
- Benefit and adjusted benefit are cents with separators; priority and probability are decimal
  strings displayed to three decimals.
- Suppressed/deferred reasons are humanised with the raw code in a mono sub-label.
- Previous revision links; first revision says so. Old plans are immutable (copy unchanged).
- No plan editing, re-planning or approval action.

Acceptance: index populated/empty/paginated; detail with all three dispositions; overrun; near
tie; missing previous; unknown capacity keys; 404.

### 6.4 Learning — `/learning`

**Purpose:** show plumbing and honest exploratory framing, never a lift claim.

```
← Queue / Learning
Learning and fitness              [Mode: Frozen] [Exploratory]

[Notice] The learning holdout remains sealed. Learning-on and frozen arms were
identical by construction in Phases 6/7. This panel shows plumbing, not lift.

┌ Count fitness 0.800 ┐ ┌ Cost fitness 0.700 ┐ ┌ Labelled 12 ┐ ┌ Censored 1 ┐

Fitness (table: family, artifact, TP, FP, excluded, count, cost)
Signature memory (table: archetype, detector, zone, hits, uplift, prefill)
Checkpoints (table: checkpoint, day, status, candidates, promoted)
Labels and censoring (definition list)
Random audits (planned, completed, coverage, IPW recall + interval)
<details> How to read these numbers </details>
```

Content rules:

- Mode and “Exploratory” are pills with text; the notice is prominent but not an incident.
- Fitness empty state: “No labels applied yet. The plumbing is visible; this is not a
  learning-lift claim.”
- Fitness/cost values render as supplied decimal strings; optional `<meter>` bars are capped
  at 0–1 and labelled with the numeric value.
- Checkpoint summary “promoted” is a list, not a Python-rendered list literal.
- Audit coverage and IPW recall come from the report’s `audit` object; if absent, say “No audit
  shift selected.”
- The sealed-holdout statement remains verbatim in meaning.

Acceptance: populated, no labels, no memory, no checkpoints, no audit, missing top-level fields.

### 6.5 Audit — `/audit`

**Purpose:** make chain/anchor health the first thing on the page.

```
← Queue / Audit
Audit                                                [Verified] or [Incident]

┌─────── status hero ────────────────────────────────────────────────────────┐
│ ✓ Audit chain verified          Head 3f9c…  ·  Anchor seq 42  ·  Sink file  │
└────────────────────────────────────────────────────────────────────────────┘

┌ Chain ─────────────────────────┐ ┌ Latest anchor ─────────────────────────┐
│ Chain OK yes                   │ │ Sequence 42                            │
│ Anchor status ok               │ │ Head 3f9c…                             │
│ Anchor OK yes                  │ │ Anchored at 10:00:00Z                  │
│ Anchor reason —                │ │ Sink file                              │
└────────────────────────────────┘ └────────────────────────────────────────┘

Run metrics: events 10,422 · open cases 4 · dead letters 0
Entries (table: seq, event, role, hash, occurred)
```

Content rules:

- Three hero states: verified (success icon + text), unverified/no anchor (info notice, not an
  incident), broken/mismatch (danger incident `role="alert"` with the runbook instruction).
- `audit_chain_ok` false always wins over anchor status.
- Head hash shows a prefix with full value in `<details>`.
- Metrics strip only when metrics are available; otherwise a muted “Run metrics unavailable”
  line (no silent omission).
- Entries table has a caption and scoped headers; empty state says “No audit entries yet.”

Acceptance: verified; chain broken; anchor mismatch; no anchor; no entries; metrics degraded.

### 6.6 Scenarios — `/scenarios` (demo only)

**Purpose:** play and inspect demo scenarios without exposing the demo token.

```
← Queue / Scenarios
Demo scenarios
[Notice] Profile A and profile B are reported separately; the Phase 7 profile-B
shift finding is not merged into a combined claim. Reset starts a new run and
never deletes events or audit rows.

┌ demo_7day_a · 7-day profile A ─────────────────────────────────────────────┐
│ [Running]  Run demo-7day-a   Offset 3d 04h   Speed 2016×   Seed 42         │
│ Days 7 · Noise profile A                                                   │
│ [Start] [Pause] [Resume]                                                   │
│ <details> <summary>Reset (starts a new run)…</summary>                      │
│   This does not delete events or audit rows. [Reset scenario]              │
│ </details>                                                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

Content rules:

- Status is a pill with text; controls submit POST with the server-side CSRF token and the
  demo admin header, unchanged.
- Reset is behind a native `<details>` disclosure with an explicit warning and a differently
  styled button. This replaces an accidental-click one-step reset without JavaScript.
- Start/Pause/Resume remain one-step; they are demo-only and audited.
- Offset and speed are formatted for humans (`3d 04h`, `2016×`) with raw values in mono if
  useful.
- In pilot mode the route returns 404 and no nav item is rendered (unchanged).
- Error after a POST: full shell error page with the upstream code; no token echoed.

Acceptance: idle/running/paused; empty catalog; POST error; CSRF failure; pilot 404; reset
disclosure keyboard operable.

### 6.7 Error, empty and degraded states

| State | Presentation | Recovery |
|---|---|---|
| 404 | Icon, “Not found”, requested path omitted or escaped, shell | Back to queue |
| 403 CSRF | “That action could not be verified.” No token echo | Back to scenarios |
| 502 API error | Error code + safe detail, no stack/SQL/secret | Refresh; check API health |
| 503 API unavailable | “The Query API is unavailable.” Read-only statement | Refresh; API `/healthz` |
| Section degraded | Inline compact banner in the section with icon + text | Refresh; other sections remain |
| Empty collection | Empty-state component with a next action | Start demo / clear filters |
| Incident | Danger banner with `role="alert"` and runbook instruction | Follow runbook |
| No anchor | Info notice, explicitly “not a chain failure” | Wait for anchoring |

All error pages use the same shell, `h1`, skip link and nav where a run is known. No raw
exception text is rendered.

---

## 7. Component inventory

All components are Python functions returning escaped HTML strings. No template engine.

| Component | Semantics | Notes |
|---|---|---|
| `shell()` | `<header>`, `<nav aria-label="Primary">`, `<main id="main">`, `<footer>` | skip link first; unique title |
| `context_bar()` | `<form method="get">` with labelled run input | preserves run; shows watermark + render time |
| `page_header()` | `h1`, eyebrow, description, actions | one per page |
| `section()` | `<section aria-labelledby>` + `h2` | stable ids |
| `stat()` | `<div>` with label/value/unit | values are preformatted |
| `pill()` | `<span>` + icon + text | variants: neutral, open, awaiting, success, warning, danger, info |
| `level_bar()` | 5 segments + numeric | class-based fill, no inline width |
| `table()` | `<div role="region" tabindex="0"><table><caption><thead>` | scoped headers; horizontal scroll |
| `definition_list()` | `<dl>` | one term/value pair per row |
| `hash()` | `<code>` + `<details>` | prefix + full value |
| `time_value()` | `<time datetime>` + relative age | injectable `now` for tests |
| `banner()` | `<div role="alert">` or `<div class="notice">` | incident vs info |
| `empty_state()` | icon + heading + body + action | next step always present |
| `pagination()` | `<nav aria-label="Pagination">` | next + back-to-first |
| `filter_bar()` | `<form method="get">` | visible labels, no placeholder-only |
| `details_disclosure()` | `<details><summary>` | hashes, legends, reset |
| `capacity_meter()` | `<meter>` + text | native, no inline style |
| `icon()` | inline `<svg aria-hidden="true">` | registry only |
| `breadcrumbs()` | `<nav aria-label="Breadcrumb"><ol>` | preserves run |

Component rules:

1. Every component escapes dynamic text with `html.escape(..., quote=True)`.
2. URLs are built with `urllib.parse.urlencode`; no manual `?` concatenation with user values.
3. No component emits `style=`, `<script>`, `on*=` or an external URL.
4. Icon-only controls are not allowed; if one is ever needed, it must carry `aria-label` and a
   visible focus ring.
5. Components accept plain data, never a `QueryClient`; data loading is separate.
6. Component output is deterministic for the same input and injected clock.

---

## 8. Implementation architecture

### 8.1 Module layout

```
src/immune/ui/
  __init__.py
  app.py          # stable entry point; re-exports render_* and Handler
  server.py       # Handler, routing, static CSS, security headers
  client.py       # QueryClient, ApiError, ApiUnavailable, API_CALLS
  loaders.py      # per-page loading, partial failures, concurrent fan-out
  format.py       # escaping, labels, time/age, cents, hashes, severity levels
  theme.py        # tokens + STYLESHEET + CSS_VERSION
  components.py   # shell and primitives
  pages/
    __init__.py
    queue.py
    case.py
    plans.py
    learning.py
    audit.py
    scenarios.py
    errors.py
  placeholder.py  # compatibility shim, re-exports
```

Dependency direction:

```
pages ──> components ──> format/theme
  │
  └──> loaders ──> client
server ──> pages + loaders + client
app ──> server + page re-exports
```

No cycle. `immune.ui` still imports only the standard library and itself. `app.py` keeps the
historical imports working:

```python
from immune.ui.client import ApiError, ApiUnavailable, QueryClient
from immune.ui.pages.audit import render_audit
from immune.ui.pages.case import render_case
from immune.ui.pages.learning import render_learning
from immune.ui.pages.plans import render_plan
from immune.ui.pages.queue import render_index
from immune.ui.pages.scenarios import render_scenarios
from immune.ui.server import Handler, main
from immune.ui.theme import STYLESHEET as STYLE
```

`placeholder.py` adds `render_plan_index` to its exports when `/plans` ships.

### 8.2 CSS delivery and CSP

Today the stylesheet is inline and the CSP needs `'unsafe-inline'`. The redesign serves it from
the UI process:

- `theme.STYLESHEET` is an immutable Python string.
- `CSS_VERSION = hashlib.sha256(STYLESHEET.encode()).hexdigest()[:12]` at import.
- `GET /static/console.css?v=<CSS_VERSION>` returns `text/css; charset=utf-8`,
  `Cache-Control: public, max-age=31536000, immutable`, and an `ETag`.
- Pages link `<link rel="stylesheet" href="/static/console.css?v=…">`.
- HTML responses set `Cache-Control: no-store` (audit data must be fresh).
- UI CSP becomes:
  `default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'`.
- Add `X-Frame-Options: DENY` and `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- Do not change the API’s `_SecurityHeadersMiddleware`; it serves JSON and is out of scope.

Why a Python string rather than a package data file: the wheel already ships `src/immune`;
a file would require package-data configuration and a new failure mode. The string keeps the
single-source, dependency-free constraint and is trivial to test.

### 8.3 Render contract and escaping

- All dynamic values pass through `format.esc()` or a typed formatter (`format_time`,
  `format_age`, `format_cents`, `format_hash`, `format_level`, `format_enum`).
- No page concatenates user data into an attribute without escaping. URLs use `urlencode`.
- `format_age(value, now=None)` accepts an injected clock so tests are not time-dependent.
- Machine enums map through a single dictionary; unknown values fall back to the escaped raw
  value plus “Unknown” treatment, never a crash.
- Long values wrap with `overflow-wrap: anywhere`; tables keep numeric columns unbroken.
- `render_*` signatures stay call-compatible. New keyword-only arguments (`metrics`,
  `watermarks`, `now`, `section_errors`) default to `None`/empty.
- Preserve test-asserted copy: `No cases yet`, `Incident`, `No audit anchor`.

### 8.4 Data loading and degraded sections

Replace the current sequential fetches and silent `try/except` with a small loader layer:

```python
@dataclass(frozen=True)
class Section(Generic[T]):
    value: T | None = None
    error: str | None = None
```

- `load_queue(client, run_id, filters)` fetches cases (required) and metrics, watermarks,
  plans, approvals and alarms concurrently with
  `concurrent.futures.ThreadPoolExecutor(max_workers=6)`.
- `load_case(...)` fetches the case (required) and evidence, tasks, plan and audit
  concurrently; evidence failure degrades the evidence section but keeps the identity and
  decision visible.
- `load_plan`, `load_learning`, `load_audit`, `load_scenarios` follow the same pattern with the
  page’s primary resource required.
- A section error is rendered as a compact banner naming the section and the safe API code;
  raw detail is not echoed beyond the current problem `detail`.
- The wall-clock page budget is one client timeout (5 s), not the sum of calls. If the required
  resource fails, cancel pending futures (`shutdown(wait=False, cancel_futures=True)`) and
  render the error page without waiting for the full timeout.
- No retries inside a request; the user refreshes.
- Loaders are pure functions of a client and are unit-tested with a fake client. The HTTP
  handler becomes thin routing.

### 8.5 Security headers

Per HTML response:

```
Content-Type: text/html; charset=utf-8
Content-Length: …
Cache-Control: no-store
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: no-referrer
Permissions-Policy: camera=(), microphone=(), geolocation=()
Content-Security-Policy: default-src 'none'; style-src 'self';
  form-action 'self'; frame-ancestors 'none'; base-uri 'none'
```

Per CSS response: `text/css`, immutable cache, ETag, same `nosniff`.

No nonce or hash is needed because no inline style or script is emitted. A CSP regression test
asserts the exact policy and the absence of `unsafe-inline`.

### 8.6 Compatibility and migration

| Item | Rule |
|---|---|
| Routes | `/`, `/cases/{id}`, `/plans/{id}`, `/learning`, `/audit`, `/scenarios`, `/healthz` unchanged |
| New route | `/plans` and `/static/console.css` only |
| Imports | `immune.ui.app` and `immune.ui.placeholder` keep their exported names |
| Render signatures | additive optional keyword arguments only |
| `API_CALLS` | no new path; keep the tuple in sync if a call is added |
| `SCHEMA_FIELDS` | expand to every field the new pages read (see §10.2) |
| Contracts | no event/OpenAPI/migration change |
| Demo script | update page descriptions, not the safety or approval instructions |
| Rollback | revert the UI commit; no data or schema to undo |

---

## 9. Accessibility and responsive requirements

### 9.1 WCAG 2.2 AA targets

| Criterion | Requirement | How it is met |
|---|---|---|
| 1.4.1 Use of colour | Status not by colour alone | icon + text + colour |
| 1.4.3 Contrast | 4.5:1 text, 3:1 large text | verified token table and contrast test |
| 1.4.4 Resize text | 200 % without loss | rem-based type, no fixed heights |
| 1.4.10 Reflow | 320 px, no horizontal page scroll | grid collapses; tables scroll in a bounded region |
| 1.4.11 Non-text contrast | 3:1 controls/focus | `--border-strong`, `--focus-ring` |
| 2.1.1 Keyboard | All operations keyboard operable | native links/forms/details; no JS |
| 2.4.1 Bypass blocks | Skip link | first focusable element |
| 2.4.3 Focus order | Visual order | DOM order matches layout |
| 2.4.7 Focus visible | Always | 3 px accent outline + offset |
| 2.4.11 Focus not obscured | Sticky header | `scroll-margin-top` |
| 2.5.8 Target size | ≥ 24 × 24 px | padded links/buttons; no tiny icon targets |
| 3.3.2 Labels | Visible labels | every input wrapped or `for`-linked |
| 4.1.2 Name/role/value | Native semantics | buttons, tables, details, meter; no ARIA substitutes |

### 9.2 Keyboard and screen reader

- Tab order: skip link → brand → nav → context form → page controls → content → footer.
- `<details>` is native; Enter/Space toggles. No focus trapping.
- Tables expose a caption and scoped headers; the scroll region is focusable and labelled.
- Page titles are unique: `<page> — IMMUNE`.
- Errors on page load use `role="alert"` sparingly; avoid multiple simultaneous alerts. A
  page-level failure has one alert, section degradation uses `role="status"`/plain text as
  appropriate.
- Icons are `aria-hidden="true"`; their meaning is in adjacent text.
- `aria-current="page"` on the active nav link.
- No content changes on hover; no focus-dependent visibility.

### 9.3 Responsive matrix

| Width | Layout |
|---|---|
| ≥ 1280 px | 12-column grid; queue KPIs 6-up; secondary panels 2-up; case “on this page” rail |
| 1024–1279 px | 10-column; KPIs 3-up; secondary panels 2-up |
| 768–1023 px | 8-column; KPIs 2-up; panels 1-up; tables scroll |
| 480–767 px | 4-column; header wraps; context bar stacks; tables scroll with sticky first column |
| 320–479 px | single column; nav wraps; queue table remains a scroll region (no fake card table); action buttons full width |

At every width: no horizontal page scroll, no clipped content, no fixed-height cards. The
queue’s case column and header stay visible while scrolling horizontally (`position: sticky`
with `border-collapse: separate`).

### 9.4 Motion, contrast and print

- `prefers-reduced-motion: reduce`: no transitions; no smooth scrolling.
- `forced-colors: active`: borders and focus remain visible; icons use `currentColor`.
- `prefers-contrast: more`: swap subtle borders for `--border-strong`.
- Print: hide nav, context bar, filters and buttons; show page title, run, timestamp and tables
  in black on white with visible borders. Plans/case pages are printable for review.

---

## 10. Testing strategy

### 10.1 Test files

| File | Coverage |
|---|---|
| `tests/unit/test_ui_format.py` | escaping, enum labels, time/age (injected clock), cents, hashes, severity buckets, unknown values |
| `tests/unit/test_ui_components.py` | shell landmarks, skip link, pills with icon+text, tables with caption/scope, empty/banner, pagination, details, meter |
| `tests/unit/test_ui_pages.py` | each page populated/empty/degraded/incident; XSS payloads in every dynamic slot; run propagation |
| `tests/unit/test_ui_loaders.py` | partial failures, concurrency path, required-vs-degraded resource, timeout mapping, no silent loss |
| `tests/unit/test_ui_a11y.py` | stdlib `html.parser` structure checks: one `h1`, landmarks, labels, table captions/scopes, link text, duplicate ids, skip target, no external URLs, no `style=`/`<script>` |
| `tests/unit/test_ui_tokens.py` | parse CSS variables; assert every published text/surface pair ≥ 4.5:1 and control boundary ≥ 3:1 |
| `tests/unit/test_ui_server.py` | start `ThreadingHTTPServer` on port 0; CSS route status/type/cache/ETag; CSP has no `unsafe-inline`; HTML `no-store`; 404 |
| `tests/integration/contract/test_ui_contract.py` | existing API/schema/import checks, expanded `SCHEMA_FIELDS`, page semantics; no external assets |
| `tests/integration/test_phase8_end_to_end.py` | keep `render_index([], run_id)` → `No cases yet` |

No browser automation, Playwright, axe or snapshot-image dependency is added. Structural
checks are deterministic and run in the existing `ui` job.

### 10.2 Contract and schema locking

Expand `SCHEMA_FIELDS` so the contract test fails if a field the redesigned UI reads is
removed:

- `CaseSummary`: add `episode_count`, `cooldown_until`.
- `CaseDetail`: add `resolved_location_id`, `zone_id`, `window_start`, `window_end`,
  `close_reason`, `suppression_expires_at`, `plan_revision_required`, `evidence_version`,
  `parent_case_id`, `superseded_by_correction_id`.
- `PlanItem`: add `disposition`, `severity`, `probability`, `value_at_risk_cents`,
  `cost_none_cents`, `cost_action_cents`.
- `LearningReport`: add `audit`, `run_id`.
- Add `RunMetrics` fields used by the queue/audit: `events_ingested`, `cases_open`,
  `cases_closed`, `audit_chain_ok`, `open_gaps`, `dead_letter_depth`,
  `watermark_age_seconds`, `processing_latency_p95_ms`, `correction_rate`.
- Add `WatermarkSnapshot`: `global_watermark`, `tick_index`, `sources`, `gaps`; and
  `WatermarkSource`: `source_id`, `status`, `last_seen`, `watermark`, `event_count`,
  `lag_seconds`.
- Add `AuditVerification.anchor_reason`.

This is a test-only tightening; the API is unchanged. If a field is not in the committed
schema, the redesign does not read it.

### 10.3 Functional and non-functional checks

| Check | Command / method |
|---|---|
| Lint and format | `make lint` |
| Types | `make typecheck` |
| UI suite | `make test-ui` |
| Contract suite | `make test-contract` |
| Non-DB gate | `make test` |
| Phase 8 regression | `make test-phase8`; full `make verify-phase8` where Docker/DB are available |
| Page-size budget | unit test on a 100-row fixture (< 150 KB) |
| Render budget | deterministic size check; timing reported but not asserted tightly (avoid CI flake) |
| Fan-out budget | loader test asserts a fixed upper bound and concurrent execution |
| Manual matrix | 320/375/768/1024/1440; keyboard only; 200 % zoom; reduced motion; forced colours; print |

### 10.4 Manual review protocol

1. Start the seeded demo (`docker compose up --build --wait`) and open `/`.
2. Walk the demo script path: queue → case → plan → audit → learning → scenarios.
3. Repeat with the API stopped: every page shows a truthful error/degraded state.
4. Repeat in pilot mode (`IMMUNE_ENV=pilot`): `/scenarios` and POST routes return 404; no
   demo hero.
5. Keyboard-only pass: skip link, nav, filters, pagination, details, scenario controls.
6. Zoom to 200 % and 320 px width; confirm no horizontal page scroll.
7. Attach screenshots to the review PR only; do not commit binary screenshots to the repo.

---

## 11. Work breakdown

Each unit is independently reviewable and shippable. U1–U4 can land as separate PRs on a
short-lived branch; intermediate pages are visually consistent enough to review.

### U0 — Guardrails and foundations (≈ 1 day)

**Tasks**

- [ ] Freeze the current page copy and contracts that tests assert (`No cases yet`,
      `Incident`, `No audit anchor`, route list, `API_CALLS`).
- [ ] Add `format.py`, `theme.py`, `components.py` skeletons; move `STYLE` to
      `theme.STYLESHEET`; keep `app.STYLE` and `placeholder.STYLE` aliases.
- [ ] Add `/static/console.css` with hash versioning, cache/ETag and the tightened CSP.
- [ ] Add token contrast, CSP/static-route, XSS and structural a11y tests.
- [ ] Expand `SCHEMA_FIELDS` with the fields in §10.2 (no page reads them yet).

**Files:** `src/immune/ui/theme.py`, `format.py`, `components.py`, `server.py` (initial),
`tests/unit/test_ui_tokens.py`, `test_ui_a11y.py`, `test_ui_server.py`,
`tests/integration/contract/test_ui_contract.py`.

**Acceptance:** `make lint`, `make typecheck`, `make test-ui`, `make test-contract` pass; HTML
has no inline style/script; CSP exact-match test passes; rendered pages are visually unchanged.

### U1 — Shell, navigation and primitives (≈ 2 days)

**Tasks**

- [ ] Build `shell`, `context_bar`, `page_header`, `section`, `stat`, `pill`, `level_bar`,
      `table`, `banner`, `empty_state`, `pagination`, `breadcrumbs`, `hash`, `time_value`,
      icon registry.
- [ ] Apply the shell to every existing page without changing page content structure.
- [ ] Propagate `run_id` through nav, breadcrumbs, pagination and filter links.
- [ ] Add the environment badge and freshness line.
- [ ] Add a footer with the read-only statement.
- [ ] Update the UI unit tests for landmarks, nav active state, run propagation and escaping.

**Acceptance:** all routes render the shell; keyboard order is correct; nav preserves run;
`render_*` signatures remain compatible; `make test-ui` green.

### U2 — Queue command view (≈ 2 days)

**Tasks**

- [ ] Add `loaders.load_queue` with concurrent fan-out and `Section` results.
- [ ] Build the KPI strip from `RunMetrics` and `WatermarkSnapshot`.
- [ ] Redesign the filter bar, results table, empty/empty-filtered states and pagination.
- [ ] Build pending approvals and source-health panels; move plans and alarms to secondary
      panels with counts. Plan rows link to the existing `/plans/{id}`; the “All plans” link
      is added with the `/plans` index in U3.
- [ ] Render section-level degraded banners instead of silently dropping sections.
- [ ] Add the legend disclosure (actions, basis, execution mode, probability).
- [ ] Update/repair the queue tests and add loader tests.

**Acceptance:** all queue states covered; 6 upstream calls in one timeout window; no silent
section loss; no horizontal page overflow at 375 px.

### U3 — Case and plans (≈ 2 days)

**Tasks**

- [ ] Redesign case header, decision, timeline, evidence cards, tasks, linked plan and
      run-activity sections.
- [ ] Add the case page “on this page” rail at ≥ 1280 px.
- [ ] Add `/plans` index and `render_plan_index`; add the Plans nav item and the queue’s
      “All plans” link once the route exists.
- [ ] Redesign plan detail with the capacity ledger, `<meter>`, grouped item tables and
      previous-revision link.
- [ ] Add humanised labels with raw-code sub-labels for evidence/plan reason codes.
- [ ] Add XSS and long-value tests for both pages.

**Acceptance:** every field from the current pages remains available; reconciliation banner,
capacity overrun and near-tie states pass; `/plans` pagination and empty state pass.

### U4 — Learning, audit, scenarios and errors (≈ 2 days)

**Tasks**

- [ ] Redesign learning KPIs, fitness/memory/checkpoints tables, censoring and audit sections;
      keep the exploratory framing.
- [ ] Redesign audit status hero, chain/anchor cards, metrics strip and entries.
- [ ] Redesign scenario cards; add the reset `<details>` confirmation; keep CSRF and demo
      gating.
- [ ] Build shared 404/403/502/503 and degraded-section components.
- [ ] Confirm the CSP test still passes and no inline styles remain.

**Acceptance:** all incident/empty/degraded states pass; pilot 404 works; reset cannot be
triggered without opening the disclosure and pressing the button.

### U5 — Hardening and sign-off (≈ 1.5 days)

**Tasks**

- [ ] Responsive pass at the matrix widths; sticky headers and first-column behaviour.
- [ ] Keyboard, screen-reader semantics, 200 % zoom, reduced motion, forced colours and print.
- [ ] Final contrast and page-size audit; remove dead CSS/components.
- [ ] Update `docs/demo-script.md` page descriptions, README console section and screenshots
      in PRs only.
- [ ] Update `progress.md` with the dated change log and verification evidence.
- [ ] Run the release checks and record any environment-limited checks as `not_run`.

**Acceptance:** Definition of Done (§14) complete; owner review recorded.

### 11.1 Sequencing and effort

| Unit | Depends on | Ideal effort |
|---|---|---|
| U0 Guardrails | — | 1 day |
| U1 Shell | U0 | 2 days |
| U2 Queue | U1, U0 loaders | 2 days |
| U3 Case/plans | U1, U2 loaders | 2 days |
| U4 Learning/audit/scenarios/errors | U1, U2 loaders | 2 days |
| U5 Hardening | U1–U4 | 1.5 days |
| **Total** | | **≈ 10.5 engineer-days**, plus review |

U2 and U3 can run in parallel after U1 if two people are available; U4 can start once U1 is
merged. Do not merge U1 until the shell tests are green, because every later page depends on
the component contract.

---

## 12. Risks and mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | CSS extraction breaks the CSP or a page | Medium | High | Exact CSP test, static-route test, no inline styles, demo smoke |
| R2 | Token contrast fails in real rendering (tints/opacity) | Low | High | Solid status surfaces, measured table, automated contrast test |
| R3 | Dense tables overflow at 320 px | Medium | Medium | Bounded scroll region, sticky first column, no fixed widths |
| R4 | Section errors remain hidden | Medium | High | Loader `Section` results; degraded banners; loader tests |
| R5 | New attributes introduce XSS | Low | Critical | Central escaping, URL builders, per-page payload tests, no raw HTML |
| R6 | Concurrent fan-out complicates error mapping | Medium | Medium | Small `ThreadPoolExecutor`, per-future catch, one required resource, tests |
| R7 | Scope creep into decision forms | Medium | Critical | Explicit non-goal; any decision form needs an ADR and a new phase decision |
| R8 | Run switching loses context | Medium | Medium | Global URL helper, tests on nav/breadcrumbs/pagination |
| R9 | HTML caching serves stale audit data | Low | High | `Cache-Control: no-store` on every HTML response |
| R10 | Static CSS route fails in a packaged deployment | Low | Medium | Python-string stylesheet, in-process route test, Docker demo smoke |
| R11 | 64-character hashes break layout | Medium | Medium | Wrap + `<details>` full value, long-value tests |
| R12 | No-JS limits (no live refresh, no copy button) | Certain | Low | Accepted; manual refresh and native selection; documented |
| R13 | Design drifts from tokens/components | Medium | Medium | One stylesheet, component inventory, no page-specific hex values |
| R14 | Phase 8 gate evidence becomes stale | Low | Medium | Treat as post-gate increment; re-run `make test-phase8` and record the result |

---

## 13. Out of scope

- Decision/approval/outcome forms and any browser-held approver identity.
- JavaScript, framework, bundler, CDN, web font, icon font, image asset or chart library.
- Light theme, theme toggle or user preferences.
- Auto-refresh, websockets, server-sent events, polling or live counters.
- New API endpoints, runs list, case-scoped audit filter, search across runs or saved filters.
- Bulk actions, exports, CSV download, clipboard buttons or editable tables.
- Authentication/authorisation changes, OIDC UI, role switching or demo-token exposure.
- Native mobile app, email templates, dashboards outside the console.
- A new phase gate, holdout decision or evaluation change.

---

## 14. Definition of done

A redesign item is done only when all of the following are true.

- [ ] All seven surfaces (`/`, case, `/plans`, plan detail, learning, audit, scenarios) and all
      error pages use the shell and tokens.
- [ ] Every page has one `h1`, a skip link, landmarks, labelled controls and a unique title.
- [ ] No `<script>`, `<style>`, `style=`, `on*=` or external URL appears in rendered HTML.
- [ ] The stylesheet is served from `/static/console.css` with a hash and immutable cache; the
      HTML is `no-store`.
- [ ] CSP is `default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none';
      base-uri 'none'`.
- [ ] Token contrast tests pass for every published pair; control boundaries ≥ 3:1.
- [ ] Every page passes the state matrix in Appendix B.
- [ ] XSS tests cover every dynamic slot, including attributes and URLs.
- [ ] No approver identity, token, secret, raw payload or free text is rendered.
- [ ] The UI still imports only the standard library and `immune.ui`; import-linter is green.
- [ ] `API_CALLS` is unchanged or exact; `SCHEMA_FIELDS` covers every read field.
- [ ] `/plans` is additive; every old URL still works; `render_*` names remain.
- [ ] Demo mode 404s scenario routes in pilot mode; CSRF and the server-side mutation proxy
      are unchanged.
- [ ] Queue fan-out is concurrent and bounded by one timeout; degraded sections are visible.
- [ ] Responsive, keyboard, zoom, reduced-motion, forced-colours and print checks are recorded.
- [ ] `make lint`, `make typecheck`, `make test-ui`, `make test-contract` and `make test` pass;
      `make test-phase8` passes, and `make verify-phase8` is run where Docker/DB are available.
- [ ] `docs/demo-script.md`, README console text and `progress.md` are updated in the same
      change.

Any unchecked item is reported as incomplete; it is never implied to pass.

---

## Appendix A — Page state matrix

| Page | Populated | Empty | Degraded | Upstream error | Special |
|---|---|---|---|---|---|
| Queue | Cases + KPIs + panels | `No cases yet` | Metrics/watermarks/plans/approvals/alarms independently | 502/503 full page | Filtered-empty; legend |
| Case | Identity + decision + evidence | No evidence/tasks | Plan/tasks/activity unavailable | 502/503 full page; 404 | Reconciliation; suppression; long values |
| Plans index | Plans | No plans | — | 502/503 | Cursor pagination |
| Plan detail | Capacity + items | Empty selected/deferred/suppressed | — | 404; 502/503 | Overrun; near tie; previous/first |
| Learning | Fitness/memory/checkpoints | No labels/no memory/no checkpoints | No audit shift | 502/503 | Sealed-holdout notice |
| Audit | Verified chain + entries | No entries | Metrics unavailable | 502/503 | Chain broken; anchor mismatch; no anchor |
| Scenarios | Idle/running/paused | No scenarios | — | 502/503 after POST | Reset disclosure; pilot 404 |
| Errors | — | — | — | 404/403/502/503 | Shell; safe copy |

## Appendix B — Review checklist

**Visual**

- [ ] One accent; status colours reserved; no gradients/glass/ornament.
- [ ] One `h1`; section hierarchy is obvious; spacing follows 4/8 rhythm.
- [ ] Tables scan cleanly at 13 px; numeric columns align; hashes wrap.
- [ ] Dense but not cramped; cards group related facts.

**Content**

- [ ] Labels are humanised; raw enums remain available where auditors need them.
- [ ] `π` is explained; actions and basis have a legend.
- [ ] Empty states say what to do next.
- [ ] Errors say what failed and what is safe; no stack traces.

**Interaction**

- [ ] All controls are native and keyboard operable.
- [ ] Focus is visible on every control; skip link works.
- [ ] Details/disclosures can be operated without a mouse.
- [ ] No hover-only information.

**Accessibility**

- [ ] Contrast tokens pass; status is icon + text + colour.
- [ ] Tables have captions and scoped headers.
- [ ] Icons are decorative or labelled; no icon-only controls.
- [ ] 320 px, 200 % zoom, reduced motion, forced colours and print pass.

**Safety**

- [ ] Read-only boundary is visually and functionally intact.
- [ ] No approver identity, token, secret, raw payload or free text.
- [ ] No external assets, scripts, inline styles or build step.
- [ ] Demo routes are absent in pilot mode.

## Appendix C — Copy reference

| Context | Copy |
|---|---|
| Console footer | “IMMUNE · read-only console · API-driven · no stock changes” |
| Shadow legend | “Shadow records the decision only. Assisted requires a human approval. The console never approves.” |
| Provisional legend | “Provisional cases may still be revised by late events; final cases are stable.” |
| Learning notice | “The learning holdout remains sealed. Learning-on and frozen arms were identical by construction in Phases 6/7; this panel shows plumbing, not lift.” |
| Queue empty | “No cases yet. Start the demo scenario from Scenarios, or wait for the worker to process events.” |
| Filtered empty | “No cases match these filters. Clear the filters or change the run.” |
| API unavailable | “The Query API is unavailable. The console is read-only and cannot retry automatically; refresh after the API is healthy.” |
| Audit broken | “Incident: audit chain broken. Stop and follow the audit-chain runbook before serving more decisions.” |
| No anchor | “No audit anchor exists yet. Anchoring is pending; this is not a chain failure.” |
| Scenarios reset | “Reset starts a new run. It never deletes events or audit rows.” |
