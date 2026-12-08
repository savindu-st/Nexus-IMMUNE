# ADR-0026 — Risk-stratified random audits and IPW (Phase 6)

- **Status:** Accepted
- **Date:** 2026-12-07
- **Owner:** Project owner
- **Scope:** Phase 6 audit sampling, labels, coverage and inverse-probability weighting
- **References:** architecture §8, §9.5; ADR-0016; ADR-0023; `docs/learning.md`

## Context

Alarm-only validation cannot estimate missed detections. Counting only completed audits as
negatives would bias recall downward; counting all sampled locations as positives would bias it
upward. Audit labour also competes with triage, so Phase 6 must reuse the existing audit reserve
rather than create a second budget.

## Decision

1. **Alarm-independent frame.** The sampling frame contains every eligible SKU-location for a
   shift, independent of alarm state. An unflagged location uses the explicit `"unflagged"`
   archetype stratum.
2. **Strata.** `value_bucket × zone_risk × confidence_bucket × archetype_family`. The frame and
   strata are deterministic for a shift.
3. **Budget.** Reuse `triage.audit_reserve_share` and `minutes_per_count`; do not create a second
   reserve. The default reserve is 10% of controller count minutes; the report sweeps
   0/5/10/20%.
4. **Selection.** Allocate proportionally with a configured minimum per stratum. Seed the PRNG
   with `(run_id, shift_key, policy_version)`, and record `selection_probability = n_h / N_h` on
   every sample. Selection is independent of alarms.
5. **Labels.** A controller records `confirmed`, `rejected` or `inconclusive` through the guarded
   learning endpoint or the eval sim-operator path. Audit labels are unique per sample and are
   never joined into case TP/FP or case precision.
6. **Estimator.** `TP_hat = sum(y_i / p_i)` and
   `recall_hat = detected_true_positives / TP_hat`. Confidence intervals use a deterministic
   cluster bootstrap by stratum (default 2,000 resamples, fixed seed). If `TP_hat = 0`, recall
   is `null` with a zero-denominator reason, not zero or one. Effective sample size and any
   zero-probability stratum are reported.
7. **Censoring.** Unlabelled samples at the window end are `censored`, not negative. Coverage,
   labour minutes and per-stratum counts are reported.

## Consequences

- Audit true positives on unflagged locations cannot inflate case precision.
- Recall estimates carry selection uncertainty and are reproducible for a fixed seed.
- The demo audit frame is derived from detected case geography and is a recorded limitation;
  production sampling uses the eligible-location frame.
- Audit labels remain learning records, not a new event type and not stock decisions.
