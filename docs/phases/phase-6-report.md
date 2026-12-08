# Phase 6 — Learning: Report

**Status:** Fully verified — `make verify-phase6`, 81 DB tests and `immune:phase6` Compose probes pass
**Date:** 2026-12-07
**Plan:** [`docs/phases/phase-6-learning.md`](phase-6-learning.md)
**Protocol:** [`docs/learning.md`](../../docs/learning.md); ADR-0023 to ADR-0026
**Migration:** `0017 (head)`
**Sign-off:** Project owner reviewed and signed off this report, ADR-0023 to ADR-0026 and
[`docs/learning.md`](../learning.md) on **2026-12-08**. The learning and detection holdouts remain
sealed; opening the learning holdout still needs a separate decision and signed access record.

## 1. Summary

Phase 6 adds a deterministic, truth-isolated learning loop:

- case outcomes are the only case labels, with `human`/`sim_operator` only;
- immediate count and cost fitness with highest-π attribution;
- signature memory with a capped severity uplift and response prefill, never auto-execution;
- simulated-day checkpoints, deterministic threshold candidates, shadow gates, registry
  promotion, rollback and family retirement/reinstatement;
- risk-stratified random audits with recorded selection probabilities, IPW recall and a
  cluster-bootstrap interval;
- a pre-registered learning protocol, a gated learning-holdout opener and a learning report;
- migration `0017`, in-memory and PostgreSQL repositories, API/UI read models and metrics.

The detection holdout remains sealed. No event-contract field or type changed.

## 2. Deliverable evidence

| ID | Deliverable | Evidence | Status |
|---|---|---|---|
| D6.1 | Label validation, late labels and censoring | `test_learning_domain.py`, `test_learning_service.py`, `test_learning_api.py` | Pass |
| D6.2 | Fitness, cost fitness and attribution | formula and tie-break tests; `/learning/fitness` | Pass |
| D6.3 | Signature memory and learning-mode response | key/upsert/late-label/cap tests; plan memory fields; frozen test | Pass |
| D6.4 | Checkpoints, candidates, promotion, rollback, retirement | checkpoint promotion/rollback/retirement tests; `learning_checkpoint` reason | Pass |
| D6.5 | Random audits and IPW | known-population estimator, censoring, plan and separation tests | Pass |
| D6.6 | Learning-on/off report | `learning-eval` report below; negative control | Pass (demo, holdout sealed) |
| D6.7 | Migration `0017` and grants | offline SQL, head `0017`, `migrate-check`, **81/81 DB tests** after the filter fix | Pass |
| D6.8 | API/UI read models | 10 endpoints, OpenAPI examples, RBAC/idempotency tests, `/learning` UI | Pass |
| D6.9 | Observability | learning counters/gauges/histograms; privacy-safe structured logs | Pass (unit) |
| D6.10 | ADRs, `docs/learning.md`, report | ADR-0023..0026, protocol and this report | Pass |
| D6.11 | Verification gate | `make verify-phase6` passed; CI `learning`/`learning-perf` added; `immune:phase6` probes pass | Pass |

## 3. Verification evidence

### Run in this environment

| Check | Result |
|---|---|
| `ruff check src tests scripts` | Pass |
| `ruff format --check src tests scripts` | Pass |
| `mypy src` | **123 files**, no issues |
| `lint-imports` | **6/6** contracts kept |
| `pytest -m 'not db and not compose'` | **324 passed**, 82 deselected |
| `pytest -m learning` | **33 passed** |
| `pytest -m learning_perf -q -s` | 2 passed; 10,000 labels × 20 candidates **0.014 s**; 2,000-resample IPW **0.291 s** |
| `pytest -m contract` | **34 passed** |
| `pytest -m api` | **25 passed** |
| `alembic heads` | `0017 (head)` |
| `alembic upgrade head --sql` | Full offline SQL generated successfully |

### Gate run

- `make verify-phase6` passed. Final line:
  `Phase 6 verification complete (Compose is verified separately).`
