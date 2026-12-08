# IMMUNE — Learning protocol (Phase 6)

This document is normative for Phase 6 behaviour after `docs/architecture.md` and
`contracts/`. It complements ADR-0023 to ADR-0026. The learning loop is deterministic,
truth-isolated and reversible; it never writes stock and never promotes without a checkpoint.

## 1. Mode

| Mode | Memory | Checkpoints | Promotion | Fitness recording |
|---|---|---|---|---|
| `frozen` (default) | not read | not run | never | allowed for reporting |
| `learning` (explicit) | read and written | run at day boundaries | only through shadow gates | yes |

`configs/policy/learning.v1.yaml` is the single source of the mode. `IMMUNE_LEARNING_MODE` is a
test and demo override only; there is no second production source. Detection evaluation always
forces frozen, regardless of the configured demo mode.

Frozen mode does not change the Phase 5 action-log hash. Learning tables are outside that hash
scope; active artifact IDs and policy hashes are recorded in the learning report.

## 2. Labels

- A case label is a `triage.case_outcome` recorded by `human` or `sim_operator`.
- `sim_truth_eval` is not a label source. It is rejected by the API, the application and the
  database.
- `confirmed` is a positive label; `rejected` is a negative label.
- `inconclusive`, `duplicate` and `superseded` are **excluded**: they increment separate
  counters and never enter TP/FP, count fitness, cost fitness or precision.
- Labels are idempotent by `outcome_id`. Re-delivery returns the existing credit set.
- Event-time `recorded_at` is stored separately from processing time. Late labels are accepted;
  counters are commutative and memory ordering uses `(recorded_at, outcome_id)`.
- An open case without an outcome at the window end is **censored**, not negative. Reports
  publish censored counts, ages and at-risk time.
- Audit labels are separate records (`learning.audit_label`), linked to an audit sample. They
  are never case labels and never inflate case precision.

## 3. Fitness and attribution

For a labeled case:

```text
contributors = latest evidence per alarm with detector_family and calibrated_probability
winner        = max by (probability DESC, detector_family ASC, alarm_id ASC)
confirmed     -> winner gets TP; others are contributors
rejected      -> winner gets FP; others are contributors
excluded      -> winner gets excluded; others are contributors

F_count = (TP + prior_tp) / (TP + FP + prior_tp + prior_fp)
F_cost  = (value_tp_cents + prior_cents) / (value_tp_cents + value_fp_cents + prior_cents)
```

A case without detector evidence is `unattributed` and updates no fitness. The count and cost
fitness are reported side by side. Calibration bins are updated on each label; a calibrator can
only be refit inside a checkpoint.

## 4. Signature memory

Key: `(run_id, archetype_family, sku_family, zone_key, shift_type, detector_family)`.

- `sku_family` comes from twin/case metadata when available; otherwise it is `"unknown"`.
- `hit_count` increments on every label. `last_outcome` and `last_outcome_at` only change when
  `(recorded_at, outcome_id)` is newer.
- At `hit_count >= recurrence_hits`, a plan item receives a capped severity uplift and a
  prefilled action/level. The uplift is recorded in the plan item and plan hash.
- Memory never creates an approval, task, control command or stock write.
- Rows contain operational keys and outcome categories only; no approver, operator, device,
  free text or raw payload is stored.

## 5. Checkpoints and registry

A checkpoint runs only when a tick crosses a simulated UTC day boundary and the global
watermark is at or beyond the boundary plus allowed lateness.

```text
checkpoint_id = uuid5(LEARNING_NAMESPACE, "checkpoint:{run_id}:{simulated_day}")
window        = [boundary - window_days, boundary]
```

Candidates are deterministic threshold jitters for configured families. A candidate must pass:

| Gate | Rule |
|---|---|
| Support | `support >= min_support` for the candidate and the active artifact |
| Fitness | `fitness >= active_fitness + fitness_margin` |
| False positives | `false_positive_rate <= max_false_positive_rate` |
| Compute | `compute_seconds <= compute_cap_seconds` |

Only the best passing candidate per family is promoted, through the Phase 4
`ArtifactRegistry.promote()` with reason `learning_checkpoint`. Active artifacts are never
mutated. If no candidate passes, the checkpoint records `skipped` and promotes nothing.

