# ADR-0016 — Truth episodes, matcher, metrics and holdout policy

**Status:** Accepted
**Date:** 2026-12-06
**Companions:** Architecture §9.4–9.5; ADR-0015

## Context

Phase 4 and later phases need a measurement contract that is fixed before detectors are
optimised. The contract has to define what counts as an episode, when a case matches it,
how precision and recall are computed, how uncertainty is reported, and when a holdout may
be opened.

## Decision

1. **Two truth episode sources.** Injection episodes come from the injection window and are
   guaranteed for all eight archetypes. Divergence episodes come from a tick-grid sweep of
   the physical and observed ledgers. A divergence that overlaps an injected episode on the
   same GTIN/lot and a compatible location is folded into the injection episode rather than
   counted twice. Divergences without an injection are labelled `quantity_mismatch` or
   `negative_available`, not a fake archetype.

2. **Tolerances are policy, not detector thresholds.** `configs/eval/tolerances.v1.yaml`
   defines the quantity bound (`max(units, ratio × expected)`), cold-chain duration,
   location compatibility, grace windows and expiry horizon. Tolerances are versioned and
   swept in sensitivity analysis.

3. **Matching rules.** A case and episode are compatible only when GTIN matches, the location
   is exact or compatible through a configured zone, the archetype family is compatible, and
   the case detection time is inside the pre-episode grace window and post-episode grace
   window. Candidate pairs are assigned deterministically by case detection time, episode
   start, case ID and episode ID. A case matches at most one episode; the primary metric
   matches at most one case per episode. Extra cases are false positives.

4. **Detection time is when the case opened**, not the causative event time. This keeps
   latency honest for deadline-driven rules.

5. **Metrics.** Primary metric is case-level precision on injected episodes:
   `TP / (TP + FP + unresolved)`. Precision excluding unresolved cases is reported beside it.
   Recall is episodes with at least one matching case divided by episodes in scope. Latency
   is the first matching case detection time minus episode start, with p50/p95. Injection-only
   and all-truth tables are always reported side by side. `SUPERSEDED` cases are reported
   separately and are never false positives. `DATA_GAP` cases are reported separately from
   inventory precision. Provisional cases are scored on their finalized outcome.

6. **Intervals.** Wilson intervals for proportions; cluster bootstrap by episode and run for
   the report. The bootstrap seed and resample count are recorded. The report states that
   intervals cover simulator sampling variation, not simulator misspecification.

7. **Splits and holdout.** `configs/eval/splits.v1.yaml` defines self, calibration, detection
   holdout and learning holdout. Phase 3 may generate the detection holdout but must not
   compute or publish metrics on it. The harness refuses sealed/holdout splits; generation
   writes `SEAL.json` with the manifest and split hashes and an access log. Opening the
   holdout needs the pre-registered Phase 4/7 unseal procedure.

8. **Equal budget.** The ABC cycle-count baseline, random audits and IMMUNE spend the same
   audit minutes and labour cost. The comparison reports counts, cost, value found and
   intervals. The baseline is a cost model, not a routing simulation.

## Consequences

- Case-level precision can be compared across detector versions without redefining labels.
- A natural missing-scan divergence is visible in the all-truth table and does not inflate
  injection-only scores.
- The sealed truth store, the holdout guard and the manifest hash are the anti-circularity
  controls. Any post-unseal change invalidates the result.
- Per-archetype results with single-digit counts are reported but not used for gate decisions
  on their own.