- Evidence: Ruff/format clean; mypy **123 files**; import-linter **6/6**; **166 unit**, 10
  property, 34 contract, 9 golden, 25 API, 33 learning, **2 learning-perf**, 30 triage, 44 eval,
  2 recovery, 3 perf, **81 DB**, 4 security; secret scan clean; `pip-audit` no known
  vulnerabilities; `migrate-check` head `0017`.
- The first DB run was **80/81**: the Phase 6 `list_retirements` optional filter passed a
  `NULL` parameter without a type, so psycopg raised `AmbiguousParameter`. The four optional
  filters in `PostgresLearningRepository` now cast the parameter to `text`; the rerun passed
  **81/81**.
- Learning perf: 10,000 labels × 20 candidates **0.014 s**; 2,000-resample IPW **0.291 s**.

### Compose

- `docker compose up -d --build --wait` built `immune:phase6` in **138.8 s**.
- All six long-running services are healthy: postgres, api, worker, control-writer, simulator
  and ui. The one-shot `migrate` exited successfully.
- `docker compose run --rm migrate alembic current` reports `0017 (head)`.
- API `/healthz`, `/readyz` (`storage=postgresql`) and UI `/healthz`/`/learning` (200) pass.
- `/v1/runs/run-2026-01-05-a/learning/status` returns frozen mode with config hash
  `06a6e13927b3791710a7604dc10877837a68224752a343ef26586ad714a82a29`; fitness, memory,
  checkpoints and audits return empty pages; the report returns zero labels/censoring.
- `/metrics` exposes `immune_learning_*`; `/v1/runs/run-2026-01-05-a/audit/verify` returns
  `audit_chain_ok=true`.

### Still not run

- The learning holdout was **not opened**. Only the demo/calibration split was evaluated.

This is an explicit Phase 6 gate item, not a claimed pass.

## 4. Learning report evidence

Command:

```bash
uv run python -m immune.eval learning-eval --out artifacts
```

Report: `artifacts/reports/learning/eval-demo-a/learning.json` and `learning.md`.

| Field | Value |
|---|---|
| Dataset | `ds-9a860262e8aa52c3a4b5` |
| Run | `eval-demo-a`; split `calibration` |
| Protocol hash | `551012732cb4abb5077dcc2ce5255140c7feb171529d8a1b96fba44c0cd60197` |
| Learning policy | `policy.learning.v1`; hash `e20df9de7902d170cf2c1c893cf7465caa45109f8744ce858cdacac43d40f517` |
| Report hash | `42db45e2ee1a4a3f56830e61d6cf3d7862badae2534fc05f24db64595f2cd7b2` |
| Labels | 8 total: 7 confirmed, 1 rejected |
| Censoring | 1 open case censored; 9 open cases; ages 29 h |
| Audit frame | 9 locations; 3 planned samples; selection probability `0.333333` |
| IPW recall | `0.888888` [0.888888–0.888888], 3 labelled, 0 censored, ESS 3 |
| Weighted Brier | `0.007119` |
| Negative control | balanced pseudo-labels: fitness `0.750000`, 2 TP / 0 FP |

Arms:

| Arm | Precision | Recall | Fitness | Cost fitness | Brier |
|---|---|---|---|---|---|
| learning_on | 0.888889 | 1.000000 | 0.800000 | 0.800000 | 0.000000 |
| frozen | 0.888889 | 1.000000 | 0.800000 | 0.800000 | 0.000000 |
| strong_baseline | 0.888889 | 1.000000 | 0.800000 | 0.800000 | 0.000000 |

**Result: no learning lift on this demo.** Phase 6 does not retrain detectors; learning-on and
frozen detection precision/recall are identical by construction. The report publishes this as a
negative result. The checkpoint path was exercised in tests, not in the demo report, because
the demo has no active candidate family artifact with enough labels.

## 5. Safety and invariant evidence