Rollback is manager-only and idempotent; it restores the previous pointer and writes an audit
entry. Retirement marks a family `retired` after the configured evaluations and precision floor;
reinstatement is manager-only and audited. The alarm writer consults `family_state` and skips
alarms from a retired family, so a retired family stops producing new cases without deleting
its artifacts or history.

## 6. Random audits and IPW

- The frame is every eligible SKU-location for a shift, independent of alarms. Unflagged
  locations use the explicit `"unflagged"` archetype stratum.
- Strata: value bucket × zone risk × confidence bucket × archetype family.
- The audit budget reuses `triage.audit_reserve_share` and `minutes_per_count`.
- Selection is deterministic for `(run_id, shift_key, policy_version)`; every sample records
  `selection_probability = n_h / N_h`.
- Audit labels are `confirmed`, `rejected` or `inconclusive`, unique per sample.
- `TP_hat = sum(y_i / p_i)`; `recall_hat = detected_true_positives / TP_hat`.
- Confidence intervals use a cluster bootstrap by stratum with a fixed seed.
- If `TP_hat = 0`, recall is `null` with `zero_estimated_true_positives`.
- Unlabelled samples at the window end are censored. Coverage and labour minutes are reported.
- Audit labels never enter case TP/FP or case precision.

## 7. Persistence and invariants

Migration `0017` creates:

| Table | Mutability |
|---|---|
| `learning.fitness` | versioned update, no delete |
| `learning.credit` | append-only |
| `learning.signature_memory` | versioned update, no delete |
| `learning.calibration_stats` | versioned update, no delete |
| `learning.audit_sample` | insert once; status/label link only |
| `learning.audit_label` | append-only; unique per sample |
| `learning.checkpoint` | insert once; terminal fields only |
| `learning.candidate` | insert once |
| `learning.family_state` | versioned update, no delete |
| `learning.retirement` | append-only |

`immune_app` has SELECT/INSERT on learning tables and UPDATE only on mutable aggregates and
terminal checkpoint fields. `immune_readonly` and `immune_eval` have SELECT. The control writer,
simulator and audit roles have no learning access. `sim_truth` remains denied to the engine.

## 8. Evaluation and holdouts

The pre-registered protocol is `configs/eval/learning_protocol.v1.yaml`; its hash is recorded
before the learning holdout is opened. `open_learning_holdout()` requires a sealed dataset,
the protocol hash and an evaluation-owner/manager sign-off, and writes
`LEARNING_PROTOCOL.json` and an access-log entry. The detection holdout is refused for all Phase 6 paths and remains sealed for Phase 7.

`immune-eval learning-eval` reports:

- label counts, delay/missing/noise parameters and censoring;
- learning-on, frozen and strong-baseline arms;
- fitness and cost fitness;
- a shuffled-label negative control;
- audit coverage, IPW recall and interval;
- the protocol and policy hashes, and the holdout access status.

Phase 6 does not retrain detectors, so learning-on and frozen detection precision/recall are
identical by construction. A zero-lift or negative result is published unchanged.

## 9. API

Read models:

```text
GET /v1/runs/{run_id}/learning/status
GET /v1/runs/{run_id}/learning/fitness
GET /v1/runs/{run_id}/learning/memory
GET /v1/runs/{run_id}/learning/checkpoints
GET /v1/runs/{run_id}/learning/checkpoints/{checkpoint_id}
GET /v1/runs/{run_id}/learning/audits
GET /v1/runs/{run_id}/learning/report
```

Commands:

```text
POST /v1/runs/{run_id}/learning/checkpoints/{checkpoint_id}/rollback   manager
POST /v1/runs/{run_id}/learning/families/{family}/reinstate            manager
POST /v1/runs/{run_id}/learning/audits/{sample_id}/label               controller
```

There is no force-promote endpoint. Reads require a demo/authenticated read role. Commands
require `Idempotency-Key`; responses contain no identity or free text.

## 10. Limitations

- Phase 6 audit planning is exercised in-process; a production online scheduler is Phase 7/8.
- Checkpoints run in the existing worker process; a dedicated learning worker is a scale
  decision.
- Candidate mutation is scalar-threshold jitter only. V-detector/clonal repertoire evolution is
  out of Phase 6 scope.
- The demo report is not the learning holdout. The holdout stays sealed unless opened under the
  protocol.
- The demo audit frame is derived from detected case geography; the estimator is tested on
  known populations and production must use the eligible-location frame.
