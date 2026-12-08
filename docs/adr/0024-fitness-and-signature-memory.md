# ADR-0024 — Fitness, attribution and signature memory (Phase 6)

- **Status:** Accepted
- **Date:** 2026-12-07
- **Owner:** Project owner
- **Scope:** Phase 6 fitness, credit attribution, calibration counters and memory
- **References:** architecture §5.5, §9.5; ADR-0023; `docs/learning.md`

## Context

A single case can carry evidence from several detector families. If every contributor is
credited, fitness rises without any family improving. Recurrence also needs a bounded,
non-executing response that cannot become an automatic stock write.

## Decision

1. **Highest-π attribution.** A labeled case ranks contributors by
   `(calibrated_probability DESC, detector_family ASC, alarm_id ASC)`. The winner receives
   TP/FP/excluded credit; every other contributor is recorded with role `contributor` and
   receives no fitness credit. The rule is deterministic across in-memory and PostgreSQL.
2. **Count and cost fitness are reported side by side.**
   `F = (TP + prior_tp) / (TP + FP + prior_tp + prior_fp)` and
   `F_cost = (value_tp + prior) / (value_tp + value_fp + prior)`. Priors are configured and
   hashed in the learning policy. Neither formula silently substitutes for the other.
3. **Calibration counters, not in-place refits.** Every label increments per-family score bins.
   A calibrator may only be refit inside a checkpoint and follows the same artifact
   promotion/rollback rules as detectors.
4. **Signature memory key.** `(run_id, archetype_family, sku_family, zone_key, shift_type,
   detector_family)`; missing `sku_family` is the explicit `"unknown"` value. No GTIN-level or
   personal identity is stored.
5. **Late labels.** `hit_count` increments for every label. `last_outcome` and
   `last_outcome_at` only change when `(recorded_at, outcome_id)` is newer. Replay order
   therefore does not change the last outcome.
6. **Bounded, non-executing response.** A recurrence at or above `recurrence_hits` applies a
   capped severity uplift and records a prefill action/level on the plan item. It never creates
   an approval, task, control command or stock write. Frozen mode applies nothing.
7. **Versioned aggregates.** Fitness, memory, calibration and family state carry a `version`;
   the database rejects stale writes and deletes.

## Consequences

- Credit history can be audited per outcome, family and artifact.
- A noisy contributor cannot lift its family's fitness without winning attribution.
- Memory is a ranking/display aid, not an authority to act.
