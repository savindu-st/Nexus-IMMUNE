# Phase 3 Report — Evaluation Spine

**Status:** Complete. Simulator, sealed truth store, matcher, metrics, baseline, datasets,
reports, splits and holdout verified. The Compose stack was rebuilt as `immune:phase3` and all
seven services are healthy; the database path was verified against PostgreSQL on port 55432.
**Date:** 2026-12-06
**Scope:** [`phase-3-evaluation-spine.md`](phase-3-evaluation-spine.md), D3.1–D3.12
**Decisions:** [ADR-0015](../adr/0015-simulator-truth-boundary.md),
[ADR-0016](../adr/0016-truth-episodes-matcher-holdout.md)

## Outcome

The Phase 3 path runs end to end:

```text
scenario + seed + noise profile
  -> SimPy physical world + separate observed scan layer
  -> frozen v1 events + clock-owned ticks
  -> Phase 2 event-time twin and cases
  -> sealed sim_truth injection/episode/balance tables
  -> Parquet dataset + manifest + truth hash
  -> deterministic case-to-episode matcher
  -> injection-only and all-truth precision/recall/latency + intervals
  -> ABC/random equal-budget comparison
  -> JSON + Markdown report + report manifest
```

Reference demo (in-memory, profile A, seed 42):

```text
dataset_id    ds-1fe1336d2601538c9747
run_id        eval-demo-a
events        980
ticks         577
injections    8
episodes      57 (8 injection + 49 natural divergence)
cases         3 (1 matched phantom-receipt case, 2 unresolved natural cases)
action-log    3b9d5f92a13036fdd9b203d2c29cfc596f506455fb771c1ffb6f78b105b0b15f
state hash    af75a7f33e4d641bd86c103e403d45356848841b1d7c990b3434dfe27d1f8c6b
dataset hash  8e2c51ca60637aca3ccad714cb322cd77100fab38c208c9ef465d79879ccf041
truth hash    3bde28d6f09819ca173fb7ae26d15b00b89e32aa5c2112dbac8b90b372939a91
```

Primary report:

| Scope | Precision | Precision (resolved) | Recall | Latency p95 | TP | FP | FN | Unresolved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Injection-only | 0.333 | 1.000 | 0.125 | 3,600,000 ms | 1 | 0 | 7 | 2 |
| All truth | 0.333 | 1.000 | 0.018 | 3,600,000 ms | 1 | 0 | 56 | 2 |

Wilson 95% interval for injection-only precision: 0.061–0.792. This is a three-case demo; it is
not evidence of detector quality. Phase 3 measures; Phase 4 detects.

Equal-budget demo (same 50 audit minutes):

| Arm | Counts | Minutes | Cost (cents) | Value found (cents) | Episodes found |
|---|---:|---:|---:|---:|---:|
| IMMUNE | 1 | 5 | 200 | 3,000 | 1 |
| ABC | 10 | 50 | 2,000 | 69,500 | 8 |
| Random | 10 | 50 | 2,000 | 17,500 | 3 |

The ABC arm is the budget anchor; IMMUNE and random receive the same minutes. IMMUNE spends
less because only one case exists. This is a scaffold, not a routing simulation.

Negative controls: detector-free 0/0, shuffled labels 0.333 precision / 0.018 recall, random
alarms 0.000 precision / 0.000 recall. Random alarms do not beat the real result.

## Work-item evidence

