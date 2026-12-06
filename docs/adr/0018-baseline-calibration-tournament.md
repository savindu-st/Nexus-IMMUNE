# ADR-0018 — Baseline, robust score, calibration and tournament

**Status:** Accepted · **Date:** 2026-12-06 · **Phase:** 4

## Context

The Stage 1 signal must be explainable, stable on sparse warehouse cells and comparable
across contexts. The Stage 2 zoo must not drown the queue in candidate alarms. Calibrated
probabilities must be honest under small positive counts, and the tournament must not become
post-hoc family selection. The detection holdout is sealed until the Phase 7 unseal record.

## Decision

### Baseline hierarchy

- Contexts fit parent before child: global → zone → family → family×zone → SKU →
  SKU-location.
- Count features use Gamma–Poisson with a conjugate parent prior and a variance floor.
- Quantity and duration features use normal–normal on `log1p(q)`.
- `tau²` is method-of-moments with the configured variance floor. Children record shrinkage
  weight and effective sample size; a sparse cell falls back to its parent via
  `minimum_support`, not a hard sample-count switch.
- Calendar profiles are shift × day-type with an ABC-dependent half-life (`A=14`, `B=30`,
  `C=90` days), refit daily. There is no 168-cell thin grid.

### Robust score

For a feature value `q`:

```text
r     = log(1 + q) − mu_log
sigma = max(1.4826 * MAD(residuals), delta_method, epsilon)
z     = r / sigma
```

The MAD factor is applied once. The delta-method term prevents zero-MAD sparse cells from
producing an infinite score. Every score is finite and quantized to six decimals before a
threshold or evidence record. Count and quantity models are not mixed: the Poisson residual
family uses `(q − mu) / sqrt(max(mu, 1))` separately.

### Candidate rate

Stage 1 scores every finalized window. Stage 2 runs only on candidate windows whose maximum
Stage 1 absolute score is at least `stage2_min_score`, capped per zone-hour and per run-hour.
The default configuration is 25 candidate scorings per zone-hour and 250 per run-hour. The
innate rules are always evaluated; they are not subject to the Stage 2 budget.

### Calibration

- Platt scaling is the default per-family calibrator.
- Isotonic regression is disabled below 200 positives.
- `pi_case = max(pi_i)` is the default case probability. The logistic meta-model is an
  explicit ablation and is never described as an independence claim.
- Brier must be no worse than the uncalibrated max baseline; ECE and reliability bins are
  reported, not gated.
- Labels join only in the evaluation harness after scoring. Calibrators fit on the
  calibration split; the detection holdout is never read.
- `belief_confidence` is measured for reliability and documented as not a posterior.

### Tournament

- Arms and families are pre-registered in `configs/detectors/tournament.v1.yaml`; the file is
  hashed before the run.
- Arms: innate only → + Stage 1 → + Isolation Forest → + MCD/LOF/dwell → meta ablation.
- Primary metric: case-level precision on injected calibration episodes, using the Phase 3
  matcher and grace/tolerance contract. Secondary: recall, latency, Brier/ECE, alarms per
  case, candidate rate, evidence completeness, baseline health.
- A family is enabled only when its alarm-only precision Wilson lower bound is at least
  0.30, it contributes at least one injected episode not already matched by the innate arm,
  and its false positives do not exceed its true positives. Families that fail are disabled
  in the default configuration and reported as negative results.
- Random alarms, shuffled labels and detector ablation are negative controls. Underpowered
  per-archetype results are labelled exploratory; no per-archetype gate is claimed.
- Profile A tunes and profile B is evaluated once. Both are reported separately.

### Freeze

Thresholds, family enablement, calibrator method and candidate limits are configuration
hashes recorded in the tournament and report manifests. Changing any of them after the
detection holdout is opened invalidates the final evaluation.

## Consequences

- Sparse SKU cells shrink to a parent instead of producing unbounded z-scores.
- The default detector set remains explainable even when the Stage 2 zoo is present.
- A family that looks good in-sample but fails the pre-registered rule is published as
  disabled, not silently tuned.
- Phase 4 reports calibration and sensitivity inside the simulator, not external validity.

## References

- `docs/detection.md`, `docs/power-analysis.md`
- `configs/detectors/baseline.v1.yaml`, `families.v1.yaml`, `calibration.v1.yaml`,
  `tournament.v1.yaml`
- `docs/phases/phase-4-report.md`
