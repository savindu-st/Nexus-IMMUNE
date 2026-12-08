# Evaluation Power Analysis and Pre-Registration

**Phase 3** · **Version 1.0** · Pre-registered before opening the detection holdout

This note fixes the statistical protocol before any detector sees the detection holdout. It
follows [`docs/evaluation.md`](evaluation.md), [ADR-0016](adr/0016-truth-episodes-matcher-holdout.md)
and architecture §9.5. Changing a number here after the holdout is opened invalidates the
result.

## 1. Primary metric and target

- **Primary metric:** case-level precision on injected episodes.
- **Planning value:** precision ≈ 0.85.
- **Target 95% half-width:** ±0.05.
- **Lower-bound sample size without clustering:**
  `n = 1.96² · 0.85 · 0.15 / 0.05² ≈ 196` eligible cases.
- The ~196 figure is a lower bound, not a target chosen after looking. It assumes independent
  cases; truth episodes are the real cluster.

## 2. Clustering and effective sample size

The unit of power is the **episode**, not the seed, case or event. Cases on one episode share
a truth label and a location, so they are correlated.

- Pre-registered design effect: **1.5**.
- Effective sample size: `n_eff = n / 1.5`.
- Target eligible episodes for the primary precision interval: **300** (effective ≈ 200).
- Target injected episodes per archetype before a per-archetype claim: **30**.
- Pool families for gate decisions. Report per-archetype intervals but do not gate on
  single-digit counts.
- Seeds are not the unit of power. Multiple seeds are used to estimate run-to-run variation,
  not to inflate `n`.

Status at Phases 3: the demo has 8 injections and the calibration scenario is configured for
16 injections; neither meets the 30-per-archetype target. This is recorded as a Phase 4/7
dataset-generation obligation, not hidden. The holdout is sealed and no Phase 3 metric reads
it.

## 3. Intervals

- Wilson score interval for proportions (primary precision, recall, per-archetype).
- Cluster bootstrap by episode for recall and by case/episode for precision; 95% percentile
  interval; seed `7`; 1,000 resamples by default; both recorded in every report.
- The CIs cover simulator sampling variation, not simulator misspecification. The fidelity
  note and profile A/B analysis are reported separately.

## 4. Secondary metrics and multiplicity

Secondary metrics are recall, detection latency p50/p95, unresolved and superseded counts,
count efficiency, value found and the equal-budget comparison. They are reported as
**exploratory** in Phase 3. Phase 4 must pre-register detector-tournament selection
multiplicity before comparing detector families. No secondary metric may turn a failed
primary gate into a pass.

## 5. Negative controls

The report always includes detector-free, shuffled-label and random-alarm controls. A control
that beats the real result is a finding. Random alarms are generated from random GTIN/location
identities and do not reuse episode labels.

## 6. Equal-budget rule

IMMUNE, ABC cycle counting and random audits pay the same audit minutes and labour cost. The
ABC arm is the budget anchor; IMMUNE and random receive the same minutes. Value found,
counts, cost and bootstrap intervals are reported for all three. The baseline is a cost model,
not a routing simulation.

## 7. Holdout and unseal

- Phase 3 may generate the detection holdout and must seal it. It must not compute or publish
  detection metrics on it.
- Phase 4 uses calibration only.
- Phase 7 opens the holdout after a signed unseal record names the frozen config hash and the
  pre-registered primary metric. Any post-unseal change to the config, matcher or truth
  contract invalidates the result.
- The unseal record must include the dataset ID, manifest hash, truth hash, split config hash
  and the code version.

## 8. Phase 7 concrete values

Phase 7 consumes the Phase 3 planning values and freezes the concrete numbers in
`configs/eval/phase7_protocol.v1.yaml`:

| Field | Frozen value |
|---|---|
| Primary metric | `case_precision_injection_only` |
| Primary point-estimate gate | 0.80 |
| Primary interval | two-level cluster bootstrap, 2,000 resamples, seed 7 |
| Planning design effect | 1.5 |
| Target eligible pooled episodes | 300 |
| Minimum injection episodes per archetype | 30 |
| Recall gate | 0.75 (0.842 calibration point − 0.10, rounded to 0.05, floor 0.50) |
| Latency gate | median < 24 simulated hours; p90 reported |
| Multiplicity | Holm–Bonferroni, alpha 0.05, secondary and ablation; primary unadjusted |

The campaign matrix uses ten calibration seeds (`42`, `43`, `101`–`108`), shift seeds
`101`–`103`, ablation seeds `101`–`103`, primary holdout seed `2027` and replication seeds
`2031`/`2032`. The powered holdout is 30 days, 120 SKUs and 40 injections per archetype. The
old two-day slice remains sealed and unused.

The observed design effect and effective sample size are reported against the 1.5 planning
value; a larger observed value records the run as underpowered rather than widening the
claim. Intervals cover simulator sampling variation, not simulator misspecification.
