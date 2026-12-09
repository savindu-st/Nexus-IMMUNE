# ADR-0037 — Final assisted-mode and lot-expiry decision (Phase 8)

- **Status:** Accepted
- **Date:** 2026-12-09
- **Scope:** Phase 8 WMS go/no-go and the lot-expiry truth decision
- **References:** ADR-0022, ADR-0032, ADR-0034; `docs/phases/phase-8-report.md`;
  `artifacts/reports/phase8/assisted_shadow.json`

## Context

Phase 5 split the decision: GO for the deterministic stub, NO-GO for a real WMS. Phase 8 adds
the HTTP adapters, the fake-WMS fault matrix and a shadow harness. No real WMS site is
available in this environment. The all-truth sweep also still reconstructs only quantity and
negative-available differences; a full physical/observed lot-expiry ledger does not exist.

## Decision

1. **GO — fake WMS, test/demo only.** The shadow harness records zero unapproved writes,
   100% evidence cards on its control run, shadow/assisted parity and a single external write
   with the stable idempotency key. This is contract verification, not production readiness.
2. **NO-GO — real-WMS assisted writes.** Real writes remain disabled until a real-site shadow
   period supplies the same evidence, the approval SLA is measured on that site, and a
   superseding ADR is signed. Default control mode remains `shadow`. The HTTP adapter can be
   configured, but `IMMUNE_ENV=pilot` is required and the real write decision is not implied by
   the adapter existing.
3. **Defer the full lot-expiry ledger.** Keep the injection-only truth plus the observable
   corrected-expiry event and publish the diagnostic limitation. A GO would be a separate
   truth-contract increment with its own migration, protocol and gate. It must not be smuggled
   into Phase 8.
4. The Phase 7 precision failure (0.665049), count-efficiency failure (−33.86%), profile-B
   shift finding (11.68 points), learning exploratory result and performance finding
   (4,378.983 s) remain published unchanged. Phase 8 does not re-score or reopen either
   holdout.

## Consequences

- The pilot package can be complete with real-WMS assisted writes still NO-GO.
- `not_run` real-site and managed-PITR evidence is explicit and never becomes a pass.
- A future real-site engagement starts from the adapter contract and the shadow harness, not
  from a code rewrite.
