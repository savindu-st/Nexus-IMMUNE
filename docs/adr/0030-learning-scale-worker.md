# ADR-0030 — Learning scale-worker decision

**Status:** Accepted · **Date:** 2026-12-08

## Context

Phase 6 runs day-boundary checkpoints and random-audit scheduling in the existing worker
process. Phase 7 could add a dedicated learning worker or keep the current process. The
decision must be based on measured day-boundary and audit-scheduler load, not on an
assumption that separation is cleaner.

## Decision

1. **Keep checkpoint execution in the existing worker for Phase 7.**
2. The decision rule is measured: if a simulated day boundary plus the audit-scheduler pass
   exceeds the worker's polling budget or delays event processing beyond its p95 target,
   Phase 8 adds a dedicated learning worker. The measurement must be recorded before the
   Phase 7 report is signed.
3. No learning checkpoint, promotion, memory uplift or audit-driven adaptation runs during
   a detection-holdout cell. Learning arms are explicit, separate cells; detection
   evaluation stays in `frozen` mode.
4. The learning holdout remains sealed. If it is not opened under its own signed access
   record, the Phase 7 learning scale result is **calibration-only exploratory** and is
   labelled that way everywhere it appears.
5. Scalar-threshold candidates remain the only promotion scope. Clonal selection and the
   V-detector remain optional research spikes, disabled by default.

## Consequences

- No new runtime service, queue or scheduler is introduced in Phase 7.
- The Phase 7 report must state the measured load or record the measurement `not_run` and
  defer the decision, rather than implying the current worker is sufficient.
- A negative learning result is published, not cut.

## References

`docs/phases/phase-7-evaluation-at-scale.md` §5.7, §3.4, §12;
`docs/learning.md`; `docs/phases/phase-6-report.md`; `src/immune/workers/main.py`.
