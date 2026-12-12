# Evaluation at Scale — Phase 7 Protocol and Operations

**Status:** Implemented core; see the Phase 7 report for gate evidence and `not_run` items.
`docs/architecture.md` remains normative for behaviour and `contracts/` for syntax.

This document is the normative Phase 7 protocol. It extends `docs/evaluation.md` without
changing the Phase 3–6 pre-registration that governs the earlier splits.

> **Post-Phase 8 amendment (2026-12-12).** The improvement program's remediation protocol is
> [`docs/improvement-protocol.md`](improvement-protocol.md). It freezes the unresolved-case
> denominator, the new-holdout power analysis, the two-iteration limit and the no-post-unseal
> rule. `configs/eval/improvement_holdout.v1.yaml` is a readiness manifest and is **not**
> authorized for generation. The opened Phase 7 holdout remains read-only; the learning
> holdout remains sealed. Where this document and the improvement protocol differ for a new
> claim, the improvement protocol applies.

## 1. Frozen protocol

`configs/eval/phase7_protocol.v1.yaml` is frozen before the detection holdout opens. Its
canonical SHA-256 is recorded in `DETECTION_UNSEAL.json`, `campaign_manifest.json` and the
report. The primary metric is `case_precision_injection_only`; the primary gate is a point
estimate of at least 0.80 with a two-level cluster bootstrap interval (2,000 resamples,
seed 7). The planning design effect is 1.5 and the target is 300 eligible pooled episodes
with at least 30 injection episodes per archetype.

The recall gate was derived before unseal from the Phase 4 powered calibration point
estimate 0.842: `0.842 - 0.10 = 0.742`, rounded to the nearest 0.05 = **0.75**, above the
0.50 floor. It is a frozen value, not a number chosen after seeing holdout data.

`configs/eval/phase7_campaign.v1.yaml` is data. It names ten calibration seeds, three shift
seeds, three ablation seeds, the primary holdout seed 2027 and replication seeds 2031 and
2032. Adding or removing a cell after the freeze is a protocol change.

## 2. Holdout lifecycle

1. `immune-eval holdout-prepare --authorize-holdout` generates and seals the powered
   detection holdout and writes `holdout_power.json`. The flag is refused without explicit
   owner authorization; decision 2 authorizes a new holdout only after Stage A exits and the
   signed access record exists. It never evaluates the dataset. A short power check stops the
   command; the short dataset is not evaluated.
2. `immune-eval holdout-bind` writes the dataset IDs, manifest hashes, truth hashes, split
   config hash and code version into the protocol. It is refused after any unseal record
   exists.
3. `immune-eval holdout-unseal` verifies the seal, protocol identity, manifest and truth
   hashes and both sign-off roles. It writes `DETECTION_UNSEAL.json` and an access-log
   entry. Opening is one-way.
4. `make eval-holdout` runs the holdout campaign. The default CI matrix never opens it.

The old two-day `ds-c879e431951359d8873f` slice remains sealed and unused. Calibration,
demo, detection-tournament and learning paths call `assert_evaluable`, which refuses every
sealed split. Only the explicit holdout campaign passes the unseal check to the harness.

## 3. Campaign cells and determinism

A scoring cell is one `(section, seed, noise profile)`. The cell ID is a UUIDv5 over the
campaign ID, scenario hash, seed, noise hash, arm and code version. Arms share the same raw
scores, so an arm comparison cannot be confounded by a different dataset or detector run.

- Dataset caches are immutable. A changed dataset needs a new ID and manifest.
- Workers use `spawn`, `PYTHONHASHSEED=0` and single-thread BLAS. Results are merged in
  sorted cell order, never completion order.
- A completed cell is reused only when its `cell.json` matches the task and code version.
  A failed cell is retried once and then recorded with a reason.
- Per-cell `scores.json` is canonical JSON with detector results and joined labels. The
  parent re-evaluates arms from those scores; it does not rerun the detector.

The campaign never writes live metrics, production tables, the API or the demo database.

The campaign code version defaults to the bound `holdout.code_version` once the protocol
identity is bound. Passing a different `--code-version` is refused before any work: the
generated dataset IDs would not match the sealed holdout. The holdout command also verifies
that every bound dataset directory exists and that the bound dataset IDs are reproduced.

Use `P7_WORKERS` for the Make targets and `--resume` to reuse completed cells:

```bash
P7_WORKERS=8 make eval-scale
P7_WORKERS=8 make eval-holdout
```

`--resume` reuses a completed cell only when its `cell.json` matches the task and code
version. A change in code, scenario, noise or protocol causes a clean cell to be rerun.

## 4. Out-of-fold calibration and arm freeze