| ID | Delivered | Evidence |
|---|---|---|
| D3.1/SIM1–SIM2 | SimPy physical world and observed scan layer; opening stock events; no simulator ticks | `adapters/simulator/world.py`; `tests/unit/test_eval_simulator.py`; ADR-0015 |
| D3.2/SIM3–SIM4 | Eight archetypes; legitimate-pattern set; noise profiles A/B/clean | `configs/scenarios/eval_demo.yaml`, `configs/noise/*.v1.yaml`; simulator tests; `docs/simulator-fidelity.md` |
| D3.3/TR1–TR3 | Migration `0013_evaluation_truth`; balances, mutations, injections, episodes, manifest; immutability and grants | `migrations/sim_truth/versions/0013_evaluation_truth.py`; `tests/integration/db/test_phase3_truth.py`; `adapters/db/truth.py` |
| D3.4/TR4–TR6 | Tick-grid truth episodes; tolerance boundaries; truth hash; Parquet truth files | `eval/truth.py`; `tests/unit/test_eval_truth.py`; `eval/dataset.py` |
| D3.5/HARN2–HARN3 | Immutable Parquet dataset, cached generation, canonical manifest, file hashes, truth hash | `eval/dataset.py`, `eval/manifest.py`, `eval/parquet.py`; `tests/unit/test_eval_dataset.py`; `contracts/eval/*.schema.json` |
| D3.6/MAT1–MAT5 | Case extraction, exact/zone matching, grace windows, deterministic assignment, provisional/superseded handling | `eval/cases.py`, `eval/matcher.py`; `tests/unit/test_eval_matcher.py` |
| D3.7/MAT4–MAT8 | Injection-only/all-truth precision, recall, latency, unresolved, Wilson/bootstrap intervals, negative controls | `eval/metrics.py`, `eval/stats.py`, `eval/controls.py`; report `metrics.json`; matcher tests |
| D3.8/BASE1–BASE4 | ABC A/B/C schedule, cost model, blind-count error, equal budget, intervals | `eval/baseline.py`; `tests/unit/test_eval_baseline.py`; report baseline table |
| D3.9/HARN1/HARN4/HARN5 | In-memory harness, DuckDB query scaffold, JSON/Markdown reports, report manifest | `eval/harness.py`, `eval/query.py`, `eval/report.py`; canonical replay/ticks in `eval/dataset.py`; report `artifacts/reports/eval-demo-a-ds-1fe1336d2601538c9747/` |
| D3.10/SPLIT1–SPLIT3 | Four split definitions; sealed detection holdout; power analysis and pre-registration | `configs/eval/splits.v1.yaml`; `eval/splits.py`; `docs/power-analysis.md`; holdout artifact |
| D3.11/SPLIT4–SPLIT5 | Profile A/B shift; legitimate-pattern no-alarm fixture; fidelity note | `docs/simulator-fidelity.md`; simulator tests |
| D3.12/DOC1–DOC5 | ADR-0015/0016; evaluation protocol; power analysis; fidelity note; this report | docs set |
| HARN6 | In-memory/PostgreSQL parity | `tests/integration/db/test_phase3_truth.py::test_in_memory_and_postgres_parity`; direct run below |
| HARN7–HARN8/VER1–VER3 | Artifact layout; `eval-dataset`/`eval-demo`/`eval`/`eval-perf`/`test-eval`/`verify-phase3`; CI `eval`/`eval-perf` jobs | `Makefile`; `.github/workflows/ci.yml`; `eval/cli.py` |
| VER4 | `sim_truth` invariants, grants and role denial | `tests/integration/db/test_phase3_truth.py`; 63 DB tests pass |
| VER5–VER8 | CI jobs added; Compose built as `immune:phase3` and healthy; report and handoff | this report; progress log |

## Exit gate

| Criterion | Evidence |
|---|---|
| Simulator deterministic physical world and separate observed stream; missing scans do not change physical truth | `test_same_seed_produces_identical_history`, `test_missing_scan_does_not_change_physical_truth`, `test_simulator_never_emits_ticks` |
| All eight archetypes injectable and produce expected truth episode; legitimate set produces none | `test_all_eight_archetypes_have_injection_episodes`, `test_legitimate_patterns_produce_no_episodes` |
| Same `(scenario, seed, profile)` produces same dataset hash | `test_dataset_is_reproducible`, `test_phase3_demo_is_deterministic`; manifest hash `8e2c51ca…f041` |
| Truth episodes at ticks in sealed tables | `sim_truth.episode`; `test_truth_relations_exist`, tolerance tests |
| Engine roles denied; eval reads; simulator writes | `test_engine_and_read_only_roles_cannot_read_truth`, `test_eval_role_reads_and_simulator_writes` |
| Matcher compatibility and deterministic rule | M-01–M-10 tests; `test_matcher_is_deterministic` |
| Injection-only and all-truth reported side by side | `metrics.json` both tables; `test_json_markdown_matches_and_manifest` |
| Provisional finalized; superseded not FP | `test_provisional_case_scored_on_finalized_outcome`, `test_superseded_case_is_reported_not_false_positive` |
| ABC and equal-budget comparison | `test_abc_schedule_periods`, `test_equal_budget_applies_one_budget`; report baseline |
| In-memory/PostgreSQL same action-log hash | parity test; direct evidence: memory/Postgres both `9210f89f8577458a2c265ca727824eadc1fd8f1d3e2ee2a36f34ffc21b6439a5`, state both `ceabfb19374d3489e8625e08fb9eba0ea85d26ab943c3b0131ba672eff598747` |
| `make eval-demo` JSON/Markdown report and manifest | CLI `immune.eval demo` produced `artifacts/reports/eval-demo-a-ds-1fe1336d2601538c9747/{metrics.json,report.md,matches.parquet,manifest.json}`; `make` absent in shell, direct equivalent used |
| Splits exist; detection holdout sealed; no Phase 3 metric | `configs/eval/splits.v1.yaml`; `artifacts/datasets/ds-c879e431951359d8873f/SEAL.json`; `HOLDOUT_ACCESS.log`; no metrics file; `test_detection_holdout_is_sealed_and_not_evaluable`, `test_holdout_is_not_evaluated` |
| Power analysis pre-registers minimums and effective sample size | `docs/power-analysis.md` |
| `make verify-phase3` passes; Compose recorded or not run | direct equivalents below; `make` unavailable in shell; Compose passed with `docker compose up --build --wait` and live probes |
| Report links every exit criterion and signs handoff | this report |

