# ADR-0023 — Learning labels, mode boundary and truth isolation (Phase 6)

- **Status:** Accepted
- **Date:** 2026-12-07
- **Owner:** Project owner
- **Scope:** Phase 6 labels, mode, truth boundary and audit labels
- **References:** architecture §5.5, §8, §9.5, §11; ADR-0009; ADR-0015; ADR-0016;
  `docs/learning.md`

## Context

Phase 6 turns case outcomes and random audits into learning state. The obvious shortcut is to
train on simulator truth, which would invalidate every reported metric and leak the sealed
holdout. A second shortcut is to treat approvals or audit labels as case labels, which would
inflate case precision.

## Decision

1. **Case labels are outcomes only.** A `CaseOutcomeRecord` with source `human` or
   `sim_operator` is the only case label. `sim_truth_eval` is rejected at the API, application
   and database boundary; the database check constraint and grants make it unrepresentable.
2. **Excluded outcomes are not TP/FP.** `inconclusive`, `duplicate` and `superseded` increment
   separate counters and never enter count or cost fitness numerators/denominators.
3. **Audit labels are separate.** `learning.audit_label` is linked to an audit sample, not a
   case. Audit labels never enter case fitness or case precision.
4. **Frozen is the default.** `configs/policy/learning.v1.yaml` is the single mode source.
   `IMMUNE_LEARNING_MODE` is a test/demo override only. Frozen mode does not read signature
   memory, generate candidates or promote. It may record fitness counters for reporting.
5. **Truth isolation.** `immune.domain`, `immune.application`, `immune.memory` and
   `immune.detectors` do not import `immune.eval` or truth modules. Only the evaluation
   harness joins truth, after learning decisions. The database denies `sim_truth` to
   `immune_app`.
6. **No new event type.** Case labels reuse the existing `outcome` decision event and
   `triage.case_outcome`. Audit labels are append-only learning records with event time, not
   stock decisions and not control-path events.

## Consequences

- Labels can be replayed from the existing append-only outcome ledger.
- Audit coverage cannot be mistaken for case precision.
- Frozen Phase 5 action-log hashes are unchanged; learning records are outside that hash
  scope.
- The detection holdout remains sealed; opening the learning holdout requires the
  pre-registered protocol and a signed access record (ADR-0026).