- Truth source rejection is tested at the application boundary; the API request schema only
  accepts `human`/`sim_operator`; the database check constraint and grants reject other
  sources.
- `learning.credit`, `learning.audit_label`, `learning.candidate` and `learning.retirement`
  reject UPDATE/DELETE in migration `0017`.
- Fitness, memory, calibration and family state require `version = OLD.version + 1` and reject
  deletes.
- Audit samples allow only status/label-link changes; probabilities and frame fields are
  immutable.
- Checkpoints allow only terminal fields and reject terminal status changes.
- `sim_truth` remains denied to `immune_app`; the control writer, simulator and audit roles get
  no learning grants.
- The alarm writer consults `family_state` and skips a retired family; the detection test
  `test_retired_family_is_skipped_by_the_alarm_writer` covers it.
- Import-linter keeps application/memory/domain free of the evaluation harness; a source-level
  leak test is included in the learning evaluation tests.
- No new event type, envelope field or control-path write was added.

## 6. Frozen-mode regression

Phase 5 golden hashes are unchanged; the 324-test non-DB run includes the golden and Phase 5
suites. Memory fields are omitted from plan items when absent, so existing plan hashes are
byte-for-byte unchanged. Frozen mode does not run checkpoints or read memory; the unit test
`test_frozen_mode_does_not_read_memory_or_run_checkpoints` covers the boundary.

## 7. Known limitations

- The demo report is not the learning holdout. The holdout remains sealed; opening it requires
  the committed protocol hash and a signed access record.
- The demo audit frame is derived from detected case geography, so it is not a production
  sampling frame. The estimator is tested on a known population and with censoring.
- The demo label simulation labels detected cases as if they had reached a controller outcome;
  the missing-label rate is the censoring mechanism. Production censors a case with no recorded
  outcome at the window end.
- The negative control has only 8 labels and wide variance; it did not exceed the real fitness
  in this run, but it is not a powered null test.
- The demo has no active `residual_z`/`poisson_residual`/`dwell_sequence` artifact with enough
  labels, so the report records no promotion. Promotion, rollback and retirement are covered by
  tests.
- PostgreSQL (`0017`, **81 DB tests**) and `immune:phase6` Compose probes pass; the first DB
  run exposed the now-fixed `AmbiguousParameter` filter bug.
- A dedicated learning worker and production online audit scheduler remain Phase 7/8 work.

## 8. Phase 7 handoff

Phase 7 may start now that the gate, PostgreSQL and Compose evidence are recorded. It must not
unseal the detection holdout without the Phase 7 unseal ADR. The learning protocol, policy and
report hashes above are the reproducibility anchors for scale runs.

## 9. Implementation decisions applied

The ten defaults in plan §14 were applied as written:

1. `configs/policy/learning.v1.yaml` is the mode source; `IMMUNE_LEARNING_MODE` is a test/demo
   override and there is no second production source.
2. Cost fitness uses confirmed value-at-risk cents and the triage false-alarm cost with a
   configured prior.
3. Signature memory uses case/twin `sku_family` (or `product_family`) and the explicit
   `"unknown"` fallback; a missing family still records recurrence but the uplift cap applies.
4. Candidate scope is scalar-threshold jitter for `residual_z`, `poisson_residual` and
   `dwell_sequence`; the V-detector/clonal spike is not implemented.
5. Promotion reasons `learning_checkpoint` and `retirement` are an additive enum extension in
   migration `0017`.
6. Retirement is `learning.family_state` plus an append-only retirement history; artifacts and
   promotion history are never deleted. Reinstatement is manager-only.
7. Audit labels live in `learning.audit_label` with event time; no new event type.
8. Unflagged locations use the explicit `"unflagged"` archetype stratum; the IPW estimator
   records per-stratum probabilities and censors open samples.
9. The protocol hash and sign-off are required before `open_learning_holdout()`; the detection
   holdout remains Phase 7.
10. UI scope is minimal read-only learning views plus manager rollback/reinstate; there is no
    force-promote button.