## Verification run

| Check | Result |
|---|---|
| Ruff check + format check | Clean over `src tests scripts` |
| mypy | Success, 89 source files |
| import-linter | 6/6 contracts kept |
| Non-database suite | **205 passed**, 64 deselected (`pytest -m 'not db and not compose'`) |
| Phase 3 eval suite | **43 passed** (`pytest -m eval`) |
| Phase 3 eval perf | **1 passed**, seven-day 50-SKU slice: generation 2.65 s, evaluation 1.47 s, 5,363 events+ticks, 0.275 ms/event; 100-SKU CLI 2.39 s / 0.437 ms/event |
| Phase 2 recovery | 2 passed |
| Phase 2 perf | 2 passed |
| Database suite | **63 passed** (`pytest -m db tests/integration/db`) against PostgreSQL 16 on port 55432 |
| Migration from empty | `scripts/migrate_check.py`: head `0013`, every relation present |
| Truth grants/immutability | `test_phase3_truth.py` role denial, append-only and no cross-schema FKs |
| In-memory/PostgreSQL parity | Same action-log, state and metrics; hashes above |
| Eval demo | Produced JSON/Markdown/matches/manifest under `artifacts/reports/eval-demo-a-ds-1fe1336d2601538c9747/`; a PostgreSQL run through the Compose database (`eval-compose-1796571406`) reported `storage=postgres`, 8 injections, 57 episodes, 3 cases and action-log `0f147860…76b0` / state `63e7cb6c…7ecd`; replaying the same dataset in memory produced identical hashes |
| Holdout | Dataset `ds-c879e431951359d8873f` generated, sealed, access log written; `immune.eval run` refuses it |
| Security | 4 security tests passed; secret scan clean; `pip-audit` no known vulnerabilities (editable package skipped) |
| Compose smoke | **Passed on operator run**: `docker compose up --build --wait` built `immune:phase3` (172 s), migrate exited successfully with `alembic current` = `0013 (head)`, and all seven services became healthy. API `/healthz`, `/readyz`, UI `/healthz` and `/metrics` probes passed. The `make compose-smoke` wrapper itself was not invoked (no `make` in the agent shell); it is destructive (`down -v`) and was not run against this volume. |
| `make verify-phase3` | **Not invoked as a single target**: `make` is absent in the agent shell. Components were run directly with `uv`; `eval-demo` was run directly. Compose was verified separately with `docker compose up --build --wait`. |

### 120-day performance