The ten calibration seeds are assigned round-robin to five folds (two seeds each). For each
fold, per-family Platt calibrators are fitted on the other eight seeds and applied to the
held-out two. The pooled calibration tournament therefore scores every cell with a
calibrator that did not see that cell's labels.

After arm selection, the final calibrator is fitted on all ten calibration seeds and written
to `artifacts/calibrators.json` with a content hash. The holdout uses only this frozen
calibrator, the frozen baseline/innate/family artifacts and the selected arm. A family or
threshold added after the freeze is a protocol violation, not a campaign cell.

## 5. Statistics and gates

`pooled.json` reports, for injection-only and all-truth scopes:

- pooled TP/FP/FN/unresolved/superseded/data-gap counts;
- precision (with unresolved in the denominator), precision excluding unresolved and recall;
- Wilson and two-level cluster-bootstrap intervals;
- observed design effect, effective sample size and the planning value;
- per-run and per-archetype tables, variants and negative controls;
- every gate with `pass`, `fail`, `finding` or `not_run` and a reason code.

The primary interval resamples runs, then clusters within each selected run. For precision
the cluster is the matched episode or unmatched case; for recall it is the episode. A
design effect above 1.5 records the run as underpowered; it does not widen the claim.

The primary gate is a single pre-registered test and is not adjusted. Secondary metrics and
ablation comparisons use Holm–Bonferroni at alpha 0.05. The tournament's own pre-registered
Holm rule is reported separately.

## 6. Shift, variants and controls

Profile A is the tuning profile. Profile B is evaluated with the same frozen arm and
calibrator; the pre-registered maximum drops are 10 points precision and 15 points recall.
Held-out variants use the existing strict injection parameter map; no event field or truth
column is added. The legitimate-pattern set is run injection-free with zero noise and with
profile noise. Negative controls are random alarms matched to the real alarm count, shuffled
labels and a detector-free arm. A control that beats the real result is a finding, not a
hidden row.

## 7. Archive, retention, DLQ and rebuild

`make verify-phase7` does not destroy data. The maintenance commands are:

| Command | Purpose |
|---|---|
| `immune-maintenance archive --run-id ... --from-offset ... --to-offset ...` | Write a SHA-verified Parquet archive and a verified metadata row |
| `immune-maintenance restore --archive ...` | Verify and restore with offsets preserved (`OVERRIDING SYSTEM VALUE`) |
| `immune-maintenance retention --run-id ...` | Dry-run by default; `--apply` requires `--maintenance-url` |
| `immune-maintenance dlq-replay --run-id ... --dead-letter-id ... --reprocess` | Verify the payload hash, replay the log through a fresh engine to the offset, and record the replay evidence; `--outcome ...` records an operator-confirmed attempt instead |
| `immune-maintenance status --run-id ...` | List recovery drills and dead letters |

Retention refuses a range without a verified archive. `immune_app` has no DELETE.
`ops.recovery_drill` is append-only. A repeated poison event stays open with an attempt
count and `resolution_code='poison'`. A projection rebuild is headless; an online swap is
Phase 8.

## 8. Reproducibility

`campaign_manifest.json` records protocol/config/scenario/noise/tolerance/split/budget/
learning/triage hashes, seeds, arms, dataset IDs and manifests, truth hashes, artifact IDs,
code version, lock hash, package/python/host summary, source sequences and per-cell
action-log/state hashes. Wall-clock fields are excluded from its hash.

`make verify-replay` runs a reduced campaign twice in different directories and compares the
canonical action-log, evidence/scores and state hashes and the manifest hash. Docker-only
chaos is recorded `not_run` when the daemon is absent; the phase gate is then explicitly
partial.

## 9. Commands

| Command | Purpose |
|---|---|
| `make test-phase7` | Campaign, statistics, archive, DLQ, holdout guards |
| `make test-phase7-chaos` | In-process stress/chaos |
| `make eval-scale-smoke` | Reduced campaign on the same code path (CI) |
| `make eval-scale` | Calibration/self/shift campaign; holdout stays sealed |
| `make eval-holdout` | One-time powered holdout (signed unseal required) |
| `make verify-replay` | Two-replay hash equality |
| `make verify-phase7` | Non-holdout gate plus the smoke campaign and replay |
| `make phase7-chaos` | Docker-only drills; records `not_run` without Docker |

## 10. Known limitations

- The simulator is a synthetic world. Intervals cover simulator sampling variation, not
  simulator misspecification.
- The all-truth sweep still reconstructs quantity and negative-available differences only;
  a full physical/observed lot-expiry ledger is Phase 8 work.
- The demo audit frame is derived from case geography; the eligible-location frame is
  Phase 8.
- Real-WMS writes remain disabled by ADR-0022. Chaos uses the deterministic stub.
- Campaign reports are file artifacts; the Query/OpenAPI contract is unchanged.
