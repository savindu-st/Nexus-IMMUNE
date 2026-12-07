# ADR-0020 — Capacity-constrained triage and plan hash scope

- **Status:** Accepted
- **Date:** 2026-12-07
- **References:** architecture §4.5, §7.2–7.3; `configs/policy/triage.v1.yaml`,
  `configs/policy/costs.v1.yaml`; `docs/triage.md` §3–4, §8

## Context

Phase 4 produced calibrated alarms and evidence but no notion of expected cost, finite
supervisor capacity or an auditable shift plan. Detection evaluation already has an
equal-budget baseline; Phase 5 needs a deterministic planner that can be replayed and
compared to ABC/random at the same count budget.

## Decision

1. Severity and expected cost use the architecture §7.2 formulas with integer cents and
   `Decimal`; `Decimal.ln` is used under a fixed context. Scores are quantized before
   comparison.
2. A plan is emitted only when a tick passes `shift_end + allowed_lateness` and the global
   watermark has finalized the shift. Decision/control sources are excluded from the
   inventory watermark.
3. Cases are ranked by `benefit / minutes` with deterministic tie-breaks. Controller,
   supervisor and QA budgets, approval time, alert cap, reserved audit share, aging and
   fairness are applied.
4. Guardrails select first and may overrun a budget; the overrun is recorded. Provisional
   cases are capped at L2 and never trigger a control action.
5. Plans and plan items are immutable. A revision has a new ID and `previous_plan_id`; the old
   plan is never edited.
6. Immutable plans/items are included in the finalized action log. Wall-clock fields are
   excluded. Phase 1–4 scenarios contain no plans and keep their golden hashes.
7. The Phase 5 curve re-ranks the same evaluation cases at equal budgets; truth is joined only
   after ranking. The detection holdout remains sealed.

## Consequences

- Policy YAML changes require a new policy version/content hash and a new plan.
- Plan generation is deterministic across in-memory and PostgreSQL adapters.
- A negative or equal-to-baseline curve is a published finding, not a gate failure dressed
  up as success.
