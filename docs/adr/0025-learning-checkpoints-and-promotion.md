# ADR-0025 — Learning checkpoints, promotion, rollback and retirement (Phase 6)

- **Status:** Accepted
- **Date:** 2026-12-07
- **Owner:** Project owner
- **Scope:** Phase 6 checkpoint cadence, candidate gates, registry promotion and retirement
- **References:** architecture §5.5, §8; ADR-0017; ADR-0018; ADR-0023; `docs/learning.md`

## Context

Promoting a threshold candidate on the same labels that produced it would overfit and could
degrade precision. Active artifacts are immutable, and the Phase 4 registry already supports
pointer promotion and rollback. Phase 6 must reuse that registry rather than invent a second
one.

## Decision

1. **Cadence and identity.** A checkpoint is considered only after a simulated UTC day boundary
   and when the global watermark is at or beyond the boundary plus allowed lateness. The ID is
   `uuid5(LEARNING_NAMESPACE, "checkpoint:{run_id}:{day}")`; `(run_id, simulated_day)` is unique,
   so a replay cannot double-promote.
2. **Candidate scope.** Only configured scalar-threshold jitters for `residual_z`,
   `poisson_residual` and `dwell_sequence`. Seeds derive from
   `(run_id, day, family, base_artifact_id, policy_version)`. A candidate is a new
   content-addressed manifest; the active artifact is never mutated.
3. **Shadow gates.** A candidate must satisfy `support >= min_support`,
   `fitness >= active_fitness + fitness_margin`, `false_positive_rate <= fp_budget` and
   `compute <= cap`. Every candidate records an enumerated decision and reason, including
   rejected ones.
4. **Promotion.** The best passing candidate per family is promoted through
   `ArtifactRegistry.promote()` with reason `learning_checkpoint` and actor `system`. A
   skipped checkpoint records no promotion. The previous artifact remains readable.
5. **Rollback.** A manager-only, idempotent command calls the registry rollback, restoring the
   exact previous pointer and writing an audit entry. Rollback is a pointer change, not a
   deployment.
6. **Retirement.** `learning.family_state` can mark a family `retired` after
   `min_evaluations` and sustained precision below `precision_floor`. Detection skips a retired
   family. Reinstatement is a manager-only audited action. Artifacts and promotion history are
   never deleted.
7. **Failed checkpoints.** A failure moves the checkpoint to `failed` with a bounded reason and
   is retried idempotently. It never leaves a partial promotion.

## Consequences

- Active artifacts stay immutable and every promotion is reversible.
- Candidate IDs and decisions are reproducible from the checkpoint coordinates.
- Retirement is a visibility/selection change, not data deletion.
- A separate learning worker remains a Phase 7/8 scale decision; Phase 6 runs checkpoints in
  the existing worker process.