Measured with `immune.eval perf` on the reference sandbox (one evaluation run, dataset generation
separate:

| Workload | Events | Ticks | Generation | Evaluation | ms/event incl. ticks |
|---|---:|---:|---:|---:|---:|
| 7 days, 100 SKUs, 5-min ticks | 3,446 | 2,017 | 4.5 s | **2.39 s** | **0.437** |
| 120 days, 100 SKUs, 5-min ticks | 56,072 | 34,561 | 86.2 s | **171.0 s** | **1.886** |
| 120 days, 400 SKUs, 1-min ticks | 56,664 | 172,801 | 52.4 s | **534.3 s** | **2.328** |

The 400-SKU / 172,801-tick / 56,664-event run completes in **8.9 minutes**, inside the
10-minute target. The architecture's full 6,000-events/day / ~720k-event reference workload was
not generated; at 2.3 ms/event it would project to roughly 27 minutes, so the 10-minute target
is **not met for the full event volume**. This is the recorded performance finding allowed by
the plan, not a hidden pass. The dominant cost is per-event twin application and obligation
maintenance, not dataset generation.


## Findings and limitations

1. **Phase 3 recall reflects available detectors, not matcher quality.** Only the
   phantom-receipt/overdue-putaway path opens cases today. Injection-only recall is 0.125
   (1 of 8 archetypes). The matcher and truth episodes cover all eight; Phase 4 must add
   detectors. This is not hidden in the report.
2. **The demo does not meet the pre-registered power target.** Eight injected episodes is a
   slice, not a powered evaluation. `docs/power-analysis.md` pre-registers 30 episodes per
   archetype and effective sample size ≈200; Phase 4/7 must generate that calibration set
   before opening the detection holdout.
3. **Cold-chain and expiry truth are injection-only.** The all-truth sweep reconstructs
   quantity and negative-available divergence from balance ledgers. It does not reconstruct a
   temperature ledger or lot-expiry metadata, so those archetypes appear only as injection
   episodes. The fidelity note records this.
4. **Parquet is written/read through DuckDB in this runtime.** The sandbox's pyarrow wheels
   segfault when `_hashlib`/`hashlib` loads in the same process. The dataset contract remains
   Parquet + manifest + SHA-256; the writer library differs. This is a runtime finding, not a
   contract change.
5. **The `make` wrapper was not run.** No `make` binary is available in the agent shell.
   Database, migrations, tests, CLI and reports were verified directly. Compose was rebuilt
   with `docker compose up --build --wait` after the stale `immune:phase0` image was found;
   the `immune:phase3` stack is healthy. The `make compose-smoke` wrapper itself remains
   uninvoked.
6. **The two-day demo's intervals are wide and exploratory.** Singleton per-archetype counts
   are reported but not gate evidence. The equal-budget comparison is a cost scaffold, not a
   routing simulation.
7. **The simulator is synthetic.** No WMS/pilot calibration was available. Profile A/B
   sensitivity is reported; external validity is not claimed.

## Phase 4 handoff

Phase 4 must follow [`phase-4-detection.md`](phase-4-detection.md). Signed by this report,
with the conditions below:

- [x] `docs/evaluation.md` is normative; matcher and metric definitions are accepted
      (ADR-0016).
- [x] Calibration demo datasets with manifests and truth episodes are generated
      (`ds-1fe1336d2601538c9747`).
- [x] Detection holdout exists, is sealed and has no Phase 3 metric report
      (`ds-c879e431951359d8873f`).
- [x] Matcher and metric code is available to detection work without truth access; engine
      roles have no `sim_truth` grant.
- [x] ABC baseline and equal-budget comparison exist.
- [x] Simulator fidelity and sensitivity note is published.
- [x] `verify-phase3` components pass; this report links the evidence; Compose is recorded as
      built and healthy (`immune:phase3`, seven services).
- [ ] Phase 4 must generate a powered calibration set (30 injected episodes per archetype)
      before any holdout unseal; the Phase 3 demo is a slice.
- [ ] Phase 4 must re-run the profile A/B comparison once detectors exist; Phase 3
      injection-only metrics are flat because seven archetypes have no detector yet.
- [ ] No open Phase 3 blocker remains; the items above are Phase 4 obligations, not Phase 3
      defects.

## Artifacts

| Artifact | Path |
|---|---|
| Demo dataset | `artifacts/datasets/ds-1fe1336d2601538c9747/` |
| Demo report | `artifacts/reports/eval-demo-a-ds-1fe1336d2601538c9747/` |
| PostgreSQL demo dataset/report | `artifacts/datasets/ds-21b9c90771e8582d8e05/`, `artifacts/reports/eval-demo-db-6-ds-21b9c90771e8582d8e05/` |
| Sealed detection holdout | `artifacts/datasets/ds-c879e431951359d8873f/` (`SEAL.json`, `HOLDOUT_ACCESS.log`) |
| Fidelity note | `docs/simulator-fidelity.md` |
| Power analysis | `docs/power-analysis.md` |

Artifacts are gitignored; the small manifests and report metrics are reproducible with
`make eval-demo`, `make eval-demo-db` and `make eval-dataset --scenario ...` direct
equivalents.
