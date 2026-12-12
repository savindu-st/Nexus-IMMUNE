# IMMUNE Improvement Program — Frozen Remediation Protocol

**Version:** `improvement-protocol.v1` · **Frozen:** 2026-12-12
**Status:** Frozen for Stage 0/A/C execution. Owner and reviewer signatures are recorded
separately; a missing signature blocks Stage B/D/E tuning, not the measurement work.

**Protocol hash:** the SHA-256 of this file's bytes is recorded in
`artifacts/reports/improvements/P0.2/protocol.sha256` and cited by every later result. The
hash is computed after the file is frozen; changing this file creates a new protocol version
and requires a new hash.

This protocol amends the Phase 7 protocol in
[`docs/evaluation-at-scale.md`](evaluation-at-scale.md) and the Phase 3 protocol in
[`docs/evaluation.md`](evaluation.md). If this document conflicts with
[`docs/architecture.md`](architecture.md) or `contracts/`, the architecture and contracts
win.

## 1. Scope and non-negotiable rules

1. The opened detection holdout is **read-only post-hoc material**. It is never used to
   select features, thresholds, matchers, calibrators, case-identity rules or variants.
2. The learning holdout remains **sealed**.
3. A new precision, recall or shift claim requires a **new pre-registered holdout** with a
   signed access record. No claim is made on the opened holdout.
4. Unresolved cases stay in the primary denominator. Closing an unmatched case makes it a
   false positive, never a true positive. `SUPERSEDED` and `DATA_GAP` exclusions require a
   recorded correction or a real data gap.
5. Every attempted variant is reported, including negative results. A failed improvement is
   published unchanged.
6. No post-unseal tuning. Reopening a holdout requires a new signed record and a new
   protocol.

## 2. Primary metric and denominator

The primary metric is **case precision in the injection-only scope** on a new holdout:

```
precision = TP / (TP + FP + U)
```

- `TP` is a case matched to an injection episode by the frozen matcher.
- `FP` is an eligible unmatched case that is closed with a real outcome other than a
  confirmed episode match.
- `U` is an eligible unmatched case still open or otherwise unresolved at run end.
- `SUPERSEDED` and `DATA_GAP` cases are excluded only when the case record carries the
  correction or data-gap basis. They are reported separately and never counted as TP.
- A matched case is a TP regardless of its status, including `CLOSED_REJECTED`; the match
  is the primary evidence.

Reported sensitivity bounds, never claims:

- `precision_if_unresolved_fp = TP / (TP + FP + U)` (equal to the primary precision);
- `precision_if_unresolved_tp = (TP + U) / (TP + FP + U)` (upper bound only);
- `unresolved_rate = U / (TP + FP + U)`.

The target is strict precision **≥ 0.80** with a 95% Wilson interval for the point estimate
and a two-level cluster bootstrap for the design-effect check. Recall must remain ≥ 0.75
(Phase 7 frozen derivation), and the unresolved rate must be ≤ 20% of eligible cases with no
unexplained increase.

## 3. Case identity and duplicate cases

Stage A measures duplicate cases; it does not suppress them. Axes:

- duplicate on a matched episode;
- no episode;
- family mismatch;
- location mismatch;
- time mismatch;
- superseded candidate;
- data gap;
- unknown.

The reconciliation must satisfy:

```
matched + duplicate + no_episode + family + location + time + superseded + data_gap + unknown
  = total cases
```

and `matched = TP`, `unresolved = U` in the frozen metric. A failure is a protocol
violation, not a result.

Any duplicate-suppression policy is a versioned behavioral change (B1). It must keep audit
history, attach the extra alarms as evidence, use deterministic tie-breaks (severity, then
detection time, then stable ID), and never delete a case. It is evaluated on calibration
only; a new holdout decides the claim. Case-identity changes require decision 8 in the
governance log.

## 4. Calibration and new-holdout split use

- Calibration data may be used for fitting, diagnostics, variant selection and the two
  pre-registered precision iterations.
- The new holdout is generated and sealed before any result is known. Its code version,
  configuration, artifacts and protocol hash are bound before unseal.
- OOF calibration follows the Phase 7 fold assignment; a cell is scored by a calibrator
  fitted without its labels.
- Case-level calibration uses `pi_case = max(pi_i)` across alarms on the same stable case
  key, unless a different aggregation is pre-registered before the run.
- Calibration is reported at the alarm and case level, overall, by detector family and by
  archetype. Decision curves are diagnostic, not a gate.

## 5. Holdout generation, sealing and access

The new holdout requires:

