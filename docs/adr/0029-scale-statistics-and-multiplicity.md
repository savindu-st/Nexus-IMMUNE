# ADR-0029 — Scale statistics, design effect and multiplicity

**Status:** Accepted · **Date:** 2026-12-08

## Context

A pooled precision computed from many simulated episodes is not automatically as
informative as the same number of independent episodes. Runs share a world, a baseline and
a detector configuration; episodes inside a run share sensor noise and a truth generator.
Reporting only a Wilson interval over pooled cases would overstate the evidence.

## Decision

1. The unit of power is the **episode**, not the seed, case or event. The primary holdout
   targets at least 300 eligible pooled episodes and at least 30 injection episodes per
   archetype.
2. The primary precision interval is a **two-level cluster bootstrap**: resample runs with
   replacement, then clusters within each selected run; for precision a cluster is the
   matched episode or the unmatched case, for recall it is the episode. Defaults are 2,000
   resamples and seed 7, frozen in the protocol.
3. Wilson intervals are reported per run and on pooled counts beside the primary cluster
   interval. The cluster interval is primary; Wilson is the conservative cross-check.
4. The observed design effect is `deff = var_cluster / var_srs` with
   `var_srs = p(1-p)/n` (Wilson variance at the 0/1 boundary) and `n_eff = n/deff`.
   The planning value is 1.5. If the observed value exceeds 1.5 the run is recorded
   **underpowered**; the claim is not silently widened.
5. The primary gate is a single pre-registered test and is not multiplicity-adjusted.
   Secondary metrics and ablation comparisons use Holm–Bonferroni at alpha 0.05. The
   detector tournament keeps its own pre-registered Holm rule; both are reported.
6. Missing data is visible: unresolved cases stay in the primary denominator, precision
   excluding unresolved and superseded/data-gap cases are separate columns, censored
   learning cases and failed cells are listed. A missing check is `not_run`, never `pass`.
7. Every gate has `pass`, `fail`, `finding` or `not_run`, a point estimate, an interval or
   threshold, and a reason code.

## Consequences

- `pooled.json` carries per-run and per-archetype tables plus design effect and ESS.
- Single-digit per-archetype counts are reported but not gated.
- A negative result, including a control that beats the real result, is published unchanged.

## References

`docs/phases/phase-7-evaluation-at-scale.md` §5.4, §6.4, §9;
`src/immune/eval/stats.py`; `src/immune/eval/pooled.py`; `docs/power-analysis.md`.
