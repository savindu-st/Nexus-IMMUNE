# Simulator Fidelity and Noise Sensitivity

**Phase 3** · **Version 1.0** · Review with `docs/phases/phase-3-report.md`

The simulator is the largest external-validity risk in the evaluation. This note records what
was calibrated, what was not, and how sensitive the Phase 3 results are to the noise profile.
It does not claim that the synthetic world matches a real warehouse.

## 1. Calibration source

| Item | Value |
|---|---|
| Calibration source | `synthetic-phase3` |
| Calibration version | `1` (profile A), `1-shifted` (profile B) |
| Real WMS data | Not used in Phase 3; no licensed M5 data loaded |
| Network at runtime | None |

Profile A is the tuning profile. Profile B is the shifted evaluation profile: more missed
scans, longer scan and sensor delay, more duplicates, more wrong scans and longer outages.

## 2. Profiles

| Parameter | Profile A | Profile B | Profile clean |
|---|---:|---:|---:|
| Scan miss rate | 3% | 8% | 0% |
| Scan delay | 5 min | 12 min | 0 |
| Duplicate delivery | 1% | 3% | 0% |
| Sensor latency | 8 min | 20 min | 0 |
| Wrong scan | 0.3% | 2% | 0% |
| Outage probability/day/source | 35% | 60% | 0% |
| Outage duration | 45 min | 90 min | 0 |

The simulator applies noise to the observed layer only. Physical mutations are recorded even
when the scan is missing. The unit test `test_scan_miss_rate_is_recovered` configures 100
receipts and checks that the recovered miss rate from the observed ledger is close to the
configured rate; `test_source_outage_creates_heartbeat_gap` checks that an outage removes
heartbeats for longer than the normal interval.

## 3. Profile A/B result on the demo dataset

The two-day demo scenario (`configs/scenarios/eval_demo.yaml`) was generated and evaluated
once per profile. Both runs use the same scenario, seed, archetypes, matcher and tolerances.

| Measure | Profile A | Profile B |
|---|---:|---:|
| Dataset ID | `ds-1fe1336d2601538c9747` | `ds-defb4644c6ae5ea29c6f` |
| Events | 980 | 947 |
| Ticks | 577 | 577 |
| Injections | 8 | 8 |
| Truth episodes (all truth) | 57 | 63 |
| Injection-only precision | 0.333 | 0.250 |
| Injection-only recall | 0.125 | 0.125 |
| Injection-only latency p95 | 3,600,000 ms | 4,140,000 ms |
| All-truth precision | 0.333 | 0.250 |
| All-truth recall | 0.018 | 0.016 |
| All-truth false positives | 0 | 0 |
| All-truth unresolved | 2 | 3 |
| Action-log hash | `3b9d5f92…b15f` | `74ddb563…b8f3` |

Interpretation:

- The all-truth episode count rises from 57 to 63 when the noise profile shifts, as expected:
  missed and delayed scans create more natural physical/record divergences.
- Injection-only recall is unchanged (0.125) because Phase 3 has no detectors for seven of the
  eight archetypes; only the phantom-receipt obligation path opens cases. Precision and the
  unresolved count shift because profile B creates more natural missing-scan cases. This is
  an honest statement about Phase 3, not evidence that the detector is noise-invariant. Phase
  4 must re-run the profile A/B comparison once the detectors exist.
- The action-log and state hashes differ because the observed streams and case timing differ.
  The dataset and truth hashes differ for the same reason.

## 4. Sensitivity plan

1. Sweep quantity tolerance (±1 unit, ±1%, ±2%, ±5%) and cold-chain duration (5, 15, 30 min).
2. Sweep profile B in two steps: scan-only degradation, then sensor/outage degradation, to
   separate their effects.
3. Add the legitimate-pattern set to every split and report any alarm as a false positive.
4. Calibrate against pilot/WMS data when available. Until then, label all results
   synthetic-only and do not use them as external-validity claims.
5. Report CIs as simulator sampling variation, not simulator misspecification.

## 5. Known limitations

- The physical world is a simplified warehouse: one site, synthetic demand, fixed zone/bin
  topology and a deterministic SimPy schedule.
- Temperature truth is represented by the cold-chain injection window; the observed sensor
  path carries latency and misses, but the all-truth sweep does not reconstruct a temperature
  ledger. Cold-chain episodes are therefore injection-only in Phase 3.
- Expiry drift is represented by the injection episode; the all-truth sweep compares
  quantities, not lot expiry metadata.
- The scanner/outage model is a rate model, not a device-level model.
- Parquet I/O uses DuckDB rather than pyarrow in this runtime; the artifact contract is the
  Parquet layout and hash. The Phase 3 report records the environment finding.