1. A frozen protocol with this document's hash.
2. A power analysis that meets §6.
3. Generation with `immune-eval holdout-prepare --authorize-holdout` (the flag is refused
   without owner authorization).
4. `SEAL.json` for each dataset and a unique dataset ID, manifest hash and truth hash.
5. `holdout-bind` before any unseal; the protocol identity is immutable once bound.
6. A signed access record with both `evaluation_owner` and `project_owner` signatures, a
   frozen 64-character protocol hash, artifact hashes, split config hash and code version.
7. One evaluation. Opening is one-way; no post-unseal tuning.

The guard refuses evaluation without the signed record, writes a refusal entry to
`HOLDOUT_ACCESS.log`, and never writes a metrics file on refusal. The opened Phase 7 holdout
and the learning holdout are outside this protocol.

## 6. Power analysis and minimum counts

The new detection holdout is powered for the precision gate, not for a secondary
subgroup:

- Target **320 eligible injection episodes**, **40 per archetype** across the eight
  archetypes, with the planned replication seeds.
- At `p = 0.80` and `n = 320`, the 95% Wilson half-width is about **0.044**; at `n = 40`
  per archetype it is about **0.124**. Per-archetype intervals are descriptive, not gates.
- A one-proportion test of `H0: p = 0.70` against `p = 0.80` at two-sided `α = 0.05` has
  power above **0.95** at `n = 320`. The design is therefore adequate to detect the
  10-point improvement the program needs, not merely to produce an interval.
- The profile-B shift gate uses the same holdout with a paired cluster bootstrap; the
  target is a precision drop ≤ 10 points and a recall drop ≤ 15 points. If the shift arm is
  underpowered for either, the result is a `finding`, not a pass.
- A power failure stops generation before sealing. The short dataset is never evaluated.

## 7. Precision iterations and multiplicity

- At most **two** precision iterations are allowed on calibration before the holdout is
  generated.
- Iteration 1: case identity/duplicate suppression (B1) with evidence closure; iteration 2:
  calibration and threshold changes (B4). Each iteration records its variants, config
  hashes and results.
- All variants are reported. No variant is silently dropped after seeing its result.
- The primary precision gate is a single pre-registered test and is not multiplicity
  adjusted. Secondary family, archetype and arm comparisons use Holm correction within
  their pre-registered family. Anything else is exploratory and labeled as such.
- A change that improves precision by removing or reclassifying unresolved cases is a
  protocol violation. A change that improves precision by suppressing true episodes is a
  recall failure.

## 8. Missing data and source gaps

- No imputation of missing events or truth. A source gap is a recorded `DATA_GAP` with an
  open/close time; the case remains in the denominator unless the metric's frozen data-gap
  rule excludes it.
- A case created during a gap is not a TP merely because the data is missing. It is
  classified as data-gap or unresolved with the gap record.
- Rate-limited or family-disabled alarms are recorded as such. They are not counted as
  detector misses and not hidden from the alarm-level table.
- A source outage drill must show zero alarms during the gap and the expected alarm after
  recovery before the outage change is accepted.

## 9. Reporting template

Every Stage A–E result uses:

1. `result.json` from plan Appendix C, including `work_package`, protocol hash, commit,
   dataset IDs, result, metrics, hashes, `not_run` reasons and `no_pii: true`.
2. `report.md` with: question, pre-registered metric, dataset and split, commands, counts,
   precision/recall/interval, unresolved and bounds, per-archetype and per-family tables,
   negative results, limitations and decision.
3. `command.txt`, `environment.json`, `hashes.json` and the generated report files.
4. A `progress.md` dated entry with the result and the checks actually run.

## 10. Stop/go rules

Stop and publish a negative result if any of the following holds:

- Calibration precision is below **0.70**, or recall falls below **0.75**, or the
  unresolved rate exceeds **20%** with no recorded data-gap explanation.
- The duplicate-suppression change loses recall, drops unresolved cases, or deletes audit
  history.
- The two precision iterations do not support a precision improvement; do not open a new
  holdout to fish.
- Determinism breaks: action-log or state hashes change for a performance-only change.
- A gate is unexecuted. Record `not_run`; never infer a pass.

Go for a new holdout only when the calibration result supports the improvement, the
protocol and power analysis are approved, and the owner authorizes generation.

## 11. Approval and change control

| Role | Signature | Date |
|---|---|---|
| Evaluation lead | pending | |
| Independent reviewer | pending | |
| Project owner | pending | |

Changes after the freeze require a new version and hash. The old hash stays in the evidence
of every result that cited it. See
[`docs/improvement-governance.md`](improvement-governance.md) for the decision log and
owners.
